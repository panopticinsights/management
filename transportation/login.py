# -*- coding: utf-8 -*-
"""Одноразовая авторизация Telegram (если сессия недействительна)."""
import asyncio

from telethon import TelegramClient

import config


async def main():
    client = TelegramClient(config.SESSION_NAME, config.API_ID, config.API_HASH)
    await client.start()
    me = await client.get_me()
    print(f"Авторизован: {me.first_name or ''} @{me.username or '—'} (id {me.id})")
    print(f"Сессия: {config.SESSION_NAME}")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
