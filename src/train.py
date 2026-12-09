import csv
import json
import math
import random

import numpy as np
import torch
from torch import nn

import config

DATA = config.DATA_DIR / "dyfi.csv"
MODELS = config.ROOT / "models"
FEATURES = ["magnitude", "log_distance", "depth", "elevation"]


def read():
    with DATA.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        for name in ("magnitude", "depth", "distance", "elevation", "intensity", "responses"):
            row[name] = float(row[name])
        row["hypocentral"] = max(math.hypot(row["distance"], row["depth"]), 5)
        row["log_distance"] = math.log10(row["hypocentral"])
    return rows


def split(rows):
    events = sorted({r["event"] for r in rows})
    random.Random(7).shuffle(events)
    first, second = int(len(events) * 0.7), int(len(events) * 0.85)
    groups = events[:first], events[first:second], events[second:]
    return [[r for r in rows if r["event"] in set(group)] for group in groups]


def arrays(rows, features):
    x = np.array([[r[name] for name in features] for r in rows], dtype=np.float32)
    y = np.array([r["intensity"] for r in rows], dtype=np.float32)
    w = np.array([math.log(1 + r["responses"]) for r in rows], dtype=np.float32)
    return x, y, w


def metrics(predicted, actual):
    error = predicted - actual
    return {
        "mae": round(float(np.abs(error).mean()), 3),
        "rmse": round(float(np.sqrt((error ** 2).mean())), 3),
        "r2": round(float(1 - (error ** 2).sum() / ((actual - actual.mean()) ** 2).sum()), 3),
    }


def train(parts, features):
    torch.manual_seed(1)
    (x, y, w), (vx, vy, _), (tx, ty, _) = [arrays(part, features) for part in parts]
    mean, std = x.mean(0), x.std(0) + 1e-6
    x, vx, tx = [torch.from_numpy((a - mean) / std) for a in (x, vx, tx)]
    y, w = torch.from_numpy(y), torch.from_numpy(w)
    model = nn.Sequential(
        nn.Linear(len(features), 32), nn.Tanh(),
        nn.Linear(32, 32), nn.Tanh(),
        nn.Linear(32, 1),
    )
    with torch.no_grad():
        model[-1].bias.fill_(float(y.mean()))
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.005, weight_decay=0.01)
    best, state, waited = float("inf"), None, 0
    for epoch in range(300):
        model.train()
        for batch in torch.randperm(len(x)).split(256):
            optimizer.zero_grad()
            error = model(x[batch]).squeeze(1) - y[batch]
            loss = (w[batch] * error ** 2).sum() / w[batch].sum()
            loss.backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            score = float(np.abs(model(vx).squeeze(1).numpy() - vy).mean())
        if score < best - 0.001:
            best, waited = score, 0
            state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            waited += 1
        if epoch % 10 == 0:
            print(f"  эпоха {epoch}: ошибка на проверке {score:.3f}")
        if waited >= 25:
            break
    model.load_state_dict(state)
    with torch.no_grad():
        result = metrics(model(tx).squeeze(1).numpy(), ty)
    layers = [
        {"w": layer.weight.tolist(), "b": layer.bias.tolist()}
        for layer in model if isinstance(layer, nn.Linear)
    ]
    export = {"features": features, "mean": mean.tolist(), "std": std.tolist(), "layers": layers}
    return export, result, best


def baselines(parts):
    train_rows, _, test_rows = parts
    actual = np.array([r["intensity"] for r in test_rows])
    formula = np.array([
        min(max(1.5 * r["magnitude"] - 3.5 * r["log_distance"] + 3.0, 1), 12) for r in test_rows
    ])
    names = ["magnitude", "log_distance", "depth"]
    x, y, w = arrays(train_rows, names)
    design = np.c_[x, np.ones(len(x))]
    scale = np.sqrt(w)[:, None]
    weights = np.linalg.lstsq(design * scale, y * scale[:, 0], rcond=None)[0]
    tx = arrays(test_rows, names)[0]
    return {
        "формула": metrics(formula, actual),
        "линейная регрессия": metrics(np.c_[tx, np.ones(len(tx))] @ weights, actual),
    }


def main():
    rows = read()
    parts = split(rows)
    print(f"Строк: обучение {len(parts[0])}, проверка {len(parts[1])}, тест {len(parts[2])}")
    results = baselines(parts)
    candidates = {}
    for title, features in (("нейросеть без высоты", FEATURES[:3]), ("нейросеть с высотой", FEATURES)):
        print(title)
        export, result, validation = train(parts, features)
        results[title] = result
        candidates[title] = (validation, export)
    chosen = min(candidates, key=lambda name: candidates[name][0])
    MODELS.mkdir(exist_ok=True)
    (MODELS / "intensity.json").write_text(json.dumps(candidates[chosen][1]), encoding="utf-8")
    report = {
        "rows": len(rows),
        "events": len({r["event"] for r in rows}),
        "chosen": chosen,
        "test": results,
    }
    (MODELS / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
