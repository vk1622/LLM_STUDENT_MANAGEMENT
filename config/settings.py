from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    university_database_path: str = "./data/temp_university.db"
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.0-flash"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    api_url: str = "http://127.0.0.1:8000"
    max_rows: int = 500
    agent_max_attempts: int = 3

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def resolve_database_path(path: str | None = None) -> Path:
    value = Path(path or settings.university_database_path)
    if not value.is_absolute():
        value = PROJECT_ROOT / value
    return value.resolve()
