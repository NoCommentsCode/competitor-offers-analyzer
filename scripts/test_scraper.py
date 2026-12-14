"""Прогон: python -m scripts.test_scraper [url ...] [--headed] [--save-db] [--dom]
--save-db: сохранить API-офферы в БД (через сервисы этапа 1)."""
import argparse
import asyncio
import json
from urllib.parse import urlparse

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


async def main(urls, headless, save_db, force_dom):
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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*", default=DEFAULT_URLS)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--save-db", action="store_true", help="сохранить API-офферы в БД")
    ap.add_argument("--dom", action="store_true", help="принудительно DOM-режим (отладка)")
    args = ap.parse_args()
    asyncio.run(main(args.urls or DEFAULT_URLS, not args.headed, args.save_db, args.dom))