"""
Pydantic-контракт для LLM-извлечения: какие поля и с каким смыслом модель
обязана вернуть из HTML карточки или попапа.

Описания полей (Field.description) попадают в JSON-схему и служат модели
инструкцией — это основной рычаг качества извлечения.
"""

from pydantic import BaseModel, Field


class CompetitorOffer(BaseModel):
    """
    Целевая структура оффера (16 полей).

    Обязательное только offer_name; остальные Optional — модель должна возвращать
    null, а не выдумывать значение. Отдельно разделены бренд (partner_name) и
    юрлицо-рекламодатель (advertiser_name/inn), цена не считается вознаграждением.
    """
    offer_name: str = Field(description="Название оффера (главный заголовок). Если не найдено — пустая строка.")
    partner_name: str | None = Field(None, description="Бренд/партнёр (часто alt логотипа). null, если нет.")
    description: str | None = Field(None, description="Суть предложения: что получает пользователь.")
    conditions: str | None = Field(None, description="Условия/ограничения/шаги получения. null, если нет.")
    reward_info: str | None = Field(None, description="Вознаграждение дословно: '500 рублей', 'кешбэк до 20%'.")
    reward_amount: float | None = Field(None, description="Числовая часть вознаграждения, только если явно указана.")
    reward_currency: str | None = Field(None, description="Единица: RUB, баллы, %.")
    category: str | None = Field(None, description="Категория, если указана.")
    partner_url: str | None = Field(None, description="ТОЛЬКО внешняя ссылка на сайт партнёра, не внутренние ссылки витрины.")
    advertiser_name: str | None = Field(None, description="Юрлицо-рекламодатель из строки 'Реклама. Рекламодатель АО «...»'. Не бренд.")
    advertiser_inn: str | None = Field(None, description="ИНН рекламодателя (10-12 цифр).")
    erid: str | None = Field(None, description="Токен Erid/erid из юридической строки.")
    badge: str | None = Field(None, description="Метка ХИТ/НОВИНКА/TOP, если есть.")
    promo_code: str | None = Field(None, description="Промокод, если явно указан.")
    image_url: str | None = Field(None, description="URL основной картинки/логотипа оффера.")
    cta_text: str | None = Field(None, description="Текст главной кнопки действия.")