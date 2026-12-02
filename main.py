import os
import time
import json
import requests
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.dates as mdates

from matplotlib.patches import Rectangle, Circle
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from math import sin, cos, pi


# =====================================================
# CONFIG
# =====================================================

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID")

BINANCE_URL = "https://data-api.binance.vision"
COINGECKO_URL = "https://api.coingecko.com/api/v3"
COINPAPRIKA_URL = "https://api.coinpaprika.com/v1"

STATE_FILE = "state.json"

UTC = timezone.utc

TIMEFRAMES = ["1m", "5m", "15m", "1h", "4h"]

LIMIT = 150
TOP_COINS_COUNT = 20
MAX_LEVERAGE = 10

REQUEST_TIMEOUT = 20

GREEN = "#006400"
PURPLE = "#D8B4FE"
BG = "#101820"
WHITE = "#FFFFFF"
GRAY = "#9AA4AE"
GOLD = "#FFB300"
BLUE = "#00BFFF"

STABLECOINS = {
    "USDT", "USDC", "BUSD", "FDUSD",
    "TUSD", "USDP", "DAI", "USDE",
    "USDD", "UST", "USTC", "FRAX",
    "PYUSD", "EURC", "USD1", "GUSD",
    "USDS", "RLUSD", "USDG"
}

LEVERAGED_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")

SESSION = requests.Session()

SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 MARKET-ANALYST-PRO"
})


# =====================================================
# SESSIONS
# =====================================================

SESSIONS = [
    {
        "name": "SYDNEY",
        "timezone": "Australia/Sydney",
        "open_hour": 8,
        "open_minute": 0,
        "color": "#FF9800"
    },
    {
        "name": "TOKYO",
        "timezone": "Asia/Tokyo",
        "open_hour": 9,
        "open_minute": 0,
        "color": "#2196F3"
    },
    {
        "name": "LONDON",
        "timezone": "Europe/London",
        "open_hour": 8,
        "open_minute": 0,
        "color": "#4CAF50"
    },
    {
        "name": "NEW YORK",
        "timezone": "America/New_York",
        "open_hour": 8,
        "open_minute": 0,
        "color": "#9C27B0"
    }
]


# =====================================================
# STATE
# =====================================================

def load_state():

    default = {
        "session_alerts": {},
        "signal_alerts": {}
    }

    if not os.path.exists(STATE_FILE):
        return default

    try:

        with open(STATE_FILE, "r") as f:
            state = json.load(f)

        for key, value in default.items():
            state.setdefault(key, value)

        return state

    except Exception as e:

        print("STATE ERROR:", e)

        return default


def save_state(state):

    try:

        temp = STATE_FILE + ".tmp"

        with open(temp, "w") as f:
            json.dump(state, f, indent=4)

        os.replace(temp, STATE_FILE)

    except Exception as e:

        print("SAVE STATE ERROR:", e)


# =====================================================
# TELEGRAM
# =====================================================

def send_photo(image_file, caption=""):

    if not BOT_TOKEN or not CHANNEL_ID:

        print("TELEGRAM CONFIG MISSING")

        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"

    try:

        with open(image_file, "rb") as photo:

            response = SESSION.post(
                url,
                data={
                    "chat_id": CHANNEL_ID,
                    "caption": caption[:1000]
                },
                files={
                    "photo": photo
                },
                timeout=60
            )

        result = response.json()

        if not result.get("ok"):

            print("TELEGRAM ERROR:", result)

            return False

        print("TELEGRAM PHOTO SENT")

        return True

    except Exception as e:

        print
