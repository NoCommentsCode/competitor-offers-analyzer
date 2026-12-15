"""Стартовые экраны. Фиксы: не кликаем карточки (логотипы, офферный текст, длина),
«сильная» CTA («Выбрать сейчас», «Пропустить») кликается прицельно, Escape закрывает случайные попапы."""
import time
from urllib.parse import urlparse

from playwright.async_api import Page

from scraper.card_collector import collect_step
from scraper.popup_handler import close_popup, find_popup

# точное совпадение всего текста кнопки — безопасно, карточки так не называются
ENTRY_STRONG = r"^(выбрать|выбери|смотреть|смотри|пропустить|перейти|начать|показать|открыть|продолжить|ok|ок|окей|okay|дальше|далее|принять|понятно|got it)(\s+(сейчас|все|всё|подарки|офферы|каталог|к\s+подаркам|к\s+офферам))?!?$"
ENTRY_SOFT = r"(выбрать|смотреть|перейти|начать|показать|открыть|пропустить|продолжить|\bok\b|\bок\b|дальше|далее|принять|\bstart\b|\bshow\b|\bview\b|\bcontinue\b|\bskip\b)"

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
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    if (r.bottom < 0 || r.top > innerHeight) continue;
    if (el.closest('nav, footer, [role="dialog"], [aria-modal="true"]')) continue;
    if (el.querySelector('img')) continue;  // карточки с логотипами — не входные кнопки
    const text = (el.innerText || el.value || '').trim().replace(/\\s+/g, ' ');
    if (!text || text.length > 30 || !re.test(text)) continue;
    if (/\\d/.test(text) && /(₽|руб|%|бонус|бесплатно|подписк|карта)/i.test(text)) continue;  // похоже на оффер
    const centerBonus = 1 - Math.min(1, Math.abs(r.left + r.width / 2 - innerWidth / 2) / (innerWidth / 2));
    scored.push({ el, text, score: r.width * r.height * (0.5 + centerBonus) });
  }
  scored.sort((a, b) => b.score - a.score);
  if (!scored.length) return null;
  scored[0].el.click();
  return { text: scored[0].text };
}
"""


async def pass_intro(page: Page, timeout_s: float = 40.0, max_clicks: int = 3) -> dict:
    deadline = time.monotonic() + timeout_s
    clicks: list[str] = []

    # 1) сильная CTA — кликаем прицельно, даже если превью-карточки уже что-то «нашли»
    strong = await page.evaluate(JS_CLICK_ENTRY, ENTRY_STRONG)
    if strong:
        clicks.append(strong["text"])
        await page.wait_for_timeout(2000)
        await page.keyboard.press("Escape")

    # 2) обычный цикл: ждём карточки, при необходимости кликаем мягкую CTA
    while time.monotonic() < deadline:
        if (await collect_step(page))["count"] >= 3:
            return {"intro_clicks": clicks, "passed": True}
        if len(clicks) < max_clicks:
            before = page.url
            clicked = await page.evaluate(JS_CLICK_ENTRY, ENTRY_SOFT)
            if clicked:
                clicks.append(clicked["text"])
                await page.wait_for_timeout(1800)
                await page.keyboard.press("Escape")  # закрыть случайно открытый попап
                if urlparse(page.url).netloc != urlparse(before).netloc:
                    await page.go_back(wait_until="domcontentloaded")
                    await page.wait_for_timeout(1000)
                continue
        await page.wait_for_timeout(800)
    return {"intro_clicks": clicks, "passed": (await collect_step(page))["count"] >= 3}


async def dismiss_intro_overlay(page: Page) -> None:
    """Если поверх листинга висит intro-модалка (колесо/сплэш) — снять её через OK/закрытие."""
    for _ in range(3):
        if await find_popup(page) is None:
            return
        await page.evaluate(JS_CLICK_ENTRY, ENTRY_STRONG)
        await page.wait_for_timeout(1200)
        if await find_popup(page) is None:
            return
        await close_popup(page)