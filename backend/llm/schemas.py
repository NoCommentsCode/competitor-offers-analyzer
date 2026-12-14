"""Pydantic-схемы — контракт для локальной LLM."""
from pydantic import BaseModel, Field


class CompetitorOffer(BaseModel):
    offer_name: str = Field(description="Название оффера. Если не найдено — пустая строка.")
    partner_name: str | None = Field(None, description="Партнёр/рекламодатель. null, если не указан в HTML.")
    description: str | None = Field(None, description="Описание предложения. null, если нет.")
    conditions: str | None = Field(None, description="Условия: мин. сумма, сроки, ограничения. null, если нет.")
    reward_info: str | None = Field(None, description="Вознаграждение дословно: '500 рублей', '3% кэшбэк'.")
    reward_amount: float | None = Field(None, description="Числовая часть вознаграждения, если явно указана.")
    reward_currency: str | None = Field(None, description="Единица: RUB, USD, баллы, %.")
    category: str | None = Field(None, description="Категория оффера, если указана.")
    partner_url: str | None = Field(None, description="Ссылка на партнёра/лендинг, если есть в HTML.")