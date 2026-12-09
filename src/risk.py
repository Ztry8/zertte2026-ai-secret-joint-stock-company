from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt


@dataclass
class Quake:
    magnitude: float
    lat: float
    lon: float
    depth: float
    place: str
    drill: bool = False
    time: float = 0


RED_FROM = 6.5
ORANGE_FROM = 5.0

LEVELS = {
    "red": ("🔴", "высокий риск"),
    "orange": ("🟠", "средний риск"),
    "yellow": ("🟡", "риск ниже"),
}


def distance_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(radians, (lat1, lon1, lat2, lon2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


def level(value):
    if value >= RED_FROM:
        return "red"
    if value >= ORANGE_FROM:
        return "orange"
    return "yellow"