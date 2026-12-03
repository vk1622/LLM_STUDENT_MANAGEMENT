from pydantic import BaseModel, Field


class AgentQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class AgentQueryResponse(BaseModel):
    session_id: str
    question: str
    answer: str
    intent: dict
    plan: list[str] = []
    sql: str = ""
    execution: dict
    analysis: dict
    activities: list[dict]
    follow_up_questions: list[str] = []
    error: str | None = None
