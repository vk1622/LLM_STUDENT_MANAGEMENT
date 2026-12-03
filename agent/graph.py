import re
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

import requests

from agent.llm_provider import LLMConfigurationError, LLMProvider
from agent.state import Activity, AgentState
from analytics.analysis import analyse_records
from config.settings import settings
from database.connection import DatabaseManager
from database.query_executor import QueryExecutor
from database.schema_inspector import SchemaInspector
from database.sql_validator import validate_readonly_sql


def _request_failure_label(error: requests.RequestException) -> str:
    status_code = getattr(getattr(error, "response", None), "status_code", None)
    return f"HTTP {status_code}" if status_code is not None else type(error).__name__


class AutonomousAgent:
    def __init__(self, database_path: str):
        self.database = DatabaseManager(database_path)
        self.schema = SchemaInspector(self.database)
        self.provider = LLMProvider()

    def run(
        self,
        question: str,
        session_id: str | None = None,
        context: list[dict] | None = None,
        activity_callback: Callable[[Activity], None] | None = None,
    ) -> dict:
        state: AgentState = {
            "session_id": session_id or str(uuid4()),
            "question": question,
            "context": context or [],
            "attempts": 0,
            "activities": [],
            "warnings": [],
            "steps": [],
            "queries": [],
        }

        def stage(name: str, message: str, status: str = "running") -> None:
            activity: Activity = {
                "stage": name,
                "status": status,
                "message": message,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            state["activities"].append(activity)
            if activity_callback:
                activity_callback(activity)

        stage("Understanding question", "Identifying requested data and operations")
        state["intent"] = self._understand_intent(question)
        stage("Understanding question", "Question intent identified", "completed")

        stage("Inspecting database schema", "Discovering tables, columns, and join candidates")
        state["schema_summary"] = self.schema.llm_schema_summary()
        table_names = {table["name"] for table in self.schema.tables()}
        stage("Inspecting database schema", "Schema inspection completed", "completed")

        stage("Planning operations", "Breaking the request into bounded investigation steps")
        try:
            plan = self.provider.plan_investigation(question, state["schema_summary"])
        except LLMConfigurationError as exc:
            state["warnings"].append(str(exc))
            plan = self._deterministic_plan(question)
            stage("Planning operations", "Using a local plan because no model is configured", "completed")
        except requests.RequestException as exc:
            warning = (
                f"The configured LLM provider request failed ({_request_failure_label(exc)}); "
                "a bounded local plan was used."
            )
            state["warnings"].append(warning)
            plan = self._deterministic_plan(question)
            stage("Planning operations", "Using a local plan after a provider request failure", "completed")
        except (ValueError, KeyError, TypeError):
            state["warnings"].append(
                "The model planner was unavailable or returned an invalid plan; a bounded local plan was used."
            )
            plan = self._deterministic_plan(question)
            stage("Planning operations", "Using a local plan after a planner error", "completed")
        else:
            stage("Planning operations", f"Created {len(plan)} investigation step(s)", "completed")
        state["plan"] = plan

        executor = QueryExecutor(self.database, table_names, settings.max_rows)
        for step in plan:
            step_result = self._execute_step(
                step,
                state,
                executor,
                table_names,
                stage,
            )
            state["steps"].append(step_result)

        successful_steps = [step for step in state["steps"] if step["status"] == "success"]
        state["queries"] = [
            {
                "id": step["id"],
                "title": step["title"],
                "question": step["question"],
                "sql": step["sql"],
                "status": step["status"],
                "execution": step["execution"],
                "analysis": step["analysis"],
            }
            for step in state["steps"]
        ]
        if successful_steps:
            latest = successful_steps[-1]
            state["sql"] = latest["sql"]
            state["execution"] = latest["execution"]
            visualizations = [
                {"step_id": step["id"], "title": step["title"], **step["analysis"]}
                for step in successful_steps
            ]
            recommendations = self._recommendations(question, successful_steps)
            state["analysis"] = {
                "summary": {
                    "successful_steps": len(successful_steps),
                    "total_steps": len(state["steps"]),
                    "records_returned": sum(
                        len(step["execution"]["records"]) for step in successful_steps
                    ),
                },
                "chart": next(
                    (item["chart"] for item in reversed(visualizations) if item.get("chart")),
                    None,
                ),
                "visualizations": visualizations,
                "recommendations": recommendations,
            }
            stage("Validating findings", "Findings are linked to successful query results", "completed")
            state["answer"] = self._build_answer(state, successful_steps)
            state["follow_up_questions"] = self._follow_up_questions(question)
        else:
            state["error"] = "No investigation steps completed successfully."
            failed = next(
                (step["execution"] for step in reversed(state["steps"])),
                {"status": "error", "records": [], "columns": [], "duration_ms": 0},
            )
            state["sql"] = next((step["sql"] for step in reversed(state["steps"]) if step["sql"]), "")
            state["execution"] = failed
            state["analysis"] = {
                "summary": {"successful_steps": 0, "total_steps": len(state["steps"])},
                "chart": None,
                "visualizations": [],
                "recommendations": [],
            }
            reasons = [
                f'{step["title"]}: {step.get("error", "query failed")}'
                for step in state["steps"]
            ]
            state["answer"] = " ".join(reasons) or (
                "The investigation could not be completed. Review the activity details and SQL errors."
            )
            state["follow_up_questions"] = []

        return self._finish_state(state, stage)

    def _execute_step(
        self,
        step: dict,
        state: AgentState,
        executor: QueryExecutor,
        table_names: set[str],
        stage: Callable[[str, str, str], None],
    ) -> dict:
        title = step["title"]
        step_question = step["question"]
        unsupported = self._unsupported_reason(step_question, state["schema_summary"])
        if unsupported:
            stage("Validating evidence", f"{title}: {unsupported}", "error")
            return {
                "id": step["id"],
                "title": title,
                "question": step_question,
                "status": "unsupported",
                "sql": "",
                "execution": {
                    "status": "unsupported",
                    "records": [],
                    "columns": [],
                    "duration_ms": 0,
                    "validation": "Not executed: required data is absent",
                    "error": unsupported,
                },
                "analysis": {"summary": {"record_count": 0}, "chart": None, "recommendations": []},
                "error": unsupported,
            }

        sql = ""
        execution = {
            "status": "error",
            "records": [],
            "columns": [],
            "duration_ms": 0,
            "validation": "Not executed",
            "error": "Query was not executed",
        }
        attempt_context = list(state["context"])

        for attempt in range(1, settings.agent_max_attempts + 1):
            state["attempts"] += 1
            stage("Generating SQL", f"{title}: generating a read-only query (attempt {attempt})", "running")
            try:
                sql = self.provider.generate_sql(
                    step_question,
                    state["schema_summary"],
                    attempt_context,
                )
            except LLMConfigurationError as exc:
                if str(exc) not in state["warnings"]:
                    state["warnings"].append(str(exc))
                sql = self._deterministic_sql(step_question, state["schema_summary"])
                if not sql:
                    execution["error"] = (
                        "The LLM is not configured and no safe local SQL pattern matches this question; "
                        "configure a provider or refine the question."
                    )
                    stage("Generating SQL", f"{title}: {execution['error']}", "error")
                    break
                stage("Generating SQL", f"{title}: using local SQL generation", "completed")
            except requests.RequestException as exc:
                failure = _request_failure_label(exc)
                warning = (
                    f"The configured LLM provider request failed ({failure}); "
                    "local SQL generation was attempted."
                )
                if warning not in state["warnings"]:
                    state["warnings"].append(warning)
                sql = self._deterministic_sql(step_question, state["schema_summary"])
                if not sql:
                    execution["error"] = (
                        "The database schema was inspected successfully, but the configured LLM provider "
                        f"request failed ({failure}) and no safe local SQL pattern matches this question."
                    )
                    stage("Generating SQL", f"{title}: {execution['error']}", "error")
                    break
                stage("Generating SQL", f"{title}: using local SQL after provider failure", "completed")
            else:
                stage("Generating SQL", f"{title}: SQL generated", "completed")

            stage("Validating SQL", f"{title}: checking syntax, tables, and read-only rules", "running")
            valid, validation_message, validated_sql = validate_readonly_sql(
                sql,
                table_names,
                settings.max_rows,
            )
            if not valid:
                execution = executor.execute(sql)
                stage("Validating SQL", f"{title}: {validation_message}", "error")
            else:
                stage("Validating SQL", f"{title}: read-only query validated", "completed")
                stage("Executing query", f"{title}: querying the active database", "running")
                execution = executor.execute(validated_sql)
                stage(
                    "Executing query",
                    f"{title}: returned {len(execution['records'])} row(s)",
                    "completed" if execution["status"] == "success" else "error",
                )

            if execution["status"] == "success":
                records = execution["records"]
                columns = execution["columns"]
                if any(set(record) != set(columns) for record in records):
                    execution["status"] = "error"
                    execution["error"] = "Query rows did not match the returned column list."
                else:
                    stage(
                        "Validating results",
                        f"{title}: checked {len(records)} returned row(s) against the query columns",
                        "completed",
                    )
                    break

            error = execution.get("error") or execution.get("validation") or "Query failed"
            stage("Query recovery", f"{title}: {error}", "error")
            attempt_context.append({
                "question": step_question,
                "sql": sql,
                "error": error,
            })

        result = {
            "id": step["id"],
            "title": title,
            "question": step_question,
            "status": execution["status"],
            "sql": execution.get("sql", sql),
            "execution": execution,
            "analysis": (
                analyse_records(execution["records"], execution["columns"], step_question)
                if execution["status"] == "success"
                else {"summary": {"record_count": 0}, "chart": None, "recommendations": []}
            ),
        }
        if execution["status"] != "success":
            result["error"] = execution.get("error") or execution.get("validation")
        return result

    def _understand_intent(self, question: str) -> dict:
        question_lower = question.lower()
        if any(word in question_lower for word in ("compare", "highest", "average", "statistics")):
            intent = "comparison"
        elif any(word in question_lower for word in ("list", "show", "find", "which", "who")):
            intent = "retrieval"
        elif any(word in question_lower for word in ("count", "total", "how many")):
            intent = "aggregation"
        else:
            intent = "investigation"
        return {"intent": intent, "question": question}

    def _deterministic_plan(self, question: str) -> list[dict]:
        clauses = [
            clause.strip(" ,")
            for clause in re.split(
                r";\s*|,\s*(?=(?:and\s+)?(?:compare|identify|find|calculate|show|list|measure|"
                r"report|analyze|analyse|determine|how|which|what)\b)|\s+and\s+"
                r"(?=(?:compare|identify|find|calculate|show|list|measure|report|"
                r"analyze|analyse|determine|how|which|what)\b)",
                question,
                flags=re.IGNORECASE,
            )
            if clause.strip(" ,")
        ][:4]
        if not clauses:
            clauses = [question]
        return [
            {"id": f"step_{index}", "title": f"Investigation {index}", "question": clause}
            for index, clause in enumerate(clauses, start=1)
        ]

    def _deterministic_sql(self, question: str, schema_summary: str) -> str:
        lower = question.lower()
        tables = {}
        current = None
        for line in schema_summary.splitlines():
            if line.startswith("TABLE "):
                current = line.split()[1].rstrip(":")
                tables[current] = set()
                column_part = line.split(":", 1)[1] if ":" in line else ""
                for item in column_part.split(", "):
                    if " (" in item:
                        tables[current].add(item.split(" (", 1)[0])

        if (
            re.search(r"\b(?:show|list|what|which|display)\b", lower)
            and re.search(r"\b(?:available\s+)?tables?\b", lower)
        ):
            escaped_names = [name.replace("'", "''") for name in sorted(tables)]
            value_rows = ", ".join("('" + name + "')" for name in escaped_names)
            if value_rows:
                return f"SELECT column1 AS table_name FROM (VALUES {value_rows})"

        if "attendance" in lower and re.search(r"\b(?:average|avg|mean)\b", lower):
            attendance_columns = tables.get("attendance", set())
            if {"classes_attended", "total_classes"} <= attendance_columns:
                if (
                    "department" in lower
                    and "students" in tables
                    and {"student_id", "department"} <= tables["students"]
                    and "student_id" in attendance_columns
                ):
                    return (
                        "SELECT s.department, ROUND(AVG(100.0 * a.classes_attended / "
                        "NULLIF(a.total_classes, 0)), 2) AS average_attendance "
                        "FROM attendance a JOIN students s ON s.student_id=a.student_id "
                        "WHERE a.total_classes > 0 GROUP BY s.department "
                        "ORDER BY average_attendance DESC"
                    )
                return (
                    "SELECT ROUND(AVG(100.0 * classes_attended / NULLIF(total_classes, 0)), 2) "
                    "AS average_attendance FROM attendance WHERE total_classes > 0"
                )
            if "attendance_percent" in tables.get("students", set()):
                return (
                    "SELECT ROUND(AVG(attendance_percent), 2) AS average_attendance "
                    "FROM students WHERE attendance_percent IS NOT NULL"
                )
            if "attendance_percent" in attendance_columns:
                return (
                    "SELECT ROUND(AVG(attendance_percent), 2) AS average_attendance "
                    "FROM attendance WHERE attendance_percent IS NOT NULL"
                )

        if re.search(r"\b(?:count|how many|total number of)\b", lower):
            count_targets = {
                "students": ("student", "students"),
                "courses": ("course", "courses"),
                "departments": ("department", "departments"),
                "enrollments": ("enrollment", "enrollments"),
                "attendance": ("attendance", "attendances"),
                "assessments": ("assessment", "assessments"),
                "fee_payments": ("payment", "payments", "fee payment", "fee payments"),
            }
            target = next(
                (
                    table for table, terms in count_targets.items()
                    if table in tables and any(
                        re.search(rf"\b{re.escape(term)}\b", lower) for term in terms
                    )
                ),
                None,
            )
            if target:
                alias = {
                    "students": "students",
                    "courses": "courses",
                    "departments": "departments",
                    "enrollments": "enrollments",
                    "attendance": "attendance",
                    "assessments": "assessments",
                    "fee_payments": "payments",
                }[target]
                return f'SELECT COUNT(*) AS total_{alias} FROM "{target}"'

        if (
            "students" in lower
            and "by department" in lower
            and {"students"} <= set(tables)
            and "department" in tables["students"]
        ):
            return (
                "SELECT department, COUNT(*) AS student_count FROM students "
                "GROUP BY department ORDER BY student_count DESC"
            )
        if "enrollment" in lower and {"students", "enrollments"} <= set(tables):
            if (
                "department" in tables["students"]
                and "student_id" in tables["students"]
                and "student_id" in tables["enrollments"]
                and "academic_year" in tables["enrollments"]
            ):
                return (
                    "SELECT s.department, e.academic_year, "
                    "COUNT(DISTINCT e.student_id) AS enrollment_count "
                    "FROM enrollments e JOIN students s ON s.student_id=e.student_id "
                    "GROUP BY s.department, e.academic_year "
                    "ORDER BY e.academic_year, s.department"
                )
        if "department" in lower and "average" in lower:
            if {"students", "assessments"} <= set(tables) and {
                "student_id", "internal_marks", "exam_marks", "assignment_score"
            } <= tables["assessments"] and {"student_id", "department"} <= tables["students"]:
                return (
                    "SELECT s.department, ROUND(AVG(a.internal_marks + a.exam_marks + "
                    "a.assignment_score) / 3.0, 2) AS average_marks "
                    "FROM students s JOIN assessments a ON a.student_id=s.student_id "
                    "GROUP BY s.department ORDER BY average_marks DESC"
                )
            if (
                {"departments", "students", "enrollments"} <= set(tables)
                and {"department_id", "department_name"} <= tables["departments"]
                and {"department_id", "student_id"} <= tables["students"]
                and {"student_id", "marks"} <= tables["enrollments"]
            ):
                return (
                    "SELECT d.department_name, ROUND(AVG(e.marks), 2) AS average_marks "
                    "FROM departments d JOIN students s ON s.department_id=d.department_id "
                    "JOIN enrollments e ON e.student_id=s.student_id "
                    "GROUP BY d.department_id, d.department_name ORDER BY average_marks DESC"
                )
        if (
            "attendance" in lower
            and "attendance" in tables
            and "students" in tables
            and "student_id" in tables["students"]
        ):
            required = {"student_id", "classes_attended", "total_classes"}
            if required <= tables["attendance"]:
                name_column = "full_name" if "full_name" in tables["students"] else "student_id"
                return (
                    f"SELECT s.{name_column}, ROUND(a.classes_attended * 100.0 / "
                    "NULLIF(a.total_classes, 0), 2) AS attendance_percent "
                    "FROM attendance a JOIN students s ON s.student_id=a.student_id "
                    "ORDER BY attendance_percent DESC"
                )
        if "fee" in lower or "payment" in lower:
            if (
                "fee_payments" in tables
                and {"payment_status", "total_fees", "amount_paid"} <= tables["fee_payments"]
            ):
                return (
                    "SELECT payment_status, COUNT(*) AS payment_count, "
                    "ROUND(SUM(total_fees), 2) AS total_fees, "
                    "ROUND(SUM(amount_paid), 2) AS amount_paid "
                    "FROM fee_payments GROUP BY payment_status"
                )
        if "students" in lower and "students" in tables:
            if "full_name" in tables["students"]:
                if "computer science" in lower and "department" in tables["students"]:
                    columns = [
                        name for name in ("student_id", "full_name", "department", "semester")
                        if name in tables["students"]
                    ]
                    return (
                        "SELECT " + ", ".join(columns) + " "
                        "FROM students WHERE department='Computer Science'"
                    )
                columns = [name for name in (
                    "student_id", "full_name", "department", "semester", "admission_year"
                ) if name in tables["students"]]
                return "SELECT " + ", ".join(columns) + " FROM students"
            return "SELECT * FROM students"
        if "course" in lower and "courses" in tables:
            columns = [name for name in (
                "course_id", "course_name", "faculty_name", "department"
            ) if name in tables["courses"]]
            return "SELECT " + ", ".join(columns) + " FROM courses" if columns else "SELECT * FROM courses"
        if "departments" in lower and "departments" in tables:
            return "SELECT * FROM departments"
        return ""

    def _unsupported_reason(self, question: str, schema_summary: str) -> str | None:
        lower = question.lower()
        if not any(term in lower for term in ("faculty", "staff", "instructor")):
            return None
        if not any(term in lower for term in ("strength", "availability", "capacity", "ratio")):
            return None
        table_names = {
            line.split()[1].rstrip(":").lower()
            for line in schema_summary.splitlines()
            if line.startswith("TABLE ")
        }
        if any(re.search(r"(faculty|staff|instructor)", name) for name in table_names):
            return None
        return (
            "A faculty or staff roster/capacity table is not present in the active schema, "
            "so this metric cannot be calculated from the available records."
        )

    def _recommendations(self, question: str, steps: list[dict]) -> list[str]:
        lower = question.lower()
        if not any(term in lower for term in ("recommend", "suggest", "attention", "declin")):
            return []

        declines = []
        found_time_series = False
        for step in steps:
            records = step["execution"]["records"]
            columns = step["execution"]["columns"]
            department = next((name for name in columns if "department" in name.lower()), None)
            period = next(
                (
                    name for name in columns
                    if re.search(r"(^|_)(academic_year|year|semester|term|date|period)(_|$)", name, re.I)
                ),
                None,
            )
            metric = next(
                (
                    name for name in columns
                    if re.search(r"(enroll|student|count|total)", name, re.I)
                    and name not in {department, period}
                ),
                None,
            )
            if not department or not period or not metric:
                continue

            grouped: dict[str, list[tuple[tuple, str, float]]] = {}
            for record in records:
                value = record.get(metric)
                period_value = record.get(period)
                department_value = record.get(department)
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and period_value is not None
                    and department_value is not None
                ):
                    period_text = str(period_value)
                    digits = re.findall(r"\d+", period_text)
                    sort_key = (
                        (0, tuple(int(digit) for digit in digits), period_text.lower())
                        if digits
                        else (1, (period_text.lower(),), period_text.lower())
                    )
                    grouped.setdefault(str(department_value), []).append(
                        (sort_key, period_text, float(value))
                    )

            for department_name, observations in grouped.items():
                period_keys = {item[0] for item in observations}
                if len(period_keys) < 2 or len(period_keys) != len(observations):
                    continue
                found_time_series = True
                ordered = sorted(observations, key=lambda item: item[0])
                first = ordered[0]
                last = ordered[-1]
                if last[2] < first[2]:
                    decline = first[2] - last[2]
                    declines.append(
                        f"{department_name} decreased by {decline:g} "
                        f"({first[2]:g} to {last[2]:g}) from {first[1]} to {last[1]}."
                    )

        if declines:
            return [
                "The returned period-aligned records show these declines: "
                + " ".join(declines[:5])
                + " Verify full period coverage before making administrative changes."
            ]
        if found_time_series:
            return [
                "No department showed a decline in the returned period-aligned records; "
                "verify full period coverage before concluding that enrollment is stable."
            ]
        return [
            "No administrative priority is recommended from these results: the returned evidence does not "
            "contain department-level enrollment counts across multiple periods."
        ]

    def _build_answer(self, state: AgentState, steps: list[dict]) -> str:
        findings = []
        for step in steps:
            records = step["execution"]["records"]
            finding = f'{step["title"]}: {len(records)} record(s) returned.'
            if len(records) == 1:
                values = [
                    f"{key}={value}"
                    for key, value in records[0].items()
                    if value is not None
                ][:4]
                if values:
                    finding += " " + "; ".join(values) + "."
            findings.append(finding)

        failed_steps = [step for step in state["steps"] if step["status"] != "success"]
        for step in failed_steps:
            findings.append(f'{step["title"]}: not completed ({step.get("error", "query failed")}).')

        answer = " ".join(findings)
        question = state["question"].lower()
        schema = state["schema_summary"].lower()
        has_unsupported_faculty_step = any(
            step["status"] == "unsupported" and "faculty" in step["question"].lower()
            for step in state["steps"]
        )
        table_names = {
            line.split()[1].rstrip(":")
            for line in state["schema_summary"].splitlines()
            if line.startswith("TABLE ")
        }
        has_faculty_table = any(
            re.search(r"(faculty|staff|instructor)", table_name, re.I)
            for table_name in table_names
        )
        if (
            not has_unsupported_faculty_step
            and "faculty" in question
            and not has_faculty_table
            and "faculty_name" in schema
        ):
            answer += (
                " Limitation: courses include a faculty_name field, but there is no separate faculty "
                "roster or capacity data to measure faculty strength or availability."
            )
        elif not has_unsupported_faculty_step and "faculty" in question and not has_faculty_table:
            answer += (
                " Limitation: the active schema has no faculty or staff roster, so faculty strength "
                "or availability cannot be calculated."
            )

        recommendations = state.get("analysis", {}).get("recommendations", [])
        if recommendations:
            answer += " Recommendation: " + " ".join(recommendations)
        warnings = state.get("warnings", [])
        if warnings:
            answer += " Notice: " + " ".join(dict.fromkeys(warnings))
        return answer

    def _follow_up_questions(self, question: str) -> list[str]:
        lower = question.lower()
        if "department" in lower:
            return ["Compare departments by enrollment", "Show the department results as a chart"]
        return ["Show a breakdown of these results", "Compare results across departments"]

    def _finish_state(self, state: AgentState, stage: Callable[[str, str, str], None]) -> dict:
        state.setdefault("follow_up_questions", [])
        state.setdefault("answer", "The request could not be completed safely.")
        state.setdefault(
            "execution",
            {
                "status": "error",
                "records": [],
                "columns": [],
                "duration_ms": 0,
                "sql": state.get("sql", ""),
                "validation": "Not executed",
            },
        )
        state.setdefault(
            "analysis",
            {"summary": {}, "chart": None, "visualizations": [], "recommendations": []},
        )
        stage(
            "Complete",
            state.get("error", "Investigation completed"),
            "error" if state.get("error") else "completed",
        )
        return dict(state)
