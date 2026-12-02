# -*- coding: utf-8 -*-
"""Transportation: следим за грузовыми предложениями в Telegram-чатах."""
import argparse
import json
import re
import subprocess
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import config
import transport_bot
import transport_bodies
import transport_cities
import transport_collect
import transport_dedup
import transport_geo
import transport_parse

REFRESH_LOCK = threading.Lock()
CHAT_LOCK = threading.Lock()
LOG = []
RUNTIME = {"running": False, "last_check": "", "next_check": "", "error": "",
           "reason": "", "last_at": 0.0, "next_at": 0.0}


def next_hour_start(after_ts=None):
    """Ближайшая первая минута часа (HH:01:00 UTC)."""
    now = datetime.fromtimestamp(after_ts if after_ts is not None else time.time(),
                                 timezone.utc)
    nxt = now.replace(minute=1, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(hours=1)
    return nxt.timestamp()

DEFAULT_CHATS = [
    "@vantazhni_perevezennya_ua",
    "@logistiksystems",
    "@com_stil",
    "@interlogistics2",
    "@interlogistik",
    "@alektor_logistics_cargo",
    "@gruzoperevozki_ukraina",
    "@gruzoperevozki_ua",
    "@free_lardi_trans_and_della_ua",
    "@logisticsukraine",
    "@dispatcher_ua_vantaji_transport",
    "@dispetcher_1",
]

LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] \[ID: ([^\]]+)\] \[([^\]]*)\]"
                     r"(?: \[MSG:(\d+)\])?(?: \[REPLY:(\d+)\])? ?(.*)$")


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def log(msg):
    line = f"[{utcnow():%H:%M:%S}] {msg}"
    print(line, flush=True)
    LOG.append(line)
    del LOG[:-30]


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_chats():
    data = load_json(config.CHATS_FILE, {"chats": []})
    chats = data.get("chats", []) if isinstance(data, dict) else data
    return [c for c in chats if isinstance(c, dict) and c.get("chat")]


def save_chats(chats):
    save_json(config.CHATS_FILE, {"chats": chats,
                                  "updated": utcnow().strftime("%Y-%m-%d %H:%M")})


def parse_chat_list(raw):
    items = raw if isinstance(raw, list) else str(raw or "").replace(",", "\n").splitlines()
    seen, out = set(), []
    for item in items:
        text = str(item or "").strip()
        if not text:
            continue
        try:
            chat = transport_collect.normalize_chat(text)
        except ValueError:
            continue
        if chat.lower() not in seen:
            seen.add(chat.lower())
            out.append(chat)
    return out[:30]


def read_messages(path):
    msgs = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return msgs
    for ln in lines:
        m = LINE_RE.match(ln)
        if m:
            msgs.append({"ts": m.group(1), "uid": m.group(2), "name": m.group(3),
                         "mid": m.group(4) or "", "reply": m.group(5) or "",
                         "text": m.group(6).strip()})
        elif msgs:
            msgs[-1]["text"] += "\n" + ln
    return [m for m in msgs if m["text"]]


def parse_offers(chats):
    """Разбирает все сохранённые сообщения в предложения."""
    offers = []
    for chat in chats:
        path = transport_collect.message_path(chat["chat"])
        for msg in read_messages(path):
            ts = datetime.strptime(msg["ts"], "%Y-%m-%d %H:%M")
            try:
                found = transport_parse.parse_message(
                    msg["text"], chat["chat"], chat.get("title") or chat["chat"],
                    ts, msg["mid"])
            except Exception:
                found = []
            for offer in found:
                offer["mid"] = msg["mid"]
                offer["post_url"] = transport_collect.post_link(chat, msg["mid"])
            offers.extend(found)
    return offers


def enrich_offers(offers):
    """Проставляет область (областной центр) и тип кузова.

    Вызывается после геокодирования: область определяется и по названию
    точки («…Білоцерківський район, Київська область»).
    """
    for offer in offers:
        offer["body"] = transport_bodies.match_offer(offer)
        offer["origin_area"] = transport_cities.area_of_endpoint(offer, "origin")
        offer["dest_area"] = transport_cities.area_of_endpoint(offer, "destination")
    return offers


def filter_offers(offers):
    """Оставляем только заявки на груз по Украине и без пустых карточек."""
    kept = []
    for offer in offers:
        if transport_parse.is_transport_ad(offer):
            continue          # свободный транспорт не интересует
        if not transport_cities.is_ua_offer(offer):
            continue
        if not transport_parse.has_route_info(offer):
            continue
        kept.append(offer)
    return kept


def sanitize(offer):
    """Даты и прочее — только JSON-совместимые типы."""
    clean = {}
    for key, value in offer.items():
        if isinstance(value, (datetime,)):
            clean[key] = value.strftime("%Y-%m-%d %H:%M")
        elif hasattr(value, "isoformat"):
            clean[key] = value.isoformat()
        elif isinstance(value, dict):
            clean[key] = sanitize(value)
        elif isinstance(value, list):
            clean[key] = [sanitize(v) if isinstance(v, dict) else v for v in value]
        else:
            clean[key] = value
    return clean


def merge_offers(old, new):
    """Новые предложения заменяют старые с тем же id."""
    old = [sanitize(o) for o in old]
    new = [sanitize(o) for o in new]
    by_id = {o["id"]: o for o in old}
    for offer in new:
        prev = by_id.get(offer["id"])
        if prev:
            # координаты и расстояние не теряем при пере-разборе
            for key in ("origin_point", "dest_point", "distance_km", "distance_source"):
                if not offer.get(key) and prev.get(key):
                    offer[key] = prev[key]
        by_id[offer["id"]] = offer
    cutoff = utcnow() - timedelta(days=30)
    fresh = []
    for offer in by_id.values():
        ts = offer.get("ts")
        try:
            when = datetime.strptime(ts, "%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            continue
        if when >= cutoff:
            fresh.append(offer)
    fresh.sort(key=lambda o: o.get("ts") or "", reverse=True)
    return fresh[:2500]


def geocode_offers(offers, budget):
    """Проставляет координаты и расстояние (ограниченный бюджет запросов)."""
    cache = transport_geo.load_cache()
    transport_geo.reset_requests()
    used = 0
    changed = False
    for offer in offers:
        if offer.get("kind") == "transport":
            continue
        if offer.get("origin_point") and offer.get("dest_point"):
            continue
        if transport_geo.requests_count() >= budget:
            break
        if not offer.get("origin_point"):
            hit = transport_geo.geocode(offer.get("origin", ""),
                                         offer.get("origin_region", ""), cache)
            if hit:
                offer["origin_point"] = hit
                changed = True
        if not offer.get("dest_point"):
            hit = transport_geo.geocode(offer.get("destination", ""),
                                         offer.get("destination_region", ""), cache)
            if hit:
                offer["dest_point"] = hit
                changed = True
    if transport_geo.requests_count():
        transport_geo.save_cache(cache)
    for offer in offers:
        if offer.get("pay_per_km") and offer.get("pay_total"):
            offer["distance_km"] = round(offer["pay_total"] / offer["pay_per_km"])
            offer["distance_source"] = "ставка"
        elif offer.get("origin_point") and offer.get("dest_point"):
            offer["distance_km"] = transport_geo.road_distance(
                offer["origin_point"], offer["dest_point"])
            offer["distance_source"] = "оценка"
    return changed


def build_state(chats, offers):
    now = utcnow()
    today = now.date()
    actual = []
    for chat in chats:
        path = transport_collect.message_path(chat["chat"])
        msgs = read_messages(path)
        actual.append({
            "chat": chat["chat"], "title": chat.get("title") or chat["chat"],
            "kind": chat.get("kind", ""), "messages": len(msgs),
            "last_ts": msgs[-1]["ts"] if msgs else "",
            "last_check": chat.get("last_check", ""), "error": chat.get("error", ""),
        })
    with_price = [o for o in offers if o.get("pay_total") or o.get("pay_per_ton")]
    with_geo = [o for o in offers if o.get("origin_point") and o.get("dest_point")]
    active = [o for o in offers
              if o.get("date_from") and str(o["date_from"]) >= today.isoformat()]
    return {
        "generated": now.strftime("%Y-%m-%d %H:%M:%S"),
        "chats": actual,
        "offers": offers,
        "stats": {
            "chats": len(actual), "offers": len(offers), "active": len(active),
            "with_price": len(with_price), "mapped": len(with_geo),
            "messages": sum(c["messages"] for c in actual),
        },
    }


def refresh(reason="manual"):
    if not REFRESH_LOCK.acquire(blocking=False):
        return None
    RUNTIME["running"] = True
    RUNTIME["reason"] = reason
    RUNTIME["error"] = ""
    try:
        chats = load_chats()
        if not chats:
            return None
        log(f"Сбор ({reason}): {len(chats)} чатов")
        results = transport_collect.collect_many(
            [c["chat"] for c in chats], on_log=lambda m: log(m))
        with CHAT_LOCK:
            by_ref = {c["chat"]: c for c in chats}
            for res in results:
                item = by_ref.get(res["chat"])
                if item is None:
                    item = {"chat": res["chat"], "added": utcnow().strftime("%Y-%m-%d %H:%M")}
                    chats.append(item)
                    by_ref[res["chat"]] = item
                item["title"] = res.get("title") or item.get("title") or res["chat"]
                item["kind"] = res.get("kind") or item.get("kind", "")
                item["username"] = res.get("username") or item.get("username", "")
                item["cid"] = res.get("cid") or item.get("cid", "")
                item["last_check"] = utcnow().strftime("%H:%M:%S")
                item["error"] = res.get("error", "")
            save_chats(chats)

        old = load_json(config.OFFERS_FILE, [])
        old_ids = {o.get("id") for o in old if isinstance(o, dict)}
        offers = merge_offers(old, parse_offers(chats))
        # грубый отсев по тексту — до геокодирования, чтобы не тратить запросы
        offers = [o for o in offers if transport_cities.is_ua_text(o)]
        save_json(config.OFFERS_FILE, offers)
        # координаты — отдельным проходом, чтобы не задерживать сбор
        try:
            changed = geocode_offers(offers, config.GEOCODE_BUDGET)
            if changed:
                save_json(config.OFFERS_FILE, offers)
                log(f"Геокод: точек с координатами {sum(1 for o in offers if o.get('origin_point') and o.get('dest_point'))}")
        except Exception as exc:
            log(f"Геокод: ошибка {type(exc).__name__}: {exc}")

        # область (областной центр) и тип кузова — после геокодирования
        try:
            enrich_offers(offers)
        except Exception as exc:
            log(f"Области: ошибка {type(exc).__name__}: {exc}")

        # только Украина и без пустых карточек
        before = len(offers)
        offers = filter_offers(offers)
        save_json(config.OFFERS_FILE, offers)
        if before != len(offers):
            log(f"Отсеяно (не Украина / без данных): {before - len(offers)}")

        # дубли: один и тот же груз в нескольких чатах
        dup_before = len(offers)
        offers = transport_dedup.dedupe_offers(offers)
        if dup_before != len(offers):
            log(f"Дублей удалено: {dup_before - len(offers)}")
            save_json(config.OFFERS_FILE, offers)

        state = build_state(chats, offers)
        save_json(config.STATE_FILE, state)
        log(f"Предложений: {len(offers)} (новых {state['stats']['active']})")

        # рассылка новых предложений подписчикам бота
        try:
            fresh = [o for o in offers if o.get("id") not in old_ids]
            if fresh:
                log(f"Новых с прошлого сбора: {len(fresh)}")
                transport_bot.notify_new(fresh, offers)
        except Exception as exc:
            log(f"Рассылка: ошибка {type(exc).__name__}: {exc}")

        RUNTIME["last_check"] = utcnow().strftime("%H:%M:%S")
        RUNTIME["last_at"] = time.time()
        RUNTIME["next_at"] = next_hour_start(RUNTIME["last_at"])
        return state
    except transport_collect.AuthError as exc:
        RUNTIME["error"] = str(exc)
        log(str(exc))
        return None
    except Exception as exc:
        RUNTIME["error"] = f"{type(exc).__name__}: {exc}"
        log(f"Ошибка: {RUNTIME['error']}")
        return None
    finally:
        RUNTIME["running"] = False
        if not RUNTIME["next_at"]:
            RUNTIME["next_at"] = next_hour_start()
        RUNTIME["next_check"] = datetime.fromtimestamp(
            RUNTIME["next_at"], timezone.utc).strftime("%H:%M:%S")
        REFRESH_LOCK.release()


def refresh_bg(reason="manual"):
    threading.Thread(target=refresh, args=(reason,), daemon=True).start()


def monitor_loop():
    """Проверка каждый час в первую минуту (HH:01 UTC)."""
    while True:
        # 1. ждём момента следующей проверки
        while True:
            next_at = RUNTIME.get("next_at")
            left = (next_at - time.time()) if next_at else 0
            if left <= 0:
                break
            time.sleep(min(left, 30))
        # 2. запускаем сбор и ждём его окончания — только тогда
        #    отсчёт заново станет корректным
        if not load_chats():
            time.sleep(30)
            continue
        refresh_bg("auto")
        time.sleep(1)                 # поток должен успеть начать сбор
        while RUNTIME["running"]:
            time.sleep(2)


def base_state():
    chats = load_chats()
    state = load_json(config.STATE_FILE, {})
    state.setdefault("chats", [])
    state.setdefault("offers", [])
    state.setdefault("stats", {})
    state["configured"] = bool(chats)
    state["collecting"] = RUNTIME["running"]
    state["cities"] = transport_cities.city_list()
    state["areas"] = transport_cities.area_list()
    state["bodies"] = transport_bodies.body_list()
    state["bot"] = transport_bot.STATE.get("username") or ""
    state["history_days"] = config.HISTORY_DAYS
    state["monitoring"] = {
        "interval": config.MONITOR_INTERVAL,
        "running": RUNTIME["running"],
        "last_check": RUNTIME["last_check"],
        "next_check": RUNTIME["next_check"],
        "last_at": RUNTIME["last_at"],
        "next_at": RUNTIME["next_at"],
        "error": RUNTIME["error"],
        "log": LOG[-6:],
    }
    return state


MINI_FIELDS = ("origin", "origin_region", "destination", "destination_region",
               "date_from", "date_to", "ts", "mid", "chat_title", "post_url",
               "cargo", "transport", "weight_t", "volume_m3", "pay_total",
               "pay_currency", "pay_per_ton", "pay_per_km", "contacts",
               "distance_km", "kind", "body", "origin_area", "dest_area")


def mini_state(user):
    """Данные для мини-приложения: карточки, города, подписка.

    Ответ обрезан по размеру — через внешний туннель есть лимит на ~200 КБ.
    """
    state = load_json(config.STATE_FILE, {})
    offers = [o for o in state.get("offers", []) if isinstance(o, dict)]
    offers.sort(key=lambda o: o.get("ts") or "", reverse=True)
    cards = []
    for offer in offers[:150]:
        card = {k: offer.get(k) for k in MINI_FIELDS if offer.get(k) is not None}
        extra = (offer.get("extra") or [])[:2]
        if extra:
            card["extra"] = extra
        cards.append(card)
    return {
        "offers": cards,
        "cities": transport_cities.city_list(),
        "areas": transport_cities.area_list(),
        "bodies": transport_bodies.body_list(),
        "stats": state.get("stats", {}),
        "subscription": transport_bot.user_subscription(user),
        "user": ({"id": user.get("id"),
                  "name": user.get("first_name") or user.get("username")}
                 if user else None),
        "bot": transport_bot.STATE.get("username") or "",
    }


def tunnel_watchdog():
    """Следит за публичным адресом мини-приложения.

    Бесплатный туннель рвётся по простою, а его домен ещё и ротируется,
    поэтому при падении поднимаем новый и обновляем кнопку бота.
    """
    fails = 0
    while True:
        time.sleep(120)
        url = transport_bot.webapp_url()
        if not url.startswith("https://"):
            continue
        # актуальный адрес туннеля (он может смениться при переподъёме)
        try:
            url_file = Path("/tmp/transport_tunnel_url")
            if url_file.exists():
                fresh = url_file.read_text(encoding="utf-8").strip()
                if fresh and fresh not in url:
                    url = fresh + "/mini"
                    transport_bot.set_webapp_url(url)
                    log(f"Адрес туннеля сменился: {url}")
        except Exception:
            pass
        probe = url.split("/mini")[0] + "/api/bot"
        try:
            request = urllib.request.Request(probe, headers={"User-Agent": "health"})
            with urllib.request.urlopen(request, timeout=15) as resp:
                ok = resp.status == 200
        except Exception:
            ok = False
        if ok:
            fails = 0
            continue
        fails += 1
        if fails < 2:
            continue
        log("Туннель не отвечает — поднимаю новый…")
        try:
            script = config.BASE_DIR / "tunnel.command"
            subprocess.run([str(script), "--daemon"], timeout=180,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            new_url = Path("/tmp/transport_tunnel_url").read_text(encoding="utf-8").strip()
            if new_url:
                transport_bot.set_webapp_url(new_url + "/mini")
                log(f"Новый адрес мини-приложения: {new_url}/mini")
            fails = 0
        except Exception as exc:
            log(f"Туннель: ошибка {type(exc).__name__}: {exc}")


class Handler(BaseHTTPRequestHandler):
    server_version = "Transportation"
    # HTTP/1.1 с keep-alive: так клиент Telegram и прокси не рвут соединение
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def _send(self, code, body, ctype="text/html; charset=utf-8", head_only=False):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False),
                   "application/json; charset=utf-8")

    def _mini_user(self):
        """Пользователь Telegram по подписи initData из заголовка."""
        auth = self.headers.get("Authorization") or ""
        if not auth.lower().startswith("tma "):
            return None
        return transport_bot.check_init_data(auth[4:].strip())

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def do_HEAD(self):
        """Telegram проверяет адрес мини-приложения запросом HEAD."""
        url = urlparse(self.path)
        path = url.path
        if path in ("/", "/index.html", "/transport", "/transport.html"):
            self._send(200, (config.BASE_DIR / "transport.html").read_text(encoding="utf-8"),
                       head_only=True)
        elif path in ("/mini", "/mini.html"):
            self._send(200, (config.BASE_DIR / "mini.html").read_text(encoding="utf-8"),
                       head_only=True)
        elif path.startswith("/api/"):
            self._send(200, "{}", ctype="application/json; charset=utf-8", head_only=True)
        else:
            self._send(404, "Not found", head_only=True)

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path in ("/", "/index.html", "/transport", "/transport.html"):
            self._send(200, (config.BASE_DIR / "transport.html").read_text(encoding="utf-8"))
        elif path in ("/mini", "/mini.html"):
            self._send(200, (config.BASE_DIR / "mini.html").read_text(encoding="utf-8"))
        elif path in ("/admin", "/admin.html"):
            self._send(200, (config.BASE_DIR / "admin.html").read_text(encoding="utf-8"))
        elif path == "/api/state":
            self._json(base_state())
        elif path == "/api/offers":
            self._json({"offers": base_state().get("offers", [])})
        elif path == "/api/mini/state":
            self._json(mini_state(self._mini_user()))
        elif path == "/api/bot":
            self._json({"username": transport_bot.STATE.get("username"),
                        "running": transport_bot.STATE.get("running"),
                        "error": transport_bot.STATE.get("error"),
                        "subscribers": len(transport_bot.load_subs()),
                        "sent": transport_bot.STATE.get("sent"),
                        "webapp": transport_bot.webapp_url()})
        elif path == "/api/admin/stats":
            user = self._mini_user()
            if not transport_bot.is_admin(user):
                self._json({"error": "forbidden"}, 403)
                return
            self._json({"admins": sorted(str(i) for i in transport_bot.ADMIN_IDS),
                        "stats": transport_bot.admin_stats()})
        elif path == "/favicon.ico":
            self._send(204, "")
        else:
            self._send(404, "Not found")

    def do_POST(self):
        url = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception as exc:
            self._json({"error": str(exc)}, 400)
            return
        if url.path == "/api/chats":
            chats = parse_chat_list(payload.get("chats"))
            if not chats:
                self._json({"error": "Введите @чат или ссылку t.me"}, 400)
                return
            with CHAT_LOCK:
                current = load_chats()
                known = {c["chat"].lower() for c in current}
                for chat in chats:
                    if chat.lower() not in known:
                        current.append({"chat": chat,
                                        "added": utcnow().strftime("%Y-%m-%d %H:%M")})
                        known.add(chat.lower())
                save_chats(current)
            refresh_bg("chats")
            self._json({"ok": True, "chats": [c["chat"] for c in load_chats()]})
            return
        if url.path == "/api/refresh":
            if RUNTIME["running"]:
                self._json({"ok": True, "started": False, "message": "Сбор уже идёт"})
            else:
                refresh_bg("manual")
                self._json({"ok": True, "started": True})
            return
        if url.path == "/api/mini/subscribe":
            user = self._mini_user()
            if not user:
                self._json({"ok": False, "error": "Подпись Telegram не прошла проверку"},
                           403)
                return
            city = str(payload.get("city") or "")
            if payload.get("off"):
                with transport_bot._lock:
                    subs = transport_bot.load_subs()
                    subs.pop(str(user.get("id")), None)
                    transport_bot.save_subs(subs)
                self._json({"ok": True, "subscription": None})
                return
            result = transport_bot.subscribe_user(user, city)
            self._json(result, 200 if result.get("ok") else 400)
            return
        if url.path == "/api/admin/message":
            user = self._mini_user()
            if not transport_bot.is_admin(user):
                self._json({"error": "forbidden"}, 403)
                return
            chat_id = str(payload.get("chat_id") or "").strip()
            text = str(payload.get("text") or "").strip()
            if not chat_id or not text:
                self._json({"error": "Укажите подписчика и текст"}, 400)
                return
            transport_bot.admin_message(chat_id, text)
            self._json({"ok": True})
            return
        self._json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser(description="Transportation — мониторинг грузовых предложений")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--port", type=int, default=config.PORT)
    args = ap.parse_args()

    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    if not load_chats():
        save_chats([{"chat": chat, "added": utcnow().strftime("%Y-%m-%d %H:%M")}
                    for chat in DEFAULT_CHATS])
        log("Чаты по умолчанию: " + ", ".join(DEFAULT_CHATS))

    port = args.port
    for _ in range(10):
        try:
            server = ThreadingHTTPServer((config.HOST, port), Handler)
            break
        except OSError:
            port += 1
    else:
        print("Не удалось занять порт")
        return 1

    url = f"http://{config.HOST}:{port}/"
    print(f"Transportation: {url}")
    print(f"Проверка чатов: каждые {config.MONITOR_INTERVAL // 60} мин "
          f"({config.MONITOR_INTERVAL} с)")
    print("Ctrl+C — остановить сервер")

    refresh_bg("startup")
    threading.Thread(target=monitor_loop, daemon=True).start()
    threading.Thread(target=tunnel_watchdog, daemon=True).start()
    transport_bot.start()
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
