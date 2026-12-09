import asyncio
import base64
import json
import logging
import random

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)

import config
import storage
import zones
from ai import assess
from geo import build_points, in_city, nearest_points, reverse
from quakes import fetch_recent
from risk import LEVELS, Quake, distance_km, intensity, level

dp = Dispatcher()

LIVE_BUTTON = "📡 Транслировать геопозицию"

location_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📍 Отправить текущую геопозицию", request_location=True)],
        [KeyboardButton(text=LIVE_BUTTON)],
    ],
    resize_keyboard=True,
)


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "👋 Привет! Это бот о землетрясениях в Алматы.\n\n"
        "Если произойдёт землетрясение, я пришлю оценку риска по вашему адресу, "
        "карту города и ближайшие пункты сбора.\n\n"
        "Нас создала команда «Тайное акционерное общество» для Zertte 2026.\n\n"
        "Выберите ниже: отправить текущую геопозицию один раз "
        "или транслировать её, чтобы я знал, где вы сейчас.",
        reply_markup=location_keyboard,
    )


async def remember(message, lat, lon, live):
    if not in_city(lat, lon):
        await message.answer("Эта точка за пределами карты Алматы. Отправьте адрес в городе или пригороде.")
        return
    address = await reverse(lat, lon)
    storage.save_user(message.from_user.id, lat, lon, address)
    if live:
        status = f"✅ Трансляция включена, вы сейчас здесь: {address}"
        hint = "Я буду учитывать ваше местоположение, пока идёт трансляция."
    else:
        status = f"✅ Адрес сохранён: {address}"
        hint = "Чтобы я учитывал, где вы находитесь, включите трансляцию геопозиции через скрепку 📎."
    await message.answer(
        f"{status}\n\n"
        "В случае землетрясения вы получите сообщение о ситуации в городе: "
        "уровень опасности там, где вы находитесь, и интерактивную карту.\n\n"
        f"{hint}",
        reply_markup=ReplyKeyboardRemove(),
    )


def map_link(lat, lon, quakes, grid, by_ai):
    strongest = sorted(quakes, key=lambda q: intensity(q, lat, lon), reverse=True)[:10]
    data = {
        "u": [round(lat, 5), round(lon, 5)],
        "q": [[q.magnitude, round(q.lat, 3), round(q.lon, 3), round(q.depth, 1)] for q in strongest],
        "n": len(quakes),
        "m": max(q.magnitude for q in quakes),
        "drill": quakes[-1].drill,
        "z": grid,
        "ai": by_ai,
        "p": [
            [round(p["lat"], 5), round(p["lon"], 5), p["name"], p["address"]]
            for p in nearest_points(lat, lon, 10)
        ],
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{config.MAP_URL}#d={base64.urlsafe_b64encode(raw).decode()}"


async def send_alert(bot, user_id, lat, lon, address, quakes, grid, by_ai):
    latest = quakes[-1]
    row, column = zones.locate(lat, lon)
    value = grid[row][column]
    icon, title = LEVELS[level(value)]
    points = nearest_points(lat, lon)
    header = "🧪 УЧЕБНАЯ ТРЕВОГА" if latest.drill else f"⚠️ ЗЕМЛЕТРЯСЕНИЕ M{latest.magnitude}"
    lines = [
        header,
        "",
        f"📍 {address or f'{lat:.5f}, {lon:.5f}'}",
        f"{icon} {title.capitalize()}, {value} из 12 баллов",
        "🤖 Оценка ИИ" if by_ai else "ИИ недоступен, расчёт по формуле",
    ]
    if points:
        lines += ["", "Пункты сбора:"]
        lines += [f"• {p['name']}, {p['address']} ({p['distance']:.1f} км)" for p in points]
    markup = None
    if config.MAP_URL:
        web_app = WebAppInfo(url=map_link(lat, lon, quakes, grid, by_ai))
        button = InlineKeyboardButton(text="🗺 Карта города", web_app=web_app)
        markup = InlineKeyboardMarkup(inline_keyboard=[[button]])
    await bot.send_message(user_id, "\n".join(lines), reply_markup=markup)


def random_quake():
    south, west, north, east = config.CITY_BOUNDS
    return Quake(
        round(random.uniform(5.0, 6.5), 1),
        random.uniform(south, north),
        random.uniform(west, east),
        round(random.uniform(5, 20), 1),
        "учебный",
        drill=True,
    )


async def broadcast(bot, quakes):
    users = storage.all_users()
    if not users:
        return 0, 0
    grid, by_ai = await assess(quakes)
    sent = 0
    for user_id, lat, lon, address in users:
        try:
            await send_alert(bot, user_id, lat, lon, address, quakes, grid, by_ai)
            sent += 1
        except Exception:
            logging.exception("Alert failed")
        await asyncio.sleep(0.05)
    return sent, len(users)


@dp.message(Command("test"), F.from_user.id.in_(config.ADMIN_IDS))
async def drill(message: Message, command: CommandObject, bot: Bot):
    argument = (command.args or "1").strip()
    if argument not in list("123456789"):
        await message.answer("Пример: /test 3 (число эпицентров от 1 до 9)")
        return
    sent, total = await broadcast(bot, [random_quake() for _ in range(int(argument))])
    await message.answer(f"Учебная тревога отправлена: {sent} из {total}")


@dp.message(F.location)
async def got_location(message: Message):
    location = message.location
    await remember(message, location.latitude, location.longitude, bool(location.live_period))


@dp.edited_message(F.location)
async def moved(message: Message):
    lat, lon = message.location.latitude, message.location.longitude
    if not in_city(lat, lon):
        return
    user = storage.get_user(message.from_user.id)
    if user and distance_km(user[0], user[1], lat, lon) < 0.1:
        return
    storage.save_user(message.from_user.id, lat, lon, await reverse(lat, lon))


@dp.message(F.text == LIVE_BUTTON)
async def how_to_share(message: Message):
    await message.answer(
        "Трансляция включается в самом Telegram:\n\n"
        "1. Нажмите скрепку 📎\n"
        "2. Выберите «Геопозиция»\n"
        "3. Нажмите «Транслировать мою геопозицию»\n"
        "4. Выберите «Пока не отключу»"
    )


@dp.message(F.text & ~F.text.startswith("/"))
async def got_text(message: Message):
    await message.answer("Отправьте, пожалуйста, ваш адрес кнопкой ниже 👇", reply_markup=location_keyboard)


async def watch(bot):
    while True:
        try:
            for quake_id, quake in await fetch_recent():
                if storage.is_seen(quake_id):
                    continue
                storage.save_shock(quake_id, quake)
                await broadcast(bot, storage.recent_shocks())
        except Exception:
            logging.exception("Quake check failed")
        await asyncio.sleep(config.POLL_SECONDS)


async def main():
    logging.basicConfig(level=logging.INFO)
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN is missing in .env")
    storage.init()
    bot = Bot(config.BOT_TOKEN)
    tasks = [asyncio.create_task(build_points()), asyncio.create_task(watch(bot))]
    try:
        await dp.start_polling(bot)
    finally:
        for task in tasks:
            task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
