import csv
import json
import random
import time

import httpx

import config
from risk import distance_km

EVENTS = 800
MIN_RESPONSES = 3
MAX_DISTANCE = 600
CACHE = config.DATA_DIR / "dyfi_cache"
ELEVATIONS = config.DATA_DIR / "elevation.json"
OUTPUT = config.DATA_DIR / "dyfi.csv"
FIELDS = ["event", "magnitude", "depth", "distance", "elevation", "lat", "lon", "intensity", "responses"]


def get(client, url, **params):
    for attempt in range(5):
        try:
            response = client.get(url, params=params or None)
            if response.status_code == 429:
                print("  сервер просит подождать…")
                time.sleep(65)
                continue
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            print(f"  повтор: {type(error).__name__}")
            time.sleep(3 + attempt * 5)
    return None


def find_events(client):
    data = get(
        client,
        "https://earthquake.usgs.gov/fdsnws/event/1/query",
        format="geojson",
        starttime="2005-01-01",
        minmagnitude=4,
        minfelt=50,
        orderby="time",
        limit=20000,
    )
    if data is None:
        raise SystemExit("USGS не отвечает, попробуйте позже.")
    features = data["features"]
    random.Random(1).shuffle(features)
    strong = [f for f in features if f["properties"]["mag"] >= 6]
    other = [f for f in features if f["properties"]["mag"] < 6]
    return (strong[:EVENTS // 2] + other)[:EVENTS]


def points(node):
    if node and isinstance(node[0], (int, float)):
        yield node[0], node[1]
        return
    for child in node:
        yield from points(child)


def center(geometry):
    unique = set(points(geometry["coordinates"]))
    lon = sum(p[0] for p in unique) / len(unique)
    lat = sum(p[1] for p in unique) / len(unique)
    return lat, lon


def load_event(client, feature):
    path = CACHE / f"{feature['id']}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    detail = get(client, feature["properties"]["detail"])
    if detail is None:
        return None
    lon, lat, depth = detail["geometry"]["coordinates"]
    rows = []
    products = detail["properties"]["products"].get("dyfi")
    if products:
        content = products[0]["contents"].get("dyfi_geo_10km.geojson")
        if content:
            grid = get(client, content["url"])
            if grid is None:
                return None
            for cell in grid["features"]:
                info = cell["properties"]
                if info.get("nresp", 0) < MIN_RESPONSES or info.get("cdi") is None:
                    continue
                cell_lat, cell_lon = center(cell["geometry"])
                distance = distance_km(lat, lon, cell_lat, cell_lon)
                if distance > MAX_DISTANCE:
                    continue
                rows.append({
                    "event": feature["id"],
                    "magnitude": feature["properties"]["mag"],
                    "depth": depth,
                    "distance": round(distance, 2),
                    "lat": round(cell_lat, 3),
                    "lon": round(cell_lon, 3),
                    "intensity": info["cdi"],
                    "responses": info["nresp"],
                })
    path.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def key(lat, lon):
    return f"{round(lat * 20) / 20:.2f},{round(lon * 20) / 20:.2f}"


def add_elevation(client, rows):
    cache = json.loads(ELEVATIONS.read_text(encoding="utf-8")) if ELEVATIONS.exists() else {}
    missing = sorted({key(r["lat"], r["lon"]) for r in rows} - cache.keys())
    for start in range(0, len(missing), 100):
        batch = missing[start:start + 100]
        data = get(
            client,
            "https://api.open-meteo.com/v1/elevation",
            latitude=",".join(k.split(",")[0] for k in batch),
            longitude=",".join(k.split(",")[1] for k in batch),
        )
        if data is None:
            raise SystemExit("Лимит высот исчерпан. Запустите скрипт позже, прогресс сохранён.")
        cache.update(zip(batch, data["elevation"]))
        ELEVATIONS.write_text(json.dumps(cache), encoding="utf-8")
        print(f"высоты: {min(start + 100, len(missing))}/{len(missing)}")
        time.sleep(10)
    for row in rows:
        row["elevation"] = cache[key(row["lat"], row["lon"])]


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    rows = []
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": config.USER_AGENT}) as client:
        events = find_events(client)
        for number, feature in enumerate(events, 1):
            result = load_event(client, feature)
            if result:
                rows += result
            if number % 25 == 0 or number == len(events):
                print(f"землетрясения: {number}/{len(events)}, строк: {len(rows)}")
        add_elevation(client, rows)
    with OUTPUT.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Готово: {len(rows)} строк, {len({r['event'] for r in rows})} землетрясений -> {OUTPUT}")


if __name__ == "__main__":
    main()
