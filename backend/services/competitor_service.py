import json
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Competitor
from backend.schemas import CompetitorCreate, CompetitorUpdate


async def create_competitor(session: AsyncSession, data: CompetitorCreate) -> Competitor:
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
    q = select(Competitor).order_by(Competitor.id)
    if not include_deleted:
        q = q.where(Competitor.is_deleted == False)
    return list(await session.scalars(q))


async def get_competitor(session: AsyncSession, competitor_id: int) -> Competitor | None:
    return await session.get(Competitor, competitor_id)


async def update_competitor(session: AsyncSession, competitor: Competitor, data: CompetitorUpdate) -> Competitor:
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
    competitor.is_deleted = True
    await session.commit()


def domain_of(url: str) -> str:
    host = (urlparse(url).netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    p = host.split(".")
    return ".".join(p[-2:]) if len(p) >= 2 else host


async def get_or_create_competitor(session, url: str) -> Competitor:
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
    competitor.is_deleted = False
    await session.commit()
    await session.refresh(competitor)
    return competitor