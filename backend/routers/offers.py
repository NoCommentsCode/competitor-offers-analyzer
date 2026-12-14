from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.schemas import OfferRead
from backend.services import offer_service

router = APIRouter(prefix="/api/offers", tags=["offers"])


@router.get("", response_model=list[OfferRead])
async def list_offers(
    competitor_id: int | None = None,
    q: str | None = Query(None, description="Поиск по названию/партнёру"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    return await offer_service.list_offers(session, competitor_id=competitor_id, q=q, limit=limit, offset=offset)


@router.get("/{offer_id}", response_model=OfferRead)
async def get_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    offer = await offer_service.get_offer(session, offer_id)
    if offer is None:
        raise HTTPException(404, "Оффер не найден")
    return offer


@router.get("/{offer_id}/html")
async def get_offer_html(offer_id: int, session: AsyncSession = Depends(get_session)):
    """Сырой HTML попапа/карточки — для отладки промптов."""
    offer = await offer_service.get_offer(session, offer_id)
    if offer is None:
        raise HTTPException(404, "Оффер не найден")
    return {"offer_id": offer.id, "raw_html": offer.raw_html}