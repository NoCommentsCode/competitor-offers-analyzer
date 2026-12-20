"""
Миграция итерации A: мягкое удаление и нормализованный поиск.

Добавляет is_deleted конкурентам и офферам, search_text офферам, и заполняет
search_text по текущим данным, чтобы поиск сразу работал по кириллице.
"""

import asyncio
from sqlalchemy import select, text
from backend.database import SessionLocal, engine
from backend.models import Offer
from backend.services.offer_service import build_search_text

async def main():
    """
    ALTER TABLE для трёх колонок (идемпотентно) и бэкфилл search_text.
    """
    async with engine.begin() as conn:
        for tbl, col, typ in (("competitors", "is_deleted", "BOOLEAN DEFAULT 0"),
                              ("offers", "is_deleted", "BOOLEAN DEFAULT 0"),
                              ("offers", "search_text", "TEXT")):
            try:
                await conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col} {typ}"))
            except Exception:
                pass
    async with SessionLocal() as s:
        for o in await s.scalars(select(Offer)):
            o.search_text = build_search_text(o)
        await s.commit()
    print("✅ миграция A")

asyncio.run(main())