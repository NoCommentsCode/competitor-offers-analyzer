"""
Проверка качества LLM-извлечения на реальных сэмплах из samples/.

Прогоняет карточку и попап, печатает извлечённые поля, отброшенные grounding'ом
значения и тайминг — быстрый способ оценить промпт и модель до батча.

python -m scripts.test_llm_extract
"""

import json
import time
from pathlib import Path

from backend.config import BASE_DIR
from backend.llm.client import extract_offer

SAMPLES = [
    ("samples/ris_card.txt", "card"),
    ("samples/ris_popup.txt", "popup"),
]


def main():
    """
    Читает сэмплы (ris_card.txt / ris_popup.txt), вызывает extract_offer и печатает
    результат в JSON с временем выполнения; отсутствующие файлы пропускает.
    """
    for rel, source in SAMPLES:
        path = BASE_DIR / rel
        if not path.exists():
            print(f"⏭️  {rel} не найден, пропускаю")
            continue
        html = path.read_text(encoding="utf-8")
        print(f"\n=== {rel} ({source}, {len(html)} симв.) ===")
        t = time.monotonic()
        offer = extract_offer(html, source=source)
        dt = time.monotonic() - t
        if offer is None:
            print("❌ извлечение не удалось")
            continue
        print(json.dumps(offer.model_dump(), ensure_ascii=False, indent=2))
        print(f"⏱️ {dt:.1f} с")


if __name__ == "__main__":
    main()