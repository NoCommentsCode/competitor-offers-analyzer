from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import ScrapeRun


async def create_run(session: AsyncSession, competitor_id: int) -> ScrapeRun:
    """Этап 1: только запись о запуске. Реальный сбор — этапы 2–4."""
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

# TODO (этапы 2–4): run_scraping() — Playwright → карточки → попапы → LLM → upsert_offer + метрики