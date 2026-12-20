"""
API-режим сбора: если витрина отдаёт офферы JSON'ом — берём их напрямую.

Три слоя: (1) детект массивов офферов в перехваченных ответах и добор пагинации;
(2) маппинг полей — LLM строит его один раз на домен, он валидируется и
кэшируется; (3) детерминированное применение маппинга, поэтому значения точные
и галлюцинации невозможны. Хардкод-алиасы остаются лишь как generic-prior.
"""

import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit, urlparse
import asyncio

from backend.config import DATA_DIR

HTML_FIELDS = {"description", "conditions"}
LEGAL_SUB = {"advertiser_name": "advertiser_name", "advertiser_inn": "advertiser_inn", "erid": "erid"}

"""
SKIP_HOSTS: аналитика/капча — их JSON не рассматриваем.
OFFER_KEY_SCORES: веса ключей для скоринга «похожести объекта на оффер»
(включая вложенные контейнеры texts/site/images у некоторых площадок).
"""
SKIP_HOSTS = ("mc.yandex.ru", "google-analytics", "doubleclick", "smartcaptcha",
              "facebook", "top-fwz1.mail.ru", "yandex.ru/metrika")

OFFER_KEY_SCORES = {
    "title": 2, "name": 2, "offer_name": 2, "offerid": 2, "offer_id": 2,
    "companyname": 2, "company_name": 2, "partner": 2, "partnername": 2, "advertiser": 2,
    "description": 1, "benefits": 1, "conditions": 1, "moreconditions": 1,
    "imageurl": 1, "image": 1, "logo": 1, "companylogourl": 1,
    "cta": 1, "ctatext": 1, "promocode": 1, "erid": 1, "ord": 1, "badge": 1, "brand": 1,
    "project_name": 2, "shop_url": 1, "logo_url": 1, "button_label": 1, "ord_marker": 1,
    "texts": 2, "site": 2, "legalname": 2, "agreement": 1, "images": 1,
    "advertisersiteurl": 1, "campaigngroupid": 1, "exchangecjm": 1,
}


def _offer_score(obj: dict) -> int:
    """
    Суммарный вес распознанных ключей объекта — насколько он похож на оффер.
    """
    keys = {k.lower().replace("-", "_") for k in obj}
    return sum(s for k, s in OFFER_KEY_SCORES.items() if k in keys)


def _item_key(o: dict) -> str:
    """
    Стабильный ключ оффера для дедупликации: offerId/id/uuid, иначе название/JSON.
    """
    for k in ("offerId", "offer_id", "id", "uuid"):
        if o.get(k) is not None:
            return str(o[k])
    return (o.get("title") or o.get("name") or json.dumps(o, sort_keys=True, ensure_ascii=False))[:200]


def find_offer_arrays(node, path="$"):
    """
    Рекурсивно ищет массивы >= 3 объектов со средним скорингом >= 4.

    Возвращает (path, items, avg) — путь нужен, чтобы потом извлекать ту же ветку
    из ответов пагинации.
    """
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
    """
    Выбирает лучший источник офферов среди перехваченных JSON-ответов.

    Сливает массивы с одного эндпоинта и пути (scroll-пагинация даёт несколько
    ответов), дедуплицирует по ключу и ранжирует по avg_score × размер.
    """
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
    """
    Достаёт массив из ответа по сохранённому пути (только ключи словарей).
    """
    node = payload
    for key in path.split(".")[1:]:
        if "[" in key or not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node if isinstance(node, list) else None


async def expand_pagination(context, sample_url, first_payload, path, referer):
    """
    Добирает все страницы API, если в URL есть offset/limit.

    Запросы идут через context.request — куки и сессия браузера (в т.ч. пройденная
    капча) переиспользуются. Ограничения: максимум 40 страниц и 1000 офферов,
    остановка при пустой странице или отсутствии прироста.
    """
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
    """
    Убирает теги и схлопывает пробелы в строковых полях API (описания/условия).
    """
    if not isinstance(s, str):
        return None
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip() or None


def _text(v):
    """
    Приводит значение к строке: dict → name/title/legalName, str → strip, иначе None.

    Защищает от падения Pydantic, когда API отдаёт объект вместо строки
    (например, partner — объект с вложенным name).
    """
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, dict):
        for k in ("name", "title", "legalName", "label"):
            if isinstance(v.get(k), str) and v[k].strip():
                return v[k].strip()
        return None
    return None


def _map_hardcoded(o: dict) -> dict:
    """
    Generic-prior маппинг по общеупотребительным ключам API.

    Сознательно не содержит site-специфичных ключей: знания о конкретном источнике
    живут в кэше маппинга, а не в коде.
    """
    def g(*keys):
        for k in keys:
            v = o.get(k)
            if v not in (None, "", [], {}):
                return v
        return None
    title = _text(g("title", "name", "offer_name", "offerName")) or ""
    desc = _strip_html(g("description", "subtitle"))
    if desc == title:
        desc = None
    ord_ = o.get("ord") or {}
    legal = parse_legal(g("erid", "legalText") if isinstance(g("erid"), str) else None)
    return {
        "offer_name": title,
        "partner_name": _text(g("companyName", "company_name", "partnerName", "partner", "brand")),
        "description": desc,
        "conditions": _strip_html(g("conditions", "moreConditions")),
        "reward_info": _text(g("reward", "rewardInfo", "bonus")),
        "reward_amount": None, "reward_currency": None,
        "category": _text(g("category", "categoryName")),
        "partner_url": _text(g("url", "link", "partnerUrl")),
        "advertiser_name": _text(ord_.get("organization")) or legal.get("advertiser_name"),
        "advertiser_inn": ord_.get("inn") or legal.get("advertiser_inn"),
        "erid": ord_.get("token") or legal.get("erid"),
        "badge": _text(g("badge")),
        "promo_code": _text(g("promoCode", "promo_code")),
        "image_url": _text(g("imageUrl", "image_url", "logo_url")),
        "cta_text": _text(g("ctaText", "cta_text", "button_label")),
    }


def validate_mapping(mapping: dict, samples: list[dict]) -> tuple[dict, list[str]]:
    """
    Отклоняет семантически неверные и мёртвые пути маппинга.

    Запрещает promo_code/cta_text равные заголовку, reward_info равный заголовку
    во всех примерах, промокод-предложение; вычищает пути, которые не резолвятся
    ни на одном примере. Возвращает очищенный маппинг и список отклонений.
    """
    cleaned = {k: list(v) for k, v in (mapping or {}).items()}
    dropped = []
    if not samples:
        return cleaned, dropped
    names = [(map_api_offer(s, {}).get("offer_name") or "").strip().lower() for s in samples]

    def vals(field):
        return [(apply_mapping(s, {field: cleaned.get(field, [])}).get(field) or "").strip().lower()
                for s in samples]

    for field in ("promo_code", "cta_text", "reward_info"):
        v = vals(field)
        if not any(v):
            continue
        same = sum(1 for x, n in zip(v, names) if x and x == n)
        if field in ("promo_code", "cta_text") and same >= max(1, len(samples) // 2):
            cleaned[field] = []
            dropped.append(f"{field}(=title)")
        elif field == "reward_info" and same == len(samples):
            cleaned[field] = []
            dropped.append(f"{field}(=title)")
    v = vals("promo_code")
    if any(v) and sum(1 for x in v if x and (len(x) > 40 or len(x.split()) > 3)) >= max(1, len(samples) // 2):
        cleaned["promo_code"] = []
        dropped.append("promo_code(sentence)")
    for field, paths in list(cleaned.items()):
        cleaned[field] = [p for p in paths
                          if any(_resolve(s, p) not in (None, "", [], {}) for s in samples)]
    return cleaned, dropped


async def try_api_mode(context, page, captured: list[dict], remap: bool = False) -> dict | None:
    """
    Полный API-пайплайн: выбор источника → добор пагинации → маппинг → результат.

    Маппинг берётся из кэша; при отсутствии или remap — строится LLM, валидируется
    и сохраняется. Возвращает {source_url, pages_fetched, raw, mapped} либо None,
    если офферы в JSON не найдены (тогда сборщик уходит в DOM-режим).
    """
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
    raw = list(merged.values())

    mapping = _load_mapping(page.url)
    if mapping is None or remap:
        from backend.llm.api_mapping import infer_api_mapping
        mapping = await asyncio.to_thread(infer_api_mapping, raw[:3])
        mapping, dropped = validate_mapping(mapping, raw[:5])
        if dropped:
            print(f"  🛡️ маппинг отклонён для полей: {', '.join(dropped)}", flush=True)
        _save_mapping(page.url, mapping)

    mapped, kept = [], []
    for o in raw:
        m = map_api_offer(o, mapping)
        if m["offer_name"]:
            mapped.append(m)
            kept.append(o)
    return {"source_url": best["url"], "pages_fetched": pages, "raw": kept, "mapped": mapped}


def parse_legal(text: str | None) -> dict:
    """
    Разбирает юридическую строку: рекламодатель, ИНН, erid.

    ИНН берётся только если он в тексте один: при нескольких ИНН (например,
    в соглашении упомянуты банк и маркетплейс) не доверяем ни одному.
    
    'Реклама. ООО «Эдюсон», ИНН 7729779476. erid: 2RanyoLLp12' → advertiser/inn/erid.
    """
    out = {}
    if not isinstance(text, str) or not text:
        return out
    inns = re.findall(r"ИНН[:\s]*(\d{10,12})", text)
    if len(inns) == 1:
        out["advertiser_inn"] = inns[0]    # несколько ИНН в тексте — не доверяем ни одному
    m = re.search(r"erid[:\s]*([0-9A-Za-z]{8,})", text, re.IGNORECASE)
    if m:
        out["erid"] = m.group(1)
    m = re.search(r"((?:ПАО|АО|ООО|ЗАО|ИП)\s*[«\"„'][^»\"\"'\n]{2,80}[»\"\"'])", text)
    if not m:
        m = re.search(r"((?:ПАО|АО|ООО|ЗАО|ИП)\s+[А-ЯЁA-Z][^.!?,;\n]{2,60})", text)
    if m:
        out["advertiser_name"] = m.group(1).strip()
    return out


def _resolve(o, path):
    """
    Резолвит JSON-путь с точками и индексами ([0]) внутри объекта оффера.
    """
    cur = o
    for part in path.split("."):
        m = re.match(r"([^\[]+)((\[\d+\])*)", part)
        if not m or not isinstance(cur, dict):
            return None
        cur = cur.get(m.group(1))
        for idx in re.findall(r"\[(\d+)\]", part):
            if isinstance(cur, list) and int(idx) < len(cur):
                cur = cur[int(idx)]
            else:
                return None
        if cur is None:
            return None
    return cur


def _coerce(field, raw):
    """
    Приводит сырое значение к целевому полю по его семантике.

    HTML-поля чистятся; юридические — парсятся; partner_url берётся из массива
    ссылок и получает схему; cta_text распознаёт строковый CJM; прочее — _text.
    """
    if raw in (None, "", [], {}):
        return None
    if field in HTML_FIELDS:
        return _strip_html(raw) if isinstance(raw, str) else _text(raw)
    if field in LEGAL_SUB:
        s = raw if isinstance(raw, str) else _text(raw)
        if field == "erid" and s and len(s) <= 40 and " " not in s:
            return s
        return parse_legal(s).get(LEGAL_SUB[field])
    if field == "partner_url":
        if isinstance(raw, list):
            raw = raw[0].get("targetUrl") if raw and isinstance(raw[0], dict) else None
        v = _text(raw)
        return ("https://" + v) if v and not v.startswith("http") else v
    if field == "cta_text":
        if isinstance(raw, str) and raw.lstrip().startswith("["):
            return _cjm_cta(raw)
        return _text(raw)
    return _text(raw)


def apply_mapping(o: dict, mapping: dict) -> dict:
    """
    Детерминированно применяет маппинг: берёт первое непустое значение по путям.

    Поддерживает необязательный суффикс "|transform" в пути; без него преобразование
    выбирается по типу целевого поля.
    """
    out = {}
    for field, paths in (mapping or {}).items():
        val = None
        for entry in paths or []:
            path, _, transform = entry.partition("|")
            raw = _resolve(o, path)
            v = _coerce(field, raw) if not transform else _coerce(transform, raw)
            if v:
                val = v
                break
        out[field] = val
    return out


def map_api_offer(o: dict, mapping: dict | None = None) -> dict:
    """
    Итоговый маппинг оффера: generic-prior, перекрытый валидным LLM-маппингом.
    """
    base = _map_hardcoded(o)
    if mapping:
        for k, v in apply_mapping(o, mapping).items():
            if v:
                base[k] = v
    if base["reward_info"] and re.fullmatch(r"[\d\s.,]+", base["reward_info"]):
        base["reward_info"] = None          # «10», «150000» — не вознаграждение
    if base["cta_text"] and (base["cta_text"].strip().lower() in {"да", "нет", "yes", "no"}
                             or re.fullmatch(r"[\d\s.,]+", base["cta_text"])):
        base["cta_text"] = None            # ответ на вопрос — не CTA
    return base


def _slug(url: str) -> str:
    """
    Кэш маппинга на домен: имя файла из домена, чтение/запись JSON в
    DATA_DIR/api_mappings. Позволяет повторным запускам не вызывать LLM.
    """
    return re.sub(r"[^a-z0-9.-]", "_", (urlparse(url).netloc or url).lower())


def _load_mapping(url: str):
    """
    Кэш маппинга на домен: имя файла из домена, чтение/запись JSON в
    DATA_DIR/api_mappings. Позволяет повторным запускам не вызывать LLM.
    """
    p = DATA_DIR / "api_mappings" / f"{_slug(url)}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def _save_mapping(url: str, mapping: dict):
    """
    Кэш маппинга на домен: имя файла из домена, чтение/запись JSON в
    DATA_DIR/api_mappings. Позволяет повторным запускам не вызывать LLM.
    """
    d = DATA_DIR / "api_mappings"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{_slug(url)}.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")


def _cjm_cta(raw):
    """
    Достаёт текст submit-кнопки из строковой CJM-схемы (JSON в строке).

    Предпочитает control с CTA-глаголом, иначе берёт последний control —
    первый часто является ответом на вопрос («Да», «6»), а не кнопкой.
    """
    if not isinstance(raw, str):
        return None
    try:
        steps = json.loads(raw)
    except Exception:
        return None
    vals = [c.get("value") for st in steps for c in (st.get("controls") or []) if c.get("value")]
    if not vals:
        return None
    for v in vals:
        if re.search(r"(получить|перейти|забрать|оформить|активировать|купить|отправить)", v, re.I):
            return _text(v)
    return _text(vals[-1])