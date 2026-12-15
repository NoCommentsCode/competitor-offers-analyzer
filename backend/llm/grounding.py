"""Детерминированная проверка: значения полей должны подтверждаться исходным HTML."""
import re

GROUNDED_FIELDS = (
    "partner_name", "cta_text", "promo_code", "image_url", "partner_url",
    "erid", "advertiser_inn", "advertiser_name", "badge",
)
NAME_FIELDS = {"partner_name", "advertiser_name", "badge"}
IMAGE_EXT = re.compile(r"\.(png|jpe?g|webp|gif|svg)(\?|$)", re.I)
DOC_HINT = re.compile(r"(/pdf/|/documents/|\.pdf(\?|$))", re.I)


def _norm(s: str) -> str:
    s = s.replace("\xa0", " ")
    s = re.sub(r"[«»\"'“”„`]", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _href_present(html: str, url: str) -> bool:
    return re.search(r'href=["\']' + re.escape(url), html) is not None


def _in_button(html: str, value: str) -> bool:
    nv = _norm(value)
    blocks = re.findall(r"<button\b[^>]*>([\s\S]*?)</button>", html, re.I)
    blocks += re.findall(r"<[^>]*role=[\"']button[\"'][^>]*>([\s\S]*?)</", html, re.I)
    for b in blocks:
        if nv and nv in _norm(re.sub(r"<[^>]+>", " ", b)):
            return True
    return False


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
        if f in NAME_FIELDS:
            toks = [t for t in nv.split() if len(t) >= 3]
            if toks and all(t in text for t in toks):
                continue
        setattr(offer, f, None)
        dropped.append(f)

    pu = offer.partner_url
    if pu and (IMAGE_EXT.search(pu) or DOC_HINT.search(pu) or not _href_present(source_html, pu)):
        offer.partner_url = None
        dropped.append("partner_url")
    ct = offer.cta_text
    if ct and not _in_button(source_html, ct):
        offer.cta_text = None
        dropped.append("cta_text")
    pc = offer.promo_code
    if pc:
        words = pc.split()
        if len(pc) > 40 or len(words) > 3 or re.search(r"(срок|действ|год|до\s|\d{2}\.\d{2}\.)", pc, re.I):
            offer.promo_code = None
            dropped.append("promo_code")

    name = _norm(offer.offer_name or "")
    if name and name not in text:
        toks = [t for t in name.split() if len(t) >= 3]
        if not (toks and all(t in text for t in toks)):
            print(f"  ⚠️ offer_name не подтверждён источником: {offer.offer_name!r}", flush=True)
    return offer, dropped