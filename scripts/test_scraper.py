"""Прогон скрейпера: python -m scripts.test_scraper [url ...] [--headed]
Без аргументов — все три витрины."""
import argparse
import asyncio
import json

from scraper.playwright_scraper import scrape_showcase

DEFAULT_URLS = [
    "https://ris.promo/",
    "https://feed.giftclick.ru/",
    "https://lovipodarki.ru/",
]


async def main(urls: list[str], headless: bool):
    for url in urls:
        print(f"\n=== {url} ===")
        m = await scrape_showcase(url, headless=headless)
        summary = {k: m[k] for k in (
            "cards_found", "scroll_steps", "intro_clicks", "card_group",
            "captcha_detected", "new_tabs", "duration_s", "errors",
        ) if k in m}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        print(f"JSON-ответов API перехвачено: {len(m['network_json'])} → debug_html/{''}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*", default=DEFAULT_URLS)
    ap.add_argument("--headed", action="store_true", help="показывать окно браузера")
    args = ap.parse_args()
    asyncio.run(main(args.urls or DEFAULT_URLS, headless=not args.headed))