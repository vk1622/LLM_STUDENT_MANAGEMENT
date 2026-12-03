import re
from datetime import datetime, timezone
from uuid import uuid4

from agent.llm_provider import LLMConfigurationError, LLMProvider
from agent.state import AgentState
from analytics.analysis import analyse_records
from config.settings import settings
from database.connection import DatabaseManager
from database.query_executor import QueryExecutor
from database.schema_inspector import SchemaInspector


class AutonomousAgent:
    def __init__(self, database_path: str):
        self.database = DatabaseManager(database_path)
        self.schema = SchemaInspector(self.database)
        self.provider = LLMProvider()

    def run(self, question: str, session_id: str | None = None, context: list[dict] | None = None) -> dict:
        state: AgentState = {
            "session_id": session_id or str(uuid4()),
            "question": question,
            "context": context or [],
            "attempts": 0,
            "activities": [],
        }
        state = self._stage(state, "Understanding intent", "Identifying requested data and operations")
        state["intent"] = self._understand_intent(question)
        state = self._stage(state, "Inspecting schema", "Discovering tables, columns and relationships")
        try:
            state["schema_summary"] = self.schema.llm_schema_summary()
        except Exception as exc:
            state["error"] = str(exc)
            return self._finish_state(state)

        state = self._stage(state, "Planning operations", "Building an execution plan")
        state["plan"] = self._plan(state["intent"])

        while state["attempts"] < settings.agent_max_attempts:
            state["attempts"] += 1
            state = self._stage(state, "Generating SQL", f"Attempt {state['attempts']} of {settings.agent_max_attempts}")
            try:
                state["sql"] = self._generate_sql(question, state)
            except LLMConfigurationError as exc:
                state["error"] = None
                state["warning"] = str(exc)
                state["sql"] = self._deterministic_sql(question, state["schema_summary"])
                state = self._stage(state, "Deterministic fallback", "Using schema-safe local SQL generation", "completed")
            except Exception as exc:
                state["error"] = f"LLM generation failed: {exc}"
                state["sql"] = self._deterministic_sql(question, state["schema_summary"])

            state = self._stage(state, "Validating SQL", "Checking syntax and read-only restrictions")
            schema = self.schema.schema()
            tables = {table["name"] for table in schema["tables"]}
            executor = QueryExecutor(self.database, tables, settings.max_rows)
            execution = executor.execute(state["sql"])
            state["execution"] = execution
            if execution["status"] == "success":
                state = self._stage(state, "Executing query", "Query executed against the read-only database")
                break
            state = self._stage(state, "Query recovery", execution.get("validation") or execution.get("error", "Unknown error"), "error")

        if not state.get("execution") or state["execution"]["status"] != "success":
            state["error"] = state["execution"].get("error") or state["execution"].get("validation", "Query could not be executed")
            return self._finish_state(state)

        state = self._stage(state, "Analysing results", "Calculating summaries and selecting visualisations")
        state["analysis"] = analyse_records(state["execution"]["records"], state["execution"]["columns"], question)
        state = self._stage(state, "Preparing response", "Communicating findings and follow-up questions")
        state["answer"] = self._build_answer(state)
        state["follow_up_questions"] = self._follow_up_questions(question)
        return self._finish_state(state)

    def _stage(self, state: AgentState, stage: str, message: str, status: str = "running") -> AgentState:
        state.setdefault("activities", []).append({
            "stage": stage,
            "status": status,
            "message": message,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        return state

    def _understand_intent(self, question: str) -> dict:
        question_lower = question.lower()
        if any(word in question_lower for word in ("compare", "highest", "average", "average", "statistics")):
            intent = "comparison"
        elif any(word in question_lower for word in ("list", "show", "find", "which", "who")):
            intent = "retrieval"
        elif any(word in question_lower for word in ("count", "total", "how many")):
            intent = "aggregation"
        else:
            intent = "investigation"
        return {"intent": intent, "question": question}

    def _plan(self, intent: dict) -> list[str]:
        return ["Inspect relevant tables", "Generate a SELECT query", "Validate read-only SQL",
                "Execute and analyse results", "Prepare an evidence-based response"]

    def _generate_sql(self, question: str, state: AgentState) -> str:
        return self.provider.generate_sql(question, state["schema_summary"], state["context"])

    def _deterministic_sql(self, question: str, schema_summary: str) -> str:
        lower = question.lower()
        tables = {}
        current = None
        for line in schema_summary.splitlines():
            if line.startswith("TABLE "):
                current = line.split()[1].rstrip(":")
                tables[current] = set()
            elif current and " (" in line:
                pass
            elif current:
                pass
            if current and line.startswith("TABLE "):
                column_part = line.split(":", 1)[1] if ":" in line else ""
                for item in column_part.split(", "):
                    if " (" in item:
                        tables[current].add(item.split(" (", 1)[0])
        if "how many" in lower or "total number" in lower:
            if "students" in tables:
                return "SELECT COUNT(*) AS total_students FROM students"
        if "department" in lower and "average" in lower:
            if {"students", "assessments"} <= set(tables):
                return ("SELECT s.department, ROUND(AVG(a.internal_marks + a.exam_marks + a.assignment_score) / 3.0, 2) AS average_marks "
                        "FROM students s JOIN assessments a ON a.student_id=s.student_id "
                        "GROUP BY s.department ORDER BY average_marks DESC")
            if {"departments", "students", "enrollments"} <= set(tables):
                return ("SELECT d.department_name, ROUND(AVG(e.marks), 2) AS average_marks "
                        "FROM departments d JOIN students s ON s.department_id=d.department_id "
                        "JOIN enrollments e ON e.student_id=s.student_id "
                        "GROUP BY d.department_id, d.department_name ORDER BY average_marks DESC")
        if "attendance" in lower and "attendance" in tables and "students" in tables:
            return ("SELECT s.full_name, ROUND(a.classes_attended * 100.0 / NULLIF(a.total_classes, 0), 2) AS attendance_percent "
                    "FROM attendance a JOIN students s ON s.student_id=a.student_id "
                    "ORDER BY attendance_percent DESC")
        if "fee" in lower or "payment" in lower:
            if "fee_payments" in tables:
                return ("SELECT payment_status, COUNT(*) AS payment_count, "
                        "ROUND(SUM(total_fees), 2) AS total_fees, ROUND(SUM(amount_paid), 2) AS amount_paid "
                        "FROM fee_payments GROUP BY payment_status")
        if "students" in lower and "students" in tables:
            if "full_name" in tables["students"]:
                if "computer science" in lower:
                    return ("SELECT student_id, full_name, department, semester "
                            "FROM students WHERE department='Computer Science'")
                return "SELECT student_id, full_name, department, semester, admission_year FROM students"
            if "name" in tables["students"]:
                return "SELECT * FROM students"
        if "course" in lower and "courses" in tables:
            return "SELECT course_id, course_name, faculty_name, department FROM courses"
        if "departments" in lower and "departments" in tables:
            return "SELECT department_id, department_name, building FROM departments"
        first_table = sorted(tables)[0] if tables else "sqlite_master"
        return f'SELECT * FROM "{first_table}"'

    def _build_answer(self, state: AgentState) -> str:
        records = state["execution"]["records"]
        if not records:
            return "The database returned no matching records. The question may need a different filter or the requested data may not be available."
        count = len(records)
        return f"I found {count} record{'s' if count != 1 else ''} in the supplied SQLite database."

    def _follow_up_questions(self, question: str) -> list[str]:
        lower = question.lower()
        if "department" in lower:
            return ["Show the departments in a bar chart", "Which department has the highest average marks?",
                    "List the students in the top department"]
        return ["Show total students", "Compare departments", "Which students have attendance above 80%"]

    def _finish_state(self, state: AgentState) -> dict:
        state.setdefault("follow_up_questions", [])
        state.setdefault("answer", "The request could not be completed safely.")
        state.setdefault("execution", {"status": "error", "records": [], "columns": [], "duration_ms": 0,
                                       "sql": state.get("sql", ""), "validation": "Not executed"})
        state.setdefault("analysis", {"summary": {}, "chart": None})
        state["activities"].append({
            "stage": "Complete",
            "status": "error" if state.get("error") else "completed",
            "message": state.get("error", "Agent workflow completed"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        return dict(state)
