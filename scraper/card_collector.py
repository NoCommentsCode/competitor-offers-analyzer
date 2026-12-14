"""Поиск карточек офферов без CSS-конфигов: ищем повторяющиеся структуры
(одинаковый родитель + одинаковая сигнатура элемента), внутри картинка + текст + CTA.
Карточки накапливаются в window.__cards на каждом шаге скролла (переживает virtual scroll)."""
from playwright.async_api import Page

JS_COLLECT = """
() => {
  const norm = t => (t || '').replace(/\\s+/g, ' ').trim();
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width >= 100 && r.height >= 80 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const sig = el => el.tagName + '|' + [...el.classList].sort().join(' ');
  const cands = [...document.querySelectorAll('div, article, li, section, a')].filter(el => {
    if (!vis(el)) return false;
    if (el.closest('nav, footer, header')) return false;
    const t = norm(el.innerText);
    if (t.length < 15 || t.length > 2500) return false;
    if (!el.querySelector('img, picture, svg')) return false;
    if (el.tagName !== 'A' && !el.querySelector('a, button, [role="button"]')) return false;
    return true;
  });
  const groups = new Map();
  for (const el of cands) {
    const key = (el.parentElement ? sig(el.parentElement) : 'ROOT') + ' >> ' + sig(el);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(el);
  }
  let best = null, bestScore = 0, bestKey = null;
  for (const [key, els] of groups) {
    if (els.length < 3) continue;
    const avg = els.reduce((a, e) => a + norm(e.innerText).length, 0) / els.length;
    const imgShare = els.filter(e => e.querySelector('img, picture')).length / els.length;
    const score = els.length * Math.min(avg, 600) * (0.5 + imgShare);
    if (score > bestScore) { bestScore = score; best = els; bestKey = key; }
  }
  window.__cards = window.__cards || Object.create(null);
  let added = 0;
  if (best) {
    const outer = best.filter(a => !best.some(b => b !== a && a.contains(b)));
    for (const el of outer) {
      const text = norm(el.innerText);
      if (!text || window.__cards[text]) continue;
      window.__cards[text] = { text: text.slice(0, 300), html: el.outerHTML.slice(0, 60000) };
      added++;
    }
  }
  return { count: Object.keys(window.__cards).length, added, group: bestKey };
}
"""

JS_DUMP = "() => Object.values(window.__cards || {})"


async def collect_step(page: Page) -> dict:
    """Один проход сбора: найти карточки, добавить новые в window.__cards."""
    return await page.evaluate(JS_COLLECT)


async def dump_cards(page: Page) -> list[dict]:
    """Все накопленные карточки: [{text, html}, ...]."""
    return await page.evaluate(JS_DUMP)