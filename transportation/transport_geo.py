# -*- coding: utf-8 -*-
"""Геокодирование точек маршрута через OpenStreetMap Nominatim + кэш."""
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import config
import transport_cities

COUNTRY_CODES = {
    "україна": "ua", "украина": "ua", "росія": "ru", "россия": "ru", "рф": "ru",
    "польща": "pl", "польша": "pl", "білорусь": "by", "беларусь": "by",
    "молдова": "md", "турція": "tr", "турция": "tr", "румунія": "ro",
    "румыния": "ro", "узбекистан": "uz", "казахстан": "kz", "грузія": "ge",
    "німеччина": "de", "германия": "de", "нідерланди": "nl", "бельгія": "be",
    "чехія": "cz", "угорщина": "hu", "італія": "it", "іспанія": "es",
    "франція": "fr", "греція": "gr", "китай": "cn", "вʼєтнам": "vn",
    "в'єтнам": "vn", "індія": "in", "індонезія": "id", "сша": "us",
    "канада": "ca", "мексика": "mx", "японія": "jp", "австралія": "au",
    "нова зеландія": "nz", "швеція": "se", "норвегія": "no", "фінляндія": "fi",
    "данія": "dk", "австрія": "at", "швейцарія": "ch", "словачина": "sk",
    "литва": "lt", "латвія": "lv", "естонія": "ee", "вірменія": "am",
    "азербайджан": "az", "киргизстан": "kg", "киргизія": "kg",
    "таджикистан": "tj", "туркменістан": "tm", "єгипет": "eg", "марокко": "ma",
    "алжир": "dz", "туніс": "tn", "түніс": "tn", "саудівська аравія": "sa",
    "оае": "ae", "ізраїль": "il", "ірак": "iq", "іран": "ir", "сирія": "sy",
    "йорданія": "jo", "бразилія": "br", "аргентина": "ar", "чилі": "cl",
    "перу": "pe", "колумбія": "co", "куба": "cu", "монако": "mc",
}

REGION_WORDS = ("область", "обл", "район", "р-н", "громада", "республіка",
                "край", "области", "регіон", "region", "voivodeship", "oblast",
                "провінція", "штат")

PREFIX_RE = re.compile(
    r"(?i)^\s*(?:м(?:істо|исте|\.)?|с(?:ело|\.)?|смт\.?|селище|смт|село|"
    r"с\.?|м\.|м)\s+")
DIGITS_ONLY = re.compile(r"^[\d\s\-]+$")

_last_call = [0.0]
_requests = [0]


def reset_requests():
    """Сбросить счётчик реальных запросов к Nominatim."""
    _requests[0] = 0


def requests_count():
    """Сколько запросов к Nominatim было реально отправлено."""
    return _requests[0]


def load_cache():
    try:
        return json.loads(config.GEO_CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_cache(cache):
    config.GEO_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.GEO_CACHE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(config.GEO_CACHE_FILE)


def split_place(text, region=""):
    """'Сумська область, Білопільський, Шкуратівка' → ('Шкуратівка', 'Сумська область')."""
    raw = (text or "").strip(" ,-")
    parts = [p.strip(" ,-") for p in raw.split(",") if p.strip(" ,-")]
    if not parts:
        return "", ""
    country = None
    for part in parts:
        low = part.lower()
        for name, code in COUNTRY_CODES.items():
            if low.startswith(name):
                country = (part, code)
                break
        if country:
            break
    if country:
        rest = [p for p in parts if p != country[0]]
        place = rest[0] if rest else country[0]
        return place, country[1]
    place = parts[-1]
    reg = ""
    for part in parts[:-1]:
        low = part.lower()
        if any(w in low for w in REGION_WORDS):
            reg = part
            break
    if not reg and region:
        reg = region.strip(" ,-")
    place = PREFIX_RE.sub("", place).strip(" ,-")
    if DIGITS_ONLY.match(place) and len(parts) > 1:
        place = parts[-2]
        place = PREFIX_RE.sub("", place).strip(" ,-")
    return place, reg


def _query(place, region, country_code):
    bits = [place]
    if region and region.lower() != place.lower():
        bits.append(region)
    query = ", ".join(b for b in bits if b)
    return query


def _lookup(query, country_code):
    """Один запрос к Nominatim."""
    params = {"q": query, "format": "jsonv2", "limit": 1, "addressdetails": 1}
    if country_code:
        params["countrycodes"] = country_code
    else:
        # Страна неизвестна — отдаём предпочтение Украине, чтобы «Орловка»
        # не превратилась в деревню в России.
        params["viewbox"] = config.GEO_VIEWBOX
        params["bounded"] = "0"
    url = config.NOMINATIM + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": config.USER_AGENT, "Accept-Language": "uk,ru,en"})
    wait = 1.1 - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    _requests[0] += 1
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    if not data:
        return None
    return {"lat": float(data[0]["lat"]), "lon": float(data[0]["lon"]),
            "name": data[0].get("display_name", "")[:160]}


def geocode(place, region="", cache=None, country_code=None):
    """Возвращает {'lat','lon','name'} или None. Кэш — dict."""
    cache = cache if cache is not None else load_cache()
    cleaned, reg = split_place(place, region)
    if not cleaned:
        return None
    if not country_code:
        cc = None
        for name, code in COUNTRY_CODES.items():
            if name in (place or "").lower() or name in reg.lower():
                cc = code
                break
        country_code = cc
    key = f"{cleaned}|{reg}|{country_code or ''}"
    if key in cache:
        return cache[key]
    query = _query(cleaned, reg, country_code)
    hit = _lookup(query, country_code)
    if hit and not country_code and not transport_cities.in_ua(hit):
        # Название вроде «Ізмаїл, Галактика»: попробовать целиком,
        # короткое имя могло указать на зарубежный населённый пункт.
        raw = (place or "").strip(" ,-")
        if raw and raw.lower() != cleaned.lower():
            alt = _lookup(raw, None)
            if alt and transport_cities.in_ua(alt):
                hit = alt
    cache[key] = hit
    return hit


def haversine(a, b):
    lat1, lon1 = math.radians(a["lat"]), math.radians(a["lon"])
    lat2, lon2 = math.radians(b["lat"]), math.radians(b["lon"])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def road_distance(origin, dest):
    """Оценка расстояния по дороге: прямое × 1.3."""
    return round(haversine(origin, dest) * 1.3)
