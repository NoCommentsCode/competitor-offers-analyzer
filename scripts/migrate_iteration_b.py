"""
Миграция итерации B: локи ручных правок.

Добавляет offers.manual_fields (JSON-список залоченных полей). Существующие
строки получают NULL — локов нет.
"""

import asyncio
from sqlalchemy import text
from backend.database import engine

async def main():
    """
    Идемпотентный ALTER TABLE offers ADD COLUMN manual_fields.
    """
    async with engine.begin() as conn:
        try:
            await conn.execute(text("ALTER TABLE offers ADD COLUMN manual_fields TEXT"))
        except Exception:
            pass
    print("✅ миграция B")
asyncio.run(main())