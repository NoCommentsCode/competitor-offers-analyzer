"""Pydantic-схемы для REST API (запросы/ответы)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class CompetitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    base_url: HttpUrl
    is_active: bool = True
    notes: str | None = None


class CompetitorUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    base_url: HttpUrl | None = None
    is_active: bool | None = None
    notes: str | None = None


class CompetitorRead(BaseModel):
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
    advertiser_name: str | None
    advertiser_inn: str | None
    erid: str | None
    badge: str | None
    promo_code: str | None
    image_url: str | None
    cta_text: str | None
    source_url: str | None
    extraction_source: str
    is_active: bool
    first_seen_at: datetime
    last_seen_at: datetime


class ScrapeRunRead(BaseModel):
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