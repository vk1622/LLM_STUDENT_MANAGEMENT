import asyncio
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from agent.graph import AutonomousAgent
from agent.memory import ConversationMemory
from backend.schemas import AgentQueryRequest, AgentQueryResponse
from analytics.analysis import detect_database_anomalies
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
    _record_query(session_id, request.question, result)
    return AgentQueryResponse(**result)


@app.post("/api/agent/query/stream")
async def agent_query_stream(request: AgentQueryRequest):
    session_id = request.session_id or "global"
    context = memory.get(session_id)
    events: asyncio.Queue = asyncio.Queue()
    complete = object()
    loop = asyncio.get_running_loop()

    def publish(event):
        loop.call_soon_threadsafe(events.put_nowait, event)

    def run_agent():
        try:
            result = agent.run(
                request.question,
                session_id=session_id,
                context=context,
                activity_callback=lambda activity: publish({
                    "type": "activity",
                    "activity": activity,
                }),
            )
            _record_query(session_id, request.question, result)
            publish({"type": "result", "result": result})
        except Exception as exc:
            publish({"type": "error", "message": f"Agent execution failed: {exc}"})
        finally:
            publish(complete)

    Thread(target=run_agent, daemon=True).start()

    async def stream_events():
        while True:
            event = await events.get()
            if event is complete:
                break
            yield f"data: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(
        stream_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/analytics/anomalies")
def analytics_anomalies():
    try:
        return detect_database_anomalies(database, inspector, settings.max_rows)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Anomaly analysis failed: {exc}")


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


def _record_query(session_id: str, question: str, result: dict) -> None:
    record = {
        "query_id": len(memory.get(session_id)) + 1,
        "session_id": session_id,
        "question": question,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "result": result,
    }
    memory.add(session_id, record)
    memory.add("global", record)


frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
