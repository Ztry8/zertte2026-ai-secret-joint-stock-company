from datetime import datetime, timedelta, timezone

import httpx

import config
from model import intensity
from risk import Quake


async def fetch_recent():
    start = datetime.now(timezone.utc) - timedelta(minutes=30)
    params = {
        "format": "geojson",
        "latitude": config.CITY_CENTER[0],
        "longitude": config.CITY_CENTER[1],
        "maxradiuskm": 600,
        "minmagnitude": 4,
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get("https://earthquake.usgs.gov/fdsnws/event/1/query", params=params)
        response.raise_for_status()
        features = response.json()["features"]
    result = []
    for feature in features:
        lon, lat, depth = feature["geometry"]["coordinates"]
        info = feature["properties"]
        quake = Quake(info["mag"], lat, lon, depth or 10, info["place"] or "", time=info["time"] / 1000)
        if intensity(quake, *config.CITY_CENTER) >= 4:
            result.append((feature["id"], quake))
    return sorted(result, key=lambda item: item[1].time)