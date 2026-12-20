"""
Слой доступа к БД: асинхронный SQLAlchemy engine, фабрика сессий, базовый класс
моделей и FastAPI-зависимость выдачи сессии.

Особенности:
- expire_on_commit=False — объекты остаются пригодными после commit (важно для
  ответов API и фоновых задач).
- Для SQLite включается PRAGMA foreign_keys=ON (по умолчанию выключен),
  чтобы работали каскады и целостность связей.
- init_db() импортирует пакет models (регистрация таблиц в Base.metadata),
  создаёт DATA_DIR и выполняет create_all — новые таблицы появляются сами,
  без ручных миграций.
"""

from collections.abc import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from backend.config import DATA_DIR, settings


class Base(DeclarativeBase):
    """
    Базовый класс всех ORM-моделей; хранит metadata со схемой таблиц.
    """
    pass


"""
engine: асинхронный движок SQLAlchemy по settings.database_url.
SessionLocal: async_sessionmaker — фабрика сессий (по одному запросу/задаче).
"""
engine = create_async_engine(settings.database_url, echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

# SQLite по умолчанию не проверяет внешние ключи — включаем
if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_fk_on(dbapi_connection, _):
        """
        Слушатель события connect: включает проверку внешних ключей в SQLite.

        Регистрируется только если DATABASE_URL начинается с "sqlite" — при переходе
        на другую СУБД не мешает.
        """
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async def init_db() -> None:
    """
    Создаёт каталог данных и все отсутствующие таблицы.

    Импортирует backend.models ради регистрации моделей в Base.metadata, затем
    create_all через connection.run_sync (асинхронный движок не умеет DDL напрямую).
    Вызывается при старте приложения (lifespan) и в скриптах/фоновых задачах.
    Идемпотентна: существующие таблицы не пересоздаёт (колонки не добавляет —
    для этого есть scripts/migrate_*).
    """
    import backend.models  # noqa: F401 — регистрирует модели в Base.metadata

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI-зависимость: выдаёт сессию на время запроса и закрывает её после.

    Используется как Depends(get_session) в роутерах. Сессия не переиспользуется
    между запросами и фоновыми задачами.
    """
    async with SessionLocal() as session:
        yield session