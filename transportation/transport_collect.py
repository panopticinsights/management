# -*- coding: utf-8 -*-
"""Сбор сообщений с грузовыми предложениями (первая загрузка + дособор)."""
import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from telethon import TelegramClient
from telethon.tl.types import Channel, User

import config

TS_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\]")
UID_RE = re.compile(r"^\[[^\]]+\] \[ID: ([^\]]+)\]")


class AuthError(RuntimeError):
    """Сессия Telegram не авторизована."""


def safe_name(chat: str) -> str:
    name = (chat.strip()
            .replace("https://", "").replace("http://", "")
            .replace("t.me/", "").replace("@", "")
            .replace("/", "_"))
    name = re.sub(r"[^\w\-. ]+", "", name, flags=re.UNICODE).strip(" ._")
    return name or "chat"


def normalize_chat(raw: str) -> str:
    chat = (raw or "").strip()
    if not chat:
        raise ValueError("Пустой чат")
    chat = chat.replace("https://", "").replace("http://", "")
    if chat.startswith("t.me/"):
        chat = chat[5:]
    chat = chat.strip("/").strip()
    if chat.startswith("@"):
        chat = chat[1:]
    # Приватные ссылки вида t.me/c/<внутреннее>/<сообщение>.
    if chat.startswith("c/"):
        chat = chat[2:].split("/")[0]
    if not chat:
        raise ValueError("Пустой чат")
    if not re.fullmatch(r"[A-Za-z0-9_]{3,64}", chat) and not re.fullmatch(r"[+-]?\d+", chat):
        raise ValueError(f"Ожидается @username или ссылка t.me, получено: {raw!r}")
    return "@" + chat


def sender_name(sender) -> str:
    if isinstance(sender, User):
        full = f"{getattr(sender, 'first_name', '') or ''} " \
               f"{getattr(sender, 'last_name', '') or ''}".strip()
        if full:
            return full
        if getattr(sender, "username", None):
            return f"@{sender.username}"
        return "Аноним"
    if isinstance(sender, Channel):
        return getattr(sender, "title", "Канал")
    return "Аноним"


def is_service(text: str, broadcast: bool) -> bool:
    t = (text or "").strip()
    if any(mark in t for mark in config.SERVICE_MARKERS):
        return True
    return (not broadcast) and t.startswith("❗")


def _blocks(lines):
    blocks = []
    for ln in lines:
        if TS_RE.match(ln):
            blocks.append([ln])
        elif blocks:
            blocks[-1].append(ln)
    return blocks


def _block_ts(block):
    m = TS_RE.match(block[0])
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def _block_uid(block):
    m = UID_RE.match(block[0])
    return m.group(1) if m else ""


def _file_state(path):
    try:
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        return [], None
    blocks = _blocks(lines)
    last = _block_ts(blocks[-1]) if blocks else None
    return lines, last


def _trim(lines, now):
    cutoff = now - timedelta(days=config.KEEP_DAYS)
    keep = []
    for block in _blocks(lines):
        ts = _block_ts(block)
        if ts is None or ts >= cutoff:
            keep.extend(block)
    return keep


def message_path(chat: str) -> Path:
    return config.WORK_DIR / f"{safe_name(normalize_chat(chat))}.txt"


def post_link(chat_meta, mid="") -> str:
    """Ссылка на сообщение: t.me/<username>/<id> или t.me/c/<внутренний>/<id>."""
    mid = str(mid or "").strip()
    if not mid or not isinstance(chat_meta, dict):
        return ""
    username = (chat_meta.get("username") or "").strip().lstrip("@")
    if username:
        return f"https://t.me/{username}/{mid}"
    cid = str(chat_meta.get("cid") or "").strip()
    if cid:
        if cid.startswith("-100"):
            cid = cid[4:]
        return f"https://t.me/c/{cid}/{mid}"
    return ""


async def _collect(chat_refs, on_log, now):
    client = TelegramClient(config.SESSION_NAME, config.API_ID, config.API_HASH)
    client.flood_sleep_threshold = 300
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        raise AuthError("Сессия Telegram не авторизована. Запустите login.py один раз.")

    results = []
    try:
        for raw in chat_refs:
            chat = normalize_chat(raw)
            path = message_path(chat)
            info = {"chat": chat, "name": safe_name(chat), "title": chat,
                    "kind": "", "count": 0, "participants": 0, "last_ts": "",
                    "new_count": 0, "error": "", "username": "", "cid": ""}
            try:
                entity = await client.get_entity(chat)
            except Exception as exc:
                info["error"] = f"Чат недоступен: {type(exc).__name__}"
                results.append(info)
                continue

            broadcast = isinstance(entity, Channel) and not getattr(entity, "megagroup", False)
            title = getattr(entity, "title", chat)
            info["title"] = title
            info["kind"] = "канал" if broadcast else "группа"
            info["username"] = getattr(entity, "username", None) or ""
            info["cid"] = str(getattr(entity, "id", "") or "")

            lines, last_dt = _file_state(path)
            if last_dt:
                cutoff = last_dt - timedelta(minutes=1)
                mode = "новые"
            else:
                cutoff = now - timedelta(days=config.HISTORY_DAYS)
                mode = "история"
            on_log(f"{title}: сбор с {cutoff:%d.%m %H:%M} UTC ({mode})")

            names, rows = {}, []

            async def fetch(since):
                got = []
                async for msg in client.iter_messages(entity):
                    if msg.date is None:
                        continue
                    if msg.date < since:
                        break
                    if len(got) >= config.MAX_MESSAGES:
                        break
                    if not msg.text:
                        continue
                    sid = msg.sender_id if msg.sender_id is not None else -1
                    if sid == -1:
                        names[sid] = title
                    elif sid not in names:
                        try:
                            sender = await msg.get_sender()
                        except Exception:
                            sender = None
                        if sender is not None and getattr(sender, "bot", False):
                            uname = getattr(sender, "username", None)
                            names[sid] = f"@{uname}" if uname else "Бот"
                        else:
                            names[sid] = sender_name(sender)
                    name = names[sid]
                    if not name:
                        continue
                    if is_service(msg.text, broadcast):
                        continue

                    ts = msg.date.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
                    meta = f" [MSG:{msg.id}]"
                    if msg.reply_to_msg_id:
                        meta += f" [REPLY:{msg.reply_to_msg_id}]"
                    got.append(config.LINE_FMT.format(
                        ts=ts, uid=sid, name=name, meta=meta, text=msg.text))
                return got

            try:
                rows = await fetch(cutoff)
                if not rows and last_dt is None:
                    # тихий чат: заглянем глубже, чтобы не оставлять его пустым
                    deep = now - timedelta(days=365)
                    on_log(f"{title}: пусто за {config.HISTORY_DAYS:g} дн., пробую год")
                    rows = await fetch(deep)
            except Exception as exc:
                info["error"] = f"{type(exc).__name__}: {exc}"
                on_log(f"{title}: ошибка сбора — {info['error']}")

            rows.reverse()
            old_heads = {block[0] for block in _blocks(lines)}
            fresh = [row for row in rows if row.split("\n", 1)[0] not in old_heads]

            merged = _trim(lines + [line for row in fresh for line in row.splitlines()], now)
            config.WORK_DIR.mkdir(parents=True, exist_ok=True)
            if merged:
                tmp = path.with_suffix(".tmp")
                tmp.write_text("\n".join(merged) + "\n", encoding="utf-8")
                tmp.replace(path)

            blocks = _blocks(merged)
            info["count"] = len(blocks)
            info["new_count"] = len(fresh)
            info["participants"] = len({_block_uid(b) for b in blocks if _block_uid(b)})
            if blocks:
                info["last_ts"] = (_block_ts(blocks[-1]) or now).strftime("%Y-%m-%d %H:%M")
            results.append(info)
            on_log(f"{title}: +{len(fresh)} новых, всего {info['count']}")
    finally:
        await client.disconnect()
    return results


def collect_many(chat_refs, on_log=lambda _m: None):
    """Одна сессия Telegram на все чаты: первая загрузка или дособор."""
    now = datetime.now(timezone.utc)
    return asyncio.run(_collect(chat_refs, on_log, now))
