"""Сравнение своей витрины (dealsy) с конкурентами: чего у нас нет."""
import difflib
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Competitor, Offer
from backend.config import settings


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-zа-я0-9]+", " ", (s or "").lower()).strip()


async def get_own_competitor(session, own_id=None):
    if own_id:
        return await session.get(Competitor, own_id)
    for c in await session.scalars(
        select(Competitor).where(Competitor.is_deleted == False)
    ):
        if (c.domain or "") == settings.own_domain or "dealsy" in (c.base_url or "").lower():
            return c
    return None


async def missing_offers(session: AsyncSession, competitor_id: int | None = None,
                         own_id: int | None = None, threshold: float = 0.85) -> dict:
    own = await get_own_competitor(session, own_id)
    if own is None:
        return {"error": "Своя витрина (dealsy) не найдена в БД"}
    own_offers = list(await session.scalars(
        select(Offer).where(Offer.competitor_id == own.id, Offer.is_active == True, Offer.is_deleted == False)))
    own_erids = {o.erid for o in own_offers if o.erid}
    own_names = [_norm(o.offer_name) for o in own_offers]
    own_inns = {o.advertiser_inn for o in own_offers if o.advertiser_inn}

    q = select(Offer).where(Offer.is_active == True, Offer.competitor_id != own.id, Offer.is_deleted == False)
    if competitor_id:
        q = q.where(Offer.competitor_id == competitor_id)
    by_comp: dict[int, list[Offer]] = {}
    for o in await session.scalars(q):
        if o.erid and o.erid in own_erids:
            continue
        n = _norm(o.offer_name)
        best = max((difflib.SequenceMatcher(None, n, on).ratio() for on in own_names), default=0)
        same_adv = o.advertiser_inn and o.advertiser_inn in own_inns
        if best >= threshold or (same_adv and best >= 0.5):
            continue
        by_comp.setdefault(o.competitor_id, []).append(o)
    return by_comp


async def summary(session: AsyncSession, own_id: int | None = None, threshold: float = 0.85) -> list[dict]:
    own = await get_own_competitor(session, own_id)
    by = await missing_offers(session, None, own_id, threshold)
    if isinstance(by, dict) and "error" in by:
        return []
    comps = {c.id: c for c in await session.scalars(
        select(Competitor).where(Competitor.is_deleted == False)
    )}
    totals: dict[int, int] = {}
    for o in await session.scalars(select(Offer).where(Offer.is_active == True, Offer.is_deleted == False)):
        totals[o.competitor_id] = totals.get(o.competitor_id, 0) + 1
    return [{"competitor_id": cid, "competitor_name": c.name,
             "total_offers": totals.get(cid, 0), "missing_offers": len(by.get(cid, []))}
            for cid, c in comps.items()
            if not (own and (cid == own.id or (c.domain or "") == (own.domain or "")))]


async def closest_own(session, offer_id, own_id=None):
    offer = await session.get(Offer, offer_id)
    own = await get_own_competitor(session, own_id)
    if offer is None or own is None: return None
    own_offers = list(await session.scalars(select(Offer).where(
        Offer.competitor_id == own.id, Offer.is_deleted == False)))
    n = _norm(offer.offer_name); best = None; bs = 0.0
    for o in own_offers:
        s = difflib.SequenceMatcher(None, n, _norm(o.offer_name)).ratio()
        if offer.erid and o.erid == offer.erid: s = 1.0
        elif offer.advertiser_inn and o.advertiser_inn == offer.advertiser_inn: s = min(1.0, s + 0.15)
        if s > bs: bs, best = s, o
    return {"score": round(bs, 2), "offer": best} if best else None