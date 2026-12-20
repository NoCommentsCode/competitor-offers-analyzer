"""LLM-судья: семантически сравнивает оффер конкурента с кандидатами нашей витрины."""
import json
from typing import Literal

import instructor
from openai import OpenAI
from pydantic import BaseModel, Field

from backend.config import settings


class MatchVerdict(BaseModel):
    best_index: int | None = Field(None, description="Номер кандидата 1..N, либо null если ни один не подходит")
    verdict: Literal['same_offer', 'same_product_different_terms', 'different'] = Field(
        description="same_offer — тот же продукт того же бренда на сопоставимых условиях; "
                    "same_product_different_terms — тот же продукт бренда, но условия заметно отличаются; "
                    "different — другой продукт или другой бренд")
    confidence: float = Field(0.0, description="Уверенность 0..1")
    reason: str = Field('', description="Короткое объяснение по-русски (до 160 символов)")


SYS = """Ты сравниваешь офферы офферволов. Дан целевой оффер конкурента и пронумерованные кандидаты нашей витрины.
Определи, есть ли среди кандидатов ТОТ ЖЕ оффер.

ЖЁСТКИЕ ПРАВИЛА:
- Разный бренд/партнёр (Литрес vs Яндекс Музыка, Сбер vs Альфа) ⇒ verdict="different", даже если формулировки почти одинаковы.
- Разный продукт одного бренда (Яндекс Плюс vs Яндекс Музыка, дебетовая карта vs кредитная) ⇒ "different".
- Тот же продукт того же бренда, но иные сроки/суммы/условия ⇒ "same_product_different_terms".
- Тот же продукт, тот же бренд, сопоставимая суть выгоды ⇒ "same_offer".
- Игнорируй маркетинговый шум: «в подарок», «бесплатно», «хит», «только сегодня», эмодзи, порядок слов.
- Смотри на партнёра, рекламодателя (ИНН), категорию и суть выгоды, а не на похожесть строк.
- Выбирай ТОЛЬКО из переданных кандидатов. Если подходящего нет — best_index=null и verdict="different".
- Не выдумывай факты, которых нет в данных."""


def _compact(o, idx=None):
    d = {'name': o.offer_name, 'partner': o.partner_name, 'advertiser': o.advertiser_name,
         'inn': o.advertiser_inn, 'category': o.category, 'reward': o.reward_info,
         'desc': (o.description or '')[:220]}
    if idx is not None:
        d = {'n': idx, **d}
    return d


_client = instructor.from_openai(
    OpenAI(base_url=settings.ollama_base_url, api_key=settings.ollama_api_key,
           timeout=120.0, max_retries=0),
    mode=instructor.Mode.JSON_SCHEMA,
)


def judge_match(target, candidates: list) -> MatchVerdict | None:
    if not candidates:
        return None
    payload = {'target': _compact(target),
               'candidates': [_compact(c['offer'], i) for i, c in enumerate(candidates, 1)]}
    try:
        v = _client.chat.completions.create(
            model=settings.ollama_model,
            messages=[{'role': 'system', 'content': SYS},
                      {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}],
            response_model=MatchVerdict,
            temperature=0,
            max_tokens=500,
        )
    except Exception as e:
        print(f'  ⚠️ match LLM: {type(e).__name__}: {e}', flush=True)
        return None
    if v.best_index is not None and not (1 <= v.best_index <= len(candidates)):
        v.best_index = None
        v.verdict = 'different'
    return v