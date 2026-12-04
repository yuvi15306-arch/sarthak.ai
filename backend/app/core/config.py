from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application configuration loaded from environment or defaults."""

    app_name: str = "AI Accounts Workforce"
    app_version: str = "0.1.0-mvp"
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'ca_workforce.db').as_posix()}"
    storage_dir: Path = BASE_DIR / "data" / "storage"
    jwt_secret_key: str = "ca-workforce-mvp-local-secret-key-2026"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    max_upload_bytes: int = 15 * 1024 * 1024
    allowed_extensions: tuple[str, ...] = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".csv", ".txt", ".json")
    default_confidence_threshold: float = 0.85

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
settings.storage_dir.mkdir(parents=True, exist_ok=True)
(BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
