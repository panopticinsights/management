# -*- coding: utf-8 -*-
"""Telegram-бот: выбор своего города, подписка на рассылку новых предложений.

Работает через Bot API (urllib), отдельным потоком внутри приложения.
Подписки лежат в data/transport/subscribers.json.
"""
import hashlib
import hmac
import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from urllib.parse import parse_qsl

import config
import transport_cities

# IDs, которым доступна панель статистики бота
ADMIN_IDS = {8647929305, 200010342}

LOG = []
STATE = {"running": False, "error": "", "username": "", "offset": 0, "sent": 0,
         "subscribers": 0, "menu_url": ""}
WEBAPP_URL = config.BOT_WEBAPP_URL

_lock = threading.Lock()
_pending_city = {}          # chat_id -> ждём название города
_stop = threading.Event()


def log(msg):
    line = f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}"
    print(line, flush=True)
    LOG.append(line)
    del LOG[:-30]


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- Bot API

def api(method, payload=None, timeout=40):
    """Вызов Bot API. Возвращает result или None."""
    if not config.BOT_TOKEN:
        return None
    url = f"https://api.telegram.org/bot{config.BOT_TOKEN}/{method}"
    data = urllib.parse.urlencode(payload or {}, encoding="utf-8").encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": "TransportationMonitor/1.0",
        "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8")[:200]
        except Exception:
            pass
        STATE["error"] = f"{method}: HTTP {exc.code} {detail}"
        return None
    except Exception as exc:
        STATE["error"] = f"{method}: {type(exc).__name__}: {exc}"
        return None
    if not body.get("ok"):
        STATE["error"] = f"{method}: {body.get('description', 'error')}"
        return None
    STATE["error"] = ""
    return body.get("result")


def html_escape(text):
    return (str(text or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def send(chat_id, text, markup=None, silent=True):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": "true"}
    if markup:
        payload["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    if silent:
        payload["disable_notification"] = "true"
    return api("sendMessage", payload)


# ------------------------------------------------------------ подписки

def load_subs():
    try:
        data = json.loads(config.SUBSCRIBERS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    subs = data.get("subs") if isinstance(data, dict) else data
    return subs if isinstance(subs, dict) else {}


def save_subs(subs):
    config.SUBSCRIBERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.SUBSCRIBERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"subs": subs, "updated": utcnow().strftime("%Y-%m-%d %H:%M")},
                               ensure_ascii=False), encoding="utf-8")
    tmp.replace(config.SUBSCRIBERS_FILE)


def record_interaction(chat_id, username=None):
    """Учесть посещение боти пользователем (количество и время последнего)."""
    try:
        with _lock:
            subs = load_subs()
            sub = subs.get(str(chat_id)) or {}
            sub["visits"] = int(sub.get("visits") or 0) + 1
            if username:
                sub["username"] = username
            sub["last_seen"] = utcnow().strftime("%Y-%m-%d %H:%M")
            subs[str(chat_id)] = sub
            save_subs(subs)
    except Exception:
        pass


def is_admin(user):
    return bool(user) and str(user.get("id")) in {str(i) for i in ADMIN_IDS}


def admin_stats():
    """Список подписчиков с городом, числом обращений и последним заходом."""
    out = []
    for chat_id, sub in load_subs().items():
        city = subscriber_city(sub)
        out.append({
            "chat_id": str(chat_id),
            "username": sub.get("username") or "",
            "city": (city or {}).get("name") or sub.get("city_title") or "",
            "visits": int(sub.get("visits") or sub.get("interactions") or 0),
            "last_seen": sub.get("last_seen") or "",
            "created": sub.get("created") or "",
        })
    out.sort(key=lambda x: (x["last_seen"] or ""), reverse=True)
    return out


def admin_message(chat_id, text):
    """Отправить сообщение подписчику от имени бота."""
    try:
        return send(int(chat_id), html_escape(text))
    except Exception:
        return None


def subscriber_city(sub):
    return transport_cities.AREA_BY_ID.get((sub or {}).get("city"))


def subscribe(chat_id, city_id):
    """Подписать чат на область (областной центр)."""
    city = transport_cities.AREA_BY_ID.get(city_id)
    if not city:
        return ("Такого города нет в списке. Выберите город кнопкой ниже.", False)
    with _lock:
        subs = load_subs()
        old = subs.get(str(chat_id)) or {}
        subs[str(chat_id)] = {
            "city": city["id"],
            "city_title": city["name"],
            "created": old.get("created") or utcnow().strftime("%Y-%m-%d %H:%M"),
            "sent": old.get("sent") or [],
            "username": old.get("username") or "",
            "visits": int(old.get("visits") or old.get("interactions") or 0),
            "last_seen": old.get("last_seen") or "",
        }
        save_subs(subs)
    _pending_city.pop(chat_id, None)
    return (f"✅ Подписка на <b>{html_escape(city['name'])}</b> оформлена.\n"
            f"Буду присылать груз, который отправляется из этого города "
            f"и его области.\n"
            f"Отписаться: /stop", True)


def unsubscribe(chat_id):
    with _lock:
        subs = load_subs()
        removed = subs.pop(str(chat_id), None)
        save_subs(subs)
    _pending_city.pop(chat_id, None)
    if removed:
        return "🔕 Отписался. Чтобы вернуться — /start."
    return "Подписки не было. Начать: /start"


def city_matches_offer(offer, city):
    """Подходит ли предложение под подписку.

    Подписка на город — это груз, который ОТПРАВЛЯЕТСЯ из него.
    Назначение (куда везут) не интересует.
    """
    if offer.get("origin_area"):
        return offer["origin_area"] == city["id"]
    # область отправки не определена — ищем по тексту места отправки
    text = transport_cities._norm(" ".join([
        offer.get("origin") or "", offer.get("origin_region") or "",
    ]))
    if not text:
        return False
    area = transport_cities.area_of_text(text)
    if area:
        return area["id"] == city["id"]
    for found in transport_cities.match_cities(text):
        area = transport_cities.area_of_city(found)
        if area:
            return area["id"] == city["id"]
    return any(transport_cities._word_in(text, alias) for alias in city["aliases"])


# ------------------------------------------------------------- сообщения

def offer_text(offer):
    """Карточка предложения для сообщения в Telegram."""
    origin = html_escape(offer.get("origin") or "—")
    dest = html_escape(offer.get("destination") or "—")
    lines = [f"🚛 <b>{origin} → {dest}</b>"]
    if offer.get("date_from"):
        lines.append(f"📅 Отгрузка: {offer['date_from']}")
    if offer.get("pay_per_ton"):
        line = f"💰 {offer['pay_per_ton']:g} ₴/т"
        if offer.get("weight_t"):
            line += f" · ≈ {offer['pay_per_ton'] * offer['weight_t']:,.0f} ₴"
        lines.append(line)
    elif offer.get("pay_total"):
        lines.append(f"💰 {offer['pay_total']:,.0f} ₴")
    if offer.get("pay_per_km"):
        lines.append(f"🛣 {offer['pay_per_km']:g} ₴/км")
    cargo = []
    if offer.get("cargo"):
        cargo.append(html_escape(offer["cargo"]))
    if offer.get("weight_t"):
        cargo.append(f"{offer['weight_t']:g} т")
    if offer.get("transport"):
        cargo.append(html_escape(offer["transport"]))
    if cargo:
        lines.append("📦 " + " · ".join(cargo))
    if offer.get("distance_km"):
        lines.append(f"📍 ≈ {offer['distance_km']} км")
    contacts = [c for c in (offer.get("contacts") or []) if str(c).startswith("+")]
    if contacts:
        lines.append("📞 " + ", ".join(html_escape(c) for c in contacts[:2]))
    link = offer.get("post_url")
    if link:
        lines.append(f'🔗 <a href="{link}">открыть пост в Telegram</a>')
    return "\n".join(lines)


def webapp_url():
    """Адрес мини-приложения (может меняться при переподъёме туннеля)."""
    return WEBAPP_URL or config.BOT_WEBAPP_URL


def set_webapp_url(url):
    global WEBAPP_URL
    if url:
        WEBAPP_URL = url


def mini_button():
    """Кнопка мини-приложения. Telegram требует HTTPS для web_app,
    поэтому с локальным адресом это обычная ссылка."""
    url = webapp_url()
    if url.startswith("https://"):
        return {"text": "📋 Все карточки", "web_app": {"url": url}}
    return {"text": "📋 Все карточки", "url": url}


def admin_button():
    """Кнопка панели статистики бота (только для ADMIN_IDS)."""
    url = webapp_url()
    url = url.replace("/mini", "/admin") if "/mini" in url else url.rstrip("/") + "/admin"
    if url.startswith("https://"):
        return {"text": "📊 Статистика бота", "web_app": {"url": url}}
    return {"text": "📊 Статистика бота", "url": url}


def offer_keyboard():
    return {"inline_keyboard": [[mini_button()]]}


# ------------------------------------------------------------- клавиатуры

POPULAR = ["kyiv", "odesa", "lviv", "dnipro", "kharkiv", "zaporizhzhia",
           "vinnytsia", "mykolaiv", "kropyvnytskyi", "poltava", "ternopil",
           "uzhorod"]


def city_keyboard(page=0, per_page=12):
    """Клавиатура выбора области: популярные + постранично остальные."""
    areas = transport_cities.AREAS
    rows = []
    popular = [a for a in areas if a["id"] in POPULAR]
    if page == 0:
        for i in range(0, len(popular), 3):
            rows.append([{"text": a["name"], "callback_data": f"city:{a['id']}"}
                         for a in popular[i:i + 3]])
        rows.append([{"text": "✏️ Ввести другой город",
                      "callback_data": "city:?"}])
    else:
        others = [a for a in areas if a["id"] not in POPULAR]
        start = (page - 1) * per_page
        chunk = others[start:start + per_page]
        for i in range(0, len(chunk), 2):
            rows.append([{"text": a["name"], "callback_data": f"city:{a['id']}"}
                         for a in chunk[i:i + 2]])
    nav = []
    if page > 1:
        nav.append({"text": "◀️", "callback_data": f"page:{page - 1}"})
    if page == 0:
        nav.append({"text": "Все области ▶️", "callback_data": "page:1"})
    else:
        nav.append({"text": "◀️ Популярные", "callback_data": "page:0"})
    if nav:
        rows.append(nav)
    rows.append([mini_button(),
                 {"text": "🔕 Отписаться", "callback_data": "unsub"}])
    return {"inline_keyboard": rows}


def main_keyboard():
    return {"inline_keyboard": [
        [{"text": "🏙 Выбрать город", "callback_data": "page:0"}],
        [mini_button()],
        [admin_button()],
        [{"text": "🔕 Отписаться", "callback_data": "unsub"}],
    ]}


def suggest_cities(text):
    """Области, похожие на введённый текст."""
    norm = transport_cities._norm(text)
    if not norm:
        return []
    found = []
    area = transport_cities.area_of_text(norm)
    if area:
        found.append(area)
    for city in transport_cities.match_cities(norm):
        found_area = transport_cities.area_of_city(city)
        if found_area and found_area not in found:
            found.append(found_area)
    for alias_area in transport_cities.AREAS:
        if any(alias in norm for alias in alias_area["aliases"]) \
                and alias_area not in found:
            found.append(alias_area)
    return found[:10]


# ------------------------------------------------------------- обработка

def handle_command(chat_id, text):
    cmd = text.split()[0].split("@")[0].lower()
    if cmd in ("/start", "/city", "/subscribe"):
        send(chat_id, "🚚 <b>Логістика України</b>\n\n"
                      "Выберите свой город — и я присылаю новые грузовые "
                      "предложения, которые отправляются из него и его области.",
              main_keyboard())
    elif cmd in ("/stop", "/unsubscribe", "/off"):
        send(chat_id, unsubscribe(chat_id))
    elif cmd == "/help":
        send(chat_id, "Команды:\n"
                      "/start — выбрать город и подписаться\n"
                      "/stop — отписаться\n"
                      "/help — эта справка\n\n"
                      "Новые предложения приходят по вашему городу: "
                      "отправка или назначение груза.",
              main_keyboard())
    else:
        send(chat_id, "Не понимаю команду. Нажмите /start.", main_keyboard())


def handle_text(chat_id, text):
    if chat_id in _pending_city:
        _pending_city.pop(chat_id, None)
        found = suggest_cities(text)
        if not found:
            send(chat_id, f"Не нашёл город «{html_escape(text)}».\n"
                          "Попробуйте ещё раз или выберите из списка.",
                city_keyboard(0))
            return
        if len(found) > 1:
            rows = [[{"text": c["name"], "callback_data": f"city:{c['id']}"}]
                    for c in found]
            rows.append([{"text": "⬅️ К списку", "callback_data": "page:0"}])
            send(chat_id, "Похоже, подходит несколько городов — выберите:",
                 {"inline_keyboard": rows})
            return
        reply, ok = subscribe(chat_id, found[0]["id"])
        send(chat_id, reply, offer_keyboard() if ok else None)
        return
    handle_command(chat_id, "/start")


def handle_callback(chat_id, data):
    if data.startswith("city:"):
        city_id = data[5:]
        if city_id == "?":
            _pending_city[chat_id] = True
            send(chat_id, "✏️ Напишите название города (например: Одесса).")
            return
        reply, ok = subscribe(chat_id, city_id)
        send(chat_id, reply, offer_keyboard() if ok else city_keyboard(0))
    elif data.startswith("page:"):
        try:
            page = int(data[5:])
        except ValueError:
            page = 0
        send(chat_id, "🏙 Выберите город:", city_keyboard(page))
    elif data == "unsub":
        send(chat_id, unsubscribe(chat_id), main_keyboard())
    elif data == "cards":
        send(chat_id, "Откройте карточки кнопкой ниже 👇", offer_keyboard())


def handle_update(update):
    if "callback_query" in update:
        cb = update["callback_query"]
        chat = (cb.get("message") or {}).get("chat") or {}
        chat_id = chat.get("id")
        if chat_id:
            record_interaction(chat_id, (cb.get("from") or {}).get("username"))
            handle_callback(chat_id, cb.get("data") or "")
        try:
            api("answerCallbackQuery", {"callback_query_id": cb.get("id")})
        except Exception:
            pass
        return
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if not chat_id:
        return
    record_interaction(chat_id, (message.get("from") or {}).get("username"))
    text = (message.get("text") or "").strip()
    log(f"сообщение от {chat_id}: {text[:60]}")
    if text.startswith("/"):
        handle_command(chat_id, text)
    elif text:
        handle_text(chat_id, text)


# ------------------------------------------------------------- рассылка

def notify_new(offers, all_offers=None):
    """Разослать предложения подписчикам по их городам.

    При первой подписке (sent пуст) отправляются ВСЕ текущие маршруты города.
    Позже — только новые предложения, появившиеся после прошлого сбора.
    all_offers — все текущие карточки (для первой рассылки).
    """
    subs = load_subs()
    STATE["subscribers"] = len(subs)
    source = all_offers if all_offers else offers
    if not subs or not source:
        return 0
    total = 0
    with _lock:
        for chat_id, sub in subs.items():
            city = subscriber_city(sub)
            if not city:
                continue
            sent = set(sub.get("sent") or [])
            first_time = not sent
            pool = source if first_time else offers
            fresh = [o for o in pool
                     if o.get("id") not in sent and city_matches_offer(o, city)]
            if not fresh:
                continue
            # не больше двух карточек из одного поста
            by_mid = {}
            picked = []
            for offer in fresh:
                mid = offer.get("mid") or offer.get("id")
                by_mid[mid] = by_mid.get(mid, 0) + 1
                if by_mid[mid] <= 2:
                    picked.append(offer)
            if not picked:
                continue
            # пакетами по NOTIFY_LIMIT, чтобы не упереться в лимит длины сообщения
            for i in range(0, len(picked), config.NOTIFY_LIMIT):
                batch = picked[i:i + config.NOTIFY_LIMIT]
                body = "\n\n──────────\n\n".join(offer_text(o) for o in batch)
                word = "предложений" if first_time else "новых предложений"
                head = (f"🔔 <b>{len(batch)} {word}</b> "
                        f"из {html_escape(city['name'])}")
                send(chat_id, f"{head}\n\n{body}", offer_keyboard())
                if i + config.NOTIFY_LIMIT < len(picked):
                    time.sleep(0.7)
                for offer in batch:
                    sent.add(offer.get("id"))
                total += len(batch)
            sub["sent"] = list(sent)[-500:]
        save_subs(subs)
    STATE["sent"] += total
    if total:
        log(f"Рассылка: {total} предложений подписчикам")
    return total


def mark_seen(offers):
    """Запомнить текущие предложения, чтобы не прислать их при подписке."""
    ids = [o.get("id") for o in offers if o.get("id")]
    try:
        config.BOT_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        config.BOT_STATE_FILE.write_text(
            json.dumps({"seen": ids[-300:]}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# -------------------------------------------------- проверка initData

def check_init_data(init_data):
    """Проверить подпись Telegram Web App. Возвращает user или None."""
    if not init_data or not config.BOT_TOKEN:
        return None
    params = dict(parse_qsl(init_data))
    received = params.get("hash", "")
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items())
                            if k != "hash")
    secret = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(expected, received):
        return None
    try:
        return json.loads(dict(parse_qsl(init_data)).get("user", "{}"))
    except (TypeError, ValueError):
        return None


def subscribe_user(user, city_id):
    """Подписка из мини-приложения (по данным Telegram-пользователя)."""
    if not user:
        return {"ok": False, "error": "Нет данных Telegram"}
    chat_id = user.get("id")
    if not chat_id:
        return {"ok": False, "error": "Нет данных Telegram"}
    reply, ok = subscribe(chat_id, city_id)
    if ok and user.get("username"):
        with _lock:
            subs = load_subs()
            sub = subs.get(str(chat_id)) or {}
            sub["username"] = user["username"]
            subs[str(chat_id)] = sub
            save_subs(subs)
    return {"ok": ok, "message": reply.replace("<b>", "").replace("</b>", ""),
            "city": city_id}


def user_subscription(user):
    if not user:
        return None
    subs = load_subs()
    sub = subs.get(str(user.get("id")))
    if not sub:
        return None
    return {"city": sub.get("city"), "city_title": sub.get("city_title")}


# ----------------------------------------------------------------- цикл

def _load_offset():
    try:
        data = json.loads(config.BOT_STATE_FILE.read_text(encoding="utf-8"))
        return int(data.get("offset") or 0)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return 0


def _save_offset(offset):
    try:
        config.BOT_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        existing = {}
        try:
            existing = json.loads(config.BOT_STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
        existing["offset"] = offset
        config.BOT_STATE_FILE.write_text(json.dumps(existing, ensure_ascii=False),
                                         encoding="utf-8")
    except OSError:
        pass


def set_menu_button():
    """Кнопка меню бота с мини-приложением (нужен https)."""
    url = webapp_url()
    if not url.startswith("https://"):
        return False
    if STATE.get("menu_url") == url:
        return True
    result = api("setChatMenuButton", {"menu_button": json.dumps({
        "type": "web_app", "text": "Карточки",
        "web_app": {"url": url}}, ensure_ascii=False)})
    if result:
        STATE["menu_url"] = url
        return True
    return False


def loop():
    STATE["offset"] = _load_offset()
    while not _stop.is_set():
        set_menu_button()
        updates = api("getUpdates", {"timeout": 25, "offset": STATE["offset"]},
                      timeout=70)
        if updates is None:
            _stop.wait(5)
            continue
        for update in updates:
            STATE["offset"] = update.get("update_id", 0) + 1
            try:
                handle_update(update)
            except Exception as exc:
                log(f"update: {type(exc).__name__}: {exc}")
        if updates:
            _save_offset(STATE["offset"])


def start():
    """Запустить бота в фоне."""
    if not config.BOT_TOKEN:
        log("Бот: токен не задан (.bot.env или TG_BOT_TOKEN)")
        return False
    me = api("getMe")
    if not me:
        log("Бот: не удалось получить getMe — " + (STATE["error"] or "ошибка"))
        return False
    STATE["username"] = me.get("username") or ""
    STATE["running"] = True
    STATE["error"] = ""
    api("setMyCommands", {"commands": json.dumps([
        {"command": "start", "description": "Выбрать город и подписаться"},
        {"command": "stop", "description": "Отписаться"},
        {"command": "help", "description": "Справка"},
    ], ensure_ascii=False)})
    set_menu_button()
    threading.Thread(target=loop, daemon=True).start()
    log(f"Бот @{STATE['username']} запущен, мини-приложение: {webapp_url()}")
    return True


def stop():
    _stop.set()
    STATE["running"] = False
