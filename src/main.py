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
from risk import LEVELS, Quake, intensity, level

dp = Dispatcher()

location_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📍 Отправить мой адрес", request_location=True)]],
    resize_keyboard=True,
)


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "👋 Привет! Это бот о землетрясениях в Алматы.\n\n"
        "Если произойдёт землетрясение, я пришлю оценку риска по вашему адресу, "
        "карту города и ближайшие пункты сбора.\n\n"
        "Нас создала команда «Тайное акционерное общество» для Zertte 2026.\n\n"
        "📍 Отправьте, пожалуйста, ваш адрес кнопкой ниже. Лучше сделать это, находясь дома.",
        reply_markup=location_keyboard,
    )


async def remember(message, lat, lon):
    if not in_city(lat, lon):
        await message.answer("Эта точка за пределами карты Алматы. Отправьте адрес в городе или пригороде.")
        return
    address = await reverse(lat, lon)
    storage.save_user(message.from_user.id, lat, lon, address)
    await message.answer(
        f"✅ Адрес сохранён: {address}\n\n"
        "В случае землетрясения вы получите сообщение о ситуации в городе: "
        "уровень опасности по вашему адресу и интерактивную карту.\n\n"
        "Чтобы изменить адрес, нажмите /start.",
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


@dp.message(Command("test"), F.from_user.id.in_(config.ADMIN_IDS))
async def drill(message: Message, command: CommandObject, bot: Bot):
    user = storage.get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала отправьте геолокацию.")
        return
    argument = (command.args or "1").strip()
    if argument not in list("123456789"):
        await message.answer("Пример: /test 3 (число эпицентров от 1 до 9)")
        return
    quakes = [random_quake() for _ in range(int(argument))]
    grid, by_ai = await assess(quakes)
    await send_alert(bot, message.from_user.id, *user, quakes, grid, by_ai)


@dp.message(F.location)
async def got_location(message: Message):
    await remember(message, message.location.latitude, message.location.longitude)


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
                series = storage.recent_shocks()
                grid, by_ai = await assess(series)
                for user_id, lat, lon, address in storage.all_users():
                    try:
                        await send_alert(bot, user_id, lat, lon, address, series, grid, by_ai)
                    except Exception:
                        logging.exception("Alert failed")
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
