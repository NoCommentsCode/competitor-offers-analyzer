"""Детерминированная проверка: значения полей должны встречаться в исходном HTML.
Не встретилось — зануляем (страховка от галлюцинаций LLM)."""
import re

GROUNDED_FIELDS = (
    "partner_name", "cta_text", "promo_code", "image_url", "partner_url",
    "erid", "advertiser_inn", "advertiser_name", "badge",
)
NAME_FIELDS = {"partner_name", "advertiser_name", "badge"}


def _norm(s: str) -> str:
    s = s.replace("\xa0", " ")
    s = re.sub(r"[«»\"'“”„`]", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def ground_offer(offer, source_html: str):
    hay = _norm(source_html)
    text = _norm(re.sub(r"<[^>]+>", " ", source_html))
    dropped = []
    for f in GROUNDED_FIELDS:
        v = getattr(offer, f, None)
        if not v:
            continue
        nv = _norm(str(v))
        if nv in hay or nv in text:
            continue
        if f in NAME_FIELDS:  # для имён допускаем совпадение по значимым токенам
            toks = [t for t in nv.split() if len(t) >= 3]
            if toks and all(t in text for t in toks):
                continue
        setattr(offer, f, None)
        dropped.append(f)
    # offer_name обязательное — не зануляем, только предупреждаем
    name = _norm(offer.offer_name or "")
    if name and name not in text:
        toks = [t for t in name.split() if len(t) >= 3]
        if not (toks and all(t in text for t in toks)):
            print(f"  ⚠️ offer_name не подтверждён источником: {offer.offer_name!r}", flush=True)
    return offer, dropped