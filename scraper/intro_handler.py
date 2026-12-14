"""Стартовые экраны: сплэш-логотипы, анимации счётчиков, кнопки «Выбрать сейчас» / «Пропустить».
Эвристика: крупная видимая CTA по тексту. LLM-fallback подключим на этапе 4, если эвристика не справится."""
import time
from urllib.parse import urlparse

from playwright.async_api import Page

from scraper.card_collector import collect_step

ENTRY_PATTERN = r"(выбрать|выбери|смотреть|смотри|перейти|начать|старт|получить|показать|открыть|пропустить|подарк|оффер|start|show|view|continue|skip)"

JS_CLICK_ENTRY = """
(pattern) => {
  const re = new RegExp(pattern, 'i');
  const nodes = [...document.querySelectorAll('button, a, [role="button"], input[type="submit"], input[type="button"]')];
  const scored = [];
  for (const el of nodes) {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    if (r.width < 60 || r.height < 25) continue;
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.5) continue;
    if (r.bottom < 0 || r.top > innerHeight) continue;
    if (el.closest('nav, footer')) continue;
    const text = (el.innerText || el.value || '').trim().replace(/\\s+/g, ' ');
    if (!text || text.length > 60 || !re.test(text)) continue;
    const centerBonus = 1 - Math.min(1, Math.abs(r.left + r.width / 2 - innerWidth / 2) / (innerWidth / 2));
    scored.push({ el, text, score: r.width * r.height * (0.5 + centerBonus) });
  }
  scored.sort((a, b) => b.score - a.score);
  if (!scored.length) return null;
  scored[0].el.click();
  return { text: scored[0].text };
}
"""


async def pass_intro(page: Page, timeout_s: float = 30.0, max_clicks: int = 3) -> dict:
    """Ждём появления карточек; если стартовый экран — кликаем самую крупную CTA."""
    deadline = time.monotonic() + timeout_s
    clicks: list[str] = []
    while time.monotonic() < deadline:
        if (await collect_step(page))["count"] >= 3:
            return {"intro_clicks": clicks, "passed": True}
        if len(clicks) < max_clicks:
            before = page.url
            clicked = await page.evaluate(JS_CLICK_ENTRY, ENTRY_PATTERN)
            if clicked:
                clicks.append(clicked["text"])
                await page.wait_for_timeout(1800)
                # если клик увели на другой домен — возвращаемся на витрину
                if urlparse(page.url).netloc != urlparse(before).netloc:
                    await page.go_back(wait_until="domcontentloaded")
                    await page.wait_for_timeout(1000)
                continue
        await page.wait_for_timeout(800)
    return {"intro_clicks": clicks, "passed": (await collect_step(page))["count"] >= 3}