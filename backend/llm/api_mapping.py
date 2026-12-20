"""
LLM-«компилятор» маппинга API конкурента на нашу схему.

Вместо хардкода путей под каждый сайт модель один раз смотрит на 2–3 сырых
объекта оффера и возвращает JSON-пути для каждого целевого поля. Значения она
не генерирует — только пути, поэтому галлюцинации в данных невозможны.
Результат валидируется и кэшируется на домен.
"""

import json

import instructor
from openai import OpenAI
from pydantic import BaseModel, Field

from backend.config import settings


class ApiMapping(BaseModel):
    """
    Схема маппинга: для каждого целевого поля — список JSON-путей в порядке
    приоритета (пустой список означает «источника нет»).
    """
    offer_name: list[str] = Field(default_factory=list)
    partner_name: list[str] = Field(default_factory=list)
    description: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    reward_info: list[str] = Field(default_factory=list)
    category: list[str] = Field(default_factory=list)
    partner_url: list[str] = Field(default_factory=list)
    advertiser_name: list[str] = Field(default_factory=list)
    advertiser_inn: list[str] = Field(default_factory=list)
    erid: list[str] = Field(default_factory=list)
    badge: list[str] = Field(default_factory=list)
    promo_code: list[str] = Field(default_factory=list)
    image_url: list[str] = Field(default_factory=list)
    cta_text: list[str] = Field(default_factory=list)


"""
Инструкция построения маппинга: пути должны существовать в примерах,
заголовок нельзя подставлять в promo_code/cta_text/reward_info, при отсутствии
источника — пустой список; подсказка про CTA внутри JSON-строки exchangeCjm.
"""
SYS = """Ты строишь маппинг полей API оффервол-конкурента на целевую схему.
Тебе дают 2-3 сырых JSON-объекта оффера. Для каждого целевого поля верни СПИСОК JSON-путей
(через точку, массивы как [0]) в порядке приоритета. Пути ДОЛЖНЫ существовать в примерах.
Если подходящего источника НЕТ — пустой список. НЕ подставляй заголовок оффера в другие поля.
Целевые поля:
offer_name=заголовок; partner_name=бренд/партнёр; description=краткое описание;
conditions=условия/как получить/юр.ограничения; reward_info=выгода пользователя (не заголовок);
category=категория; partner_url=ссылка на партнёра; advertiser_name=юрлицо-рекламодатель;
advertiser_inn=ИНН; erid=токен erid; badge=метка ХИТ/НОВИНКА;
promo_code=РЕАЛЬНЫЙ короткий код/токен (не название и не предложение о сроке);
image_url=URL картинки; cta_text=текст кнопки (может лежать в JSON-строке exchangeCjm, controls[].value — укажи путь exchangeCjm).
Не выдумывай пути и не добавляй поля вне схемы."""


def infer_api_mapping(samples: list[dict]) -> dict:
    """
    Вызывает LLM и возвращает маппинг полей по примерам сырых офферов.

    Примеры обрезаются до 2500 символов каждый, чтобы уложиться в контекст.
    Результат — model_dump() схемы ApiMapping (dict поле → список путей).
    """
    client = instructor.from_openai(
        OpenAI(base_url=settings.ollama_base_url, api_key=settings.ollama_api_key,
               timeout=120.0, max_retries=0),
        mode=instructor.Mode.JSON_SCHEMA,
    )
    sample_txt = "\n\n".join(json.dumps(s, ensure_ascii=False)[:2500] for s in samples[:3])
    m = client.chat.completions.create(
        model=settings.ollama_model,
        messages=[{"role": "system", "content": SYS},
                  {"role": "user", "content": "Примеры офферов:\n" + sample_txt}],
        response_model=ApiMapping,
        temperature=0,
        max_tokens=1500,
    )
    return m.model_dump()