"""
REST-эндпоинты по офферам: список с поиском/фильтрами, счётчики, сырой HTML,
ручное редактирование, мягкое удаление/восстановление и управление локами.

Важно: маршрут "/counts" объявлен ДО "/{offer_id}", иначе FastAPI попытается
разобрать строку "counts" как int и вернёт 422.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models import Offer
from backend.schemas import OfferLockUpdate, OfferRead, OfferUpdate
from backend.services import offer_service

router = APIRouter(prefix="/api/offers", tags=["offers"])


async def _get_or_404(offer_id, session):
    """
    Достаёт оффер или бросает 404 (в том числе удалённый — для восстановления).
    """
    o = await offer_service.get_offer(session, offer_id)
    if o is None:
        raise HTTPException(404, "Оффер не найден")
    return o


@router.get("", response_model=list[OfferRead])
async def list_offers(competitor_id: int | None = None, q: str | None = None,
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                      include_deleted: bool = False, only_deleted: bool = False,
                      session: AsyncSession = Depends(get_session)):
    """
    Список офферов с фильтрами.

    q — подстрочный поиск по нормализованному search_text (6 полей).
    only_deleted=true — только удалённые; include_deleted=true — все;
    по умолчанию — только активные.
    """
    return await offer_service.list_offers(session, competitor_id, q, limit, offset,
                                           include_deleted, only_deleted)


@router.get("/counts")
async def offer_counts(session: AsyncSession = Depends(get_session)):
    """
    Количество неудалённых офферов по каждому конкуренту: {competitor_id: count}.

    Используется колонкой «Офферов» и toast'ами по завершении сбора.
    """
    rows = await session.execute(
        select(Offer.competitor_id, func.count())
        .where(Offer.is_deleted == False)
        .group_by(Offer.competitor_id))
    return {str(cid): n for cid, n in rows.all()}


@router.get("/{offer_id}", response_model=OfferRead)
async def get_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    """
    Полные данные одного оффера.
    """
    return await _get_or_404(offer_id, session)


@router.get("/{offer_id}/html")
async def get_offer_html(offer_id: int, session: AsyncSession = Depends(get_session)):
    """
    Сырой источник оффера (HTML попапа/карточки или JSON API) — для отладки промптов.
    """
    o = await _get_or_404(offer_id, session)
    return {"offer_id": o.id, "raw_html": o.raw_html}


@router.patch("/{offer_id}", response_model=OfferRead)
async def update_offer(offer_id: int, data: OfferUpdate, session: AsyncSession = Depends(get_session)):
    """
    Ручное редактирование: применяет только переданные поля и лочит их.
    """
    return await offer_service.update_offer(session, await _get_or_404(offer_id, session),
                                            data.model_dump(exclude_unset=True))


@router.delete("/{offer_id}", status_code=204)
async def delete_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    """
    Мягкое удаление оффера (скрытие из выдачи и аналитики).
    """
    await offer_service.delete_offer(session, await _get_or_404(offer_id, session))


@router.post("/{offer_id}/restore", response_model=OfferRead)
async def restore_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    """
    Восстанавливает скрытый оффер и возвращает его.
    """
    return await offer_service.restore_offer(session, await _get_or_404(offer_id, session))


@router.post("/{offer_id}/locks", response_model=OfferRead)
async def set_locks(offer_id: int, data: OfferLockUpdate, session: AsyncSession = Depends(get_session)):
    """
    Ставит или снимает локи с указанных полей (locked=true/false).
    """
    return await offer_service.set_offer_locks(session, await _get_or_404(offer_id, session),
                                               data.fields, data.locked)