"""
REST-эндпоинты управления конкурентами.

Тонкий слой: валидация ввода, перевод доменных ошибок в HTTP-коды
(404 — не найден, 409 — конфликт URL), делегирование в competitor_service.
Удаление мягкое; есть отдельный эндпоинт восстановления.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models import Competitor
from backend.schemas import CompetitorCreate, CompetitorRead, CompetitorUpdate
from backend.services import competitor_service

router = APIRouter(prefix="/api/competitors", tags=["competitors"])


async def _get_or_404(competitor_id: int, session: AsyncSession) -> Competitor:
    """
    Достаёт конкурента или бросает HTTPException(404).

    Не фильтрует is_deleted — восстановление удалённого тоже должно работать.
    """
    competitor = await competitor_service.get_competitor(session, competitor_id)
    if competitor is None:
        raise HTTPException(404, "Конкурент не найден")
    return competitor


@router.get("", response_model=list[CompetitorRead])
async def list_competitors(include_deleted: bool = False, session: AsyncSession = Depends(get_session)):
    """
    Список конкурентов; include_deleted=true добавляет мягко удалённых.
    """
    return await competitor_service.list_competitors(session, include_deleted)


@router.post("", response_model=CompetitorRead, status_code=201)
async def create_competitor(data: CompetitorCreate, session: AsyncSession = Depends(get_session)):
    """
    Создаёт конкурента (или оживляет ранее удалённого с тем же доменом/URL).

    ValueError из сервиса (дубликат активного) превращается в 409.
    """
    try:
        return await competitor_service.create_competitor(session, data)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.get("/{competitor_id}", response_model=CompetitorRead)
async def get_competitor(competitor_id: int, session: AsyncSession = Depends(get_session)):
    """
    Возвращает одного конкурента по id.
    """
    return await _get_or_404(competitor_id, session)


@router.patch("/{competitor_id}", response_model=CompetitorRead)
async def update_competitor(competitor_id: int, data: CompetitorUpdate, session: AsyncSession = Depends(get_session)):
    """
    Частичное обновление конкурента; конфликт URL → 409.
    """
    competitor = await _get_or_404(competitor_id, session)
    try:
        return await competitor_service.update_competitor(session, competitor, data)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.delete("/{competitor_id}", status_code=204)
async def delete_competitor(competitor_id: int, session: AsyncSession = Depends(get_session)):
    """
    Мягкое удаление: помечает is_deleted, данные сохраняются.
    """
    competitor = await _get_or_404(competitor_id, session)
    await competitor_service.delete_competitor(session, competitor)


@router.post("/{competitor_id}/restore", response_model=CompetitorRead)
async def restore_competitor(competitor_id: int, session: AsyncSession = Depends(get_session)):
    """
    Снимает is_deleted и возвращает восстановленного конкурента.
    """
    return await competitor_service.restore_competitor(session, await _get_or_404(competitor_id, session))