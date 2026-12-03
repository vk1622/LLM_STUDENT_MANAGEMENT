import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from agent.graph import AutonomousAgent
from agent.memory import ConversationMemory
from backend.schemas import AgentQueryRequest, AgentQueryResponse
from config.settings import resolve_database_path, settings
from database.connection import DatabaseManager
from database.schema_inspector import SchemaInspector
from data.create_temp_database import create_database

app = FastAPI(title="Autonomous University Intelligence System", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

memory = ConversationMemory()


def initialize_database_path(database_path: Path) -> Path:
    if database_path.exists():
        return database_path
    if os.getenv("VERCEL"):
        runtime_database_path = Path(tempfile.gettempdir()) / "yantrix_temp_university.db"
        if not runtime_database_path.exists():
            return create_database(runtime_database_path)
        return runtime_database_path
    return create_database()


database_path = initialize_database_path(resolve_database_path())

database = DatabaseManager(database_path)
inspector = SchemaInspector(database)
agent = AutonomousAgent(database_path)


@app.get("/api/health")
def health():
    status = database.status()
    return {"status": "healthy" if status["connected"] else "database_missing", **status}


@app.get("/api/database/status")
def database_status():
    return database.status()


@app.get("/api/database/tables")
def database_tables():
    try:
        return {"tables": inspector.tables()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/database/schema")
def database_schema():
    try:
        return inspector.schema()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/dashboard/overview")
def dashboard_overview():
    try:
        tables = inspector.tables()
        schema = inspector.schema()
        return {
            "status": "connected",
            "temporary_fixture": database.status()["is_temporary_fixture"],
            "table_count": len(tables),
            "record_count": sum(table["row_count"] for table in tables),
            "tables": tables,
            "llm_configured": bool(
                (settings.llm_provider.lower() == "gemini" and settings.gemini_api_key)
                or (settings.llm_provider.lower() in ("openai", "compatible") and settings.openai_api_key)
            ),
            "recent_query_activity": [
                {"question": record["question"], "timestamp": record["timestamp"]}
                for record in memory.get("global")[-10:]
            ],
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/agent/query", response_model=AgentQueryResponse)
def agent_query(request: AgentQueryRequest):
    session_id = request.session_id or "global"
    context = memory.get(session_id)
    try:
        result = agent.run(request.question, session_id=session_id, context=context)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {exc}")
    record = {
        "query_id": len(memory.get(session_id)) + 1,
        "session_id": session_id,
        "question": request.question,
        "timestamp": __import__("datetime").datetime.now().isoformat(),
        "result": result,
    }
    memory.add(session_id, record)
    memory.add("global", record)
    return AgentQueryResponse(**result)


@app.get("/api/agent/activity/{session_id}")
def agent_activity(session_id: str):
    records = memory.get(session_id)
    if not records:
        return {"activities": []}
    return {"activities": records[-1]["result"].get("activities", [])}


@app.get("/api/history")
def history():
    return {"history": memory.get("global")}


@app.get("/api/history/{query_id}")
def history_item(query_id: int):
    for record in memory.get("global"):
        if record["query_id"] == query_id:
            return record
    raise HTTPException(status_code=404, detail="Query history item not found")


frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
