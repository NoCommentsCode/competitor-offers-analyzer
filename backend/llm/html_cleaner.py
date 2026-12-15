"""Чистка HTML перед LLM: убираем скрипты/стили/svg/шум, оставляем текст и значимые атрибуты."""
import re

from bs4 import BeautifulSoup, Comment

KEEP_ATTRS = {"alt", "title", "aria-label", "href", "src", "placeholder", "data-offer-id"}


def clean_html(html: str, max_chars: int = 5000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "svg", "path", "noscript", "iframe", "link", "meta"]):
        tag.decompose()
    for tag in soup.select('[data-share], [role="progressbar"], [data-legal-consent]'):
        tag.decompose()
    for c in soup.find_all(string=lambda t: isinstance(t, Comment)):
        c.extract()
    for tag in soup.find_all(True):
        attrs = {k: v for k, v in tag.attrs.items() if k in KEEP_ATTRS}
        href = attrs.get("href", "")
        if href.startswith(("javascript:", "#", "/")):
            attrs.pop("href", None)  # внутренние ссылки витрины — не партнёрские
        tag.attrs = attrs
    for node in soup.find_all(string=re.compile(r"я\s+(соглашаюсь|принимаю)", re.I)):
        block = node.find_parent(["div", "p", "span"])
        if block and len(block.get_text()) < 600:
            block.decompose()  # «Нажимая кнопку… я соглашаюсь/принимаю…» — не описание оффера
    text = re.sub(r"\s+", " ", str(soup)).strip()
    return text[:max_chars]