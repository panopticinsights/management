# -*- coding: utf-8 -*-
"""Фильтр по типу кузова: бочка/зерновой (ставка ₴/т), тент, цельномет…

Синонимы записаны «стемами»: к ним подставляются окончания
(цистерн → цистернах, самоскид → самоскидів).
"""
import re

# (id, название, пояснение, синонимы через "|")
BODY_TABLE = [
    ("bulk", "Бочка/зерновой", "ставка ₴/т",
     "цистерн|автоцистерн|нафтовоз|водовоз|молоковоз|хімовоз|химовоз|"
     "спиртовоз|безцовоз|бочк|зерновоз|самоскид|самосвал|хлібн|хлебн|"
     "щеповоз|шерловоз"),
    ("tent", "Тент", "бортовой с тентом", "тент|брезент|бортов|намет|curtain"),
]

# Коротким стемам — меньше хвост, иначе «реф» поймал бы «реферат».
SUFFIX_MAX = 4


def _norm(text):
    t = (text or "").lower().replace("ё", "е")
    t = re.sub(r"[^\w]+", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


def _stem_in(words, stem):
    tail = 3 if len(stem) <= 5 else SUFFIX_MAX
    limit = len(stem) + tail
    for word in words:
        if word.startswith(stem) and len(word) <= limit:
            return True
    return False


def _build():
    out = []
    for cid, name, note, aliases in BODY_TABLE:
        words = set()
        for part in aliases.split("|"):
            word = _norm(part)
            if word:
                words.add(word)
        out.append({"id": cid, "name": name, "note": note, "aliases": sorted(words)})
    return out


BODIES = _build()
BODY_BY_ID = {b["id"]: b for b in BODIES}

_INDEX = []
for _body in BODIES:
    for _alias in _body["aliases"]:
        _INDEX.append((_alias, _body))
_INDEX.sort(key=lambda pair: -len(pair[0]))


def body_list():
    """Список типов кузова для интерфейса."""
    return [{"id": b["id"], "name": b["name"], "note": b["note"]} for b in BODIES]


def match_body(text):
    """Тип кузова по тексту (id) или '' — не распознан."""
    norm = _norm(text)
    if not norm:
        return ""
    words = norm.split(" ")
    for alias, body in _INDEX:
        if _stem_in(words, alias):
            return body["id"]
    return ""


def match_offer(offer):
    """Тип кузова по предложению: тип машины, груз и доп. строки."""
    text = " ".join([
        offer.get("transport") or "",
        offer.get("cargo") or "",
        " ".join(offer.get("extra") or []),
    ])
    return match_body(text)
