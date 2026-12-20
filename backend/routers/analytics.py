import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models import Competitor
from backend.schemas import OfferRead
from backend.services import analytics_service

router = APIRouter(prefix='/api/analytics', tags=['analytics'])


@router.get('/missing', response_model=list[OfferRead])
async def missing(competitor_id: int | None = None, own_id: int | None = None,
                  session: AsyncSession = Depends(get_session)):
    by = await analytics_service.missing_offers(session, competitor_id, own_id)
    if isinstance(by, dict) and 'error' in by:
        raise HTTPException(404, by['error'])
    return [o for lst in by.values() for o in lst]


@router.get('/summary')
async def summary(own_id: int | None = None, session: AsyncSession = Depends(get_session)):
    return await analytics_service.summary(session, own_id)


@router.get('/closest')
async def closest(offer_id: int, own_id: int | None = None, force: bool = False,
                  session: AsyncSession = Depends(get_session)):
    r = await analytics_service.closest_own(session, offer_id, own_id, force)
    if r is None:
        raise HTTPException(404, 'Ближайший наш не найден')
    return {
        'score': r['score'], 'verdict': r['verdict'], 'reason': r['reason'],
        'confidence': r['confidence'], 'cached': r.get('cached', False),
        'offer': OfferRead.model_validate(r['offer']) if r['offer'] else None,
        'candidates': [{'score': c['score'], 'offer': OfferRead.model_validate(c['offer'])}
                       for c in r['candidates']],
    }


@router.get('/alerts')
async def alerts(session: AsyncSession = Depends(get_session)):
    return await analytics_service.alerts(session)


@router.get('/missing.csv')
async def missing_csv(competitor_id: int | None = None, own_id: int | None = None,
                      session: AsyncSession = Depends(get_session)):
    by = await analytics_service.missing_offers(session, competitor_id, own_id)
    if isinstance(by, dict) and 'error' in by:
        raise HTTPException(404, by['error'])
    names = {c.id: c.name for c in await session.scalars(select(Competitor))}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';')
    w.writerow(['Конкурент', 'Оффер', 'Партнёр', 'Рекламодатель', 'ИНН', 'erid',
                'Категория', 'Вознаграждение', 'URL партнёра', 'Источник'])
    for cid, lst in by.items():
        for o in lst:
            w.writerow([names.get(cid, cid), o.offer_name, o.partner_name or '', o.advertiser_name or '',
                        o.advertiser_inn or '', o.erid or '', o.category or '', o.reward_info or '',
                        o.partner_url or '', o.source_url or ''])
    return Response(content=buf.getvalue().encode('utf-8-sig'), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=missing_offers.csv'})