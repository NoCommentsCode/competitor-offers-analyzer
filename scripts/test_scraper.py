"""
CLI-сбор витрин: отладка сборщика и наполнение БД без веб-интерфейса.

Флаги: --headed (видимый браузер), --save-db (API-офферы в БД), --llm (извлечение
карточек), --popups (обход попапов), --limit N, --remap (пересобрать маппинг),
--dom (принудительно DOM-режим).

Прогон: python -m scripts.test_scraper [url ...] [--headed] [--save-db] [--dom] [--llm] [--popups] [--limit N]
"""

import argparse
import asyncio
import json
import time
from urllib.parse import urlparse

from scraper.playwright_scraper import scrape_showcase

DEFAULT_URLS = ["https://ris.promo/", "https://feed.giftclick.ru/", "https://lovipodarki.ru/"]


async def get_or_create_competitor(session, url):
    """
    Создает сущность конкурента или ищет в БД существующего по url.
    """
    from sqlalchemy import select
    from backend.models import Competitor
    comp = await session.scalar(select(Competitor).where(Competitor.base_url == url))
    if comp is None:
        comp = Competitor(name=urlparse(url).netloc, base_url=url)
        session.add(comp)
        await session.commit()
        await session.refresh(comp)
    return comp


async def save_to_db(url, mapped, raw):
    """
    Сохраняет API-офферы (маппинг уже применён) и печатает счётчики новых/обновлённых.
    """
    from backend.database import SessionLocal, init_db
    from backend.llm.schemas import CompetitorOffer
    from backend.services.offer_service import upsert_offer
    await init_db()
    async with SessionLocal() as session:
        comp = await get_or_create_competitor(session, url)
        new = updated = 0
        for m, r in zip(mapped, raw):
            _, created = await upsert_offer(session, comp.id, CompetitorOffer(**m),
                                            source_url=url, raw_html=json.dumps(r, ensure_ascii=False),
                                            extraction_source="api")
            new += int(created); updated += int(not created)
        print(f"💾 БД (API): новых {new}, обновлено {updated}")


async def save_cards_llm(url, cards, limit=0):
    """
    Извлекает поля из DOM-карточек через LLM и сохраняет; печатает прогресс и ошибки.
    """
    from backend.database import SessionLocal, init_db
    from backend.llm.client import extract_offer
    from backend.services.offer_service import upsert_offer
    await init_db()
    subset = cards[:limit] if limit else cards
    async with SessionLocal() as session:
        comp = await get_or_create_competitor(session, url)
        new = updated = failed = 0
        t0 = time.monotonic()
        for i, card in enumerate(subset, 1):
            offer = await asyncio.to_thread(extract_offer, card["html"], source="card")
            if offer is None or not offer.offer_name:
                failed += 1; continue
            _, created = await upsert_offer(session, comp.id, offer, source_url=url,
                                            raw_html=card["html"], extraction_source="card")
            new += int(created); updated += int(not created)
            if i % 10 == 0 or i == len(subset):
                print(f"  LLM-карточки {i}/{len(subset)}: новых {new}, обновлено {updated}, ошибок {failed}, {time.monotonic()-t0:.0f} с")


async def save_popups_llm(url, popups, limit=0):
    """
    Извлекает поля из попапов и обогащает существующие строки по match_name.
    """
    from backend.database import SessionLocal, init_db
    from backend.llm.client import extract_offer
    from backend.services.offer_service import upsert_offer
    await init_db()
    subset = [r for r in popups if r["popup_html"]][:limit] if limit else [r for r in popups if r["popup_html"]]
    async with SessionLocal() as session:
        comp = await get_or_create_competitor(session, url)
        new = updated = failed = 0
        t0 = time.monotonic()
        for i, rec in enumerate(subset, 1):
            offer = await asyncio.to_thread(extract_offer, rec["popup_html"], source="popup")
            if offer is None or not offer.offer_name:
                failed += 1; continue
            _, created = await upsert_offer(session, comp.id, offer, source_url=url,
                                            raw_html=rec["popup_html"], extraction_source="popup",
                                            match_name=rec["card_key"])
            new += int(created); updated += int(not created)
            if i % 10 == 0 or i == len(subset):
                print(f"  LLM-попапы {i}/{len(subset)}: новых {new}, обновлено {updated}, ошибок {failed}, {time.monotonic()-t0:.0f} с")
        print(f"💾 БД (попапы): новых {new}, обновлено {updated}, ошибок {failed}")


async def main(urls, headless, save_db, force_dom, llm, popups, limit, remap):
    """
    Последовательно обходит указанные витрины, печатает сводку метрик и при
    соответствующих флагах сохраняет данные в БД.
    """
    for url in urls:
        print(f"\n=== {url} ===")
        res = await scrape_showcase(url, headless=headless, force_dom=force_dom,
                                    collect_popups=popups, popup_limit=limit, remap=remap)
        m = res["metrics"]
        summary = {k: m.get(k) for k in (
            "mode", "cards_found", "api_offers_found", "popups_opened", "popup_expand_steps",
            "tab_redirects", "scroll_steps", "intro_clicks", "captcha_detected", "duration_s", "errors")}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if save_db and res["api_mapped"]:
            await save_to_db(url, res["api_mapped"], res["api_raw"])
        if llm and res["cards"] and not res["api_mapped"]:
            await save_cards_llm(url, res["cards"], limit=limit)
        if popups and res["popups"]:
            await save_popups_llm(url, res["popups"], limit=limit)


async def _get_comp(session, url):
    """
    Получает конкурента через единую точку get_or_create_competitor — чтобы CLI и
    веб не расходились в идентификации конкурентов.
    """
    from backend.services.competitor_service import get_or_create_competitor
    return await get_or_create_competitor(session, url)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*", default=DEFAULT_URLS)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--save-db", action="store_true")
    ap.add_argument("--dom", action="store_true")
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--popups", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--remap", action="store_true", help="пересобрать LLM-маппинг API")
    args = ap.parse_args()
    asyncio.run(main(args.urls or DEFAULT_URLS, not args.headed, args.save_db, args.dom,
                     args.llm, args.popups, args.limit, args.remap))