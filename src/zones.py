import json
import re

import osmium

import config
from config import PBF_PATH

TALL = re.compile(r"[5-9]|[1-9][0-9]")
SOUTH, WEST, NORTH, EAST = config.CITY_BOUNDS

ROWS = 10
COLUMNS = 10

def locate(lat, lon):
    south, west, north, east = config.CITY_BOUNDS
    row = int((lat - south) / (north - south) * ROWS)
    column = int((lon - west) / (east - west) * COLUMNS)
    return min(max(row, 0), ROWS - 1), min(max(column, 0), COLUMNS - 1)

# pip install osmium
# curl -L -o kazakhstan.osm.pbf https://download.geofabrik.de/asia/kazakhstan-latest.osm.pbf

class Counter(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.zones = {
            f"{r},{c}": {"buildings": 0, "tall": 0}
            for r in range(ROWS)
            for c in range(COLUMNS)
        }

    def way(self, w):
        if "building" not in w.tags:
            return
        try:
            location = w.nodes[0].location
            lat, lon = location.lat, location.lon
        except osmium.InvalidLocationError:
            return
        if not (SOUTH <= lat <= NORTH and WEST <= lon <= EAST):
            return
        row, column = locate(lat, lon)
        zone = self.zones[f"{row},{column}"]
        zone["buildings"] += 1
        if TALL.fullmatch(w.tags.get("building:levels", "")):
            zone["tall"] += 1


if __name__ == "__main__":
    counter = Counter()
    counter.apply_file(str(PBF_PATH), locations=True)
    config.ZONES_PATH.write_text(json.dumps(counter.zones), encoding="utf-8")
    total = sum(z["buildings"] for z in counter.zones.values())
    tall = sum(z["tall"] for z in counter.zones.values())
    print(f"Готово: {total} зданий, из них {tall} с 5+ этажами")