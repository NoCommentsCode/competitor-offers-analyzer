"""
ORM-модель оффера — основная сущность системы.

Хранит извлечённые поля (название, партнёр, условия, вознаграждение,
рекламодатель/ИНН/erid и др.), сырой источник (raw_html: HTML попапа/карточки
или JSON API), служебные поля дедупликации и поиска, а также локи ручных правок.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base

if TYPE_CHECKING:
    from backend.models.competitor import Competitor


class Offer(Base):
    """
    Таблица offers.

    Уникальность: UniqueConstraint(competitor_id, content_hash) — один и тот же
    оффер у конкурента не дублируется.
    content_hash: sha256 от нормализованных названия+партнёра+URL.
    search_text: нормализованный blob из 6 полей для регистронезависимого поиска
    по кириллице (SQLite LIKE сам по себе регистронезависим только для ASCII).
    manual_fields: JSON-список полей, залоченных ручными правками.
    extraction_source: api | card | popup — откуда получены данные.
    is_deleted: мягкое удаление; сборщик такие офферы не «воскрешает».
    erid проиндексирован для кросс-матчинга креативов между конкурентами.
    """
    __tablename__ = "offers"
    __table_args__ = (
        UniqueConstraint("competitor_id", "content_hash", name="uq_offer_competitor_hash"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    competitor_id: Mapped[int] = mapped_column(ForeignKey("competitors.id", ondelete="CASCADE"), index=True)

    offer_name: Mapped[str] = mapped_column(String(500))
    partner_name: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    conditions: Mapped[str | None] = mapped_column(Text)          # условия: мин. сумма, сроки, ограничения
    reward_info: Mapped[str | None] = mapped_column(String(500))  # дословно: "500 рублей", "3% кэшбэк"
    reward_amount: Mapped[float | None] = mapped_column(Float)    # число — для будущей аналитики
    reward_currency: Mapped[str | None] = mapped_column(String(50))
    category: Mapped[str | None] = mapped_column(String(200))
    partner_url: Mapped[str | None] = mapped_column(String(2000))
    source_url: Mapped[str | None] = mapped_column(String(2000))
    advertiser_name: Mapped[str | None] = mapped_column(String(300))   # юрлицо из строки "Реклама. Рекламодатель..."
    advertiser_inn: Mapped[str | None] = mapped_column(String(12))
    erid: Mapped[str | None] = mapped_column(String(64), index=True)   # токен креатива — матчинг между конкурентами
    badge: Mapped[str | None] = mapped_column(String(50))              # ХИТ / НОВИНКА / TOP
    promo_code: Mapped[str | None] = mapped_column(String(100))
    image_url: Mapped[str | None] = mapped_column(String(2000))
    cta_text: Mapped[str | None] = mapped_column(String(100))          # "Получить подарок" / "Перейти"

    extraction_source: Mapped[str] = mapped_column(String(20), default="popup")  # popup | card | partner_page
    raw_html: Mapped[str | None] = mapped_column(Text)  # сырой HTML — датасет для отладки промптов
    content_hash: Mapped[str] = mapped_column(String(64), index=True)  # ключ дедупликации

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # ещё присутствует на витрине
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    competitor: Mapped["Competitor"] = relationship(back_populates="offers")
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    search_text: Mapped[str | None] = mapped_column(Text)  # нормализованный blob для поиска
    manual_fields: Mapped[str | None] = mapped_column(Text)  # JSON-список залоченных полей