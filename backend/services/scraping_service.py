"""Запуски сборщика: создание, список, фоновое исполнение с остановкой и прогрессом."""
import asyncio
import sys
import traceback
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import SessionLocal
from backend.models import Competitor, ScrapeRun
from backend.services import ingest_service
from scraper import control
from scraper.playwright_scraper import scrape_showcase


async def create_run(session: AsyncSession, competitor_id: int) -> ScrapeRun:
    """Создаёт запись о запуске (pending; роутер переведёт в running)."""
    run = ScrapeRun(competitor_id=competitor_id, status="pending")
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run


async def list_runs(session: AsyncSession, competitor_id: int | None = None, limit: int = 20) -> list[ScrapeRun]:
    stmt = select(ScrapeRun).order_by(ScrapeRun.id.desc()).limit(limit)
    if competitor_id is not None:
        stmt = stmt.where(ScrapeRun.competitor_id == competitor_id)
    return list(await session.scalars(stmt))


def _scrape_blocking(url: str, **kw):
    """Скрейп в отдельном потоке с собственным loop: Proactor на Windows независимо от uvicorn."""
    loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
    try:
        return loop.run_until_complete(scrape_showcase(url, **kw))
    finally:
        loop.close()


async def execute_run(run_id: int, competitor_id: int, *, popups=False, llm=False, limit=0, remap=False, headed=False):
    key = str(run_id)
    control.start(key)
    async with SessionLocal() as s:
        run = await s.get(ScrapeRun, run_id)
        comp = await s.get(Competitor, competitor_id)
        try:
            res = await asyncio.to_thread(
                _scrape_blocking, comp.base_url, headless=not headed,
                collect_popups=popups, popup_limit=limit, remap=remap, run_key=key)
            m = res["metrics"]
            new = upd = processed = 0
            if res["api_mapped"]:
                n, u, p = await ingest_service.save_api(comp.base_url, res["api_mapped"], res["api_raw"], limit, run_key=key)
                new += n; upd += u; processed += p
            elif (llm or popups) and res["cards"]:
                n, u, f, p = await ingest_service.save_dom(comp.base_url, res["cards"], res["popups"], limit, run_key=key)
                new += n; upd += u; processed += p
            run.cards_found = m.get("cards_found", 0)
            run.popups_opened = m.get("popups_opened") or 0
            run.tab_redirects = m.get("tab_redirects") or 0
            run.offers_extracted = processed
            run.offers_new, run.offers_updated = new, upd
            run.errors_count = len(m.get("errors", []))
            run.error_log = "; ".join(m.get("errors", [])) or None
            run.status = "stopped" if control.is_stopped(key) else "success"
            comp.last_scraped_at = datetime.now(timezone.utc)
        except Exception:
            run.status = "failed"
            run.error_log = traceback.format_exc()[-2000:]
            print(run.error_log, flush=True)
        run.finished_at = datetime.now(timezone.utc)
        await s.commit()
    control.finish(key)