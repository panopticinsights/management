# -*- coding: utf-8 -*-
"""Удаление дублей: один и тот же груз, опубликованный в нескольких чатах.

Чаты-зеркала (@vantazhni_perevezennya_ua и @gruzoperevozki_ukraina) печатают
одни и те же заявки, поэтому в ленте они видны дважды-трижды.

Дублем считаем совпадение маршрута, груза, даты и ставки. Если у двух
карточек в группе РАЗНЫЕ телефоны — это разные предложения, их не склеиваем.
Склеивая, берём самую полную карточку и добавляем к ней телефоны и ссылки
из остальных.
"""

CONTACTS = "contacts"
LINKS = "links"
EXTRA = "extra"


def _norm(text):
    return " ".join(str(text or "").lower().split())


def dup_key(offer):
    """Ключ содержимого предложения (без телефона)."""
    return (
        _norm(offer.get("origin")),
        _norm(offer.get("destination")),
        _norm(offer.get("date_from")),
        _norm(offer.get("cargo")),
        offer.get("weight_t"),
        offer.get("volume_m3"),
        _norm(offer.get("transport")),
        offer.get("pay_total"),
        offer.get("pay_per_ton"),
        offer.get("pay_per_km"),
    )


def _phones(offer):
    return tuple(sorted(str(c) for c in (offer.get(CONTACTS) or [])))


def _score(offer):
    """Насколько карточка полная."""
    score = 0
    if offer.get(CONTACTS):
        score += 3
    if offer.get("pay_total") or offer.get("pay_per_ton") or offer.get("pay_per_km"):
        score += 2
    if offer.get("cargo"):
        score += 2
    if offer.get("weight_t"):
        score += 1
    if offer.get("volume_m3"):
        score += 1
    if offer.get("date_from"):
        score += 1
    if offer.get("post_url"):
        score += 1
    score += len(offer.get(LINKS) or []) * 0.5
    score += len(offer.get(EXTRA) or []) * 0.5
    return score


def _merge(items):
    """Оставляем самую полную карточку и дополняем её телефонами и ссылками."""
    best = max(items, key=lambda o: (_score(o), o.get("ts") or "", o.get("id") or ""))
    merged = dict(best)
    for field in (CONTACTS, LINKS):
        values = []
        for item in items:
            for value in (item.get(field) or []):
                if value not in values:
                    values.append(value)
        merged[field] = values
    extra = []
    for item in items:
        for value in (item.get(EXTRA) or []):
            if value not in extra:
                extra.append(value)
    merged[EXTRA] = extra[:6]
    merged["dup_count"] = len(items)
    # самая свежая публикация из группы
    merged["ts"] = max((o.get("ts") or "") for o in items)
    return merged


def dedupe_offers(offers):
    """Возвращает список без дублей, отсортированный по свежести."""
    groups = {}
    for offer in offers:
        groups.setdefault(dup_key(offer), []).append(offer)
    out = []
    for items in groups.values():
        if len(items) == 1:
            out.append(items[0])
            continue
        phones = {_phones(i) for i in items}
        if len(phones) > 1:
            # разные контакты — разные предложения, оставляем как есть
            out.extend(items)
            continue
        out.append(_merge(items))
    out.sort(key=lambda o: o.get("ts") or "", reverse=True)
    return out
