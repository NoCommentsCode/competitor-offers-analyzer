"""
Бизнес-логика конкурентов: CRUD, мягкое удаление и канонизация по домену.

Ключевая идея: конкурент идентифицируется доменом, а не URL. Это не даёт
плодить дубли, когда у бренда несколько витрин, и позволяет «оживлять»
ранее удалённого конкурента вместо ошибки уникальности.
"""

import json
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Competitor
from backend.schemas import CompetitorCreate, CompetitorUpdate


async def create_competitor(session: AsyncSession, data: CompetitorCreate) -> Competitor:
    """
    Создаёт конкурента или восстанавливает мягко удалённого.

    Ищет существующего по домену, затем по base_url. Если найден и не удалён —
    ValueError (роутер вернёт 409). Если удалён — снимает is_deleted, обновляет
    имя/URL/заметки и добавляет URL в showcase_urls.
    """
    url = str(data.base_url)
    dom = domain_of(url)
    existing = await session.scalar(select(Competitor).where(Competitor.domain == dom))
    if existing is None:
        existing = await session.scalar(select(Competitor).where(Competitor.base_url == url))
    if existing is not None:
        if not existing.is_deleted:
            raise ValueError("Конкурент с таким URL уже существует")
        existing.is_deleted = False
        existing.name = data.name.strip()
        existing.base_url = url
        existing.is_active = data.is_active
        existing.notes = data.notes
        urls = json.loads(existing.showcase_urls or "[]")
        if url not in urls:
            urls.append(url)
        existing.showcase_urls = json.dumps(urls)
        await session.commit()
        await session.refresh(existing)
        return existing
    competitor = Competitor(name=data.name.strip(), base_url=url, domain=dom,
                            showcase_urls=json.dumps([url]), is_active=data.is_active, notes=data.notes)
    session.add(competitor)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ValueError("Конкурент с таким URL уже существует")
    await session.refresh(competitor)
    return competitor


async def list_competitors(session, include_deleted: bool = False):
    """
    Список конкурентов по id; по умолчанию без мягко удалённых.
    """
    q = select(Competitor).order_by(Competitor.id)
    if not include_deleted:
        q = q.where(Competitor.is_deleted == False)
    return list(await session.scalars(q))


async def get_competitor(session: AsyncSession, competitor_id: int) -> Competitor | None:
    """
    Точечное получение конкурента (включая удалённых).
    """
    return await session.get(Competitor, competitor_id)


async def update_competitor(session: AsyncSession, competitor: Competitor, data: CompetitorUpdate) -> Competitor:
    """
    Частичное обновление: применяет только переданные поля.

    HttpUrl приводится к строке; IntegrityError по уникальному URL → ValueError.
    """
    changes = data.model_dump(exclude_unset=True)
    if changes.get("base_url") is not None:
        changes["base_url"] = str(changes["base_url"])
    for field, value in changes.items():
        setattr(competitor, field, value)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ValueError("Конкурент с таким URL уже существует")
    await session.refresh(competitor)
    return competitor


async def delete_competitor(session: AsyncSession, competitor: Competitor) -> None:
    """
    Мягкое удаление: is_deleted=True (офферы и история сохраняются).
    """
    competitor.is_deleted = True
    await session.commit()


def domain_of(url: str) -> str:
    """
    Извлекает регистрируемый домен из URL.

    Убирает порт и префикс www, берёт последние две метки (feed.giftclick.ru →
    giftclick.ru). Используется как ключ идентичности конкурента.
    """
    host = (urlparse(url).netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    p = host.split(".")
    return ".".join(p[-2:]) if len(p) >= 2 else host


async def get_or_create_competitor(session, url: str) -> Competitor:
    """
    Единая точка получения конкурента для любого пути сбора (CLI и веб).

    Порядок: поиск по домену → fallback по base_url (legacy-строки без domain) →
    создание. При IntegrityError (гонка/legacy) откатывает и перечитывает по URL.
    У найденного: бэкфиллит domain, оживляет удалённого, добавляет URL в showcase_urls.
    """
    dom = domain_of(url)
    comp = await session.scalar(select(Competitor).where(Competitor.domain == dom))
    if comp is None:  # legacy-строки без domain ищем по URL
        comp = await session.scalar(select(Competitor).where(Competitor.base_url == url))
    if comp is None:
        comp = Competitor(name=dom, base_url=url, domain=dom, showcase_urls=json.dumps([url]))
        session.add(comp)
        try:
            await session.commit()
            await session.refresh(comp)
            return comp
        except IntegrityError:  # гонка/legacy: кто-то уже держит URL
            await session.rollback()
            comp = await session.scalar(select(Competitor).where(Competitor.base_url == url))
            if comp is None:
                raise
    if not comp.domain:
        comp.domain = dom
    if comp.is_deleted:
        comp.is_deleted = False
    urls = json.loads(comp.showcase_urls or "[]")
    if url not in urls:
        urls.append(url)
    comp.showcase_urls = json.dumps(urls)
    await session.commit()
    await session.refresh(comp)
    return comp


async def restore_competitor(session, competitor):
    """
    Снимает is_deleted и возвращает объект (возврат обязателен: роутер объявил
    response_model, None привёл бы к ResponseValidationError).
    """
    competitor.is_deleted = False
    await session.commit()
    await session.refresh(competitor)
    return competitor