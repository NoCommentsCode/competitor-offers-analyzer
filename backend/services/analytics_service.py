"""Сравнение своей витрины (dealsy) с конкурентами + алерты мониторинга."""
import difflib
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.models import Competitor, Offer, ScrapeRun


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-zа-я0-9]+", " ", (s or "").lower()).strip()


async def get_own_competitor(session: AsyncSession, own_id: int | None = None) -> Competitor | None:
    if own_id:
        return await session.get(Competitor, own_id)
    for c in await session.scalars(select(Competitor)):
        if not c.is_deleted and ((c.domain or "") == settings.own_domain or "dealsy" in (c.base_url or "").lower()):
            return c
    return None


async def missing_offers(session: AsyncSession, competitor_id: int | None = None,
                         own_id: int | None = None, threshold: float = 0.85) -> dict:
    own = await get_own_competitor(session, own_id)
    if own is None:
        return {"error": "Своя витрина (dealsy) не найдена в БД"}
    own_offers = list(await session.scalars(select(Offer).where(
        Offer.competitor_id == own.id, Offer.is_active == True, Offer.is_deleted == False)))
    own_erids = {o.erid for o in own_offers if o.erid}
    own_inns = {o.advertiser_inn for o in own_offers if o.advertiser_inn}
    own_names = [_norm(o.offer_name) for o in own_offers]

    q = select(Offer).where(Offer.is_active == True, Offer.is_deleted == False,
                           Offer.competitor_id != own.id)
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
    comps = {c.id: c for c in await session.scalars(select(Competitor)) if not c.is_deleted}
    totals: dict[int, int] = {}
    for o in await session.scalars(select(Offer).where(Offer.is_active == True, Offer.is_deleted == False)):
        totals[o.competitor_id] = totals.get(o.competitor_id, 0) + 1
    return [{"competitor_id": cid, "competitor_name": c.name,
             "total_offers": totals.get(cid, 0), "missing_offers": len(by.get(cid, []))}
            for cid, c in comps.items()
            if not (own and (cid == own.id or (c.domain or "") == (own.domain or "")))]


async def closest_own(session: AsyncSession, offer_id: int, own_id: int | None = None):
    offer = await session.get(Offer, offer_id)
    own = await get_own_competitor(session, own_id)
    if offer is None or own is None:
        return None
    own_offers = list(await session.scalars(select(Offer).where(
        Offer.competitor_id == own.id, Offer.is_deleted == False)))
    n = _norm(offer.offer_name); best = None; bs = 0.0
    for o in own_offers:
        s = difflib.SequenceMatcher(None, n, _norm(o.offer_name)).ratio()
        if offer.erid and o.erid == offer.erid:
            s = 1.0
        elif offer.advertiser_inn and o.advertiser_inn == offer.advertiser_inn:
            s = min(1.0, s + 0.15)
        if s > bs:
            bs, best = s, o
    return {"score": round(bs, 2), "offer": best} if best else None


async def alerts(session: AsyncSession) -> list[dict]:
    """Сигналы о поломках: резкое падение извлечения, упавший/отсутствующий/устаревший сбор."""
    now = datetime.now(timezone.utc)
    own = await get_own_competitor(session)
    out = []
    for c in await session.scalars(select(Competitor)):
        if c.is_deleted or (own and c.id == own.id):
            continue
        runs = list(await session.scalars(select(ScrapeRun).where(
            ScrapeRun.competitor_id == c.id).order_by(ScrapeRun.id.desc()).limit(4)))
        good = [r for r in runs if r.status in ("success", "stopped")]
        if not runs:
            out.append({"competitor_id": c.id, "name": c.name, "type": "never",
                        "severity": "warn", "message": "ещё ни разу не собирался"})
            continue
        if runs[0].status == "failed":
            out.append({"competitor_id": c.id, "name": c.name, "type": "failed",
                        "severity": "danger", "message": "последний сбор упал"})
        if len(good) >= 2 and good[1].offers_extracted > 0:
            drop = 1 - good[0].offers_extracted / good[1].offers_extracted
            if drop >= 0.4:
                out.append({"competitor_id": c.id, "name": c.name, "type": "drop",
                            "severity": "danger",
                            "message": f"извлечено {good[0].offers_extracted} против {good[1].offers_extracted} ранее (−{int(drop*100)}%)"})
        ls = c.last_scraped_at
        if ls is not None:
            if ls.tzinfo is None:
                ls = ls.replace(tzinfo=timezone.utc)
            if (now - ls).days >= 7:
                out.append({"competitor_id": c.id, "name": c.name, "type": "stale",
                            "severity": "warn", "message": f"не собирался {(now-ls).days} дн."})
    return out