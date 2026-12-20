"""
Детерминированный брендо-зависимый матчинг офферов (без LLM).

Заменяет наивное посимвольное сравнение названий: русские офферы на 70% состоят
из общего маркетингового шума («месяца», «подписка», «в подарок»), поэтому
похожесть строк даёт ложные срабатывания. Здесь сравниваются бренд-токены
(с транслитом и доменной нормализацией) и взвешенные по редкости токены названия,
а разные бренды жёстко ограничены по итоговому баллу.
"""

import math
import re
from difflib import SequenceMatcher

"""
Словари доменных знаний: юридические формы, доменные зоны, маркетинговый шум,
продуктовые слова (шум для бренда), канонизация категорий и таблица транслита.
Это знания о предметной области, а не о конкретном сайте.
"""
LEGAL = {'ооо', 'ао', 'пао', 'зао', 'ип', 'оао', 'нао', 'ltd', 'llc', 'inc', 'gmbh', 'jsc', 'pjsc'}
DOMAIN = {'ru', 'com', 'net', 'org', 'su', 'рф', 'io', 'app', 'pro', 'online', 'shop', 'store'}
MARKETING = {
    'в', 'на', 'за', 'с', 'по', 'и', 'или', 'для', 'от', 'до', 'из', 'под', 'при', 'без', 'не',
    'бесплатно', 'бесплатный', 'бесплатная', 'подарок', 'подарки', 'подарков', 'дарим',
    'скидка', 'скидку', 'скидки', 'кешбэк', 'кэшбэк', 'кешбек', 'бонус', 'бонусов', 'бонусами',
    'руб', 'рублей', 'рубль', 'р', 'процент', 'процентов', 'месяц', 'месяца', 'месяцев',
    'день', 'дня', 'дней', 'год', 'года', 'лет', 'неделя', 'недели',
    'получить', 'оформить', 'заказать', 'купить', 'перейти', 'забрать', 'активировать',
    'предложение', 'акция', 'акции', 'хит', 'новинка', 'топ', 'новый', 'новая',
    'только', 'уже', 'еще', 'ещё', 'все', 'всё', 'любой', 'любая', 'любые',
    'онлайн', 'сайт', 'сайте', 'приложение', 'приложении', 'первый', 'первая', 'первые',
}
PRODUCT = {'подписка', 'подписки', 'подписку', 'карта', 'карты', 'картой', 'займ', 'кредит',
           'курс', 'курсы', 'курсов', 'обучение', 'урок', 'уроки', 'уроков', 'счет', 'счёт',
           'вклад', 'сертификат', 'купон', 'промокод', 'доставка', 'товар', 'товары'}

CAT_MAP = {
    'bank': 'finance', 'финансы': 'finance', 'finance': 'finance', 'банки': 'finance',
    'education': 'education', 'образование': 'education', 'обучение': 'education',
    'health': 'health', 'красота и здоровье': 'health', 'здоровье': 'health', 'медицина': 'health',
    'travel': 'travel', 'путешествия': 'travel',
    'hypermarket': 'ecommerce', 'маркет': 'ecommerce', 'ecommerce': 'ecommerce', 'магазины': 'ecommerce',
    'food': 'food', 'еда': 'food',
    'entertainment': 'entertainment', 'развлечения': 'entertainment', 'кино': 'entertainment',
    'games': 'games', 'игры': 'games',
    'telecom': 'telecom', 'связь': 'telecom', 'mobile': 'telecom',
}

_TR = {'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','ё':'e','ж':'zh','з':'z','и':'i','й':'y',
       'к':'k','л':'l','м':'m','н':'n','о':'o','п':'p','р':'r','с':'s','т':'t','у':'u','ф':'f',
       'х':'h','ц':'ts','ч':'ch','ш':'sh','щ':'sch','ъ':'','ы':'y','ь':'','э':'e','ю':'yu','я':'ya'}


def translit(s: str) -> str:
    """
    Транслитерирует кириллицу в латиницу для сопоставления брендов
    («литрес» ↔ «litres»).
    """
    return ''.join(_TR.get(c, c) for c in s)


def norm(s: str | None) -> str:
    """
    Нормализует строку: nbsp → пробел, только буквы/цифры, lower, схлопывание пробелов.
    """
    return re.sub(r'[^a-zа-я0-9]+', ' ', (s or '').replace('\xa0', ' ').lower()).strip()


def tokens(s: str | None) -> set[str]:
    """
    Токены названия без маркетингового шума и чисел — основа сравнения названий.
    """
    return {t for t in norm(s).split() if len(t) >= 2 and t not in MARKETING and not t.isdigit()}


def brand_tokens(*sources: str | None) -> set[str]:
    """
    Извлекает токены бренда из произвольных источников (партнёр, текст в скобках).

    Отбрасывает юр. формы, доменные зоны, маркетинг, продуктовые слова,
    короткие токены и хвостовые цифры («happylook.ru2» → happylook).
    """
    out = set()
    for s in sources:
        for t in norm(s).split():
            t = t.rstrip('0123456789')
            if len(t) < 3 or t in LEGAL or t in DOMAIN or t in MARKETING or t in PRODUCT or t.isdigit():
                continue
            out.add(t)
    return out


def offer_brand(o) -> set[str]:
    """
    Бренд оффера: токены партнёра + содержимое скобок в названии
    («2 месяца подписки (Литрес)» → литрес).
    """
    paren = ' '.join(re.findall(r'\(([^)]{2,40})\)', o.offer_name or ''))
    return brand_tokens(o.partner_name, paren)


def canon_cat(c: str | None) -> str:
    """
    Приводит категорию к каноническому виду (bank/финансы → finance и т.п.),
    чтобы категории разных площадок были сравнимы.
    """
    k = norm(c)
    return CAT_MAP.get(k, k)


def describe(o) -> dict:
    """
    Единая структура оффера для матчинга: токены названия, бренд, erid, ИНН,
    категория и нормализованное название (raw).

    Используется и для цели, и для элементов каталога — гарантирует одинаковый
    набор ключей (в частности 'raw', нужный score_pair).
    """
    return {'offer': o, 'nt': tokens(o.offer_name), 'bt': offer_brand(o),
            'erid': o.erid, 'inn': o.advertiser_inn, 'cat': canon_cat(o.category),
            'raw': norm(o.offer_name)}


def prepare_catalog(own_offers: list) -> dict:
    """
    Готовит наш каталог к массовому сравнению: items через describe + IDF по токенам.

    IDF считается один раз на вызов, чтобы редкие слова (бренды, продукты) весили
    больше шаблонных — это ускоряет и уточняет сравнение.
    """
    items = [describe(o) for o in own_offers]
    df: dict[str, int] = {}
    for it in items:
        for t in it['nt']:
            df[t] = df.get(t, 0) + 1
    n = max(1, len(items))
    idf = {t: math.log(1 + n / c) for t, c in df.items()}
    return {'items': items, 'idf': idf, 'n': n}


def _tok_match(a: str, b: str) -> bool:
    """
    Сопоставляет два бренд-токена: равенство, транслит, префикс (len>=4)
    или посимвольная близость >= 0.86 (len>=5).
    """
    if a == b:
        return True
    if translit(a) == translit(b):
        return True
    if len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    if len(a) >= 5 and len(b) >= 5 and SequenceMatcher(None, a, b).ratio() >= 0.86:
        return True
    return False


def brand_sim(a: set[str], b: set[str]) -> float:
    """
    Близость брендов: доля сопоставленных токенов от большего множества.

    Возвращает -1.0, если бренд неизвестен хотя бы у одной стороны — в этом случае
    штраф не применяется (нечего сравнивать).
    """
    if not a or not b:
        return -1.0  # бренд неизвестен — не штрафуем
    used, hits = set(), 0
    for x in a:
        for j, y in enumerate(b):
            if j in used:
                continue
            if _tok_match(x, y):
                used.add(j); hits += 1
                break
    return hits / max(len(a), len(b))


def name_sim(a: set[str], b: set[str], idf: dict) -> float:
    """
    Взвешенная по IDF мера Дайса между токенами названий.

    Редкие токены дают больший вклад, поэтому совпадение бренда/продукта важнее
    совпадения шаблонных слов.
    """
    if not a or not b:
        return 0.0
    w = lambda s: sum(idf.get(t, 1.5) for t in s)
    denom = w(a) + w(b)
    return (2 * w(a & b) / denom) if denom else 0.0


def score_pair(target: dict, cand: dict, idf: dict) -> tuple[float, dict]:
    """
    Итоговая близость пары офферов и разбор факторов.

    Совпадение erid → 1.0 (тот же креатив). Иначе комбинация близости названий и
    брендов; бонусы за одинаковые ИНН (+0.10) и категорию (+0.05).
    Жёсткий гейт: если бренды известны и не совпали — балл не выше 0.25,
    и посимвольное сравнение не выполняется (экономия времени).
    Возвращает (score, parts) с флагами different_brand/same_inn/same_cat.
    """
    if target['erid'] and cand['erid'] and target['erid'] == cand['erid']:
        return 1.0, {'erid': True, 'brand': 1.0, 'name': 1.0, 'different_brand': False}
    bs = brand_sim(target['bt'], cand['bt'])
    ns = name_sim(target['nt'], cand['nt'], idf)
    different_brand = (bs == 0.0)
    if not different_brand:
        raw = SequenceMatcher(None, target['raw'], cand['raw']).ratio()
        ns = max(ns, 0.6 * ns + 0.4 * raw)
    base = 0.55 * ns + 0.45 * (bs if bs >= 0 else ns)
    same_inn = bool(target['inn'] and cand['inn'] and target['inn'] == cand['inn'])
    same_cat = bool(target['cat'] and cand['cat'] and target['cat'] == cand['cat'])
    if same_inn:
        base += 0.10
    if same_cat:
        base += 0.05
    if different_brand:
        base = min(base, 0.25)
    return max(0.0, min(1.0, base)), {'brand': round(bs, 2), 'name': round(ns, 2),
                                      'same_inn': same_inn, 'same_cat': same_cat,
                                      'different_brand': different_brand}


def rank(target_offer, catalog: dict, limit: int = 5) -> list[dict]:
    """
    Ранжирует наш каталог по близости к целевому офферу, возвращает топ-N.

    Каждый элемент: {offer, score, parts}. Используется и в missing_offers
    (limit=1), и при формировании кандидатов для LLM-судьи (limit=5).
    """
    t = describe(target_offer)
    scored = []
    for c in catalog['items']:
        s, parts = score_pair(t, c, catalog['idf'])
        scored.append({'offer': c['offer'], 'score': round(s, 3), 'parts': parts})
    scored.sort(key=lambda x: -x['score'])
    return scored[:limit]