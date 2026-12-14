"""Создание таблиц БД. Запуск из корня проекта: python -m scripts.init_db"""
import asyncio

from backend.database import init_db

if __name__ == "__main__":
    asyncio.run(init_db())
    print("✅ Таблицы созданы (или уже существовали)")