import asyncio
import base64
import json
import logging

import httpx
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
from geo import build_points, geocode, in_city, nearest_points
from quakes import fetch_recent
from risk import LEVELS, Quake, intensity, level

dp = Dispatcher()

location_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📍 Отправить геолокацию", request_location=True)]],
    resize_keyboard=True,
)


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Напишите свой адрес в Алматы (например: Абая 48) или отправьте геолокацию.\n"
        "При землетрясении я пришлю расчётный статус вашего адреса и карту города.",
        reply_markup=location_keyboard,
    )


async def remember(message, lat, lon):
    if not in_city(lat, lon):
        await message.answer("Этот адрес вне Алматы. Напишите другой.")
        return
    storage.save_user(message.from_user.id, lat, lon)
    await message.answer(
        "Адрес сохранён. Проверить, как выглядит тревога: /test",
        reply_markup=ReplyKeyboardRemove(),
    )


def map_link(lat, lon, quake):
    data = {
        "u": [round(lat, 5), round(lon, 5)],
        "q": [quake.magnitude, quake.lat, quake.lon, quake.depth],
        "drill": quake.drill,
        "p": [
            [round(p["lat"], 5), round(p["lon"], 5), p["name"], p["address"]]
            for p in nearest_points(lat, lon, 10)
        ],
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{config.MAP_URL}#d={base64.urlsafe_b64encode(raw).decode()}"


async def send_alert(bot, user_id, lat, lon, quake):
    value = intensity(quake, lat, lon)
    icon, title = LEVELS[level(value)]
    points = nearest_points(lat, lon)
    header = "🧪 УЧЕБНАЯ ТРЕВОГА" if quake.drill else "⚠️ ЗЕМЛЕТРЯСЕНИЕ"
    lines = [
        header,
        f"M{quake.magnitude}, {quake.place}",
        "",
        f"Ваш адрес: {icon} {title}",
        f"Расчётная интенсивность: {value} из 12",
    ]
    buttons = []
    if config.MAP_URL:
        web_app = WebAppInfo(url=map_link(lat, lon, quake))
        buttons.append([InlineKeyboardButton(text="🗺 Карта города", web_app=web_app)])
    if points:
        lines += ["", "Ближайшие пункты сбора (по прямой):"]
        lines += [f"• {p['name']}, {p['address']} ({p['distance']:.1f} км)" for p in points]
        target = points[0]
        url = (
            "https://www.google.com/maps/dir/?api=1&travelmode=walking"
            f"&origin={lat},{lon}&destination={target['lat']},{target['lon']}"
        )
        buttons.append([InlineKeyboardButton(text="🚶 Маршрут пешком", url=url)])
    await bot.send_message(user_id, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.message(Command("test"))
async def drill(message: Message, command: CommandObject, bot: Bot):
    user = storage.get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала отправьте адрес.")
        return
    try:
        magnitude = float((command.args or "6.5").replace(",", "."))
    except ValueError:
        magnitude = 0
    if not 4 <= magnitude <= 9:
        await message.answer("Пример: /test 6.5 (от 4 до 9)")
        return
    quake = Quake(magnitude, 43.08, 76.95, 15, "учебный сценарий южнее Алматы", drill=True)
    await send_alert(bot, message.from_user.id, user[0], user[1], quake)


@dp.message(F.location)
async def got_location(message: Message):
    await remember(message, message.location.latitude, message.location.longitude)


@dp.message(F.text & ~F.text.startswith("/"))
async def got_address(message: Message):
    try:
        coords = await geocode(message.text)
    except httpx.HTTPError:
        await message.answer("Поиск адреса сейчас недоступен. Отправьте геолокацию.")
        return
    if not coords:
        await message.answer("Не нашёл такой адрес. Напишите иначе или отправьте геолокацию.")
        return
    await remember(message, *coords)


async def watch(bot):
    while True:
        try:
            for quake_id, quake in await fetch_recent():
                if storage.is_seen(quake_id):
                    continue
                storage.mark_seen(quake_id)
                for user_id, lat, lon in storage.all_users():
                    try:
                        await send_alert(bot, user_id, lat, lon, quake)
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
