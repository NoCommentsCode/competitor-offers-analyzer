import asyncio
import json

from sqlalchemy import select

from backend.database import SessionLocal, init_db
from backend.llm.client import extract_offer
from backend.llm.schemas import CompetitorOffer
from backend.services.competitor_service import get_or_create_competitor
from backend.services.offer_service import upsert_offer


async def save_api(url, mapped, raw):
    await init_db()
    new = upd = 0
    async with SessionLocal() as s:
        comp = await get_or_create_competitor(s, url)
        for m, r in zip(mapped, raw):
            _, c = await upsert_offer(s, comp.id, CompetitorOffer(**m), source_url=url,
                                      raw_html=json.dumps(r, ensure_ascii=False), extraction_source="api")
            new += int(c); upd += int(not c)
    return new, upd


async def save_cards(url, cards, limit=0):
    await init_db()
    new = upd = fail = 0
    subset = cards[:limit] if limit else cards
    async with SessionLocal() as s:
        comp = await get_or_create_competitor(s, url)
        for card in subset:
            o = await asyncio.to_thread(extract_offer, card["html"], source="card")
            if o is None or not o.offer_name:
                fail += 1; continue
            _, c = await upsert_offer(s, comp.id, o, source_url=url, raw_html=card["html"], extraction_source="card")
            new += int(c); upd += int(not c)
    return new, upd, fail


async def save_popups(url, popups, limit=0):
    await init_db()
    new = upd = fail = 0
    subset = [r for r in popups if r["popup_html"]]
    subset = subset[:limit] if limit else subset
    async with SessionLocal() as s:
        comp = await get_or_create_competitor(s, url)
        for rec in subset:
            o = await asyncio.to_thread(extract_offer, rec["popup_html"], source="popup")
            if o is None or not o.offer_name:
                fail += 1; continue
            _, c = await upsert_offer(s, comp.id, o, source_url=url, raw_html=rec["popup_html"],
                                      extraction_source="popup", match_name=rec["card_key"])
            new += int(c); upd += int(not c)
    return new, upd, fail