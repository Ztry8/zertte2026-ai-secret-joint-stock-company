import asyncio
import csv
import json
import re

import httpx

import config
from risk import distance_km

_lock = asyncio.Lock()


def in_city(lat, lon):
    south, west, north, east = config.CITY_BOUNDS
    return south <= lat <= north and west <= lon <= east


DISTRICTS = (
    (51, ("алатау",)),
    (122, ("алмалин", "алмалы")),
    (184, ("ауэзов", "әуезов")),
    (252, ("бостандык", "бостандық")),
    (283, ("жетысу", "жетісу")),
    (328, ("медеу",)),
    (346, ("наурызбай",)),
    (384, ("турксиб", "түрксіб")),
)


def district_of(number):
    return next((names for last, names in DISTRICTS if number <= last), ())


def normalize(house):
    return house.lower().replace(" ", "").replace("a", "а")


def house_of(address):
    found = re.findall(r"\d+\s?[а-яa-z]?(?:/\d+)?(?![\w-])", address.lower())
    return normalize(found[-1]) if found else None


def matches(result, districts, house=None, number=None):
    details = result.get("address", {})
    area = " ".join(str(value) for key, value in details.items() if key != "road").lower()
    area = area.replace("наурызбай батыра", "")
    if "алматинская область" in area or not any(name in area for name in districts):
        return False
    if number:
        return bool(re.search(rf"№\s*{number}(?!\d)", result.get("name", "")))
    found = normalize(details.get("house_number", ""))
    return bool(house and found) and (found == house or found == house.split("/")[0])


async def search(query):
    if "алмат" not in query.lower():
        query += ", Алматы"
    async with _lock:
        try:
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": config.USER_AGENT}) as client:
                response = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={
                        "q": query,
                        "format": "jsonv2",
                        "addressdetails": 1,
                        "limit": 10,
                        "countrycodes": "kz",
                        "accept-language": "ru",
                    },
                )
                response.raise_for_status()
                return response.json()
        finally:
            await asyncio.sleep(1.1)


async def locate_point(number, name, address):
    districts = district_of(number)
    house = house_of(address)
    for query, school in variants(name, address):
        for result in await search(query):
            if matches(result, districts, house, school):
                coords = float(result["lat"]), float(result["lon"])
                if in_city(*coords):
                    return coords
    return None


async def reverse(lat, lon):
    fallback = f"{lat:.5f}, {lon:.5f}"
    async with _lock:
        try:
            async with httpx.AsyncClient(timeout=10, headers={"User-Agent": config.USER_AGENT}) as client:
                response = await client.get(
                    "https://nominatim.openstreetmap.org/reverse",
                    params={"lat": lat, "lon": lon, "format": "json", "zoom": 18, "accept-language": "ru"},
                )
                response.raise_for_status()
                found = response.json().get("address", {})
        except (httpx.HTTPError, ValueError):
            return fallback
        finally:
            await asyncio.sleep(1.1)
    street = found.get("road") or found.get("neighbourhood") or found.get("suburb")
    if not street:
        return fallback
    return ", ".join(part for part in (street, found.get("house_number")) if part)


def variants(name, address):
    clean = re.sub(r"\b(ул|пр)\.\s*", "", address).strip(" ,")
    result = [(clean, None)]
    short = re.sub(r"(?i)\bмкр\.?\s*[^,]*,\s*", "", clean)
    if short != clean and re.search(r"[а-яА-Я]{3}", short):
        result.append((short, None))
    number = re.search(r"№\s*(\d+)", name)
    kind = re.search(r"(?i)школа|гимназия|лицей", name)
    if number and kind:
        result.append((f"{kind.group().lower()} №{number.group(1)}", number.group(1)))
    return result


def load_points():
    if not config.POINTS_CACHE.exists():
        return []
    cache = json.loads(config.POINTS_CACHE.read_text(encoding="utf-8"))
    return [point for point in cache.values() if point]


async def build_points():
    cache = {}
    if config.POINTS_CACHE.exists():
        cache = json.loads(config.POINTS_CACHE.read_text(encoding="utf-8"))
    with config.POINTS_CSV.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter=";"))
    for row in rows:
        if row["number"] in cache:
            continue
        try:
            coords = await locate_point(int(row["number"]), row["name"], row["address"])
        except (httpx.HTTPError, ValueError):
            continue
        point = None
        if coords:
            point = {"name": row["name"], "address": row["address"], "lat": coords[0], "lon": coords[1]}
        cache[row["number"]] = point
        config.POINTS_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(cache)}/{len(rows)}", row["address"], "ok" if point else "не найден")
    public = [[p["lat"], p["lon"], p["name"], p["address"]] for p in load_points()]
    config.PUBLIC_POINTS.write_text(json.dumps(public, ensure_ascii=False), encoding="utf-8")


def nearest_points(lat, lon, count=3):
    points = [dict(p, distance=distance_km(lat, lon, p["lat"], p["lon"])) for p in load_points()]
    return sorted(points, key=lambda p: p["distance"])[:count]