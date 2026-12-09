import json
import math

import config
from risk import distance_km

_model = None


def load():
    global _model
    if _model is None:
        _model = json.loads(config.MODEL_PATH.read_text(encoding="utf-8"))
    return _model


def predict(magnitude, distance, depth):
    model = load()
    inputs = {
        "magnitude": magnitude,
        "log_distance": math.log10(max(math.hypot(distance, depth), 5)),
        "depth": depth,
    }
    values = [
        (inputs[name] - mean) / std
        for name, mean, std in zip(model["features"], model["mean"], model["std"])
    ]
    for number, layer in enumerate(model["layers"], 1):
        values = [sum(w * v for w, v in zip(row, values)) + b for row, b in zip(layer["w"], layer["b"])]
        if number < len(model["layers"]):
            values = [math.tanh(v) for v in values]
    return round(min(max(values[0], 1), 12), 1)


def intensity(quake, lat, lon):
    return predict(quake.magnitude, distance_km(quake.lat, quake.lon, lat, lon), quake.depth)


if __name__ == "__main__":
    distances = (5, 15, 30, 60, 150, 300)
    print("M \\ км " + "".join(f"{d:>6}" for d in distances))
    for magnitude in (4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5):
        print(f"{magnitude:<7}" + "".join(f"{predict(magnitude, d, 12):>6}" for d in distances))