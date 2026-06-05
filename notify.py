"""Telegram-алерт про діф (Фаза 4) — aiogram.

Шле коротке повідомлення «новий бренд / нові креативи / зникли» після рефрешу.
Якщо токен/чат не задані — друкує в консоль (offline-демо).
"""
from __future__ import annotations

import asyncio

from config import settings


def format_message(res: dict) -> str:
    diff = res.get("diff", {})
    lines = [
        "🟢 <b>Ad-Intelligence: рефреш</b>",
        f"Ніша: {settings.niche} | ринки: {', '.join(settings.markets)}",
        f"Кваліфікованих брендів: {res.get('brands_qualified')} | "
        f"креативів: {res.get('ads_written')}",
    ]
    if diff.get("is_first_run"):
        lines.append("Перший запуск — базовий зріз збережено.")
    else:
        new_brands = diff.get("new_brands", [])
        lines.append(f"➕ Нові оголошення: {len(diff.get('new_ads', []))}")
        lines.append(f"➖ Зникли: {len(diff.get('disappeared_ads', []))}")
        if new_brands:
            lines.append("🆕 Нові бренди: " + ", ".join(new_brands[:10]))
    if res.get("output"):
        lines.append(f"Вивід: {res['output']}")
    return "\n".join(lines)


async def _send_async(text: str) -> None:
    from aiogram import Bot

    bot = Bot(token=settings.telegram_bot_token)
    try:
        await bot.send_message(settings.telegram_chat_id, text, parse_mode="HTML")
    finally:
        await bot.session.close()


def notify(res: dict) -> None:
    text = format_message(res)
    if not settings.telegram_enabled:
        print("\n[notify:console — Telegram не налаштовано]\n" + text)
        return
    asyncio.run(_send_async(text))
