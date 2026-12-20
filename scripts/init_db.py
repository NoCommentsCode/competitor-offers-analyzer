"""
Явная инициализация БД: создаёт каталог данных и все таблицы.

Запуск из корня проекта: python -m scripts.init_db. При обычном старте сервера
то же самое делает lifespan, поэтому скрипт нужен в основном для подготовки
окружения и CI.
"""

import asyncio

from backend.database import init_db

if __name__ == "__main__":
    asyncio.run(init_db())
    print("✅ Таблицы созданы (или уже существовали)")