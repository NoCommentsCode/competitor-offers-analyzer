"""Универсальный скролл до конца: stagnation detection + скролл внутреннего контейнера."""
from playwright.async_api import Page

from scraper.card_collector import collect_step

JS_SCROLL_BOTTOM = """
() => {
  const scrollables = [...document.querySelectorAll('*')].filter(e => {
    const s = getComputedStyle(e);
    return /(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 100;
  });
  scrollables.sort((a, b) => b.scrollHeight - a.scrollHeight);
  const inner = scrollables[0];
  if (inner && inner.scrollHeight > document.documentElement.scrollHeight) {
    inner.scrollTop = inner.scrollHeight;
    return 'inner';
  }
  window.scrollTo(0, document.documentElement.scrollHeight);
  return 'window';
}
"""


async def scroll_until_all_loaded(
    page: Page,
    max_iterations: int = 60,      # 300 офферов батчами ~12 = 25 шагов, 60 с запасом
    stagnation_limit: int = 3,
    step_wait_ms: int = 1300,
) -> dict:
    prev, stagnation, steps = 0, 0, 0
    last_group = None
    for _ in range(max_iterations):
        stats = await collect_step(page)  # собираем НА КАЖДОМ шаге (virtual scroll)
        last_group = stats.get("group") or last_group
        if stats["count"] > prev:
            stagnation = 0
        else:
            stagnation += 1
        prev = stats["count"]
        if stagnation >= stagnation_limit:
            break
        await page.evaluate(JS_SCROLL_BOTTOM)
        await page.wait_for_timeout(step_wait_ms)
        await page.mouse.wheel(0, 2500)  # дожать lazy-load
        await page.wait_for_timeout(400)
        steps += 1
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)
    stats = await collect_step(page)
    return {
        "scroll_steps": steps,
        "cards_found": max(prev, stats["count"]),
        "card_group": last_group,
    }