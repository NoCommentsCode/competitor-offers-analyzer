import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.llm.schemas import CompetitorOffer
from backend.models import Offer


def compute_content_hash(offer_name: str, partner_name: str | None, partner_url: str | None) -> str:
    """Ключ дедупликации: нормализованные название + партнёр + ссылка."""
    def norm(s: str | None) -> str:
        return " ".join((s or "").lower().split())

    key = "|".join([norm(offer_name), norm(partner_name), norm(partner_url)])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


async def upsert_offer(
    session: AsyncSession,
    competitor_id: int,
    data: CompetitorOffer,
    *,
    source_url: str | None = None,
    raw_html: str | None = None,
    extraction_source: str = "popup",
) -> tuple[Offer, bool]:
    """Создаёт оффер или обновляет существующий. Возвращает (оффер, создан_ли_новый)."""
    content_hash = compute_content_hash(data.offer_name, data.partner_name, data.partner_url)
    offer = await session.scalar(
        select(Offer).where(Offer.competitor_id == competitor_id, Offer.content_hash == content_hash)
    )
    created = offer is None
    if created:
        offer = Offer(competitor_id=competitor_id, content_hash=content_hash)
        session.add(offer)

    # TODO (этап 3): стратегия слияния — не затирать богатые данные более бедным повторным извлечением
    offer.offer_name = data.offer_name
    offer.partner_name = data.partner_name
    offer.description = data.description
    offer.conditions = data.conditions
    offer.reward_info = data.reward_info
    offer.reward_amount = data.reward_amount
    offer.reward_currency = data.reward_currency
    offer.category = data.category
    offer.partner_url = data.partner_url
    offer.extraction_source = extraction_source
    offer.is_active = True
    offer.last_seen_at = datetime.now(timezone.utc)
    if source_url:
        offer.source_url = source_url
    if raw_html:
        offer.raw_html = raw_html

    await session.commit()
    await session.refresh(offer)
    return offer, created


async def list_offers(
    session: AsyncSession,
    competitor_id: int | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Offer]:
    stmt = select(Offer).order_by(Offer.id.desc())
    if competitor_id is not None:
        stmt = stmt.where(Offer.competitor_id == competitor_id)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(Offer.offer_name.ilike(pattern) | Offer.partner_name.ilike(pattern))
    return list(await session.scalars(stmt.limit(limit).offset(offset)))


async def get_offer(session: AsyncSession, offer_id: int) -> Offer | None:
    return await session.get(Offer, offer_id)