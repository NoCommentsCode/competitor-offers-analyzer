"""
Смоук-тест слоя хранения без сборщика: проверяет upsert и дедупликацию.

python -m scripts.test_db
"""

import asyncio

from sqlalchemy import func, select

from backend.database import SessionLocal, init_db
from backend.llm.schemas import CompetitorOffer
from backend.models import Competitor, Offer
from backend.services.offer_service import upsert_offer

DEMO_URL = "https://demo.example/offers"


async def main():
    """
    Создаёт демо-конкурента, дважды сохраняет один и тот же оффер и проверяет,
    что второй вызов обновил существующую строку, а не создал дубль.
    """
    await init_db()
    async with SessionLocal() as session:
        comp = await session.scalar(select(Competitor).where(Competitor.base_url == DEMO_URL))
        if comp is None:
            comp = Competitor(name="Demo", base_url=DEMO_URL)
            session.add(comp)
            await session.commit()
            await session.refresh(comp)

        data = CompetitorOffer(
            offer_name="Кэшбэк 500 рублей за первую покупку",
            partner_name="Яндекс.Маркет",
            reward_info="500 рублей",
            reward_amount=500,
            reward_currency="RUB",
        )
        offer1, created1 = await upsert_offer(session, comp.id, data, raw_html="<div>test v1</div>")
        offer2, created2 = await upsert_offer(session, comp.id, data, raw_html="<div>test v2</div>")

        count = await session.scalar(
            select(func.count()).select_from(Offer).where(Offer.competitor_id == comp.id)
        )
        assert offer1.id == offer2.id, "Дедупликация сломалась: создались два разных оффера"
        assert created2 is False, "Второй upsert должен обновлять, а не создавать"
        print(f"✅ upsert: первый created={created1}, второй created={created2}")
        print(f"✅ Офферов у демо-конкурента: {count} (ожидаем 1)")


if __name__ == "__main__":
    asyncio.run(main())