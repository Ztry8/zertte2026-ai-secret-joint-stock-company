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


async def geocode(address):
    query = re.sub(r"\b(ул|пр)\.\s*", "", address).strip()
    if "алмат" not in query.lower():
        query += ", Алматы"
    async with _lock:
        try:
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": config.USER_AGENT}) as client:
                response = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": query, "format": "json", "limit": 1, "countrycodes": "kz"},
                )
                response.raise_for_status()
                found = response.json()
        finally:
            await asyncio.sleep(1.1)
    if not found:
        return None
    return float(found[0]["lat"]), float(found[0]["lon"])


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
            coords = await geocode(row["address"])
        except httpx.HTTPError:
            continue
        point = None
        if coords and in_city(*coords):
            point = {"name": row["name"], "address": row["address"], "lat": coords[0], "lon": coords[1]}
        cache[row["number"]] = point
        config.POINTS_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def nearest_points(lat, lon, count=3):
    points = [dict(p, distance=distance_km(lat, lon, p["lat"], p["lon"])) for p in load_points()]
    return sorted(points, key=lambda p: p["distance"])[:count]
