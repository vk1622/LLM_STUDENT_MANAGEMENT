# Autonomous University Intelligence System

A FastAPI and React application for safe, schema-driven SQLite investigation.

## Temporary database

The project starts with `data/temp_university.db`, explicitly labeled as a development fixture. It is generated from `data/create_temp_database.py` and is not represented as a supplied university database.

## Setup

```powershell
py -3.14 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
python data/create_temp_database.py
npm --prefix frontend install
python run.py
```

Open the React app at `http://127.0.0.1:5173` and FastAPI docs at `http://127.0.0.1:8000/docs`.

Vercel deploys two services from the repository root: the FastAPI API serves `/api/*`, and the Vite frontend serves all other paths. The API service uses `backend.main:app`; the frontend service builds from `frontend/package.json`. The SQLite fixture fallback on Vercel is temporary and is not persistent storage.

## LLM configuration

Set `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env`. With a key, the agent can plan up to four investigation steps and generate a separately validated read-only query for each. Without a key, it uses a bounded local plan and supports only common schema-safe query patterns; the response labels this limitation.

Set `UNIVERSITY_DATABASE_PATH` to the absolute path of the real supplied university SQLite database.

## Intelligence features

- The AI workspace streams investigation stages while the agent plans, generates, validates, executes, and checks each query.
- Query results select a suitable KPI, bar, line, pie, or comparison-table view automatically.
- The Insights page flags numerical outliers using the 1.5x interquartile-range rule. Scans are capped at `MAX_ROWS` per field and report whether coverage was complete; flags are signals, not proof of errors or causes.
- The Database explorer distinguishes declared foreign keys from inferred join candidates and lets users navigate between connected tables.
- Each investigation can be downloaded as a PDF with its question, findings, statistics, charts, supporting records, SQL, and qualified recommendations.
- Recommendations are based on returned data. If a faculty roster or capacity data is missing, the agent states that faculty strength or availability cannot be measured.

The agent sends the question and schema metadata to the configured LLM provider to plan and generate SQL. Query result records are analyzed locally and are not included in LLM prompts.

## Security

- SQLite read-only URI mode
- `PRAGMA query_only = ON`
- SQLite authorizer denies write operations
- Independent SQLGlot validation
- One statement only
- SELECT statements only
- Known-table validation
- Automatic row limit
