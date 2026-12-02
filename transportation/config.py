# -*- coding: utf-8 -*-
"""Transportation: настройки отслеживания грузовых предложений в Telegram."""
import os
import base64
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WORK_DIR = DATA_DIR / "transport"

SESSION_NAME = os.getenv("TG_SESSION", str(BASE_DIR / "session_name"))

# Опционально: сессия из переменной окружения (base64), чтобы не хранить файл в репо.
_session_b64 = os.getenv("TG_SESSION_B64")
if _session_b64:
    _session_path = Path(SESSION_NAME + ".session")
    if not _session_path.exists():
        try:
            _session_path.write_bytes(base64.b64decode(_session_b64))
        except Exception:
            pass

API_ID = int(os.getenv("TG_API_ID", "36253854"))
API_HASH = os.getenv("TG_API_HASH", "de6b5717727045aee1625a5be65e5769")

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8782"))

# Сколько дней истории забираем при первом запуске.
HISTORY_DAYS = float(os.getenv("HISTORY_DAYS", "5"))
# Ограничение на количество сообщений из одного чата (очень шумные каналы).
MAX_MESSAGES = int(os.getenv("MAX_MESSAGES", "3000"))
# Как часто проверять новые сообщения, секунды (раз в 5 минут).
MONITOR_INTERVAL = int(os.getenv("MONITOR_INTERVAL", "3600"))
# Сколько дней хранить сырые сообщения.
KEEP_DAYS = float(os.getenv("KEEP_DAYS", "14"))
# Сколько новых геокодов делать за один проход.
GEOCODE_BUDGET = int(os.getenv("GEOCODE_BUDGET", "120"))

CHATS_FILE = WORK_DIR / "chats.json"
OFFERS_FILE = WORK_DIR / "offers.json"
GEO_CACHE_FILE = WORK_DIR / "geo_cache.json"
STATE_FILE = WORK_DIR / "state.json"
SUBSCRIBERS_FILE = WORK_DIR / "subscribers.json"
BOT_STATE_FILE = WORK_DIR / "bot_state.json"

# --- Telegram-бот: рассылка новых предложений и мини-приложение ---
BOT_ENV_FILE = BASE_DIR / ".bot.env"


def _read_env_file(path):
    """Читает файл вида KEY=VALUE (как .osm.env)."""
    values = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    return values


_BOT_ENV = _read_env_file(BOT_ENV_FILE)
BOT_TOKEN = os.getenv("TG_BOT_TOKEN") or _BOT_ENV.get("TG_BOT_TOKEN", "")
# Публичный HTTPS-адрес мини-приложения (для телефона нужен https).
BOT_WEBAPP_URL = (os.getenv("TG_WEBAPP_URL")
                  or _BOT_ENV.get("TG_WEBAPP_URL", "http://127.0.0.1:8782/mini"))
# Сколько новых предложений отправлять подписчику за одну рассылку.
NOTIFY_LIMIT = int(os.getenv("NOTIFY_LIMIT", "8"))

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "TransportationMonitor/1.0 (Telegram cargo tracker; contact: local)"
# Рамка предпочтения для геокодера, когда страна не указана (Украина).
GEO_VIEWBOX = os.getenv("GEO_VIEWBOX", "21.5,44.3,40.8,52.6")

LINE_FMT = "[{ts}] [ID: {uid}] [{name}]{meta} {text}"

SERVICE_MARKERS = ("Приветствуем вас в чате канала", "max.ru/OpenUkraine")
