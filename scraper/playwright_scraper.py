"""Этап 2: открыть витрину → пройти стартовый экран → доскроллить → собрать карточки.
Артефакты в debug_html/<домен>/. Попапы и LLM — этапы 3–4."""
import asyncio
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from backend.config import BASE_DIR
from scraper.card_collector import collect_step, dump_cards
from scraper.intro_handler import pass_intro
from scraper.scroll_handler import scroll_until_all_loaded

DEBUG_DIR = BASE_DIR / "debug_html"
VIEWPORT = {"width": 1366, "height": 900}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def _slug(url: str) -> str:
    host = urlparse(url).netloc or url
    return re.sub(r"[^a-z0-9.-]", "_", host.lower())


async def scrape_showcase(url: str, *, headless: bool = True, save_artifacts: bool = True) -> dict:
    started = time.monotonic()
    out_dir = DEBUG_DIR / _slug(url)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = {
        "url": url, "cards_found": 0, "scroll_steps": 0, "intro_clicks": [],
        "network_json": [], "new_tabs": [], "captcha_detected": False, "errors": [],
    }

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(viewport=VIEWPORT, user_agent=UA, locale="ru-RU")
        page = await context.new_page()

        # страховка: новые вкладки (партнёрские сайты) запоминаем и сразу закрываем
        def _on_new_page(new_page):
            async def _handle():
                try:
                    await new_page.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception:
                    pass
                metrics["new_tabs"].append(new_page.url)
                try:
                    await new_page.close()
                except Exception:
                    pass
            asyncio.create_task(_handle())
        context.on("page", _on_new_page)

        # сниффер JSON-ответов: у giftclick офферы приходят из API — поймаем payload
        async def _on_response(resp):
            try:
                if "json" not in resp.headers.get("content-type", ""):
                    return
                if len(metrics["network_json"]) >= 40:
                    return
                body = await resp.body()
                if len(body) < 500:
                    return
                metrics["network_json"].append({"url": resp.url, "size": len(body)})
                if save_artifacts:
                    name = re.sub(r"[^a-z0-9]+", "_", resp.url.lower())[-80:]
                    (out_dir / f"net_{len(metrics['network_json']):03d}_{name}.json").write_bytes(body)
            except Exception:
                pass
        page.on("response", lambda r: asyncio.create_task(_on_response(r)))

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(2500)  # сплэш/анимации

            intro = await pass_intro(page)
            metrics["intro_clicks"] = intro["intro_clicks"]

            body_text = await page.evaluate("document.body.innerText")
            metrics["captcha_detected"] = bool(
                re.search(r"smart\s*captcha|капча|я не робот|captcha", body_text, re.IGNORECASE)
            )

            metrics.update(await scroll_until_all_loaded(page))
            cards = await dump_cards(page)
            metrics["cards_found"] = len(cards)

            if save_artifacts:
                (out_dir / "page.html").write_text(await page.content(), encoding="utf-8")
                await page.screenshot(path=str(out_dir / "page.png"), full_page=True)
                (out_dir / "cards.json").write_text(
                    json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
                cards_dir = out_dir / "cards"
                cards_dir.mkdir(exist_ok=True)
                for i, c in enumerate(cards, 1):
                    (cards_dir / f"card_{i:03d}.html").write_text(c["html"], encoding="utf-8")
        except Exception as e:
            metrics["errors"].append(f"{type(e).__name__}: {e}")
            if save_artifacts:
                try:
                    await page.screenshot(path=str(out_dir / "error.png"))
                    (out_dir / "error_page.html").write_text(await page.content(), encoding="utf-8")
                except Exception:
                    pass
        finally:
            if save_artifacts:
                (out_dir / "metrics.json").write_text(
                    json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
            await browser.close()

    metrics["duration_s"] = round(time.monotonic() - started, 1)
    return metrics