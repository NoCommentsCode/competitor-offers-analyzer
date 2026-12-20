"""
Точка входа FastAPI-приложения.

Собирает приложение: lifespan (инициализация БД при старте), CORS, middleware
запрета кэширования HTML, подключение роутеров и раздача фронтенда как статики.
Статика монтируется последней на "/", чтобы маршруты /api/* и /docs имели
приоритет над SPA-файлами.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.config import settings, BASE_DIR
from backend.database import init_db
from backend.routers import analytics, competitors, offers, scraping


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Контекст жизненного цикла приложения: до yield вызывает init_db().

    Гарантирует, что таблицы существуют к моменту первого запроса — отдельная
    миграция для свежей установки не нужна.
    """
    await init_db()  # создаём таблицы при старте
    yield


"""
Экземпляр приложения с lifespan и метаданными (title, version).
"""
app = FastAPI(
    title="Competitor Offers Analyzer",
    description="Сбор и анализ офферов с витрин конкурентов",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # для разработки; при деплое ограничим
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(competitors.router)
app.include_router(offers.router)
app.include_router(scraping.router)
app.include_router(analytics.router)

app.mount("/", StaticFiles(directory=BASE_DIR / "frontend", html=True), name="frontend")


@app.get("/health", tags=["system"])
async def health():
    """
    Healthcheck для мониторинга/прокси: статус ok и имя используемой LLM-модели.
    """
    return {"status": "ok", "model": settings.ollama_model}


@app.middleware("http")
async def no_cache_html(request, call_next):
    """
    Запрещает кэширование index.html (Cache-Control: no-store).

    Нужно, чтобы браузер всегда получал свежую разметку с актуальными ?v= у
    ассетов; сами js/css версионируются query-параметром.
    """
    resp = await call_next(request)
    if request.url.path in ("/", "/index.html"):
        resp.headers["Cache-Control"] = "no-store"
    return resp