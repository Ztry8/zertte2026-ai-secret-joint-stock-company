import asyncio
import csv
import re
from html.parser import HTMLParser

import httpx

import config
from geo import build_points, load_points

URL = (
    "https://open-almaty.kz/zhiznennye-situatsii/zhitelyam/prochee/prochee/"
    "adresa-punktov-priema-postradavshego-naseleniya-ostavshegosya-bez-krova"
)


class Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag in ("br", "p") and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def parse(html):
    parser = Rows()
    parser.feed(html)
    points = {}
    for row in parser.rows:
        cells = [cell for cell in row if cell]
        if len(cells) >= 3 and re.fullmatch(r"\d{1,3}\.?", cells[0]):
            points.setdefault(int(cells[0].rstrip(".")), (cells[1], cells[2]))
    return points


async def main():
    async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": config.USER_AGENT}) as client:
        response = await client.get(URL)
        response.raise_for_status()
    points = parse(response.text)
    print(f"В официальном списке прочитано пунктов: {len(points)}")
    if len(points) < 300:
        raise SystemExit("Слишком мало строк, points.csv не изменён. Пришлите этот вывод.")
    with config.POINTS_CSV.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["number", "name", "address"])
        writer.writerows([number, *points[number]] for number in sorted(points))
    config.POINTS_CACHE.unlink(missing_ok=True)
    print("Ищу координаты, это займёт 10-20 минут…")
    await build_points()
    print(f"На карте будет пунктов: {len(load_points())} из {len(points)}")


if __name__ == "__main__":
    asyncio.run(main())
