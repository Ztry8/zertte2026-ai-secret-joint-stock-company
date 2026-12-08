from dataclasses import dataclass
from math import asin, cos, log10, radians, sin, sqrt


@dataclass
class Quake:
    magnitude: float
    lat: float
    lon: float
    depth: float
    place: str
    drill: bool = False
    time: float = 0


LEVELS = {
    "red": ("🔴", "высокий риск"),
    "orange": ("🟠", "средний риск"),
    "yellow": ("🟡", "риск ниже"),
}


def distance_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(radians, (lat1, lon1, lat2, lon2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


def intensity(quake, lat, lon):
    surface = distance_km(quake.lat, quake.lon, lat, lon)
    hypocentral = max(sqrt(surface ** 2 + quake.depth ** 2), 5)
    value = 1.5 * quake.magnitude - 3.5 * log10(hypocentral) + 3.0
    return round(min(max(value, 1), 12), 1)


def level(value):
    if value >= 8:
        return "red"
    if value >= 7:
        return "orange"
    return "yellow"
