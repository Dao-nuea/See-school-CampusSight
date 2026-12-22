"""Application configuration loaded from environment variables / .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "看见校园 CampusSight"
    app_version: str = "0.2"

    # LLM: selected in SDD v0.2 (Zhipu BigModel GLM-4.6V-Flash)
    llm_base_url: str = "https://open.bigmodel.cn/api/paas/v4/"
    llm_api_key: str = ""
    llm_model: str = "glm-4.6v-flash"
    # Optional two-model free fallback. Leave blank to use llm_model for both.
    # When GLM-4.6V-Flash is overloaded we can split tools and vision across
    # Zhipu's free text/vision models without changing the public API.
    llm_planner_model: str = ""
    llm_vision_model: str = ""
    # Comma-separated free-model fallback chains used only when the primary
    # free model is overloaded / rate-limited. Leave blank to disable.
    llm_planner_fallback_models: str = "glm-4.5-flash,glm-4-flash-250414"
    llm_vision_fallback_models: str = "glm-4.1v-thinking-flash,glm-4.6v-flash"
    llm_timeout_seconds: float = 45.0
    llm_max_tool_rounds: int = 3

    database_url: str = "sqlite:///./data/app.db"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 8

    weather_city: str = "武汉"
    weather_timeout_seconds: float = 8.0

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
