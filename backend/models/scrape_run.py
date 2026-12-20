"""
ORM-модель запуска сборщика — источник метрик для мониторинга поломок.

Каждый запуск фиксирует, сколько найдено карточек, открыто попапов, извлечено и
сохранено офферов, сколько было редиректов и ошибок. Резкое падение метрик —
сигнал, что конкурент сменил разметку или API.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base

if TYPE_CHECKING:
    from backend.models.competitor import Competitor


class ScrapeRun(Base):
    """
    Таблица scrape_runs.

    Один запуск сборщика + метрики. Если offers_extracted резко упал — сигнал о поломке.
    
    status: pending | running | success | stopped | failed.
    Метрики: cards_found, popups_opened, tab_redirects, offers_extracted,
    offers_new, offers_updated, errors_count.
    error_log: текст ошибок или полный traceback при падении.
    started_at / finished_at — время запуска и завершения.
    """
    __tablename__ = "scrape_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    competitor_id: Mapped[int] = mapped_column(ForeignKey("competitors.id", ondelete="CASCADE"), index=True)

    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | running | success | failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cards_found: Mapped[int] = mapped_column(Integer, default=0)
    popups_opened: Mapped[int] = mapped_column(Integer, default=0)
    tab_redirects: Mapped[int] = mapped_column(Integer, default=0)
    offers_extracted: Mapped[int] = mapped_column(Integer, default=0)
    offers_new: Mapped[int] = mapped_column(Integer, default=0)
    offers_updated: Mapped[int] = mapped_column(Integer, default=0)
    errors_count: Mapped[int] = mapped_column(Integer, default=0)
    error_log: Mapped[str | None] = mapped_column(Text)

    competitor: Mapped["Competitor"] = relationship(back_populates="runs")