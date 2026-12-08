import json
import logging

from openai import AsyncOpenAI

import config
import zones
from risk import intensity

SYSTEM = (
    "Ты сейсмический аналитик Алматы. Город разделён на зоны, строка 0 самая южная, столбец 0 самый западный. "
    "Тебе дают эпицентры (магнитуда, широта, долгота, глубина) и зоны (строка, столбец, центр, "
    "число зданий и число зданий от 5 этажей; null означает, что данных нет). "
    "Оцени для каждой зоны силу воздействия в баллах от 1 до 12 по шкале MSK-64 с учётом близости, "
    "магнитуды и глубины всех эпицентров, затем повышай оценку там, где плотная и высокая застройка. "
    'Ответь только JSON вида {"rows": [[10 чисел], ... всего 10 строк]}.'
)


def formula(quakes):
    return [
        [max(intensity(q, *zones.center(row, column)) for q in quakes) for column in range(zones.COLUMNS)]
        for row in range(zones.ROWS)
    ]


def parse(text):
    rows = json.loads(text)["rows"]
    if len(rows) != zones.ROWS or any(len(row) != zones.COLUMNS for row in rows):
        raise ValueError("wrong grid size")
    return [[round(min(max(float(value), 1), 12), 1) for value in row] for row in rows]


def prompt(quakes):
    data = zones.load()
    cells = []
    for row in range(zones.ROWS):
        for column in range(zones.COLUMNS):
            lat, lon = zones.center(row, column)
            info = data.get(f"{row},{column}", {})
            cells.append([row, column, round(lat, 3), round(lon, 3), info.get("buildings"), info.get("tall")])
    return json.dumps({
        "epicenters": [[q.magnitude, round(q.lat, 3), round(q.lon, 3), q.depth] for q in quakes[-10:]],
        "zones": cells,
    }, separators=(",", ":"))


async def assess(quakes):
    if config.GROQ_API_KEY:
        client = AsyncOpenAI(
            api_key=config.GROQ_API_KEY,
            base_url="https://api.groq.com/openai/v1",
            timeout=30,
            max_retries=0,
        )
        async with client:
            for _ in range(2):
                try:
                    response = await client.chat.completions.create(
                        model=config.GROQ_MODEL,
                        messages=[
                            {"role": "system", "content": SYSTEM},
                            {"role": "user", "content": prompt(quakes)},
                        ],
                        response_format={"type": "json_object"},
                        reasoning_effort="low",
                        temperature=0,
                    )
                    grid = parse(response.choices[0].message.content)
                    reference = formula(quakes)
                    difference = sum(
                        abs(a - b) for x, y in zip(grid, reference) for a, b in zip(x, y)
                    ) / (zones.ROWS * zones.COLUMNS)
                    logging.info("AI grid ready, mean difference from formula: %.2f", difference)
                    return grid, True
                except Exception:
                    logging.exception("AI assessment failed")
    return formula(quakes), False
