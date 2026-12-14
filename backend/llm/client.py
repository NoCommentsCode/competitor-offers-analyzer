"""Клиент локальной LLM: Ollama (OpenAI-совместимый API) + Instructor (валидация Pydantic + retry)."""
import instructor
from openai import OpenAI

from backend.config import settings
from backend.llm.html_cleaner import clean_html
from backend.llm.prompts import EXTRACT_SYSTEM, build_extract_prompt
from backend.llm.schemas import CompetitorOffer

_client = instructor.from_openai(
    OpenAI(base_url=settings.ollama_base_url, api_key=settings.ollama_api_key),
    mode=instructor.Mode.JSON,
)


def extract_offer(html: str, *, source: str = "popup", max_retries: int = 2) -> CompetitorOffer | None:
    """Извлекает оффер из HTML. None при ошибке (батч не должен падать из-за одного оффера)."""
    cleaned = clean_html(html)
    try:
        return _client.chat.completions.create(
            model=settings.ollama_model,
            messages=[
                {"role": "system", "content": EXTRACT_SYSTEM},
                {"role": "user", "content": build_extract_prompt(cleaned, source)},
            ],
            response_model=CompetitorOffer,
            max_retries=max_retries,
            temperature=0,
        )
    except Exception as e:
        print(f"  ⚠️ LLM ошибка: {type(e).__name__}: {e}")
        return None