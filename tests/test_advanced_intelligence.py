import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import requests

from agent.graph import AutonomousAgent
from agent.llm_provider import LLMProvider
from analytics.analysis import analyse_records, detect_database_anomalies
from database.connection import DatabaseManager
from database.schema_inspector import SchemaInspector


def create_database(path: Path) -> Path:
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE departments (department_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE students (
            student_id INTEGER PRIMARY KEY,
            department_id INTEGER,
            department TEXT
        );
        CREATE TABLE enrollments (
            enrollment_id INTEGER PRIMARY KEY,
            student_id INTEGER REFERENCES students(student_id),
            academic_year TEXT
        );
        CREATE TABLE metrics (metric_id INTEGER PRIMARY KEY, score REAL);
        INSERT INTO departments VALUES (1, 'Science'), (2, 'Arts');
        INSERT INTO students VALUES (1, 1, 'Science');
        INSERT INTO students VALUES (2, 2, 'Arts');
        INSERT INTO enrollments VALUES (1, 1, '2024');
        INSERT INTO metrics VALUES (1, 10), (2, 10), (3, 10), (4, 10), (5, 100);
        """
    )
    connection.commit()
    connection.close()
    return path


def test_relationship_discovery_marks_declared_and_inferred_links(tmp_path):
    inspector = SchemaInspector(DatabaseManager(create_database(tmp_path / "relations.db")))

    relationships = inspector.relationships()

    inferred = next(
        item for item in relationships
        if item["source_table"] == "students" and item["source_column"] == "department_id"
    )
    declared = next(
        item for item in relationships
        if item["source_table"] == "enrollments" and item["source_column"] == "student_id"
    )
    assert inferred["kind"] == "inferred"
    assert inferred["target_table"] == "departments"
    assert declared["kind"] == "declared"
    assert declared["confidence"] == "verified"


def test_planner_normalizes_bounded_json_steps(monkeypatch):
    provider = LLMProvider()
    monkeypatch.setattr(
        provider,
        "_generate",
        lambda prompt: '{"steps":[{"title":"Enrollment trend","question":"Count enrollments by year"}]}',
    )

    plan = provider.plan_investigation("Show enrollment trends", "TABLE enrollments: academic_year")

    assert plan == [{
        "id": "step_1",
        "title": "Enrollment trend",
        "question": "Count enrollments by year",
    }]


def test_agent_executes_each_planned_query_and_emits_activities(tmp_path):
    path = create_database(tmp_path / "agent.db")
    agent = AutonomousAgent(str(path))

    class FakeProvider:
        def plan_investigation(self, question, schema_summary):
            return [
                {"id": "step_1", "title": "Student total", "question": "Count students"},
                {"id": "step_2", "title": "Department comparison", "question": "Compare students by department"},
            ]

        def generate_sql(self, question, schema_summary, context):
            if "Count students" in question:
                return "SELECT COUNT(*) AS total_students FROM students"
            return "SELECT department, COUNT(*) AS student_count FROM students GROUP BY department"

    agent.provider = FakeProvider()
    streamed_activities = []

    result = agent.run(
        "Count students and compare by department",
        activity_callback=streamed_activities.append,
    )

    assert len(result["steps"]) == 2
    assert all(step["status"] == "success" for step in result["steps"])
    assert result["steps"][0]["execution"]["records"] == [{"total_students": 2}]
    assert sorted(result["steps"][1]["execution"]["records"], key=lambda row: row["department"]) == [
        {"department": "Arts", "student_count": 1},
        {"department": "Science", "student_count": 1},
    ]
    assert result["analysis"]["visualizations"][1]["chart"]["type"] == "bar"
    assert result["queries"][1]["analysis"]["chart"]["type"] == "bar"
    assert streamed_activities
    assert any(item["stage"] == "Executing query" for item in streamed_activities)
    assert result["activities"] == streamed_activities


def test_anomaly_detection_reports_observed_outlier_and_coverage(tmp_path):
    database = DatabaseManager(create_database(tmp_path / "anomalies.db"))
    inspector = SchemaInspector(database)

    report = detect_database_anomalies(database, inspector)

    metric_signal = next(
        anomaly for anomaly in report["anomalies"]
        if anomaly["table"] == "metrics" and anomaly["column"] == "score"
    )
    assert metric_signal["outlier_count"] == 1
    assert metric_signal["sample_records"] == [{"record_id": 5, "value": 100.0}]
    assert metric_signal["coverage_complete"]


def test_visualization_selection_handles_kpis_and_distribution_charts():
    distribution = analyse_records(
        [{"department": "Science", "student_count": 8}, {"department": "Arts", "student_count": 4}],
        ["department", "student_count"],
        "Show student distribution by department",
    )
    kpi = analyse_records([{"total_students": 12}], ["total_students"], "How many students?")
    trend = analyse_records(
        [
            {"department": "Science", "academic_year": "2023", "enrollment_count": 10},
            {"department": "Science", "academic_year": "2024", "enrollment_count": 7},
            {"department": "Arts", "academic_year": "2023", "enrollment_count": 4},
            {"department": "Arts", "academic_year": "2024", "enrollment_count": 5},
        ],
        ["department", "academic_year", "enrollment_count"],
        "Show enrollment trends by year",
    )

    assert distribution["chart"]["type"] == "pie"
    assert kpi["chart"]["type"] == "kpi"
    assert trend["chart"] == {
        "type": "line",
        "x": "academic_year",
        "y": "enrollment_count",
        "series": "department",
    }


def test_recommendations_only_name_departments_with_observed_declines(tmp_path):
    agent = AutonomousAgent(str(create_database(tmp_path / "recommendations.db")))
    steps = [{
        "execution": {
            "columns": ["department", "academic_year", "enrollment_count"],
            "records": [
                {"department": "Science", "academic_year": "2023", "enrollment_count": 10},
                {"department": "Science", "academic_year": "2024", "enrollment_count": 7},
                {"department": "Arts", "academic_year": "2023", "enrollment_count": 4},
                {"department": "Arts", "academic_year": "2024", "enrollment_count": 5},
            ],
        },
    }]

    recommendations = agent._recommendations("Identify declining enrollments and suggest attention", steps)

    assert len(recommendations) == 1
    assert "Science decreased by 3" in recommendations[0]
    assert "Arts" not in recommendations[0]


def test_faculty_strength_is_marked_unsupported_without_roster_data(tmp_path):
    agent = AutonomousAgent(str(create_database(tmp_path / "faculty.db")))
    schema_summary = agent.schema.llm_schema_summary()

    plan = agent._deterministic_plan(
        "Identify departments with declining enrollment, compare faculty strength, "
        "and suggest which departments need attention."
    )
    reason = agent._unsupported_reason(
        "Compare faculty strength by department",
        schema_summary,
    )

    assert len(plan) == 2
    assert "suggest which departments" in plan[1]["question"]
    assert reason is not None
    assert "cannot be calculated" in reason
    assert agent._deterministic_sql("Forecast the moon", schema_summary) == ""


def test_agent_uses_local_fallback_and_marks_missing_faculty_data(tmp_path):
    from agent.llm_provider import LLMConfigurationError

    agent = AutonomousAgent(str(create_database(tmp_path / "local-fallback.db")))

    class UnconfiguredProvider:
        def plan_investigation(self, question, schema_summary):
            raise LLMConfigurationError("LLM provider is not configured")

        def generate_sql(self, question, schema_summary, context):
            raise LLMConfigurationError("LLM provider is not configured")

    agent.provider = UnconfiguredProvider()
    result = agent.run(
        "Identify departments with declining student enrollment, compare their faculty strength, "
        "and suggest which departments need administrative attention."
    )

    assert len(result["steps"]) == 2
    assert result["steps"][0]["status"] == "success"
    assert result["steps"][0]["execution"]["records"]
    assert result["steps"][1]["status"] == "unsupported"
    assert "cannot be calculated" in result["steps"][1]["error"]


def test_offline_fallback_answers_attendance_average_and_table_list(tmp_path):
    path = tmp_path / "attendance.db"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE students (
            student_id INTEGER PRIMARY KEY,
            full_name TEXT,
            department TEXT
        );
        CREATE TABLE attendance (
            attendance_id INTEGER PRIMARY KEY,
            student_id INTEGER,
            classes_attended INTEGER,
            total_classes INTEGER
        );
        INSERT INTO students VALUES (1, 'Student One', 'Science');
        INSERT INTO students VALUES (2, 'Student Two', 'Arts');
        INSERT INTO attendance VALUES (1, 1, 3, 4), (2, 2, 4, 4);
        """
    )
    connection.commit()
    connection.close()

    agent = AutonomousAgent(str(path))

    class UnavailableProvider:
        def plan_investigation(self, question, schema_summary):
            raise requests.ConnectionError()

        def generate_sql(self, question, schema_summary, context):
            raise requests.ConnectionError()

    agent.provider = UnavailableProvider()

    attendance_result = agent.run("What is the average attendance?")
    tables_result = agent.run("Show me the available tables")

    assert attendance_result["steps"][0]["status"] == "success"
    assert attendance_result["execution"]["records"] == [{"average_attendance": 87.5}]
    assert any("ConnectionError" in warning for warning in attendance_result["warnings"])
    assert tables_result["steps"][0]["status"] == "success"
    assert [row["table_name"] for row in tables_result["execution"]["records"]] == [
        "attendance",
        "students",
    ]


def test_stream_endpoint_emits_activity_before_the_result(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main

    def fake_run(question, session_id, context, activity_callback):
        activity = {
            "stage": "Planning operations",
            "status": "running",
            "message": "Planning",
            "timestamp": "2025-01-01T00:00:00+00:00",
        }
        activity_callback(activity)
        return {
            "session_id": session_id,
            "question": question,
            "answer": "One record returned.",
            "intent": {"intent": "retrieval"},
            "plan": [],
            "steps": [],
            "queries": [],
            "sql": "SELECT 1",
            "execution": {
                "status": "success",
                "records": [{"value": 1}],
                "columns": ["value"],
                "duration_ms": 1,
            },
            "analysis": {"summary": {}, "chart": None},
            "activities": [activity],
            "follow_up_questions": [],
            "warnings": [],
        }

    monkeypatch.setattr(main.agent, "run", fake_run)
    session_id = str(uuid4())

    response = TestClient(main.app).post(
        "/api/agent/query/stream",
        json={"question": "Count records", "session_id": session_id},
    )

    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert [event["type"] for event in events] == ["activity", "result"]
