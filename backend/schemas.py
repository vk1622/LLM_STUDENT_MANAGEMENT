from pydantic import BaseModel, Field


class AgentQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class AgentQueryResponse(BaseModel):
    session_id: str
    question: str
    answer: str
    intent: dict
    plan: list[dict] = Field(default_factory=list)
    steps: list[dict] = Field(default_factory=list)
    queries: list[dict] = Field(default_factory=list)
    sql: str = ""
    execution: dict
    analysis: dict
    activities: list[dict]
    follow_up_questions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
