"""
Единая точка конфигурации приложения.

Читает переменные окружения и файл .env из корня проекта через pydantic-settings.
Все модули импортируют готовый объект `settings`, а не os.environ напрямую —
это гарантирует одинаковые значения во всех слоях (API, сборщик, LLM).

BASE_DIR — корень проекта (вычисляется от расположения файла, поэтому не зависит
от текущей рабочей директории процесса). DATA_DIR — каталог данных (SQLite,
кэш LLM-маппингов); создаётся автоматически при инициализации БД.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

"""
BASE_DIR: абсолютный путь к корню проекта (parent.parent от backend/config.py).
DATA_DIR: BASE_DIR / "data" — БД offers.db и подкаталог api_mappings/.
"""
BASE_DIR = Path(__file__).resolve().parent.parent  # корень проекта
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    """
    Схема настроек приложения с значениями по умолчанию.

    database_url по умолчанию строится как абсолютный sqlite+aiosqlite-URL внутри
    DATA_DIR (через as_posix(), чтобы путь корректно работал и в Windows).
    own_domain задаёт домен «своей» витрины для аналитики «чего нет у нас».
    model_config: env_file=.env, кодировка utf-8, extra="ignore" (лишние переменные
    не ломают запуск).
    """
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


"""
Готовый синглтон настроек, импортируемый всеми модулями.
"""
settings = Settings()