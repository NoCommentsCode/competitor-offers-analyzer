import asyncio
from sqlalchemy import text
from backend.database import engine

async def main():
    async with engine.begin() as conn:
        try:
            await conn.execute(text("ALTER TABLE offers ADD COLUMN manual_fields TEXT"))
        except Exception:
            pass
    print("✅ миграция B")
asyncio.run(main())