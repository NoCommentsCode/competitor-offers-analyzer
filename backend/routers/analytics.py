from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.schemas import OfferRead
from backend.services import analytics_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/missing", response_model=list[OfferRead])
async def missing(competitor_id: int | None = None, own_id: int | None = None,
                  session: AsyncSession = Depends(get_session)):
    """Офферы конкурентов, которых нет у нас (по erid / названию)."""
    by = await analytics_service.missing_offers(session, competitor_id, own_id)
    if isinstance(by, dict) and "error" in by:
        raise HTTPException(404, by["error"])
    return [o for lst in by.values() for o in lst]


@router.get("/summary")
async def summary(own_id: int | None = None, session: AsyncSession = Depends(get_session)):
    """По каждому конкуренту: всего офферов / сколько отсутствует у нас."""
    return await analytics_service.summary(session, own_id)


@router.get("/closest")
async def closest(offer_id: int, own_id: int | None = None, session: AsyncSession = Depends(get_session)):
    r = await analytics_service.closest_own(session, offer_id, own_id)
    if r is None: raise HTTPException(404, "Ближайший наш не найден")
    return {"score": r["score"], "offer": OfferRead.model_validate(r["offer"])}