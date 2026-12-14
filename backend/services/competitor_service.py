from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Competitor
from backend.schemas import CompetitorCreate, CompetitorUpdate


async def create_competitor(session: AsyncSession, data: CompetitorCreate) -> Competitor:
    competitor = Competitor(
        name=data.name.strip(),
        base_url=str(data.base_url),
        is_active=data.is_active,
        notes=data.notes,
    )
    session.add(competitor)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ValueError("Конкурент с таким URL уже существует")
    await session.refresh(competitor)
    return competitor


async def list_competitors(session: AsyncSession) -> list[Competitor]:
    return list(await session.scalars(select(Competitor).order_by(Competitor.id)))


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
    await session.delete(competitor)
    await session.commit()