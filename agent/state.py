from typing import Any, Literal, TypedDict


class Activity(TypedDict, total=False):
    stage: str
    status: Literal["running", "completed", "error"]
    message: str
    timestamp: str


class AgentState(TypedDict, total=False):
    session_id: str
    question: str
    context: list[dict]
    intent: dict
    plan: list[str]
    schema_summary: str
    sql: str
    execution: dict
    analysis: dict
    answer: str
    follow_up_questions: list[str]
    activities: list[Activity]
    error: str
    attempts: int
