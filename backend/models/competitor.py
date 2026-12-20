"""
ORM-модель конкурента (владельца витрин).

Конкурент = бренд/домен, а не отдельный URL: один конкурент может иметь много
витрин (showcase_urls хранит их JSON-списком). Удаление мягкое (is_deleted),
связи с офферами и запусками каскадные.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base

if TYPE_CHECKING:
    from backend.models.offer import Offer
    from backend.models.scrape_run import ScrapeRun


class Competitor(Base):
    """
    Таблица competitors.

    Поля: name, base_url (unique), domain (ключ группировки), showcase_urls (JSON),
    is_active (участвует ли в сборе), is_deleted (мягкое удаление), notes,
    created_at, last_scraped_at.
    Связи: offers и runs с cascade="all, delete-orphan".
    """
    __tablename__ = "competitors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str] = mapped_column(String(2000), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    offers: Mapped[list["Offer"]] = relationship(back_populates="competitor", cascade="all, delete-orphan")
    runs: Mapped[list["ScrapeRun"]] = relationship(back_populates="competitor", cascade="all, delete-orphan")
    domain: Mapped[str | None] = mapped_column(String(200), index=True)
    showcase_urls: Mapped[str | None] = mapped_column(Text)   # JSON-список URL витрин