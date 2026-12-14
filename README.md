# Competitor Offers Analyzer

Инструмент конкурентной разведки для офферволов: собирает витрины конкурентов
(Playwright), извлекает структурированные данные офферов локальной LLM
(Ollama + Instructor), хранит в БД и отдаёт через REST API (FastAPI).

## Требования
- Python 3.11+ (проверено на 3.13)
- [Ollama](https://ollama.com) с моделью `llama3.1:8b`

## Быстрый старт
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
ollama pull llama3.1:8b
cp .env.example .env            # Windows: copy .env.example .env

python -m scripts.init_db
python -m scripts.test_db
uvicorn backend.main:app --reload