import json
import re

import config

TALL = re.compile(r"[5-9]|[1-9][0-9]")
ROWS = 10
COLUMNS = 10

def bounds(row, column):
    south, west, north, east = config.CITY_BOUNDS
    height = (north - south) / ROWS
    width = (east - west) / COLUMNS
    return (
        south + row * height,
        west + column * width,
        south + (row + 1) * height,
        west + (column + 1) * width,
    )


def center(row, column):
    south, west, north, east = bounds(row, column)
    return (south + north) / 2, (west + east) / 2


def locate(lat, lon):
    south, west, north, east = config.CITY_BOUNDS
    row = int((lat - south) / (north - south) * ROWS)
    column = int((lon - west) / (east - west) * COLUMNS)
    return min(max(row, 0), ROWS - 1), min(max(column, 0), COLUMNS - 1)

# pip install osmium
# curl -L -o kazakhstan.osm.pbf https://download.geofabrik.de/asia/kazakhstan-latest.osm.pbf

def load():
    if not config.ZONES_PATH.exists():
        return {}
    return json.loads(config.ZONES_PATH.read_text(encoding="utf-8"))


def build(path):
    import osmium

    south, west, north, east = config.CITY_BOUNDS
    zones = {f"{r},{c}": {"buildings": 0, "tall": 0} for r in range(ROWS) for c in range(COLUMNS)}

    class Counter(osmium.SimpleHandler):
        def way(self, way):
            if "building" not in way.tags:
                return
            try:
                location = way.nodes[0].location
                lat, lon = location.lat, location.lon
            except osmium.InvalidLocationError:
                return
            if not (south <= lat <= north and west <= lon <= east):
                return
            row, column = locate(lat, lon)
            zone = zones[f"{row},{column}"]
            zone["buildings"] += 1
            if TALL.fullmatch(way.tags.get("building:levels", "")):
                zone["tall"] += 1

    Counter().apply_file(str(path), locations=True)
    return zones


if __name__ == "__main__":
    result = build(config.PBF_PATH)
    config.ZONES_PATH.write_text(json.dumps(result), encoding="utf-8")
    total = sum(zone["buildings"] for zone in result.values())
    tall = sum(zone["tall"] for zone in result.values())
    print(f"Готово: {total} зданий, из них {tall} с 5+ этажами")