"""
Бизнес-логика офферов: дедупликация, слияние данных, локи полей, поиск, CRUD.

Главная функция — upsert_offer: она решает, создавать оффер или обновлять
существующий, и какие поля можно перезаписывать. Ручные правки защищены локами,
скрытые офферы не воскрешаются сбором.
"""

import hashlib
import json
import re
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.llm.schemas import CompetitorOffer
from backend.models import Offer

"""
Кортеж имён полей, которые приходят из извлечения и могут редактироваться
вручную. Единый список для upsert, ручного обновления и локов.
"""
EDITABLE_FIELDS = (
    "offer_name", "partner_name", "description", "conditions", "reward_info",
    "reward_amount", "reward_currency", "category", "partner_url",
    "advertiser_name", "advertiser_inn", "erid", "badge", "promo_code", "image_url", "cta_text",
)


def compute_content_hash(offer_name, partner_name, partner_url):
    """
    Ключ дедупликации: sha256 от нормализованных названия, партнёра и URL.

    Нормализация — lower + схлопывание пробелов (в т.ч. неразрывных), поэтому
    косметические различия формулировок не плодят дубли.
    """
    def norm(s): return " ".join((s or "").lower().split())
    return hashlib.sha256("|".join([norm(offer_name), norm(partner_name), norm(partner_url)]).encode()).hexdigest()


def _norm(s):
    """
    Нормализация строки для поиска: nbsp → пробел, схлопывание пробелов, lower.
    """
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip().lower()


def build_search_text(o):
    """
    Собирает нормализованный поисковый blob из 6 полей оффера.

    Записывается в Offer.search_text при каждом upsert/ручной правке; поиск по нему
    корректно работает с кириллицей в SQLite.
    """
    return " ".join(_norm(getattr(o, f)) for f in
                    ("offer_name", "partner_name", "description", "conditions", "reward_info", "category"))


def _locks(o):
    """
    Читает manual_fields (JSON-строка) в множество залоченных имён полей.

    Битый JSON трактуется как отсутствие локов (не роняет сбор).
    """
    try: return set(json.loads(o.manual_fields or "[]"))
    except Exception: return set()


async def upsert_offer(session, competitor_id, data, *, source_url=None, raw_html=None,
                       extraction_source="popup", match_name=None):
    """
    Создаёт оффер или обновляет существующий; возвращает (оффер, создан_ли_новый).

    Поиск существующего: сначала по match_name (имя карточки-источника — так
    попап обогащает именно ту строку, даже если партнёр/URL изменились), затем
    по content_hash.
    Если найденный оффер мягко удалён — обновляется только last_seen_at, данные
    не трогаются и is_deleted не снимается.
    Слияние: залоченные поля пропускаются; остальные перезаписываются только
    непустыми значениями (бедное повторное извлечение не затирает богатое).
    В конце пересобирает search_text и фиксирует источник/время.
    """
    content_hash = compute_content_hash(data.offer_name, data.partner_name, data.partner_url)
    offer = None
    if match_name:
        offer = await session.scalar(select(Offer).where(
            Offer.competitor_id == competitor_id,
            func.lower(Offer.offer_name) == " ".join(match_name.split()).lower()))
    if offer is None:
        offer = await session.scalar(select(Offer).where(
            Offer.competitor_id == competitor_id, Offer.content_hash == content_hash))
    created = offer is None
    if created:
        offer = Offer(competitor_id=competitor_id, content_hash=content_hash)
        session.add(offer)
    elif offer.is_deleted:                      # скрыт вручную — не воскрешаем
        offer.last_seen_at = datetime.now(timezone.utc)
        await session.commit(); await session.refresh(offer)
        return offer, False
    locked = _locks(offer)
    for f in EDITABLE_FIELDS:
        if f in locked: continue                # залоченное сборщик не трогает
        new = getattr(data, f)
        if new is not None: setattr(offer, f, new)
        elif created: setattr(offer, f, None)
    offer.extraction_source = extraction_source
    offer.is_active = True
    offer.last_seen_at = datetime.now(timezone.utc)
    if source_url: offer.source_url = source_url
    if raw_html: offer.raw_html = raw_html
    offer.search_text = build_search_text(offer)
    await session.commit(); await session.refresh(offer)
    return offer, created


async def list_offers(session, competitor_id=None, q=None, limit=50, offset=0,
                      include_deleted=False, only_deleted=False):
    """
    Список офферов с фильтрами и подстрочным поиском по search_text.

    only_deleted — только скрытые; include_deleted — все; иначе только активные.
    Поиск использует contains(..., autoescape=True), чтобы % и _ в запросе
    не работали как wildcards.
    """
    stmt = select(Offer).order_by(Offer.id.desc())
    if only_deleted:
        stmt = stmt.where(Offer.is_deleted == True)
    elif not include_deleted:
        stmt = stmt.where(Offer.is_deleted == False)
    if competitor_id is not None:
        stmt = stmt.where(Offer.competitor_id == competitor_id)
    if q:
        stmt = stmt.where(Offer.search_text.contains(_norm(q), autoescape=True))
    return list(await session.scalars(stmt.limit(limit).offset(offset)))


async def get_offer(session, offer_id):
    """
    Точечное получение оффера (включая скрытые).
    """
    return await session.get(Offer, offer_id)


async def update_offer(session, offer, changes: dict):
    """
    Ручное редактирование: применяет изменения и лочит затронутые поля.

    Пустая строка означает очистку (None). Пересобирает search_text.
    После этого сборщик не перезапишет залоченные поля.
    """
    locked = _locks(offer)
    for f, v in changes.items():
        if f not in EDITABLE_FIELDS: continue
        setattr(offer, f, None if v == "" else v)
        locked.add(f)
    offer.manual_fields = json.dumps(sorted(locked)) if locked else None
    offer.search_text = build_search_text(offer)
    await session.commit(); await session.refresh(offer)
    return offer


async def set_offer_locks(session, offer, fields, locked: bool):
    """
    Ставит или снимает локи с перечисленных полей (игнорируя неизвестные имена).
    """
    cur = _locks(offer)
    if locked: cur.update(f for f in fields if f in EDITABLE_FIELDS)
    else: cur.difference_update(fields)
    offer.manual_fields = json.dumps(sorted(cur)) if cur else None
    await session.commit(); await session.refresh(offer)
    return offer


async def delete_offer(session, offer):
    """
    Мягкое удаление оффера: is_deleted=True.
    """
    offer.is_deleted = True
    await session.commit()


async def restore_offer(session, offer):
    """
    Восстанавливает скрытый оффер и возвращает его (нужно для response_model).
    """
    offer.is_deleted = False
    await session.commit()
    await session.refresh(offer)
    return offer