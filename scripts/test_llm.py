"""
Минимальная проверка связки Ollama + Instructor на синтетическом HTML.

Полезен при первичной настройке окружения: подтверждает, что модель отвечает
и структурированный вывод валидируется.
"""

import instructor
from openai import OpenAI
from pydantic import BaseModel, Field
from typing import Optional

# Pydantic схема для оффера
class CompetitorOffer(BaseModel):
    offer_name: str = Field(description="Название предложения/оффера")
    partner_name: str = Field(description="Название компании-партнера")
    description: Optional[str] = Field(None, description="Описание предложения")
    reward_info: Optional[str] = Field(None, description="Информация о вознаграждении")

# Настройка клиента для Ollama (OpenAI-совместимый API)
client = instructor.from_openai(
    OpenAI(
        base_url="http://localhost:11434/v1",
        api_key="ollama",  # не требуется, но нужен для клиента
    ),
    mode=instructor.Mode.JSON,
)

# Тестовый HTML попапа
test_html = """
<div class="popup">
    <h2>Кэшбэк 500 рублей за первую покупку</h2>
    <p>Партнер: Яндекс.Маркет</p>
    <p>Получите 500 рублей на счет после первой покупки от 1000 рублей</p>
    <button>Получить</button>
</div>
"""

# Промпт для LLM
prompt = f"""
Извлеки из HTML-кода попапа информацию об оффере:
- Название оффера
- Название партнера
- Описание
- Информацию о вознаграждении

HTML:
{test_html}
"""

# Вызов LLM с валидацией Pydantic
try:
    offer = client.chat.completions.create(
        model="llama3.1:8b",  # или "phi3:mini", "mistral:7b"
        messages=[{"role": "user", "content": prompt}],
        response_model=CompetitorOffer,
    )
    
    print("✅ LLM успешно извлекла данные:")
    print(f"Название: {offer.offer_name}")
    print(f"Партнер: {offer.partner_name}")
    print(f"Описание: {offer.description}")
    print(f"Вознаграждение: {offer.reward_info}")
    
except Exception as e:
    print(f"❌ Ошибка: {e}")
    print("Убедитесь, что Ollama запущена и модель загружена")