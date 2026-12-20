"""
Аналитика «чего нет у нас» и мониторинг качества сбора.

Сравнение с нашей витриной двухуровневое: точное совпадение erid, затем
брендо-зависимая детерминированная близость (matching). Для интерактивного
поиска «≈ наш» дополнительно вызывается LLM-судья, а вердикт кэшируется.
"""

import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.models import Competitor, MatchCache, Offer, ScrapeRun
from backend.services import matching

"""
Порог детерминированной близости, выше которого оффер считается покрытым нашим.
"""
MATCH_THRESHOLD = 0.70


async def get_own_competitor(session: AsyncSession, own_id: int | None = None) -> Competitor | None:
    """
    Определяет нашу витрину: по явному own_id, иначе по settings.own_domain
    или вхождению 'dealsy' в URL. Мягко удалённые исключаются.
    """
    if own_id:
        return await session.get(Competitor, own_id)
    for c in await session.scalars(select(Competitor)):
        if not c.is_deleted and ((c.domain or '') == settings.own_domain or 'dealsy' in (c.base_url or '').lower()):
            return c
    return None


async def _own_offers(session: AsyncSession, own: Competitor) -> list[Offer]:
    """
    Активные неудалённые офферы нашей витрины — база для сравнения.
    """
    return list(await session.scalars(select(Offer).where(
        Offer.competitor_id == own.id, Offer.is_active == True, Offer.is_deleted == False)))


def _signature(target: Offer, own_offers: list[Offer]) -> str:
    """
    Сигнатура входа для кэша LLM-вердикта.

    sha256 от ключевых полей целевого оффера + размера нашего каталога + максимальной
    last_seen_at. Меняется при правке оффера или обновлении нашей витрины —
    кэш автоматически инвалидируется.
    """
    last = max((o.last_seen_at.isoformat() if o.last_seen_at else '') for o in own_offers) if own_offers else ''
    key = '|'.join([target.offer_name or '', target.partner_name or '', target.erid or '',
                    target.advertiser_inn or '', str(len(own_offers)), last])
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


async def missing_offers(session: AsyncSession, competitor_id: int | None = None,
                         own_id: int | None = None, threshold: float = MATCH_THRESHOLD) -> dict:
    """
    Возвращает {competitor_id: [офферы, которых нет у нас]}.

    Совпадение erid сразу исключает оффер из «отсутствующих». Иначе считается
    лучшая детерминированная близость к нашему каталогу; при score >= threshold
    оффер считается покрытым. Брендовый гейт внутри matching не даёт покрыть
    оффер другого бренда похожей формулировкой.
    """
    own = await get_own_competitor(session, own_id)
    if own is None:
        return {'error': 'Своя витрина (dealsy) не найдена в БД'}
    own_offers = await _own_offers(session, own)
    catalog = matching.prepare_catalog(own_offers)
    own_erids = {o.erid for o in own_offers if o.erid}

    q = select(Offer).where(Offer.is_active == True, Offer.is_deleted == False,
                            Offer.competitor_id != own.id)
    if competitor_id:
        q = q.where(Offer.competitor_id == competitor_id)

    by_comp: dict[int, list[Offer]] = {}
    for o in await session.scalars(q):
        if o.erid and o.erid in own_erids:
            continue
        best = matching.rank(o, catalog, limit=1)
        if best and best[0]['score'] >= threshold:
            continue
        by_comp.setdefault(o.competitor_id, []).append(o)
    return by_comp


async def summary(session: AsyncSession, own_id: int | None = None, threshold: float = MATCH_THRESHOLD) -> list[dict]:
    """
    Сводка по конкурентам: всего офферов и сколько отсутствует у нас.

    Наша витрина (по домену) исключается из списка конкурентов.
    """
    own = await get_own_competitor(session, own_id)
    by = await missing_offers(session, None, own_id, threshold)
    if isinstance(by, dict) and 'error' in by:
        return []
    comps = {c.id: c for c in await session.scalars(select(Competitor)) if not c.is_deleted}
    totals: dict[int, int] = {}
    for o in await session.scalars(select(Offer).where(Offer.is_active == True, Offer.is_deleted == False)):
        totals[o.competitor_id] = totals.get(o.competitor_id, 0) + 1
    return [{'competitor_id': cid, 'competitor_name': c.name,
             'total_offers': totals.get(cid, 0), 'missing_offers': len(by.get(cid, []))}
            for cid, c in comps.items()
            if not (own and (cid == own.id or (c.domain or '') == (own.domain or '')))]


async def closest_own(session: AsyncSession, offer_id: int, own_id: int | None = None, force: bool = False):
    """
    Ищет наш оффер, наиболее похожий на оффер конкурента, с LLM-верификацией.

    Порядок: кэш по сигнатуре (если не force) → детерминированный топ-5 кандидатов
    (score > 0.12) → шорткат при совпадении erid → LLM-судья (matcher.judge_match).
    При недоступной LLM — откат к детерминированной оценке с вердиктом unverified.
    Вердикт «different» означает, что похожего нашего нет (offer=None).
    Результат пишется в MatchCache. Возвращает offer/score/verdict/reason/
    confidence/candidates/cached.
    """
    target = await session.get(Offer, offer_id)
    own = await get_own_competitor(session, own_id)
    if target is None or own is None:
        return None
    own_offers = await _own_offers(session, own)
    if not own_offers:
        return None
    sig = _signature(target, own_offers)

    if not force:
        cached = await session.scalar(select(MatchCache).where(MatchCache.offer_id == offer_id))
        if cached and cached.signature == sig:
            match = await session.get(Offer, cached.own_offer_id) if cached.own_offer_id else None
            if cached.own_offer_id is None or (match is not None and not match.is_deleted):
                catalog = matching.prepare_catalog(own_offers)
                return {'offer': match, 'score': cached.score, 'verdict': cached.verdict,
                        'reason': cached.reason or '', 'confidence': cached.confidence,
                        'candidates': matching.rank(target, catalog, limit=5), 'cached': True}

    catalog = matching.prepare_catalog(own_offers)
    candidates = [c for c in matching.rank(target, catalog, limit=5) if c['score'] > 0.12]
    if not candidates:
        verdict, reason, conf, chosen, score = 'different', 'Похожих кандидатов не найдено', 0.0, None, 0.0
    elif candidates[0]['parts'].get('erid'):
        chosen, score = candidates[0]['offer'], 1.0
        verdict, reason, conf = 'same_offer', 'Совпадает erid — тот же рекламный креатив', 1.0
    else:
        from backend.llm.matcher import judge_match
        v = judge_match(target, candidates)
        if v is None:
            chosen = candidates[0]['offer'] if candidates[0]['score'] >= MATCH_THRESHOLD else None
            score = candidates[0]['score']
            verdict = 'unverified' if chosen else 'different'
            reason = 'LLM недоступна — оценка по бренду и названию'
            conf = 0.4
        elif v.verdict == 'different' or v.best_index is None:
            chosen, score = None, candidates[0]['score']
            verdict, reason, conf = 'different', v.reason or 'Разные продукты или бренды', v.confidence
        else:
            pick = candidates[v.best_index - 1]
            chosen, score = pick['offer'], pick['score']
            verdict, reason, conf = v.verdict, v.reason or '', v.confidence

    row = await session.scalar(select(MatchCache).where(MatchCache.offer_id == offer_id))
    if row is None:
        row = MatchCache(offer_id=offer_id)
        session.add(row)
    row.own_offer_id = chosen.id if chosen else None
    row.verdict = verdict
    row.score = float(score)
    row.confidence = float(conf)
    row.reason = reason
    row.signature = sig
    row.computed_at = datetime.now(timezone.utc)
    await session.commit()

    return {'offer': chosen, 'score': round(float(score), 3), 'verdict': verdict,
            'reason': reason, 'confidence': float(conf), 'candidates': candidates, 'cached': False}


async def alerts(session: AsyncSession) -> list[dict]:
    """
    Формирует сигналы о проблемах со сбором по каждому конкуренту.

    never — запусков не было; failed — последний запуск упал;
    drop — извлечено на ≥40% меньше, чем в предыдущем успешном запуске;
    stale — последний успешный сбор был более 7 дней назад.
    Наша витрина и удалённые конкуренты исключаются.
    """
    now = datetime.now(timezone.utc)
    own = await get_own_competitor(session)
    out = []
    for c in await session.scalars(select(Competitor)):
        if c.is_deleted or (own and c.id == own.id):
            continue
        runs = list(await session.scalars(select(ScrapeRun).where(
            ScrapeRun.competitor_id == c.id).order_by(ScrapeRun.id.desc()).limit(4)))
        good = [r for r in runs if r.status in ('success', 'stopped')]
        if not runs:
            out.append({'competitor_id': c.id, 'name': c.name, 'type': 'never',
                        'severity': 'warn', 'message': 'ещё ни разу не собирался'})
            continue
        if runs[0].status == 'failed':
            out.append({'competitor_id': c.id, 'name': c.name, 'type': 'failed',
                        'severity': 'danger', 'message': 'последний сбор упал'})
        if len(good) >= 2 and good[1].offers_extracted > 0:
            drop = 1 - good[0].offers_extracted / good[1].offers_extracted
            if drop >= 0.4:
                out.append({'competitor_id': c.id, 'name': c.name, 'type': 'drop', 'severity': 'danger',
                            'message': f'извлечено {good[0].offers_extracted} против {good[1].offers_extracted} ранее (−{int(drop*100)}%)'})
        ls = c.last_scraped_at
        if ls is not None:
            if ls.tzinfo is None:
                ls = ls.replace(tzinfo=timezone.utc)
            if (now - ls).days >= 7:
                out.append({'competitor_id': c.id, 'name': c.name, 'type': 'stale',
                            'severity': 'warn', 'message': f'не собирался {(now-ls).days} дн.'})
    return out