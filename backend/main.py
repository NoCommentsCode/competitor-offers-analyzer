from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.config import settings, BASE_DIR
from backend.database import init_db
from backend.routers import analytics, competitors, offers, scraping


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()  # создаём таблицы при старте
    yield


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
    return {"status": "ok", "model": settings.ollama_model}


@app.middleware("http")
async def no_cache_html(request, call_next):
    resp = await call_next(request)
    if request.url.path in ("/", "/index.html"):
        resp.headers["Cache-Control"] = "no-store"
    return resp