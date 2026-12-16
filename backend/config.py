from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # корень проекта
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Абсолютный путь, чтобы БД не зависела от того, откуда запущен сервер
    database_url: str = f"sqlite+aiosqlite:///{(DATA_DIR / 'offers.db').as_posix()}"

    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "llama3.1:8b"
    ollama_api_key: str = "ollama"  # заглушка: Ollama не проверяет ключ

    app_host: str = "127.0.0.1"
    app_port: int = 8000
    debug: bool = True

    own_domain: str = "dealsy.ru"


settings = Settings()