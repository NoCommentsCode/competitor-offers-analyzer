"""
Разовая чистка накопленных артефактов извлечения в БД.

Зануляет partner_url, ведущие на картинки; промокоды-предложения и CTA, равные
заголовку; сливает дубли офферов по (competitor, название), сохраняя наиболее
богатую запись (api > popup > card) и перенося в неё непустые поля.

Запуск: python -m scripts.cleanup_offers
"""

import asyncio
import re
from datetime import datetime

from sqlalchemy import select

from backend.database import SessionLocal, init_db
from backend.models import Offer

IMG = re.compile(r"\.(png|jpe?g|webp|gif|svg)(\?|$)", re.I)
RANK = {"api": 3, "popup": 2, "card": 1}
FIELDS = ("partner_name", "description", "conditions", "reward_info", "reward_amount",
          "reward_currency", "category", "partner_url", "advertiser_name", "advertiser_inn",
          "erid", "badge", "promo_code", "image_url", "cta_text")


async def main():
    """
    Выполняет чистку и слияние, печатает количество исправлений и удалённых дублей.
    """
    await init_db()
    async with SessionLocal() as s:
        rows = list(await s.scalars(select(Offer)))
        fixed = 0
        for o in rows:
            if o.partner_url and IMG.search(o.partner_url):
                o.partner_url = None
                fixed += 1
            nm = (o.offer_name or "").strip().lower()
            if o.promo_code and (o.promo_code.strip().lower() == nm or len(o.promo_code.split()) > 3):
                o.promo_code = None
                fixed += 1
            if o.cta_text and o.cta_text.strip().lower() == nm:
                o.cta_text = None
                fixed += 1
            if o.partner_name and "." in o.partner_name:
                o.partner_name = re.sub(r"\d+$", "", o.partner_name)
        await s.commit()

        groups = {}
        for o in rows:
            groups.setdefault((o.competitor_id, (o.offer_name or "").strip().lower()), []).append(o)
        removed = 0
        for grp in groups.values():
            if len(grp) < 2:
                continue
            grp.sort(key=lambda o: (RANK.get(o.extraction_source, 0), o.last_seen_at or datetime.min), reverse=True)
            keep = grp[0]
            for o in grp[1:]:
                for f in FIELDS:
                    if getattr(keep, f) is None and getattr(o, f) is not None:
                        setattr(keep, f, getattr(o, f))
                await s.delete(o)
                removed += 1
        await s.commit()
        print(f"🧹 partner_url-картинок очищено: {fixed}, дублей слито/удалено: {removed}")


if __name__ == "__main__":
    asyncio.run(main())