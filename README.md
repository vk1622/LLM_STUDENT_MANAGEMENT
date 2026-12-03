# Autonomous University Intelligence System

A modular FastAPI/Streamlit agentic application for safe, schema-driven SQLite investigation.

## Temporary database

The project starts with `data/temp_university.db`, explicitly labeled as a development fixture. It is generated from `data/create_temp_database.py` and is not represented as a supplied university database.

## Setup

```powershell
py -3.14 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
python data/create_temp_database.py
python run.py
```

Open Streamlit at `http://127.0.0.1:8501` and FastAPI docs at `http://127.0.0.1:8000/docs`.

## LLM configuration

Set `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env`. Without a key, the app reports the configuration requirement and can use only clearly labeled local schema-safe fallback SQL for basic questions.

Set `UNIVERSITY_DATABASE_PATH` to the absolute path of the real supplied university SQLite database.

## Security

- SQLite read-only URI mode
- `PRAGMA query_only = ON`
- SQLite authorizer denies write operations
- Independent SQLGlot validation
- One statement only
- SELECT statements only
- Known-table validation
- Automatic row limit
