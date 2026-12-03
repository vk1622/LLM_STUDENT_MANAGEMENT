import requests
from config.settings import settings


class LLMConfigurationError(RuntimeError):
    pass


class LLMProvider:
    def generate_sql(self, question: str, schema_summary: str, context: list[dict] | None = None) -> str:
        provider = settings.llm_provider.lower()
        context_text = "\n".join(
            f"User: {item.get('question', '')}\nAnswer SQL: {item.get('sql', '')}"
            for item in (context or [])[-3:]
        )
        prompt = (
            "You are a SQLite SQL generator. Return only one read-only SELECT statement. "
            "Use only the supplied tables and columns. Never modify data. "
            f"\nSCHEMA:\n{schema_summary}\n"
            f"\nCONTEXT:\n{context_text}\n"
            f"\nQUESTION:\n{question}\n"
        )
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
        candidates = response.json().get("candidates", [])
        if not candidates:
            raise LLMConfigurationError("Gemini returned no SQL candidate")
        return candidates[0]["content"]["parts"][0]["text"].strip()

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
        return response.json()["choices"][0]["message"]["content"].strip()
