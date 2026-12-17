from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.schemas import ScrapeRunRead
from backend.services import competitor_service, scraping_service

from backend.models import ScrapeRun
from sqlalchemy import select

router = APIRouter(prefix="/api/scraping", tags=["scraping"])


@router.post("/run/{competitor_id}", response_model=ScrapeRunRead, status_code=201)
async def start_scraping(competitor_id: int, background: BackgroundTasks,
                         popups: bool = False, llm: bool = False, limit: int = 0, remap: bool = False,
                         session: AsyncSession = Depends(get_session), headed: bool = False):
    comp = await competitor_service.get_competitor(session, competitor_id)
    if comp is None:
        raise HTTPException(404, "Конкурент не найден")
    active = await session.scalar(select(ScrapeRun).where(
        ScrapeRun.competitor_id == competitor_id, ScrapeRun.status == "running"))
    if active:
        raise HTTPException(409, "Сбор уже запущен")
    run = await scraping_service.create_run(session, competitor_id)
    run.status = "running"
    await session.commit()
    background.add_task(scraping_service.execute_run, run.id, competitor_id,
                        popups=popups, llm=llm, limit=limit, remap=remap, headed=headed)
    return run


@router.get("/runs", response_model=list[ScrapeRunRead])
async def list_runs(competitor_id: int | None = None, limit: int = 20, session: AsyncSession = Depends(get_session)):
    return await scraping_service.list_runs(session, competitor_id=competitor_id, limit=limit)