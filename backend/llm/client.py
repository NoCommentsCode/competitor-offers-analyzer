"""Клиент локальной LLM: Ollama + Instructor + детерминированный grounding."""
import time

import instructor
from openai import OpenAI

from backend.config import settings
from backend.llm.grounding import ground_offer
from backend.llm.html_cleaner import clean_html
from backend.llm.prompts import EXTRACT_SYSTEM, build_extract_prompt
from backend.llm.schemas import CompetitorOffer

_client = instructor.from_openai(
    OpenAI(
        base_url=settings.ollama_base_url,
        api_key=settings.ollama_api_key,
        timeout=120.0,
        max_retries=0,
    ),
    mode=instructor.Mode.JSON_SCHEMA,
)


def extract_offer(html: str, *, source: str = "popup", max_retries: int = 1) -> CompetitorOffer | None:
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
            max_tokens=1024,
        )
    except Exception as e:
        print(f"  ⚠️ ошибка за {time.monotonic() - t:.1f} с: {type(e).__name__}: {e}", flush=True)
        return None
    offer, dropped = ground_offer(offer, cleaned)
    if dropped:
        print(f"  🛡️ отброшены неподтверждённые поля: {', '.join(dropped)}", flush=True)
    print(f"  ✅ ответ за {time.monotonic() - t:.1f} с", flush=True)
    return offer