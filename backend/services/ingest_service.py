"""
Сохранение собранных данных в БД (слой между сборщиком и offer_service).

Разделяет два источника: готовые API-офферы (маппинг уже применён) и DOM-офферы
(нужно LLM-извлечение). Все функции уважают лимит и кооперативную остановку,
возвращают счётчики для метрик запуска.
"""

import asyncio
import json

from backend.database import SessionLocal, init_db
from backend.llm.client import extract_offer
from backend.llm.schemas import CompetitorOffer
from backend.services.competitor_service import get_or_create_competitor
from backend.services.offer_service import upsert_offer
from scraper import control


async def save_api(url, mapped, raw, limit=0, run_key=None):
    """
    Сохраняет офферы, полученные из API конкурента.

    Маппинг уже применён, LLM не нужна: значения точные. Режет выборку по limit,
    проверяет флаг остановки между записями, репортит прогресс.
    Возвращает (новых, обновлено, обработано).
    """
    await init_db()
    pairs = list(zip(mapped, raw))
    if limit:
        pairs = pairs[:limit]
    new = upd = 0
    async with SessionLocal() as s:
        comp = await get_or_create_competitor(s, url)
        for i, (m, r) in enumerate(pairs, 1):
            if control.is_stopped(run_key):
                break
            control.report(run_key, stage="save", done=i, total=len(pairs), detail=f"сохраняю {i}/{len(pairs)}")
            _, c = await upsert_offer(s, comp.id, CompetitorOffer(**m), source_url=url,
                                      raw_html=json.dumps(r, ensure_ascii=False), extraction_source="api")
            new += int(c); upd += int(not c)
    return new, upd, len(pairs)


async def save_dom(url, cards, popups, limit=0, run_key=None):
    """
    Один проход по DOM-офферам: попап если есть, иначе карточка.

    Строит карту попапов по card_key, берёт первые limit карточек и для каждой
    извлекает поля через LLM (в отдельном потоке). Попапные данные сохраняются с
    match_name=card_key — обогащают существующую строку, а не создают дубль.
    Каждый оффер считается один раз. Возвращает (новых, обновлено, ошибок, обработано).
    """
    await init_db()
    pmap = {r["card_key"]: r["popup_html"] for r in (popups or []) if r.get("popup_html")}
    subset = cards[:limit] if limit else cards
    new = upd = fail = 0
    async with SessionLocal() as s:
        comp = await get_or_create_competitor(s, url)
        for i, card in enumerate(subset, 1):
            if control.is_stopped(run_key):
                break
            control.report(run_key, stage="extract", done=i - 1, total=len(subset), detail=f"LLM {i}/{len(subset)}")
            ph = pmap.get(card.get("key"))
            html = ph or card["html"]
            source = "popup" if ph else "card"
            o = await asyncio.to_thread(extract_offer, html, source=source)
            if o is None or not o.offer_name:
                fail += 1; continue
            _, c = await upsert_offer(s, comp.id, o, source_url=url, raw_html=html,
                                      extraction_source=source,
                                      match_name=card.get("key") if ph else None)
            new += int(c); upd += int(not c)
    control.report(run_key, stage="save", done=new + upd, total=len(subset))
    return new, upd, fail, len(subset)


async def save_cards(url, cards, limit=0):
    """
    Legacy-путь CLI: LLM-извлечение только по карточкам (без попапов).
    """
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
    """
    Legacy-путь CLI: LLM-извлечение только по захваченным попапам.
    """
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