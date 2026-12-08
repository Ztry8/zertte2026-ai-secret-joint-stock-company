import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
MAP_URL = os.getenv("MAP_URL", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = "openai/gpt-oss-120b"
ADMIN_IDS = {int(i) for i in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if i}

DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "bot.db"
POINTS_CSV = DATA_DIR / "points.csv"
POINTS_CACHE = DATA_DIR / "points_geo.json"
ZONES_PATH = DATA_DIR / "zones.json"
PBF_PATH = DATA_DIR / "kazakhstan.osm.pbf"
PUBLIC_POINTS = ROOT / "docs" / "points.json"

CITY_CENTER = (43.25, 76.92)
CITY_BOUNDS = (43.05, 76.55, 43.55, 77.30)

USER_AGENT = "almaty-quake-bot/0.1"
POLL_SECONDS = 60
SERIES_HOURS = 24
