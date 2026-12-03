import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import settings

API_URL = os.getenv("API_URL", settings.api_url)

st.set_page_config(page_title="Yantrix Intelligence", page_icon="Y", layout="wide")
st.markdown("""
<style>
.stApp, [data-testid="stAppViewContainer"] { background: #f4f7fb; color: #182230; }
header[data-testid="stHeader"] { background: #f4f7fb; }
.block-container { max-width: 1440px; padding-top: 2rem; padding-bottom: 3rem; }
[data-testid="stSidebar"] { background: #fff; border-right: 1px solid #e6eaf0; }
[data-testid="stSidebar"] > div:first-child { padding-top: 1.5rem; }
[data-testid="stSidebar"] [data-testid="stRadio"] label { padding: .3rem .2rem; }
[data-testid="stSidebar"] [data-testid="stRadio"] p,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p { color: #344054; }
[data-testid="stMetric"] {
    background: #fff; border: 1px solid #e6eaf0; border-radius: 12px;
    padding: 1rem 1.1rem; box-shadow: 0 1px 2px rgba(16, 24, 40, .04);
}
[data-testid="stMetricLabel"] p { color: #475467; }
[data-testid="stMetricValue"] { color: #182230; }
[data-testid="stDataFrame"], [data-testid="stPlotlyChart"] {
    background: #fff; border: 1px solid #e6eaf0; border-radius: 12px;
    padding: .35rem;
}
h1, h2, h3 { color: #172b4d; letter-spacing: -.025em; }
h1 { margin-bottom: .15rem; }
[data-testid="stCaptionContainer"] p { color: #475467; }
.stButton > button {
    border-radius: 8px; border: 1px solid #d0d5dd; color: #344054;
    background: #fff; min-height: 2.6rem;
}
.stButton > button[kind="primary"] { background: #2457c5; border-color: #2457c5; color: #fff; }
[data-testid="stChatMessage"] {
    background: #fff; border: 1px solid #e6eaf0; border-radius: 12px;
}
div[data-baseweb="select"] > div, [data-testid="stTextInput"] input {
    border-radius: 8px;
}
hr { border-color: #e6eaf0; }
</style>
""", unsafe_allow_html=True)

if "session_id" not in st.session_state:
    st.session_state.session_id = "streamlit-session"
if "messages" not in st.session_state:
    st.session_state.messages = []

PAGE_DESCRIPTIONS = {
    "Overview": "A clear snapshot of your database, available tables, and recent activity.",
    "AI Workspace": "Ask questions in plain language and inspect the results and generated SQL.",
    "Analytics": "Explore table data and build a quick distribution chart.",
    "Database Explorer": "Browse table structure, relationships, and sample records.",
    "Agent Activity": "Follow the steps from the latest agent investigation.",
    "Query History": "Review questions submitted across the application.",
    "Settings": "Check the active database and language model configuration.",
}


def api_get(path: str):
    try:
        response = requests.get(f"{API_URL}{path}", timeout=10)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        return {"error": str(exc)}


def api_post(path: str, payload: dict):
    try:
        response = requests.post(f"{API_URL}{path}", json=payload, timeout=60)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        return {"error": str(exc)}


def open_page(page_name: str):
    st.session_state.navigation = page_name


def page_header(page_name: str):
    st.title(page_name)
    st.caption(PAGE_DESCRIPTIONS[page_name])


with st.sidebar:
    st.title("Yantrix")
    st.caption("University Intelligence")
    st.markdown("---")
    st.caption("WORKSPACE")
    page = st.radio(
        "Navigation",
        list(PAGE_DESCRIPTIONS),
        label_visibility="collapsed",
        key="navigation",
    )
    st.markdown("---")
    st.caption("SYSTEM STATUS")
    health = api_get("/api/health")
    if health.get("connected"):
        st.success("Database connected")
    else:
        st.error("Database unavailable")
    st.caption("Use the menu above to access every workspace tool.")

if page == "Overview":
    page_header(page)
    data = api_get("/api/dashboard/overview")
    if data.get("error"):
        st.error(data["error"])
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tables", data["table_count"])
        c2.metric("Total records", data["record_count"])
        c3.metric("Database", "Temporary fixture" if data["temporary_fixture"] else "Supplied")
        c4.metric("LLM", "Configured" if data["llm_configured"] else "Not configured")
        st.subheader("Quick access")
        quick_actions = st.columns(3)
        quick_actions[0].button(
            "Ask a question",
            type="primary",
            use_container_width=True,
            on_click=open_page,
            args=("AI Workspace",),
        )
        quick_actions[1].button(
            "Explore database",
            use_container_width=True,
            on_click=open_page,
            args=("Database Explorer",),
        )
        quick_actions[2].button(
            "View analytics",
            use_container_width=True,
            on_click=open_page,
            args=("Analytics",),
        )
        st.subheader("Your data")
        st.caption("Tables currently available to explore.")
        st.dataframe(pd.DataFrame(data["tables"]), use_container_width=True)
        st.subheader("Recent activity")
        recent = data["recent_query_activity"]
        st.dataframe(pd.DataFrame(recent), use_container_width=True, hide_index=True) if recent else st.caption("No queries yet")

elif page == "AI Workspace":
    page_header(page)
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    question = st.chat_input("Ask about the university database...")
    if question:
        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("The agent is investigating..."):
                result = api_post("/api/agent/query", {"question": question, "session_id": st.session_state.session_id})
            if result.get("error"):
                st.error(result["error"])
                content = result["error"]
            else:
                st.markdown(result["answer"])
                if result.get("execution", {}).get("status") == "success":
                    records = result["execution"]["records"]
                    if records:
                        st.dataframe(pd.DataFrame(records), use_container_width=True)
                    chart = result["analysis"].get("chart")
                    if chart and records:
                        frame = pd.DataFrame(records)
                        fig = px.bar(frame, x=chart["x"], y=chart["y"])
                        st.plotly_chart(fig, use_container_width=True)
                with st.expander("SQL Inspector"):
                    st.code(result.get("sql", ""), language="sql")
                    st.caption(result["execution"].get("validation", ""))
                    st.caption(f"Duration: {result['execution'].get('duration_ms', 0)} ms")
                for suggestion in result.get("follow_up_questions", []):
                    st.caption(f"Suggested: {suggestion}")
                content = result["answer"]
        st.session_state.messages.append({"role": "assistant", "content": content})

elif page == "Analytics":
    page_header(page)
    schema = api_get("/api/database/schema")
    if schema.get("error"):
        st.error(schema["error"])
    else:
        table_names = [table["name"] for table in schema["tables"]]
        selected = st.selectbox("Table", table_names)
        table = next(table for table in schema["tables"] if table["name"] == selected)
        frame = pd.DataFrame(table["preview"])
        if not frame.empty:
            numeric_columns = list(frame.select_dtypes(include="number").columns)
            if numeric_columns:
                column = st.selectbox("Numeric column", numeric_columns)
                st.plotly_chart(px.histogram(frame, x=column, nbins=10), use_container_width=True)
            st.dataframe(frame, use_container_width=True)

elif page == "Database Explorer":
    page_header(page)
    schema = api_get("/api/database/schema")
    if schema.get("error"):
        st.error(schema["error"])
    else:
        for table in schema["tables"]:
            with st.expander(f"{table['name']} ({table['row_count']} rows)"):
                st.dataframe(pd.DataFrame(table["columns"]), use_container_width=True)
                if table["foreign_keys"]:
                    st.write("Relationships")
                    st.dataframe(pd.DataFrame(table["foreign_keys"]), use_container_width=True)
                if table["preview"]:
                    st.dataframe(pd.DataFrame(table["preview"]), use_container_width=True)

elif page == "Agent Activity":
    page_header(page)
    activity = api_get(f"/api/agent/activity/{st.session_state.session_id}")
    activities = activity.get("activities", [])
    if activities:
        for item in activities:
            st.markdown(f"**{item['stage']}** — `{item['status']}`")
            st.caption(f"{item['timestamp']} · {item['message']}")
    else:
        st.info("Run a query in AI Workspace to see the agent timeline.")

elif page == "Query History":
    page_header(page)
    history = api_get("/api/history")
    records = history.get("history", [])
    if records:
        st.dataframe(pd.DataFrame([{
            "Question": r["question"], "Timestamp": r["timestamp"], "Session": r["session_id"]
        } for r in records]), use_container_width=True)
    else:
        st.info("No query history yet.")

else:
    page_header(page)
    status = api_get("/api/database/status")
    st.subheader("Database")
    st.json(status)
    st.warning("The temporary fixture is for development only. Configure UNIVERSITY_DATABASE_PATH to use the supplied university database.")
    st.subheader("LLM Provider")
    st.write(f"Provider: {settings.llm_provider}")
    st.write(f"Model: {settings.llm_model}")
