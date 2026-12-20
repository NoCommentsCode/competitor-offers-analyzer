"""
Миграция к модели «конкурент = домен»: добавляет колонки и сливает дубли.

Добавляет competitors.domain и showcase_urls, бэкфиллит их из base_url,
перепривязывает офферы к сохранённому конкуренту и удаляет дубли по домену.
Нужна только при обновлении со старых версий.
"""

import asyncio, json
from sqlalchemy import select, text
from backend.database import SessionLocal, engine
from backend.models import Competitor, Offer
from backend.services.competitor_service import domain_of

async def main():
    """
    ALTER TABLE (идемпотентно), бэкфилл доменов/URL-ов, слияние дублей с переносом офферов.
    """
    async with engine.begin() as conn:
        for col, typ in (("domain", "VARCHAR(200)"), ("showcase_urls", "TEXT")):
            try:
                await conn.execute(text(f"ALTER TABLE competitors ADD COLUMN {col} {typ}"))
            except Exception:
                pass
    async with SessionLocal() as s:
        comps = list(await s.scalars(select(Competitor)))
        for c in comps:
            c.domain = domain_of(c.base_url)
            c.showcase_urls = json.dumps([c.base_url])
        await s.commit()
        by_dom = {}
        for c in comps:
            by_dom.setdefault(c.domain, []).append(c)
        for dom, grp in by_dom.items():
            if len(grp) < 2:
                continue
            grp.sort(key=lambda c: c.id)
            keep = grp[0]
            urls = []
            for c in grp:
                urls += json.loads(c.showcase_urls or "[]")
                if c.id != keep.id:
                    for o in await s.scalars(select(Offer).where(Offer.competitor_id == c.id)):
                        o.competitor_id = keep.id
                    await s.delete(c)
            keep.showcase_urls = json.dumps(sorted(set(urls)))
        await s.commit()
        print("🧹 конкуренты слиты по домену")

asyncio.run(main())