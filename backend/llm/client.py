"""Клиент локальной LLM: Ollama + Instructor.
Фиксы: timeout (иначе OpenAI-клиент молча ждёт 600 с × ретраи), лимит генерации,
JSON_SCHEMA — structured outputs Ollama, JSON гарантируется грамматикой."""
import time

import instructor
from openai import OpenAI

from backend.config import settings
from backend.llm.html_cleaner import clean_html
from backend.llm.prompts import EXTRACT_SYSTEM, build_extract_prompt
from backend.llm.schemas import CompetitorOffer

_client = instructor.from_openai(
    OpenAI(
        base_url=settings.ollama_base_url,
        api_key=settings.ollama_api_key,
        timeout=120.0,   # через 2 минуты — видимая ошибка, а не «зависание»
        max_retries=0,   # ретраями управляет instructor, а не openai-библиотека
    ),
    mode=instructor.Mode.JSON_SCHEMA,  # если Ollama старой версии ругнётся — верни Mode.JSON
)


def extract_offer(html: str, *, source: str = "popup", max_retries: int = 1) -> CompetitorOffer | None:
    """Извлекает оффер из HTML. None при ошибке (батч не должен падать из-за одного оффера)."""
    cleaned = clean_html(html)
    print(f"  ⏳ LLM: {len(cleaned)} симв. HTML, модель {settings.ollama_model}...", flush=True)
    t = time.monotonic()
    try:
        offer = _client.chat.completions.create(
            model=settings.ollama_model,
            messages=[
                {"role": "system", "content": EXTRACT_SYSTEM},
                {"role": "user", "content": build_extract_prompt(cleaned, source)},
            ],
            response_model=CompetitorOffer,
            max_retries=max_retries,
            temperature=0,
            max_tokens=1024,  # потолок генерации, чтобы модель не «уходила в размышления»
        )
        print(f"  ✅ ответ за {time.monotonic() - t:.1f} с", flush=True)
        return offer
    except Exception as e:
        print(f"  ⚠️ ошибка за {time.monotonic() - t:.1f} с: {type(e).__name__}: {e}", flush=True)
        return None