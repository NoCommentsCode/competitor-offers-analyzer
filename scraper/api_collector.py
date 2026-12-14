"""API-режим: витрина отдаёт офферы JSON'ом — берём напрямую, без LLM и DOM.
giftclick: /api/v1/feeds (все сразу), lovipodarki: /api/offers?offset&limit (пагинация),
ris: возможно /rpc. Детектор универсальный — ищет массивы объектов, похожих на офферы."""
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

SKIP_HOSTS = ("mc.yandex.ru", "google-analytics", "doubleclick", "smartcaptcha",
              "facebook", "top-fwz1.mail.ru", "yandex.ru/metrika")

OFFER_KEY_SCORES = {
    "title": 2, "name": 2, "offer_name": 2, "offerid": 2, "offer_id": 2,
    "companyname": 2, "company_name": 2, "partner": 2, "partnername": 2, "advertiser": 2,
    "description": 1, "benefits": 1, "conditions": 1, "moreconditions": 1,
    "imageurl": 1, "image": 1, "logo": 1, "companylogourl": 1,
    "cta": 1, "ctatext": 1, "promocode": 1, "erid": 1, "ord": 1, "badge": 1, "brand": 1,
    "project_name": 2, "shop_url": 1, "logo_url": 1, "button_label": 1, "ord_marker": 1,
}


def _offer_score(obj: dict) -> int:
    keys = {k.lower().replace("-", "_") for k in obj}
    return sum(s for k, s in OFFER_KEY_SCORES.items() if k in keys)


def _item_key(o: dict) -> str:
    for k in ("offerId", "offer_id", "id", "uuid"):
        if o.get(k) is not None:
            return str(o[k])
    return (o.get("title") or o.get("name") or json.dumps(o, sort_keys=True, ensure_ascii=False))[:200]


def find_offer_arrays(node, path="$"):
    """Рекурсивно ищет массивы >=3 объектов, похожих на офферы (score >= 4)."""
    found = []
    if isinstance(node, list):
        objs = [x for x in node if isinstance(x, dict)]
        if len(objs) >= 3:
            avg = sum(_offer_score(o) for o in objs) / len(objs)
            if avg >= 4:
                found.append((path, objs, avg))
        for i, x in enumerate(node[:5]):
            found += find_offer_arrays(x, f"{path}[{i}]")
    elif isinstance(node, dict):
        for k, v in node.items():
            found += find_offer_arrays(v, f"{path}.{k}")
    return found


def pick_best(captured: list[dict]) -> dict | None:
    """captured: [{url, json}]. Сливаем массивы с одного эндпоинта (scroll-пагинация) и выбираем лучший."""
    groups = {}
    for cap in captured:
        for path, items, avg in find_offer_arrays(cap["json"]):
            parts = urlsplit(cap["url"])
            key = (f"{parts.scheme}://{parts.netloc}{parts.path}", path)
            g = groups.setdefault(key, {"items": {}, "avg": avg, "url": cap["url"],
                                        "payload": cap["json"], "path": path})
            g["avg"] = max(g["avg"], avg)
            for o in items:
                g["items"].setdefault(_item_key(o), o)
    if not groups:
        return None
    best = max(groups.values(), key=lambda g: g["avg"] * min(len(g["items"]), 50))
    return {"url": best["url"], "items": list(best["items"].values()),
            "payload": best["payload"], "path": best["path"]}


def _extract_by_path(payload, path):
    node = payload
    for key in path.split(".")[1:]:
        if "[" in key or not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node if isinstance(node, list) else None


async def expand_pagination(context, sample_url, first_payload, path, referer):
    """Если в URL есть offset/limit — добираем все страницы через context.request (куки браузера)."""
    parts = urlsplit(sample_url)
    q = parse_qs(parts.query)
    if "offset" not in q and "limit" not in q:
        return None
    limit = max(1, int(q.get("limit", ["50"])[0]))
    total = first_payload.get("totalCount") or first_payload.get("total") or first_payload.get("count") or 1000
    try:
        total = int(total)
    except (TypeError, ValueError):
        total = 1000
    merged, pages = {}, 0
    for offset in range(0, min(total, 1000) + limit, limit):
        if pages >= 40:
            break
        new_q = {**q, "offset": [str(offset)], "limit": [str(limit)]}
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(new_q, doseq=True), ""))
        try:
            resp = await context.request.get(
                url, headers={"referer": referer, "accept": "application/json"}, timeout=15000)
            if not resp.ok:
                break
            payload = await resp.json()
        except Exception:
            break
        items = _extract_by_path(payload, path)
        if not isinstance(items, list):
            break
        pages += 1
        before = len(merged)
        for o in items:
            if isinstance(o, dict):
                merged[_item_key(o)] = o
        if not items or len(merged) == before or len(merged) >= total:
            break
    return list(merged.values()), pages


def _strip_html(s):
    if not isinstance(s, str):
        return None
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip() or None


def map_api_offer(o: dict) -> dict:
    def g(*keys):
        for k in keys:
            if o.get(k) not in (None, "", []):
                return o[k]
        return None

    title = str(g("title", "name", "offer_name", "offerName") or "").strip()
    desc = _strip_html(g("description", "subtitle"))
    if desc == title:
        desc = None  # у lovi description часто дублирует title — не несёт информации

    cond_parts = []
    benefits = g("benefits")
    if isinstance(benefits, list) and benefits:
        cond_parts.append("Преимущества: " + "; ".join(str(b) for b in benefits))
    for k in ("conditions", "moreConditions", "detailedConditions", "more_conditions", "detailed_conditions"):
        v = _strip_html(g(k))
        if v:
            cond_parts.append(v)

    # рекламодатель: giftclick отдаёт структурированный ord, lovi — текстовую строку erid
    ord_ = o.get("ord") or {}
    legal = parse_legal(g("erid", "legalText", "legal_text") if isinstance(g("erid"), str) else None)
    advertiser = ord_.get("organization") or legal.get("advertiser_name")
    inn = ord_.get("inn") or legal.get("advertiser_inn")
    erid = ord_.get("token") or g("ord_marker") or legal.get("erid")

    badge = g("badge")
    style = o.get("showcase_style") or {}
    if style.get("label_text"):
        badge = style["label_text"]
    elif o.get("is_hit"):
        badge = badge or "ХИТ"

    images = o.get("images") or {}
    return {
        "offer_name": title,
        "partner_name": g("companyName", "company_name", "project_name", "partner", "partnerName", "brand"),
        "description": desc,
        "conditions": "\n".join(cond_parts) or None,
        "reward_info": g("reward", "rewardInfo", "reward_info", "bonus"),
        "reward_amount": None,
        "reward_currency": None,
        "category": g("category", "categoryName", "project_type"),
        "partner_url": g("shop_url", "partnerUrl", "partner_url", "url", "link"),
        "advertiser_name": advertiser,
        "advertiser_inn": inn,
        "erid": erid,
        "badge": badge,
        "promo_code": g("promoCode", "promo_code"),
        "image_url": g("imageUrl", "image_url", "logo_url") or images.get("RECTANGLE"),
        "cta_text": g("ctaText", "cta_text", "button_label"),
    }


async def try_api_mode(context, page, captured: list[dict]) -> dict | None:
    best = pick_best(captured)
    if not best:
        return None
    merged = {_item_key(o): o for o in best["items"]}
    pages = 0
    expanded = await expand_pagination(
        context, best["url"], best["payload"] if isinstance(best["payload"], dict) else {},
        best["path"], page.url)
    if expanded:
        extra, pages = expanded
        for o in extra:
            merged[_item_key(o)] = o
    raw, mapped = [], []
    for o in merged.values():
        m = map_api_offer(o)
        if m["offer_name"]:
            raw.append(o)
            mapped.append(m)
    return {"source_url": best["url"], "pages_fetched": pages, "raw": raw, "mapped": mapped}


def parse_legal(text: str | None) -> dict:
    """'Реклама. ООО «Эдюсон», ИНН 7729779476. erid: 2RanyoLLp12' → advertiser/inn/erid."""
    out = {}
    if not isinstance(text, str) or not text:
        return out
    m = re.search(r"ИНН[:\s]*(\d{10,12})", text)
    if m:
        out["advertiser_inn"] = m.group(1)
    m = re.search(r"erid[:\s]*([0-9A-Za-z]{8,})", text, re.IGNORECASE)
    if m:
        out["erid"] = m.group(1)
    m = re.search(r"((?:ПАО|АО|ООО|ЗАО|ИП)\s*[«\"„'][^»\"\"'\n]{2,80}[»\"\"'])", text)
    if not m:
        m = re.search(r"((?:ПАО|АО|ООО|ЗАО|ИП)\s+[А-ЯЁA-Z][^.!?,;\n]{2,60})", text)
    if m:
        out["advertiser_name"] = m.group(1).strip()
    return out