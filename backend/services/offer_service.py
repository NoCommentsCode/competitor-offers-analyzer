import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy import func, select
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
    match_name: str | None = None,
) -> tuple[Offer, bool]:
    """Создаёт оффер или обновляет существующий.
    match_name — имя карточки-источника: обогащаем ту же строку, даже если партнёр/URL drifted."""
    content_hash = compute_content_hash(data.offer_name, data.partner_name, data.partner_url)
    offer = None
    if match_name:
        norm = " ".join(match_name.split()).lower()
        offer = await session.scalar(
            select(Offer).where(
                Offer.competitor_id == competitor_id,
                func.lower(Offer.offer_name) == norm,
            )
        )
    if offer is None:
        offer = await session.scalar(
            select(Offer).where(Offer.competitor_id == competitor_id, Offer.content_hash == content_hash)
        )
    created = offer is None
    if created:
        offer = Offer(competitor_id=competitor_id, content_hash=content_hash)
        session.add(offer)

    FIELDS = (
        "offer_name", "partner_name", "description", "conditions", "reward_info",
        "reward_amount", "reward_currency", "category", "partner_url",
        "advertiser_name", "advertiser_inn", "erid", "badge", "promo_code", "image_url", "cta_text",
    )
    for f in FIELDS:
        new = getattr(data, f)
        if new is not None:
            setattr(offer, f, new)
        elif created:
            setattr(offer, f, None)
    offer.extraction_source = extraction_source
    offer.is_active = True
    offer.last_seen_at = datetime.now(timezone.utc)
    if source_url:
        offer.source_url = source_url
    if raw_html:
        offer.raw_html = raw_html

    offer.search_text = build_search_text(offer)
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
    stmt = select(Offer).where(Offer.is_deleted == False).order_by(Offer.id.desc())
    if competitor_id is not None:
        stmt = stmt.where(Offer.competitor_id == competitor_id)
    if q:
        stmt = stmt.where(Offer.search_text.contains(_norm(q), autoescape=True))
    return list(await session.scalars(stmt.limit(limit).offset(offset)))


async def get_offer(session: AsyncSession, offer_id: int) -> Offer | None:
    return await session.get(Offer, offer_id)


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip().lower()

def build_search_text(o) -> str:
    return " ".join(_norm(getattr(o, f)) for f in
                    ("offer_name", "partner_name", "description", "conditions", "reward_info", "category"))