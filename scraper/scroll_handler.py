"""
Универсальный скролл до конца листинга с защитой от зацикливания.

Работает и для бесконечного скролла, и для ленивой подгрузки: крутится, пока
прирастают карточки, с stagnation detection. Скроллит как window, так и самый
большой внутренний scrollable-контейнер (частый случай у SPA-витрин).
"""

from playwright.async_api import Page

from scraper import control
from scraper.card_collector import collect_step

"""
JS: находит крупнейший прокручиваемый контейнер и скроллит его, либо window,
если внутреннего контейнера нет. Возвращает 'inner' или 'window'.
"""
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


async def scroll_until_all_loaded(page: Page, max_iterations: int = 60, stagnation_limit: int = 3,
                                  step_wait_ms: int = 1300, run_key=None) -> dict:
    """
    Скроллит до исчерпания подгрузки, собирая карточки на каждом шаге.

    Останавливается при отсутствии прироста N итераций подряд, по лимиту итераций
    или по флагу остановки. Репортит прогресс. В конце возвращается наверх и
    делает финальный сбор (для virtual scroll). Возвращает scroll_steps,
    cards_found, card_group.
    """
    prev, stagnation, steps = 0, 0, 0
    last_group = None
    for _ in range(max_iterations):
        if control.is_stopped(run_key):
            break
        stats = await collect_step(page)
        last_group = stats.get("group") or last_group
        if stats["count"] > prev:
            stagnation = 0
        else:
            stagnation += 1
        prev = stats["count"]
        control.report(run_key, stage="scroll", done=prev, detail=f"карточек: {prev}")
        if stagnation >= stagnation_limit:
            break
        await page.evaluate(JS_SCROLL_BOTTOM)
        await page.wait_for_timeout(step_wait_ms)
        await page.mouse.wheel(0, 2500)
        await page.wait_for_timeout(400)
        steps += 1
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)
    stats = await collect_step(page)
    return {"scroll_steps": steps, "cards_found": max(prev, stats["count"]), "card_group": last_group}