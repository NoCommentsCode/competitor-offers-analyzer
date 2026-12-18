from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models import Offer
from backend.schemas import OfferLockUpdate, OfferRead, OfferUpdate
from backend.services import offer_service

router = APIRouter(prefix="/api/offers", tags=["offers"])


async def _get_or_404(offer_id, session):
    o = await offer_service.get_offer(session, offer_id)
    if o is None:
        raise HTTPException(404, "Оффер не найден")
    return o


@router.get("", response_model=list[OfferRead])
async def list_offers(competitor_id: int | None = None, q: str | None = None,
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                      include_deleted: bool = False, only_deleted: bool = False,
                      session: AsyncSession = Depends(get_session)):
    return await offer_service.list_offers(session, competitor_id, q, limit, offset,
                                           include_deleted, only_deleted)


@router.get("/counts")
async def offer_counts(session: AsyncSession = Depends(get_session)):
    rows = await session.execute(
        select(Offer.competitor_id, func.count())
        .where(Offer.is_deleted == False)
        .group_by(Offer.competitor_id))
    return {str(cid): n for cid, n in rows.all()}


@router.get("/{offer_id}", response_model=OfferRead)
async def get_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    return await _get_or_404(offer_id, session)


@router.get("/{offer_id}/html")
async def get_offer_html(offer_id: int, session: AsyncSession = Depends(get_session)):
    o = await _get_or_404(offer_id, session)
    return {"offer_id": o.id, "raw_html": o.raw_html}


@router.patch("/{offer_id}", response_model=OfferRead)
async def update_offer(offer_id: int, data: OfferUpdate, session: AsyncSession = Depends(get_session)):
    return await offer_service.update_offer(session, await _get_or_404(offer_id, session),
                                            data.model_dump(exclude_unset=True))


@router.delete("/{offer_id}", status_code=204)
async def delete_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    await offer_service.delete_offer(session, await _get_or_404(offer_id, session))


@router.post("/{offer_id}/restore", response_model=OfferRead)
async def restore_offer(offer_id: int, session: AsyncSession = Depends(get_session)):
    return await offer_service.restore_offer(session, await _get_or_404(offer_id, session))


@router.post("/{offer_id}/locks", response_model=OfferRead)
async def set_locks(offer_id: int, data: OfferLockUpdate, session: AsyncSession = Depends(get_session)):
    return await offer_service.set_offer_locks(session, await _get_or_404(offer_id, session),
                                               data.fields, data.locked)