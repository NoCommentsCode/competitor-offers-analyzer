"""Этап 2.5: API-first сбор витрин.
1) Ждём JSON с офферами → дожимаем скроллом scroll-пагинацию → забираем API (с replay пагинации).
2) Fallback: стартовый экран → скролл → DOM-карточки.
Артефакты: debug_html/<домен>/."""
import asyncio
import json
import re
import time
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from backend.config import BASE_DIR
from scraper.api_collector import SKIP_HOSTS, pick_best, try_api_mode
from scraper.card_collector import dump_cards
from scraper.intro_handler import dismiss_intro_overlay, pass_intro
from scraper.scroll_handler import scroll_until_all_loaded
from scraper.popup_handler import crawl_popups

DEBUG_DIR = BASE_DIR / "debug_html"
VIEWPORT = {"width": 1366, "height": 900}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def _slug(url: str) -> str:
    return re.sub(r"[^a-z0-9.-]", "_", (urlparse(url).netloc or url).lower())


async def scrape_showcase(url: str, *, headless=True, save_artifacts=True, force_dom=False,
                          collect_popups=False, popup_limit=0, remap=False) -> dict:
    started = time.monotonic()
    out_dir = DEBUG_DIR / _slug(url)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = {
        "url": url, "mode": "pending", "cards_found": 0, "api_offers_found": 0,
        "scroll_steps": 0, "intro_clicks": [], "network_json": [], "new_tabs": [],
        "captcha_detected": False, "errors": [],
    }
    captured: list[dict] = []
    cards: list[dict] = []
    popups = []
    api = None

    def _save_json(name, data):
        (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless,
                                          args=["--disable-blink-features=AutomationControlled"])
        context = await browser.new_context(viewport=VIEWPORT, user_agent=UA, locale="ru-RU")
        await context.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        page = await context.new_page()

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

        async def _on_response(resp):
            try:
                if "smartcaptcha" in resp.url:
                    metrics["captcha_detected"] = True  # капча была (не обязательно блокировала)
                if "json" not in resp.headers.get("content-type", ""):
                    return
                if any(h in resp.url for h in SKIP_HOSTS) or len(captured) >= 60:
                    return
                body = await resp.body()
                if len(body) < 500:
                    return
                captured.append({"url": resp.url, "json": json.loads(body)})
                metrics["network_json"].append({"url": resp.url, "size": len(body)})
                if save_artifacts:
                    name = re.sub(r"[^a-z0-9]+", "_", resp.url.lower())[-80:]
                    (out_dir / f"net_{len(captured):03d}_{name}.json").write_bytes(body)
            except Exception:
                pass
        page.on("response", lambda r: asyncio.create_task(_on_response(r)))

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)

            # 1) ждём появления JSON с офферами (сплэш, невидимая капча, первая загрузка)
            if not force_dom:
                for _ in range(20):
                    if pick_best(captured):
                        break
                    await page.wait_for_timeout(1000)
                if pick_best(captured):
                    # дожимаем скроллом API, которые пагинируются при скролле (например, ris /rpc)
                    metrics.update(await scroll_until_all_loaded(page))
                    candidate = await try_api_mode(context, page, captured, remap=remap)
                    if candidate and len(candidate["mapped"]) >= 3:
                        api = candidate
                        metrics["mode"] = "api"

            # 2) DOM-fallback
            if api is None:
                metrics["mode"] = "dom"
                intro = await pass_intro(page)
                metrics["intro_clicks"] = intro["intro_clicks"]
                await dismiss_intro_overlay(page)   # снять колесо/сплэш поверх листинга
                metrics.update(await scroll_until_all_loaded(page))
                cards = await dump_cards(page)
                metrics["cards_found"] = len(cards)
                popups = []
                if collect_popups:
                    popups = await crawl_popups(page, context, cards, limit=popup_limit)
                    metrics["popups_opened"] = sum(1 for r in popups if r["popup_html"])
                    metrics["popup_expand_steps"] = sum(r["expand_steps"] for r in popups)
                    metrics["tab_redirects"] = sum(1 for r in popups if r["tab_url"])
                    if save_artifacts:
                        pdir = out_dir / "popups"
                        pdir.mkdir(exist_ok=True)
                        for r in popups:
                            if r["popup_html"]:
                                (pdir / f"popup_{r['index']:03d}.html").write_text(r["popup_html"], encoding="utf-8")
                        _save_json("popups.json", [
                            {k: v for k, v in r.items() if k != "popup_html"} | {"html_len": len(r["popup_html"] or "")}
                            for r in popups
                        ])
                if not force_dom:
                    candidate = await try_api_mode(context, page, captured, remap=remap)
                    if candidate and len(candidate["mapped"]) >= 3:
                        api = candidate
                        metrics["mode"] = "dom+api"

            if api:
                metrics["api_source_url"] = api["source_url"]
                metrics["api_offers_found"] = len(api["mapped"])
                metrics["api_pages_fetched"] = api["pages_fetched"]
                if save_artifacts:
                    _save_json("offers_api.json", api["raw"])
                    _save_json("offers_mapped.json", api["mapped"])

            if save_artifacts:
                (out_dir / "page.html").write_text(await page.content(), encoding="utf-8")
                await page.screenshot(path=str(out_dir / "page.png"), full_page=True)
                if cards:
                    _save_json("cards.json", cards)
                    cards_dir = out_dir / "cards"
                    cards_dir.mkdir(exist_ok=True)
                    for i, c in enumerate(cards, 1):
                        (cards_dir / f"card_{i:03d}.html").write_text(c["html"], encoding="utf-8")
        except Exception as e:
            metrics["errors"].append(f"{type(e).__name__}: {e}")
            if save_artifacts:
                try:
                    await page.screenshot(path=str(out_dir / "error.png"))
                except Exception:
                    pass
        finally:
            metrics["duration_s"] = round(time.monotonic() - started, 1)
            if save_artifacts:
                _save_json("metrics.json", metrics)
            await browser.close()

    return {"metrics": metrics, "cards": cards, "popups": popups,
            "api_raw": api["raw"] if api else [], "api_mapped": api["mapped"] if api else []}