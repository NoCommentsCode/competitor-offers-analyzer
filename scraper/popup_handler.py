"""Универсальная работа с попапами без CSS-конфигов."""
import re

from playwright.async_api import Page

from scraper.tab_handler import click_with_tab_guard

EXPAND_STRONG = re.compile(r"(подробн|развернуть|читать далее|показать всё|показать все|ещё|еще|^да$|show all|expand|details)", re.I)
EXPAND_RE = re.compile(r"(подробн|показать|услови|ещё|еще|развернуть|читать далее|больше|more|details|show|expand|^да$)", re.I)
COLLAPSE_RE = re.compile(r"(скрыть|свернуть|collapse|hide|less)", re.I)
CTA_RE = re.compile(r"(получить|перейти|оформить|купить|отправить|подписаться|забрать|активировать|email|почт|войти|регистрац)", re.I)
CLOSE_RE = re.compile(r"(закры|close|×|✕|✖)", re.I)

JS_FIND_POPUP = """
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 200 && r.height > 100 && s.display !== 'none' && s.visibility !== 'hidden'; };
  const dialogs = [...document.querySelectorAll('[role="dialog"], [aria-modal="true"]')].filter(vis);
  if (dialogs.length) return dialogs[dialogs.length - 1];
  const overlays = [...document.querySelectorAll('body *')].filter(el => {
    const s = getComputedStyle(el); const z = parseInt(s.zIndex) || 0;
    return (s.position === 'fixed' || s.position === 'absolute' || z > 100) && z > 10 && vis(el);
  }).sort((a, b) => (parseInt(getComputedStyle(b).zIndex) || 0) - (parseInt(getComputedStyle(a).zIndex) || 0));
  return overlays[0] || null;
}
"""

JS_HAS_DIALOG = """
() => [...document.querySelectorAll('[role="dialog"], [aria-modal="true"]')].some(el => {
  const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
  return r.width > 200 && r.height > 100 && s.display !== 'none' && s.visibility !== 'hidden';
})
"""

JS_FINGERPRINT = """
(el) => {
  const text = el.innerText || ''; const html = el.innerHTML || '';
  let h = 0; for (let i = 0; i < html.length; i++) { h = ((h << 5) - h + html.charCodeAt(i)) | 0; }
  return { textLength: text.length, elementsCount: el.querySelectorAll('*').length, hash: h };
}
"""

# Кандидаты = видимые "листья" с коротким текстом. Не требуем cursor:pointer
# (у ris триггер — div с hover:cursor-pointer, без hover cursor=auto).
JS_EXPAND_CANDIDATES = """
(el) => {
  const out = [];
  const norm = t => (t || '').trim().replace(/\\s+/g, ' ');
  for (const n of el.querySelectorAll('*')) {
    const r = n.getBoundingClientRect(); const s = getComputedStyle(n);
    if (r.width < 8 || r.height < 8 || s.display === 'none' || s.visibility === 'hidden') continue;
    const text = norm(n.innerText);
    if (!text || text.length > 40) continue;
    if ([...n.children].some(c => (c.innerText || '').trim())) continue;  // только лист текста
    out.push({ text });
  }
  return out;
}
"""

JS_CLICK_BY_TEXT = """
(el, target) => {
  const norm = t => (t || '').trim().replace(/\\s+/g, ' ');
  let fallback = null;
  for (const n of el.querySelectorAll('*')) {
    const r = n.getBoundingClientRect(); const s = getComputedStyle(n);
    if (r.width < 8 || r.height < 8 || s.display === 'none' || s.visibility === 'hidden') continue;
    if (norm(n.innerText) !== target) continue;
    if ([...n.children].some(c => (c.innerText || '').trim())) continue;
    const cls = (n.className || '').toString(); const tag = n.tagName;
    const interactive = tag === 'BUTTON' || tag === 'A' || tag === 'SUMMARY' ||
      n.getAttribute('role') === 'button' || s.cursor === 'pointer' || /cursor-pointer/.test(cls);
    if (interactive) { n.click(); return true; }
    if (!fallback) fallback = n;
  }
  if (fallback) { fallback.click(); return true; }
  return false;
}
"""

JS_CLICK_CLOSE = """
() => {
  const re = /закры|close|×|✕|✖/i;
  for (const n of document.querySelectorAll('[aria-label], [alt], button, a, [role="button"], img')) {
    const r = n.getBoundingClientRect();
    if (r.width < 5 || r.height < 5) continue;
    const label = (n.getAttribute('aria-label') || '') + (n.getAttribute('alt') || '') + (n.innerText || '');
    if (re.test(label)) { n.click(); return true; }
  }
  return false;
}
"""

JS_CLICK_CARD = """
(key) => {
  const norm = t => (t || '').replace(/\\s+/g, ' ').trim();
  const els = [...document.querySelectorAll('div, article, li, section, a, button')]
    .filter(el => norm(el.innerText) === key);
  if (!els.length) return false;
  const outer = els.filter(a => !els.some(b => b !== a && a.contains(b)));
  const card = outer[0] || els[0];
  card.scrollIntoView({ block: 'center' });
  const trigger = card.querySelector('a, button, [role="button"]') || card;
  trigger.click();
  return true;
}
"""


async def find_popup(page: Page):
    handle = await page.evaluate_handle(JS_FIND_POPUP)
    return handle.as_element()


async def _modal_gone(page: Page) -> bool:
    return not await page.evaluate(JS_HAS_DIALOG)


async def wait_popup(page: Page, timeout_ms: int = 5000):
    for _ in range(timeout_ms // 300):
        popup = await find_popup(page)
        if popup is not None:
            return popup
        await page.wait_for_timeout(300)
    return None


async def expand_popup(page: Page, popup, max_expand: int = 6) -> int:
    prev = await popup.evaluate(JS_FINGERPRINT)
    history, steps, stagnation = set(), 0, 0
    for _ in range(max_expand):
        popup = await find_popup(page) or popup
        candidates = await popup.evaluate(JS_EXPAND_CANDIDATES)
        eligible = [c["text"] for c in candidates
                    if c["text"] not in history
                    and not COLLAPSE_RE.search(c["text"])
                    and not CTA_RE.search(c["text"])
                    and not CLOSE_RE.search(c["text"])
                    and EXPAND_RE.search(c["text"])]
        if not eligible:
            break
        eligible.sort(key=lambda t: 0 if EXPAND_STRONG.search(t) else 1)  # сначала «Подробнее/Да»
        target = eligible[0]
        history.add(target)
        await popup.evaluate(JS_CLICK_BY_TEXT, target)
        steps += 1
        await page.wait_for_timeout(800)
        current = await find_popup(page) or popup
        new = await current.evaluate(JS_FINGERPRINT)
        if new == prev:
            stagnation += 1
            if stagnation >= 2:
                break
        else:
            stagnation = 0
        prev = new
    return steps


async def close_popup(page: Page) -> bool:
    await page.evaluate(JS_CLICK_CLOSE)
    await page.wait_for_timeout(400)
    if await _modal_gone(page):
        return True
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(400)
    if await _modal_gone(page):
        return True
    await page.mouse.click(5, 5)
    await page.wait_for_timeout(400)
    return await _modal_gone(page)


async def crawl_popups(page: Page, context, cards: list[dict], limit: int = 0) -> list[dict]:
    results = []
    subset = cards[:limit] if limit else cards
    for i, card in enumerate(subset, 1):
        key = card.get("key") or card["text"]
        rec = {"index": i, "card_key": key, "popup_html": None, "expand_steps": 0,
               "closed": False, "tab_url": None, "error": None}
        before_url = page.url
        try:
            clicked = await click_with_tab_guard(context, page, JS_CLICK_CARD, key)
            if clicked:
                rec["tab_url"] = clicked
                rec["error"] = "partner_redirect"
                results.append(rec)
                continue
            popup = await wait_popup(page)
            if popup is None:
                if page.url != before_url:
                    rec["tab_url"] = page.url
                    rec["error"] = "partner_navigation"
                    await page.go_back(wait_until="domcontentloaded")
                    await page.wait_for_timeout(800)
                else:
                    rec["error"] = "no_popup"
                results.append(rec)
                continue
            rec["expand_steps"] = await expand_popup(page, popup)
            rec["popup_html"] = await popup.evaluate("el => el.outerHTML")
            rec["closed"] = await close_popup(page)
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
            try:
                await close_popup(page)
            except Exception:
                pass
        results.append(rec)
        if i % 10 == 0:
            ok = sum(1 for r in results if r["popup_html"])
            print(f"  попапы {i}/{len(subset)}: захвачено {ok}", flush=True)
    return results