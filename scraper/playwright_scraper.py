"""API-first сбор витрин + остановка/прогресс. Артефакты: debug_html/<домен>/."""
import asyncio
import json
import re
import time
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from backend.config import BASE_DIR
from scraper import control
from scraper.api_collector import SKIP_HOSTS, pick_best, try_api_mode
from scraper.card_collector import dump_cards
from scraper.intro_handler import dismiss_intro_overlay, pass_intro
from scraper.popup_handler import crawl_popups
from scraper.scroll_handler import scroll_until_all_loaded

DEBUG_DIR = BASE_DIR / "debug_html"
VIEWPORT = {"width": 1366, "height": 900}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def _slug(url: str) -> str:
    return re.sub(r"[^a-z0-9.-]", "_", (urlparse(url).netloc or url).lower())


async def scrape_showcase(url: str, *, headless: bool = True, save_artifacts: bool = True,
                          force_dom: bool = False, collect_popups: bool = False,
                          popup_limit: int = 0, remap: bool = False, run_key=None) -> dict:
    started = time.monotonic()
    out_dir = DEBUG_DIR / _slug(url)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = {
        "url": url, "mode": "pending", "cards_found": 0, "api_offers_found": 0,
        "scroll_steps": 0, "intro_clicks": [], "network_json": [], "new_tabs": [],
        "captcha_detected": False, "errors": [], "stopped": False,
    }
    captured: list[dict] = []
    cards: list[dict] = []
    popups: list[dict] = []
    api = None

    def _save_json(name, data):
        (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless,
                                          args=["--disable-blink-features=AutomationControlled"])
        context = await browser.new_context(viewport=VIEWPORT, user_agent=UA, locale="ru-RU")
        await context.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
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
                    metrics["captcha_detected"] = True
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
            control.report(run_key, stage="load", detail="открываю витрину")
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)

            if not force_dom:
                for _ in range(20):
                    if control.is_stopped(run_key) or pick_best(captured):
                        break
                    await page.wait_for_timeout(1000)
                if pick_best(captured) and not control.is_stopped(run_key):
                    control.report(run_key, stage="api", detail="читаю API")
                    metrics.update(await scroll_until_all_loaded(page, run_key=run_key))
                    candidate = await try_api_mode(context, page, captured, remap=remap)
                    if candidate and len(candidate["mapped"]) >= 3:
                        api = candidate
                        metrics["mode"] = "api"

            if api is None and not control.is_stopped(run_key):
                metrics["mode"] = "dom"
                control.report(run_key, stage="intro", detail="прохожу стартовый экран")
                intro = await pass_intro(page)
                metrics["intro_clicks"] = intro["intro_clicks"]
                await dismiss_intro_overlay(page)
                metrics.update(await scroll_until_all_loaded(page, run_key=run_key))
                cards = await dump_cards(page)
                metrics["cards_found"] = len(cards)
                if collect_popups and not control.is_stopped(run_key):
                    popups = await crawl_popups(page, context, cards, limit=popup_limit, run_key=run_key)
                    metrics["popups_opened"] = sum(1 for r in popups if r["popup_html"])
                    metrics["popup_expand_steps"] = sum(r["expand_steps"] for r in popups)
                    metrics["tab_redirects"] = sum(1 for r in popups if r["tab_url"])
                if not force_dom:
                    candidate = await try_api_mode(context, page, captured, remap=remap)
                    if candidate and len(candidate["mapped"]) >= 3:
                        api = candidate
                        metrics["mode"] = "dom+api"

            metrics["stopped"] = control.is_stopped(run_key)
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
                    cdir = out_dir / "cards"; cdir.mkdir(exist_ok=True)
                    for i, c in enumerate(cards, 1):
                        (cdir / f"card_{i:03d}.html").write_text(c["html"], encoding="utf-8")
                if popups:
                    pdir = out_dir / "popups"; pdir.mkdir(exist_ok=True)
                    for r in popups:
                        if r["popup_html"]:
                            (pdir / f"popup_{r['index']:03d}.html").write_text(r["popup_html"], encoding="utf-8")
                    _save_json("popups.json", [
                        {k: v for k, v in r.items() if k != "popup_html"} | {"html_len": len(r["popup_html"] or "")}
                        for r in popups])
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