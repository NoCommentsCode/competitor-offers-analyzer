from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.schemas import ScrapeRunRead
from backend.services import competitor_service, scraping_service

router = APIRouter(prefix="/api/scraping", tags=["scraping"])


@router.post("/run/{competitor_id}", response_model=ScrapeRunRead, status_code=201)
async def start_scraping(competitor_id: int, session: AsyncSession = Depends(get_session)):
    """ЗАГЛУШКА этапа 1: создаёт запуск со статусом pending.
    Реальный сбор (Playwright + LLM) подключим на этапах 2–4."""
    competitor = await competitor_service.get_competitor(session, competitor_id)
    if competitor is None:
        raise HTTPException(404, "Конкурент не найден")
    return await scraping_service.create_run(session, competitor_id)


@router.get("/runs", response_model=list[ScrapeRunRead])
async def list_runs(competitor_id: int | None = None, limit: int = 20, session: AsyncSession = Depends(get_session)):
    return await scraping_service.list_runs(session, competitor_id=competitor_id, limit=limit)