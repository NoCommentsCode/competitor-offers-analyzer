"""
Управление запусками сборщика: старт фоновой задачи, история, остановка,
живой прогресс.

Сбор не блокирует HTTP-запрос: роутер создаёт запись запуска, переводит её в
running и кладёт execute_run в BackgroundTasks. Прогресс и остановка живут
в памяти процесса (scraper.control), поэтому сервер должен работать в один worker.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models import ScrapeRun
from backend.schemas import ScrapeRunRead
from backend.services import competitor_service, scraping_service
from scraper import control

router = APIRouter(prefix="/api/scraping", tags=["scraping"])


@router.post("/run/{competitor_id}", response_model=ScrapeRunRead, status_code=201)
async def start_scraping(competitor_id: int, background: BackgroundTasks,
                         popups: bool = False, llm: bool = False, limit: int = 0,
                         remap: bool = False, headed: bool = False,
                         session: AsyncSession = Depends(get_session)):
    """
    Запускает сбор витрины конкурента в фоне.

    Параметры: popups (обход попапов), llm (извлечение карточек), limit (максимум
    офферов за запуск), remap (пересобрать LLM-маппинг API), headed (видимый браузер).
    Guard: если у конкурента уже есть запуск в статусе running — 409.
    """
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
async def list_runs(competitor_id: int | None = None, limit: int = 20,
                    session: AsyncSession = Depends(get_session)):
    """
    История запусков (по всем или по конкретному конкуренту), новые первыми.
    """
    return await scraping_service.list_runs(session, competitor_id=competitor_id, limit=limit)


@router.post("/runs/{run_id}/stop")
async def stop_run(run_id: int, session: AsyncSession = Depends(get_session)):
    """
    Просит кооперативную остановку активного запуска.

    Ставит флаг в scraper.control; сборщик проверяет его между шагами и корректно
    завершается, сохраняя уже собранное (итоговый статус — stopped).
    """
    run = await session.get(ScrapeRun, run_id)
    if run is None:
        raise HTTPException(404, "Запуск не найден")
    if run.status != "running":
        raise HTTPException(409, "Запуск не активен")
    return {"stopping": control.request_stop(str(run_id))}


@router.get("/runs/{run_id}/progress")
async def run_progress(run_id: int, session: AsyncSession = Depends(get_session)):
    """
    Живой прогресс запуска: stage, done, total, detail.

    Читается из памяти (control.get); если запуск уже завершён — отдаёт данные
    из строки ScrapeRun, чтобы фронт не получал 404 после финиша.
    """
    p = control.get(str(run_id))
    if p:
        return p
    run = await session.get(ScrapeRun, run_id)
    if run is None:
        raise HTTPException(404, "Запуск не найден")
    return {"stage": run.status, "done": run.offers_extracted, "total": run.offers_extracted, "detail": ""}