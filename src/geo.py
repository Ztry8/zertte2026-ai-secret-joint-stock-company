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
    result = [address]
    short = re.sub(r"(?i)\bмкр\.?\s*[^,]*,\s*(?=ул|пр)", "", address)
    if short != address:
        result.append(short)
    number = re.search(r"№\s*(\d+)", name)
    kind = re.search(r"(?i)школа|гимназия|лицей", name)
    if number and kind:
        result.append(f"{kind.group().lower()} №{number.group(1)}")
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
        coords = None
        try:
            for query in variants(row["name"], row["address"]):
                found = await geocode(query)
                if found and in_city(*found):
                    coords = found
                    break
        except httpx.HTTPError:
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
