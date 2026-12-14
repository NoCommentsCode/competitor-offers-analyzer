"""Прогон: python -m scripts.test_scraper [url ...] [--headed] [--save-db] [--dom]
--save-db: сохранить API-офферы в БД (через сервисы этапа 1)."""
import argparse
import asyncio
import json
from urllib.parse import urlparse
import time

from scraper.playwright_scraper import scrape_showcase

DEFAULT_URLS = ["https://ris.promo/", "https://feed.giftclick.ru/", "https://lovipodarki.ru/"]


async def save_to_db(url: str, mapped: list[dict], raw: list[dict]) -> None:
    from sqlalchemy import select

    from backend.database import SessionLocal, init_db
    from backend.llm.schemas import CompetitorOffer
    from backend.models import Competitor
    from backend.services.offer_service import upsert_offer

    await init_db()
    async with SessionLocal() as session:
        comp = await session.scalar(select(Competitor).where(Competitor.base_url == url))
        if comp is None:
            comp = Competitor(name=urlparse(url).netloc, base_url=url)
            session.add(comp)
            await session.commit()
            await session.refresh(comp)
        new = updated = 0
        for m, r in zip(mapped, raw):
            _, created = await upsert_offer(
                session, comp.id, CompetitorOffer(**m),
                source_url=url, raw_html=json.dumps(r, ensure_ascii=False), extraction_source="api",
            )
            new += int(created)
            updated += int(not created)
        print(f"💾 БД: новых {new}, обновлено {updated} (конкурент #{comp.id} {comp.name})")


async def main(urls, headless, save_db, force_dom, llm, limit):
    for url in urls:
        print(f"\n=== {url} ===")
        res = await scrape_showcase(url, headless=headless, force_dom=force_dom)
        m = res["metrics"]
        summary = {k: m.get(k) for k in (
            "mode", "cards_found", "api_offers_found", "api_source_url", "api_pages_fetched",
            "scroll_steps", "intro_clicks", "captcha_detected", "new_tabs", "duration_s", "errors",
        )}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if save_db and res["api_mapped"]:
            await save_to_db(url, res["api_mapped"], res["api_raw"])
        if llm and res["cards"] and not res["api_mapped"]:
            await save_cards_llm(url, res["cards"], limit=limit)

async def save_cards_llm(url: str, cards: list[dict], limit: int = 0) -> None:
    """Этап 3: извлечение полей из DOM-карточек через LLM → БД."""
    from sqlalchemy import select

    from backend.database import SessionLocal, init_db
    from backend.llm.client import extract_offer
    from backend.models import Competitor
    from backend.services.offer_service import upsert_offer

    await init_db()
    subset = cards[:limit] if limit else cards
    async with SessionLocal() as session:
        comp = await session.scalar(select(Competitor).where(Competitor.base_url == url))
        if comp is None:
            comp = Competitor(name=urlparse(url).netloc, base_url=url)
            session.add(comp)
            await session.commit()
            await session.refresh(comp)
        new = updated = failed = 0
        t0 = time.monotonic()
        for i, card in enumerate(subset, 1):
            offer = await asyncio.to_thread(extract_offer, card["html"], source="card")
            if offer is None or not offer.offer_name:
                failed += 1
                continue
            _, created = await upsert_offer(
                session, comp.id, offer,
                source_url=url, raw_html=card["html"], extraction_source="card",
            )
            new += int(created)
            updated += int(not created)
            if i % 10 == 0 or i == len(subset):
                print(f"  LLM {i}/{len(subset)}: новых {new}, обновлено {updated}, ошибок {failed}, "
                      f"{time.monotonic() - t0:.0f} с")
        print(f"💾 БД (LLM): новых {new}, обновлено {updated}, ошибок {failed}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*", default=DEFAULT_URLS)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--save-db", action="store_true", help="сохранить API-офферы в БД")
    ap.add_argument("--dom", action="store_true", help="принудительно DOM-режим (отладка)")
    ap.add_argument("--llm", action="store_true", help="извлечь DOM-карточки через LLM и сохранить в БД")
    ap.add_argument("--limit", type=int, default=0, help="ограничить число карточек для LLM (0 = все)")
    args = ap.parse_args()
    asyncio.run(main(args.urls or DEFAULT_URLS, not args.headed, args.save_db, args.dom, args.llm, args.limit))