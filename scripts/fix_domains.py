"""
Бэкфилл доменов и слияние дублей конкурентов (устранение legacy-строк).

Лечит случай, когда конкурент был создан старым кодом без domain: такие строки
не находились поиском по домену и провоцировали конфликт уникальности base_url.
"""

import asyncio
import json

from sqlalchemy import select

from backend.database import SessionLocal
from backend.models import Competitor, Offer
from backend.services.competitor_service import domain_of


async def main():
    """
    Проставляет domain/showcase_urls там, где пусто, затем сливает конкурентов с
    одинаковым доменом, перенося офферы и объединяя списки витрин.
    """
    async with SessionLocal() as s:
        comps = list(await s.scalars(select(Competitor)))
        fixed = 0
        for c in comps:
            if not c.domain:
                c.domain = domain_of(c.base_url)
                fixed += 1
            if not c.showcase_urls:
                c.showcase_urls = json.dumps([c.base_url])
        await s.commit()
        by = {}
        for c in comps:
            by.setdefault(c.domain, []).append(c)
        merged = 0
        for grp in by.values():
            if len(grp) < 2:
                continue
            grp.sort(key=lambda c: c.id)
            keep = grp[0]
            for c in grp[1:]:
                for o in await s.scalars(select(Offer).where(Offer.competitor_id == c.id)):
                    o.competitor_id = keep.id
                keep.showcase_urls = json.dumps(sorted(set(
                    json.loads(keep.showcase_urls or "[]") + json.loads(c.showcase_urls or "[]"))))
                await s.delete(c)
                merged += 1
        await s.commit()
        print(f"✅ доменов проставлено: {fixed}, дублей слито: {merged}")


asyncio.run(main())