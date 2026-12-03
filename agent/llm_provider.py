import json
import re

import requests
from config.settings import settings


class LLMConfigurationError(RuntimeError):
    pass


class LLMProvider:
    def generate_sql(self, question: str, schema_summary: str, context: list[dict] | None = None) -> str:
        context_text = "\n".join(
            f"Question: {item.get('question', '')}\nSQL: {item.get('sql', '')}\n"
            f"Execution feedback: {item.get('error', '')}"
            for item in (context or [])[-3:]
        )
        prompt = (
            "You are a SQLite SQL generator. Return only one read-only SELECT statement. "
            "Use only the supplied tables and columns. Never modify data. "
            f"\nSCHEMA:\n{schema_summary}\n"
            f"\nCONTEXT:\n{context_text}\n"
            f"\nQUESTION:\n{question}\n"
        )
        return self._generate(prompt)

    def plan_investigation(self, question: str, schema_summary: str) -> list[dict]:
        prompt = (
            "You are planning a read-only university database investigation. "
            "Break the question into the smallest useful sequence of independent SQL questions. "
            "Return JSON only, in this exact shape: "
            '{"steps":[{"title":"short label","question":"one answerable database question"}]}. '
            "Use 1 to 4 steps. Do not write SQL, invent tables, or include recommendations. "
            "If part of the request cannot be answered from the schema, make that limitation explicit "
            "in a step question instead of assuming data exists.\n"
            f"\nSCHEMA:\n{schema_summary}\n"
            f"\nQUESTION:\n{question}\n"
        )
        response = self._generate(prompt)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.strip(), flags=re.I)
        payload = json.loads(cleaned)
        steps = payload.get("steps") if isinstance(payload, dict) else None
        if not isinstance(steps, list) or not 1 <= len(steps) <= 4:
            raise ValueError("The investigation planner returned an invalid number of steps.")

        normalized = []
        for index, step in enumerate(steps, start=1):
            if not isinstance(step, dict):
                raise ValueError("The investigation planner returned an invalid step.")
            title = step.get("title")
            step_question = step.get("question")
            if not isinstance(title, str) or not title.strip():
                raise ValueError("The investigation planner returned a step without a title.")
            if not isinstance(step_question, str) or not step_question.strip():
                raise ValueError("The investigation planner returned a step without a question.")
            normalized.append({
                "id": f"step_{index}",
                "title": title.strip()[:120],
                "question": step_question.strip()[:2000],
            })
        return normalized

    def _generate(self, prompt: str) -> str:
        provider = settings.llm_provider.lower()
        if provider == "gemini" and settings.gemini_api_key:
            return self._gemini(prompt)
        if provider in ("openai", "compatible") and settings.openai_api_key:
            return self._openai(prompt)
        raise LLMConfigurationError(
            "No LLM API key is configured. Set GEMINI_API_KEY or OPENAI_API_KEY in .env."
        )

    def _gemini(self, prompt: str) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.llm_model}:generateContent"
        response = requests.post(url, params={"key": settings.gemini_api_key},
                                 json={"contents": [{"parts": [{"text": prompt}]}]},
                                 timeout=30)
        response.raise_for_status()
        try:
            candidates = response.json().get("candidates", [])
        except (AttributeError, ValueError) as exc:
            raise LLMConfigurationError("Gemini returned an invalid response") from exc
        if not candidates:
            raise LLMConfigurationError("Gemini returned no content candidate")
        try:
            return candidates[0]["content"]["parts"][0]["text"].strip()
        except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMConfigurationError("Gemini returned an invalid content response") from exc

    def _openai(self, prompt: str) -> str:
        response = requests.post(
            f"{settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}",
                     "Content-Type": "application/json"},
            json={"model": settings.llm_model,
                  "messages": [{"role": "user", "content": prompt}],
                  "temperature": 0},
            timeout=30,
        )
        response.raise_for_status()
        try:
            return response.json()["choices"][0]["message"]["content"].strip()
        except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMConfigurationError("OpenAI-compatible provider returned an invalid response") from exc
