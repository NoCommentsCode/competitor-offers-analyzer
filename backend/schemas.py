"""
Pydantic-схемы REST API (запросы и ответы) — контракт между фронтендом и бэкендом.

Отделены от ORM-моделей: схемы описывают, что наружу отдаём и что принимаем,
ORM — как храним. Read-схемы используют from_attributes=True, чтобы строить
ответ прямо из ORM-объекта.
"""
import json
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class CompetitorCreate(BaseModel):
    """
    Тело запроса на создание конкурента: name, base_url (HttpUrl), is_active, notes.
    """
    name: str = Field(min_length=1, max_length=200)
    base_url: HttpUrl
    is_active: bool = True
    notes: str | None = None


class CompetitorUpdate(BaseModel):
    """
    Частичное обновление конкурента: все поля опциональны.

    Применяется через model_dump(exclude_unset=True), чтобы не затирать
    непереданные поля значениями по умолчанию.
    """
    name: str | None = Field(None, min_length=1, max_length=200)
    base_url: HttpUrl | None = None
    is_active: bool | None = None
    notes: str | None = None


class CompetitorRead(BaseModel):
    """
    Ответ API о конкуренте, включая is_deleted и last_scraped_at.
    """
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    base_url: str
    is_active: bool
    is_deleted: bool
    notes: str | None
    created_at: datetime
    last_scraped_at: datetime | None


class OfferRead(BaseModel):
    """
    Ответ API об оффере: все извлечённые поля + служебные (extraction_source,
    is_deleted, manual_fields, временные метки).

    manual_fields приходит из БД как JSON-строка и нормализуется валидатором
    _parse_locks в список имён залоченных полей.
    """
    model_config = ConfigDict(from_attributes=True)
    id: int
    competitor_id: int
    offer_name: str
    partner_name: str | None
    description: str | None
    conditions: str | None
    reward_info: str | None
    reward_amount: float | None
    reward_currency: str | None
    category: str | None
    partner_url: str | None
    source_url: str | None
    extraction_source: str
    advertiser_name: str | None
    advertiser_inn: str | None
    erid: str | None
    badge: str | None
    promo_code: str | None
    image_url: str | None
    cta_text: str | None
    is_active: bool
    is_deleted: bool
    first_seen_at: datetime
    last_seen_at: datetime
    manual_fields: list[str] = []

    @field_validator("manual_fields", mode="before")
    @classmethod
    def _parse_locks(cls, v):
        """
        Приводит manual_fields к списку строк до валидации.

        Принимает JSON-строку из БД, None или уже готовый список; при битом JSON
        возвращает пустой список (не роняет ответ API).
        """
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return []
        return v or []


class OfferUpdate(BaseModel):
    """
    Частичное ручное редактирование оффера: все 16 полей опциональны.

    Переданные поля применяются и автоматически лочатся (см. offer_service.update_offer).
    Пустая строка трактуется как очистка значения (None).
    """
    offer_name: str | None = None
    partner_name: str | None = None
    description: str | None = None
    conditions: str | None = None
    reward_info: str | None = None
    reward_amount: float | None = None
    reward_currency: str | None = None
    category: str | None = None
    partner_url: str | None = None
    advertiser_name: str | None = None
    advertiser_inn: str | None = None
    erid: str | None = None
    badge: str | None = None
    promo_code: str | None = None
    image_url: str | None = None
    cta_text: str | None = None


class OfferLockUpdate(BaseModel):
    """
    Управление локами полей: fields (список имён) + locked (поставить/снять).
    """
    fields: list[str]
    locked: bool


class ScrapeRunRead(BaseModel):
    """
    Ответ API о запуске сборщика: статус, метрики (карточки, попапы, извлечено,
    новых/обновлено, редиректы), ошибки и error_log.
    """
    model_config = ConfigDict(from_attributes=True)
    id: int
    competitor_id: int
    status: str
    started_at: datetime
    finished_at: datetime | None
    cards_found: int
    popups_opened: int
    tab_redirects: int
    offers_extracted: int
    offers_new: int
    offers_updated: int
    errors_count: int
    error_log: str | None