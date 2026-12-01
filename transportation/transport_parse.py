# -*- coding: utf-8 -*-
"""Разбор грузовых предложений: маршрут, оплата, груз, транспорт, контакты."""
import re
from datetime import datetime

import transport_cities

COUNTRIES = {
    "україна": "ua", "украина": "ua", "россия": "ru", "рф": "ru",
    "польща": "pl", "польша": "pl", "білорусь": "by", "беларусь": "by",
    "молдова": "md", "турція": "tr", "турция": "tr", "румунія": "ro",
    "румыния": "ro", "узбекистан": "uz", "казахстан": "kz", "грузія": "ge",
    "німеччина": "de", "германия": "de", "нідерланди": "nl", "бельгія": "be",
    "чехія": "cz", "угорщина": "hu", "італія": "it", "іспанія": "es",
    "франція": "fr", "греція": "gr", "китай": "cn", "вʼєтнам": "vn",
    "в'єтнам": "vn", "індія": "in", "індонезія": "id", "сша": "us",
    "канада": "ca", "мексика": "mx", "японія": "jp", "австралія": "au",
    "швеція": "se", "норвегія": "no", "фінляндія": "fi", "данія": "dk",
    "австрія": "at", "швейцарія": "ch", "словачина": "sk", "литва": "lt",
    "латвія": "lv", "естонія": "ee", "вірменія": "am", "азербайджан": "az",
    "киргизія": "kg", "китайська": "cn", "єгипет": "eg", "марокко": "ma",
    "түніс": "tn", "туніс": "tn", "оае": "ae", "ізраїль": "il", "ірак": "iq",
    "іран": "ir", "сирія": "sy", "йорданія": "jo", "бразилія": "br",
    "аргентина": "ar", "чилі": "cl", "перу": "pe", "колумбія": "co",
    "молдова ": "md", "іспанія ": "es", "куба": "cu", "мексика ": "mx",
}

TRANSPORT_WORDS = [
    "самоскид", "самоскиди", "зерновоз", "трал", "рефрижератор", "фура",
    "тент", "тентований", "тентованный", "бензовоз", "цистерна", "цистерни",
    "контейнеровоз", "платформа", "автопоезд", "автопоїзд", "напівпричеп",
    "причеп", "бус", "мікроавтобус", "автобус", "маневровий", "вахтовий",
    "малотоннажний", "середньотоннажний", "важковантажний", "хлібна",
    "зернова", "промтова", "бочка", "мусоровоз", "трал", "напів trailers",
]

PAY_TYPES = [
    ("карта", ["карта", "на карту", "переказом", "переказ"]),
    ("готівка", ["готівка", "готівкою", "наличные", "наличка", "наличными",
                  "наличку", "готівка."]),
    ("безготівка", ["безготівка", "безготівкою", "безналичка", "безналичными"]),
    ("аванс", ["аванс", "передоплата", "предоплата"]),
    ("ФОП", ["фоп"]),
    ("ПДВ", ["пдв", "ндс"]),
]

PHONE_RE = re.compile(r"(?:\+?38[\s\-]?)?(?:\(?0\d{2,3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2})")
LINK_RE = re.compile(r"https?://[^\s)\]]+")
NAME_AFTER_PHONE = re.compile(r"(\+?\d[\d\s\-()]{8,15}\d)\s+([А-ЯЁІЇЄҐA-Z][а-яёіїєґa-z]{2,15})")

RE_DATE_A = re.compile(r"(\d{1,2})[-.](\d{1,2})[-.](\d{4})\s*[-–]\s*(\d{1,2})[-.](\d{1,2})[-.](\d{4})")
RE_DATE_F = re.compile(r"(\d{1,2})[-.](\d{1,2})\.(\d{1,2})\.(\d{4})")
RE_DATE_C = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s*[-–]\s*(\d{1,2})\.(\d{1,2})")
RE_DATE_E = re.compile(r"(\d{1,2})\.(\d{1,2})\s*[-–]\s*(\d{1,2})\.(\d{1,2})")
RE_DATE_D = re.compile(r"(\d{1,2})[-.](\d{1,2})\s*[-–]\s*(\d{1,2})[-.](\d{1,2})")
RE_DATE_B = re.compile(r"(\d{1,2})[-.](\d{1,2})[-.](\d{4})")
RE_DATE_G = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?![\d.])")

RE_RATE_TON = re.compile(r"(\d[\d\s ]*(?:[.,]\d+)?)\s*(?:грн\.?|₴)\s*/\s*(?:т\.?|тн\.?|тонн\w*)", re.I)
RE_RATE_KM = re.compile(r"(\d[\d\s ]*(?:[.,]\d+)?)\s*(?:грн\.?|₴)\s*\.?\s*/\s*(?:км|километр\w*)", re.I)
RE_TOTAL = re.compile(r"(\d[\d\s ]*(?:[.,]\d+)?)\s*(?:грн\.?|₴|евро|€|\$|доллар\w*)", re.I)
RE_EUR = re.compile(r"(евро|€)", re.I)
RE_WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(т\.?|тн\.?|тон[\w'’]*|кг|kg)(?![\w])", re.I)
RE_VOLUME = re.compile(r"(\d+(?:[.,]\d+)?)\s*(м\s?3|м³|м2|м²)\b", re.I)
RE_HEIGHT = re.compile(r"висота[^0-9\n]{0,25}(\d+(?:[.,]\d+)?)", re.I)
RE_LENGTH = re.compile(r"(\d+(?:[.,]\d+)?)\s*м\s*/\s*ldm", re.I)
RE_BARE_NUMBER = re.compile(r"(\d[\d\s ]*(?:[.,]\d+)?)")

RE_ROUTE_ARROW = re.compile(r"\s+[-–]\s+")
RE_ROUTE_TIGHT = re.compile(r"(?<=[А-Яа-яІіЇїЄєҐґA-Za-z0-9])-(?=[А-Яа-яІіЇїЄєҐґA-Za-z0-9])")

MONEY_HINT = re.compile(r"грн|₴|евро|€|\$|%|ставка|оплат|цін|цен[аи]|з\s*пдв|"
                        r"без\s*пдв|фоп|ндс|пдв", re.I)

LABEL_RE = re.compile(
    r"(?i)^\s*(Дата|Місце|Место|Завантаження|Розвантаження|Вивантаження|Вантаж|"
    r"Груз|Тип|Авто|Вес|Вага|Waga|Ładunek|Data|Miejsce|Typ|Об'єм|Объем|"
    r"Обм'єм|Вантажопідйомність|Кількість|Количество|Ціни|Цены|Ставка|Оплата|"
    r"Висота|Довжина|Нав\.|Направление|Напрямок|Контакт|Відправлення|"
    r"Отправление|Получател|Одержувач|Відправник|Заказчик|Замовник)\b")

PLACE_LINE_RE = re.compile(r"^(.+?)\s*\(([^)]+)\)$")

STOP_LEFT = {
    "термін", "список", "будь", "заповніть", "заявку", "очистка", "таможенная",
    "поиск", "web", "веб", "сайт", "адрес", "маршрут", "вантаж", "груз",
    "загрузка", "выгрузка", "погрузка", "откуда", "куда", "напрямок",
    "направление", "дополнительно", "логист", "замовник", "заказчик",
    "грузоподъемность", "вантажопідйомність", "компания", "компанія",
    "потрібно", "потрібні", "нужно", "требуються", "шукаємо", "ищем",
    "іщем", "шукаємо", "набираємо", "підробіток", "потрібні", "чекаємо",
}

PURE_LABELS = {
    "дата", "вантаж", "груз", "оплата", "ціни", "цены", "авто", "тип авто",
    "тип машини", "тип машины", "вага", "вес", "об'єм", "объем", "тип",
    "розвантаження", "вивантаження", "завантаження", "місце погр",
    "место погр", "місце розгр", "место разгр", "місце загрузки",
    "место загрузки", "дата завантаження", "дата погр", "высока",
}


def _num(text):
    if text is None:
        return None
    t = re.sub(r"[\s ]", "", str(text)).replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def clean(text):
    t = (text or "").replace("\r", "")
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"[*_]{1,3}", "", t)
    for arrow in ("➔️", "➡️", "➤", "→", "⇢", "⇒", "⟶", "❯", "❗"):
        t = t.replace(arrow, " - ")
    t = t.replace("–", "-").replace("—", "-").replace("−", "-")
    t = re.sub("[\U0001F300-\U0001FAFF☀-➿⬀-⯿️]", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{2,}", "\n", t)
    return t.strip()


def split_blocks(text):
    """Делит сообщение на отдельные предложения."""
    raw = text or ""
    if raw.count("🚚") >= 6:
        parts = [p for p in re.split(r"🚚{2,}", raw) if p.strip()]
        if len(parts) > 1:
            return parts
    numbered = [m.start() for m in re.finditer(r"(?m)^\s*\d{1,2}\.\s+", raw)]
    if len(numbered) >= 2:
        return [raw[start:(numbered[i + 1] if i + 1 < len(numbered) else len(raw))]
                for i, start in enumerate(numbered)]
    headers = [m.start() for m in re.finditer(r"(?m)^\s*Завантаження\s*$", raw)]
    if len(headers) >= 2:
        return [raw[start:(headers[i + 1] if i + 1 < len(headers) else len(raw))]
                for i, start in enumerate(headers)]
    dated = [m.start() for m in re.finditer(r"(?m)^\s*\*+\s*\d{1,2}[.\-]\d{1,2}", raw)]
    if len(dated) >= 2:
        return [raw[start:(dated[i + 1] if i + 1 < len(dated) else len(raw))]
                for i, start in enumerate(dated)]
    return [raw]


def _parse_dates(text, today):
    def mk(day, month, year=None):
        y = year or today.year
        try:
            d = datetime(y, int(month), int(day)).date()
        except ValueError:
            return None
        if year is None:
            delta = (d - today).days
            if delta > 120:
                d = d.replace(year=y - 1)
            elif delta < -120:
                d = d.replace(year=y + 1)
        return d

    m = RE_DATE_A.search(text)
    if m:
        d1 = mk(m.group(1), m.group(2), int(m.group(3)))
        d2 = mk(m.group(4), m.group(5), int(m.group(6)))
        return d1, d2 or d1, m.group(0)
    m = RE_DATE_F.search(text)
    if m:
        d1 = mk(m.group(1), m.group(3), int(m.group(4)))
        d2 = mk(m.group(2), m.group(3), int(m.group(4)))
        return d1, d2 or d1, m.group(0)
    m = RE_DATE_C.search(text)
    if m:
        d1 = mk(m.group(1), m.group(2), int(m.group(3)))
        d2 = mk(m.group(4), m.group(5))
        return d1, d2 or d1, m.group(0)
    m = RE_DATE_E.search(text)
    if m:
        d1 = mk(m.group(1), m.group(2))
        d2 = mk(m.group(3), m.group(4))
        return d1, d2 or d1, m.group(0)
    m = RE_DATE_D.search(text)
    if m:
        d1 = mk(m.group(1), m.group(2))
        d2 = mk(m.group(3), m.group(4))
        return d1, d2 or d1, m.group(0)
    m = RE_DATE_B.search(text)
    if m:
        d = mk(m.group(1), m.group(2), int(m.group(3)))
        return d, d, m.group(0)
    m = RE_DATE_G.search(text)
    if m:
        d = mk(m.group(1), m.group(2))
        return d, d, m.group(0)
    return None, None, ""


def split_route(line):
    norm = re.sub(r"(?<=[^\s\-])-\s+", " - ", line)
    parts = [p.strip() for p in RE_ROUTE_ARROW.split(norm) if p.strip()]
    if len(parts) >= 2:
        if len(parts) == 2:
            return parts[0], parts[1]
        # круговой маршрут «Рені - Умань - Рені» — берём первую часть
        if parts[0].lower() == parts[-1].lower():
            return parts[0], parts[1]
        if "," in parts[0] or ROUTE_HINT.search(parts[0]):
            return parts[0], " - ".join(parts[1:])
        return parts[0], " - ".join(parts[1:])
    tight = [p.strip() for p in RE_ROUTE_TIGHT.split(norm) if p.strip()]
    if len(tight) == 2 and len(tight[1]) >= 4 and tight[1][:1].isupper():
        # «Івано-Франківська обл» — это название области, а не маршрут
        if re.search(r"(?i)область|обл\.?$|обл\b", tight[1]):
            return None, None
        return tight[0], tight[1]
    if len(tight) >= 3:
        right = tight[-1]
        if len(right) >= 4 and right[:1].isupper():
            return "-".join(tight[:-1]), right
    return None, None


ROUTE_HINT = re.compile(r"область|обл\.?|район|р-н|смт|село|село|с\.\s|м\.\s|"
                        r"province|voivodeship|oblast|ralyun|громада", re.I)


def is_route_line(line):
    if not line or len(line) > 140:
        return False
    if LABEL_RE.match(line):
        return False
    if "(" in line or ")" in line:
        return False
    if MONEY_HINT.search(line):
        return False
    if "http" in line.lower():
        return False
    if not re.search(r"[А-Яа-яІіЇїЄєҐґA-Za-z]", line):
        return False
    if " - " in line:
        left, right = split_route(line)
    elif RE_ROUTE_TIGHT.search(line):
        left, right = split_route(line)
    else:
        return False
    if not left or not right:
        return False
    if left.split()[0].lower().strip(":,") in STOP_LEFT:
        return False
    if re.search(r"\d{1,2}[.\-/]\d{1,2}", left) or re.search(r"\d{4}", left):
        return False
    if right.endswith(":") or len(right.split()) > 5:
        return False
    if right[:1].isdigit():
        return False
    return True


def country_code(text):
    low = (text or "").lower()
    for name, code in COUNTRIES.items():
        if name and name.strip() in low:
            return code
    return None


def _pay_types(text):
    low = text.lower()
    out = []
    for name, keys in PAY_TYPES:
        if any(k in low for k in keys):
            if name not in out:
                out.append(name)
    return out


def _transport_type(line):
    low = line.lower()
    for word in TRANSPORT_WORDS:
        if word in low:
            return line.strip() if len(line) <= 45 else word
    return None


def _weigh_place(text):
    low = text.lower()
    if "вагова" in low:
        if "місц" in low or "по месцях" in low:
            return "на місці"
        if "кордон" in low:
            return "за кордоном"
        if "пути" in low or "шляху" in low:
            return "по пути"
        return "так"
    if "замітнення на місці" in low or "замитнення на місці" in low:
        return "замітнення на місці"
    if "мо по місцях" in low:
        return "МО по місцях"
    if "розмитнення" in low:
        return "розмитнення"
    return None


def _label_value(line, labels):
    for lab in labels:
        m = re.match(r"(?i)^\s*" + lab + r"\s*[:\-–]\s*(.+)$", line)
        if m:
            return m.group(1).strip()
    return None


def _empty_offer():
    return {
        "kind": "cargo",
        "origin": "", "destination": "", "route_raw": "", "direction": "",
        "date_from": None, "date_to": None, "date_text": "",
        "pay_total": None, "pay_currency": "UAH", "pay_per_ton": None,
        "pay_per_km": None, "pay_types": [],
        "origin_region": "", "destination_region": "",
        "cargo": "", "weight_t": None, "tons_total": None, "volume_m3": None,
        "transport": "", "height": None, "length": None, "weigh": None,
        "contacts": [], "links": [], "extra": [],
        "vehicles": None, "capacity_t": None,
    }


def _extra(leftovers):
    """Только осмысленные остатки: без ссылок и служебных строк."""
    out = []
    for line in leftovers:
        low = line.lower()
        if low in PURE_LABELS or "http" in low:
            continue
        if "контакт" in low or "заказчик" in low or "замовник" in low:
            continue
        if low.startswith(("подписатися", "підписатися", "подпишись", "подпис")):
            continue
        if len(line) < 4 or len(line) > 140:
            continue
        out.append(line[:120])
    return out[:4]


def _parse_segment(lines, ctx):
    offer = _empty_offer()
    used = set()
    places = []
    route = None
    leftovers = []

    for idx, line in enumerate(lines):
        if idx in used:
            continue
        low = line.lower()

        # свободный транспорт
        if "дислокації" in low or "дислокации" in low:
            offer["kind"] = "transport"
            val = _label_value(line, [r"(?:Місце|Место)\s+дислокації"])
            if val:
                offer["origin"] = val
            used.add(idx)
            continue
        if low.startswith(("напрямок", "направление")):
            val = _label_value(line, [r"Напрямок", r"Направление"])
            if val:
                offer["direction"] = val
            used.add(idx)
            continue
        if "готовності" in low or "готовности" in low:
            val = _label_value(line, [r"Дата готовності", r"Дата готовности"])
            if val:
                d1, d2, raw = _parse_dates(val, ctx["today"])
                if d1:
                    offer["date_from"] = d1.isoformat()
                    offer["date_to"] = (d2 or d1).isoformat()
                    offer["date_text"] = raw or val
            used.add(idx)
            continue
        if "кількість авто" in low or "количество авто" in low:
            val = _label_value(line, [r"Кількість авто", r"Количество авто"])
            if val:
                offer["vehicles"] = int(_num(val) or 0) or None
            used.add(idx)
            continue
        if "вантажопідйомність" in low or "грузоподъемность" in low:
            val = _label_value(line, [r"Вантажопідйомність", r"Грузоподъемность"])
            if val:
                offer["capacity_t"] = _num(val)
            used.add(idx)
            continue

        # дата
        if "дата" in low or "data " in low:
            val = _label_value(line, [r"Дата\s+завантаження", r"Дата\s+погр\.?",
                                      r"Data\s+zał\.?", r"Дата", r"Дата\s+готовності"])
            if not val and re.fullmatch(r"(?i)\s*да[тат][аa]\s+\w+", line):
                nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
                val = nxt.strip() or None
                if val:
                    used.add(idx + 1)
            if val:
                d1, d2, raw = _parse_dates(val, ctx["today"])
                if d1:
                    offer["date_from"] = d1.isoformat()
                    offer["date_to"] = (d2 or d1).isoformat()
                    offer["date_text"] = raw or val
                    used.add(idx)
                    continue
            if re.search(r"\d{1,2}\.\d{1,2}", line):
                d1, d2, raw = _parse_dates(line, ctx["today"])
                if d1:
                    offer["date_from"] = d1.isoformat()
                    offer["date_to"] = (d2 or d1).isoformat()
                    offer["date_text"] = raw
                    used.add(idx)
                    continue
        if re.fullmatch(r"\d{1,2}[.\-/]\d{1,2}([.\-/]\d{2,4})?", line.strip()):
            d1, d2, raw = _parse_dates(line, ctx["today"])
            if d1:
                offer["date_from"] = d1.isoformat()
                offer["date_to"] = (d2 or d1).isoformat()
                offer["date_text"] = raw
                used.add(idx)
                continue

        # места по подписям
        val = _label_value(line, [r"(?:Місце|Место)\s+погр\.?", r"Miejsce\s+zał\.?",
                                  r"(?:Місце|Место)\s+загрузки",
                                  r"Адрес\s+загрузки", r"Пункт\s+загрузки",
                                  r"Откуда"])
        if val:
            offer["origin"] = val
            used.add(idx)
            continue
        val = _label_value(line, [r"(?:Розвантаження|Вивантаження)", r"Miejsce\s+rozł\.?",
                                  r"(?:Місце|Место)\s+(?:розгр|разгр|выгрузки)\.?",
                                  r"Куда"])
        if val:
            offer["destination"] = val
            used.add(idx)
            continue

        # груз
        val = _label_value(line, [r"Вантаж", r"Груз", r"Ładunek", r"Товар"])
        if val:
            offer["cargo"] = val[:90]
            used.add(idx)
            continue
        if low.startswith(("вантаж", "груз", "ładunek")):
            nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
            plain = re.fullmatch(r"[\d\s.,]+\s*(т\.?|тн\.?|тонн\w*|м\s?3|м³)?", nxt or "")
            if nxt and not plain and not LABEL_RE.match(nxt) \
                    and not re.fullmatch(r"\d{1,2}[.\-/]\d{1,2}.*", nxt) \
                    and not _transport_type(nxt):
                offer["cargo"] = nxt[:90]
                used.add(idx)
                used.add(idx + 1)
                continue

        # транспорт
        val = _label_value(line, [r"Тип\s+авто", r"Тип\s+машини", r"Тип\s+машины",
                                  r"Тип\s+транспорту", r"Typ\s+pojazdu", r"Авто"])
        if val:
            offer["transport"] = val[:60]
            used.add(idx)
            continue

        # габариты
        m = RE_HEIGHT.search(line)
        if m:
            offer["height"] = _num(m.group(1))
            used.add(idx)
            continue
        m = RE_LENGTH.search(line)
        if m:
            offer["length"] = _num(m.group(1))
            used.add(idx)
            continue

        # объём
        m = RE_VOLUME.search(line)
        if m:
            offer["volume_m3"] = _num(m.group(1))
            used.add(idx)
            continue

        # вес
        m = RE_WEIGHT.search(line)
        if m:
            val = _num(m.group(1))
            unit = m.group(2).lower()
            if unit.startswith(("кг", "kg")) and val:
                val = val / 1000.0
            if offer["weight_t"] is None:
                offer["weight_t"] = val
            elif val and val >= 100:
                offer["tons_total"] = val
            if not LABEL_RE.match(line) and not offer["cargo"]:
                head = line[:m.start()].strip(" ,-")
                if head:
                    head = re.split(r"\s+[-]\s+", head)[0].strip(" ,-")
                    if 2 < len(head) <= 45:
                        offer["cargo"] = head
            used.add(idx)
            continue

        # оплата
        m = RE_RATE_KM.search(line)
        if m:
            offer["pay_per_km"] = _num(m.group(1))
            used.add(idx)
            continue
        m = RE_RATE_TON.search(line)
        if m:
            offer["pay_per_ton"] = _num(m.group(1))
            used.add(idx)
            continue
        m = RE_TOTAL.search(line)
        if m:
            if offer["pay_total"] is None:
                offer["pay_total"] = _num(m.group(1))
                offer["pay_currency"] = "EUR" if RE_EUR.search(line) else "UAH"
            used.add(idx)
            continue
        if "ставка" in low or "оплата" in low or "ціна" in low or "цена" in low:
            if not RE_TOTAL.search(line) and not RE_RATE_TON.search(line) \
                    and not RE_RATE_KM.search(line):
                num = RE_BARE_NUMBER.search(line)
                value = _num(num.group(1)) if num else None
                if value is not None:
                    if value < 8000:
                        offer["pay_per_ton"] = value
                    else:
                        offer["pay_total"] = value
            used.add(idx)
            continue

        # взвешивание
        weigh = _weigh_place(line)
        if weigh:
            offer["weigh"] = weigh
            used.add(idx)
            continue

        # маршрут
        if is_route_line(line):
            left, right = split_route(line)
            if left and right:
                route = (left, right)
                for ph in PHONE_RE.findall(line):
                    norm = re.sub(r"[^\d+]", "", ph)
                    if len(norm.replace("+", "")) >= 9 and norm not in offer["contacts"]:
                        offer["contacts"].append(norm)
                used.add(idx)
                continue

        # контакты
        phones = PHONE_RE.findall(line)
        if phones:
            for ph in phones:
                norm = re.sub(r"[^\d+]", "", ph)
                if len(norm.replace("+", "")) >= 9 and norm not in offer["contacts"]:
                    offer["contacts"].append(norm)
            m = NAME_AFTER_PHONE.search(line)
            if m:
                name = m.group(2)
                if name not in offer["contacts"]:
                    offer["contacts"].append(name)
            used.add(idx)
            continue

        # «Місто (Область)»
        m = PLACE_LINE_RE.match(line)
        if m and not MONEY_HINT.search(line):
            places.append((m.group(1).strip(), m.group(2).strip()))
            used.add(idx)
            continue

        # "Соняшник - 1 а/м Самоскид"
        if " - " in line and not MONEY_HINT.search(line):
            left, right = [x.strip() for x in line.split(" - ", 1)]
            right_t = _transport_type(right)
            if right_t and not offer["cargo"]:
                offer["cargo"] = left[:60]
                offer["transport"] = right_t[:60]
                used.add(idx)
                continue

        # транспорт одной строкой
        if not RE_WEIGHT.search(line):
            tt = _transport_type(line)
            if tt and len(line) <= 45:
                offer["transport"] = tt[:60]
                used.add(idx)
                continue

        leftovers.append(line)

    # места вида "Вінниця (Вінницька обл.)"
    if route:
        offer["origin"] = offer["origin"] or route[0]
        offer["destination"] = offer["destination"] or route[1]
    if not offer["origin"] and places:
        offer["origin"] = places[0][0]
        offer["origin_region"] = places[0][1]
    if not offer["destination"] and len(places) > 1:
        offer["destination"] = places[1][0]
        offer["destination_region"] = places[1][1]
    offer["origin"] = re.sub(r"^[^0-9A-Za-zА-Яа-яІіЇїЄєҐґ]+", "",
                             (offer["origin"] or "").strip(" ,-")).strip(" ,-")
    offer["destination"] = re.sub(r"^[^0-9A-Za-zА-Яа-яІіЇїЄєҐґ]+", "",
                                  (offer["destination"] or "").strip(" ,-")).strip(" ,-")
    if offer["cargo"]:
        offer["cargo"] = re.sub(r"\s+до\b.*$", "", offer["cargo"]).strip()[:90]

    if offer["kind"] == "transport":
        if not offer["origin"]:
            return []
        offer["extra"] = _extra(leftovers)
        return [_finish(offer, ctx, "\n".join(lines))]

    if not offer["origin"] or not offer["destination"]:
        return []
    offer["route_raw"] = f"{offer['origin']} - {offer['destination']}"
    offer["extra"] = _extra(leftovers)
    return [_finish(offer, ctx, "\n".join(lines))]


def _finish(offer, ctx, seg_text):
    if not offer["pay_types"]:
        offer["pay_types"] = _pay_types(seg_text)
    if not offer["weigh"]:
        offer["weigh"] = _weigh_place(seg_text)
    if offer["pay_total"] is None and offer["pay_per_ton"] and offer["weight_t"] \
            and offer["pay_per_ton"] >= 100:
        offer["pay_total"] = offer["pay_per_ton"] * offer["weight_t"]
    for ln in [l for l in LINK_RE.findall(seg_text) if "t.me/" not in l][:2]:
        if ln not in offer["links"]:
            offer["links"].append(ln)
    if offer["date_from"] is None and ctx.get("ts"):
        offer["date_from"] = ctx["ts"].date().isoformat()
        offer["date_to"] = offer["date_from"]
        offer["date_text"] = offer["date_text"] or "пост"
    offer["id"] = f"{ctx.get('chat', '')}-{ctx.get('mid', '')}-{len(ctx.get('seq', []))}"
    return offer


def _contacts_in(lines):
    """Телефоны и имена из строк."""
    contacts = []
    for line in lines:
        for ph in PHONE_RE.findall(line):
            norm = re.sub(r"[^\d+]", "", ph)
            if len(norm.replace("+", "")) >= 9 and norm not in contacts:
                contacts.append(norm)
        m = NAME_AFTER_PHONE.search(line)
        if m:
            name = m.group(2)
            if name not in contacts:
                contacts.append(name)
    return contacts


def parse_block(block, ctx):
    """Один блок сообщения → список предложений."""
    lines = [ln.strip() for ln in clean(block).split("\n") if ln.strip()]
    if not lines:
        return []
    route_idx = [i for i, ln in enumerate(lines) if is_route_line(ln)]
    segments = []
    head = []
    if len(route_idx) >= 2:
        head = lines[:route_idx[0]]
        for k, start in enumerate(route_idx):
            end = route_idx[k + 1] if k + 1 < len(route_idx) else len(lines)
            seg = lines[start:end]
            if k == 0 and head:
                seg = head + seg
            segments.append(seg)
    else:
        segments = [lines]

    # Телефон в шапке сообщения — общий для всех маршрутов этого сообщения.
    shared = _contacts_in(head)

    out = []
    for seg in segments:
        try:
            offers = _parse_segment(seg, ctx)
        except Exception:
            continue
        for offer in offers:
            for contact in shared:
                if contact not in offer["contacts"]:
                    offer["contacts"].append(contact)
        out.extend(offers)
    return out


def parse_message(text, chat, chat_title, ts, mid=""):
    """Сообщение → список предложений."""
    today = ts.date() if hasattr(ts, "date") else datetime.utcnow().date()
    ctx = {"chat": chat, "chat_title": chat_title, "ts": ts, "mid": mid, "today": today}
    out = []
    for block in split_blocks(text):
        offers = parse_block(block, ctx)
        for i, offer in enumerate(offers):
            offer["chat"] = chat
            offer["chat_title"] = chat_title
            offer["mid"] = str(mid or "")
            offer["ts"] = ts.strftime("%Y-%m-%d %H:%M") if hasattr(ts, "strftime") else str(ts)
            offer["id"] = f"{chat}-{mid}-{i}"
            out.append(offer)
    return out


TRANSPORT_ADS = re.compile(
    r"(?i)вільн\w*\s+транспорт|вольн\w*\s+транспорт|free\s*transport|"
    r"потрібн\w*\s+(машин\w*|водител\w*|транспорт)|"
    r"пошук\w*\s+(машин\w*|транспорт\w*|водител\w*)|"
    r"шукаємо\s+(машин\w*|водител\w*|транспорт\w*)|"
    r"потрібен\s+(водій|водитель)|потрібні\s+машини")


def is_transport_ad(offer):
    """Объявление о свободном транспорте (ищем машину/водителя), а не о грузе."""
    if offer.get("kind") == "transport":
        return True
    hay = " ".join([
        offer.get("origin") or "", offer.get("destination") or "",
        offer.get("direction") or "", offer.get("cargo") or "",
        " ".join(offer.get("extra") or []),
    ])
    return bool(TRANSPORT_ADS.search(hay))


def has_route_info(offer):
    """Есть ли в предложении хоть какие-то данные.

    Карточка с настоящим маршрутом остаётся даже если груз и ставка не
    указаны — такие маршруты тоже нужны (и их видно на карте).
    """
    kind = offer.get("kind") or "cargo"
    origin = offer.get("origin") or ""
    destination = offer.get("destination") or ""
    if transport_cities.is_placeholder_place(origin):
        return False
    if kind != "transport" and transport_cities.is_placeholder_place(destination):
        return False
    if kind == "transport":
        return bool((offer.get("direction") or "").strip()
                    or offer.get("pay_total") or offer.get("pay_per_ton")
                    or offer.get("pay_per_km"))
    if not destination.strip():
        return False
    if any([
        offer.get("cargo"), offer.get("weight_t"), offer.get("tons_total"),
        offer.get("volume_m3"), offer.get("transport"), offer.get("pay_total"),
        offer.get("pay_per_ton"), offer.get("pay_per_km"), offer.get("height"),
        offer.get("length"), offer.get("contacts"), offer.get("extra"),
    ]):
        return True
    # данных нет — оставляем только если маршрут выглядит настоящим
    return _looks_like_place(origin) and _looks_like_place(destination)


def _looks_like_place(text):
    """Похоже ли на название населённого пункта, а не на подпись."""
    value = (text or "").strip()
    if len(value) < 4:
        return False
    if " - " in value or "→" in value:
        return False
    return not transport_cities.is_placeholder_place(value)
