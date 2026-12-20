"""
Кэш вердиктов LLM-судьи о похожести офферов.

Поиск «≈ наш» стоит один LLM-вызов; результат кэшируется по offer_id вместе с
сигнатурой входных данных. Повторные клики мгновенны; при изменении оффера или
каталога своей витрины сигнатура меняется и вердикт пересчитывается.
"""

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class MatchCache(Base):
    """
    Таблица match_cache: одна строка на оффер конкурента.

    own_offer_id: найденный наш оффер (None, если похожего нет).
    verdict: same_offer | same_product_different_terms | different | unverified.
    score / confidence: детерминированная близость и уверенность LLM.
    reason: короткое объяснение вердикта.
    signature: хэш ключевых полей цели + состояния нашего каталога (инвалидация).
    """
    __tablename__ = 'match_cache'

    id: Mapped[int] = mapped_column(primary_key=True)
    offer_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    own_offer_id: Mapped[int | None] = mapped_column(Integer)
    verdict: Mapped[str] = mapped_column(String(40), default='different')
    score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str | None] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(String(64), index=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())