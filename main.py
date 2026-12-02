import os
import time
import json
import requests
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.dates as mdates

from matplotlib.patches import Rectangle
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


# =====================================================
# CONFIG
# =====================================================

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID")

BINANCE_URL = "https://data-api.binance.vision"

STATE_FILE = "state.json"

UTC = timezone.utc
TEHRAN = ZoneInfo("Asia/Tehran")

GREEN = "#006400"
PURPLE = "#D8B4FE"
RED = "#D32F2F"
BG = "#101820"
WHITE = "#FFFFFF"
GRAY = "#9AA4AE"

SYMBOLS = {
    "BTC": "BTCUSDT",
    "ETH": "ETHUSDT",
    "HYPE": "HYPEUSDT",
    "XAU": "XAUUSD=X",
    "XAG": "XAGUSD=X"
}

TIMEFRAMES = [
    "1m",
    "5m",
    "15m",
    "1h",
    "4h"
]

LIMIT = 150

MIN_RR = 1.5

SESSIONS = [
    {
        "name": "SYDNEY",
        "timezone": "Australia/Sydney",
        "open_hour": 8,
        "open_minute": 0
    },
    {
        "name": "TOKYO",
        "timezone": "Asia/Tokyo",
        "open_hour": 9,
        "open_minute": 0
    },
    {
        "name": "LONDON",
        "timezone": "Europe/London",
        "open_hour": 8,
        "open_minute": 0
    },
    {
        "name": "NEW YORK",
        "timezone": "America/New_York",
        "open_hour": 8,
        "open_minute": 0
    }
]


# =====================================================
# STATE
# =====================================================

def load_state():

    default_state = {
        "session_alerts": {},
        "signal_alerts": {},
        "last_analysis_date": None
    }

    if not os.path.exists(STATE_FILE):
        return default_state

    try:
        with open(STATE_FILE, "r") as f:
            state = json.load(f)

        for key, value in default_state.items():
            state.setdefault(key, value)

        return state

    except Exception as e:
        print("STATE ERROR:", e)
        return default_state


def save_state(state):

    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=4)

    except Exception as e:
        print("SAVE STATE ERROR:", e)


# =====================================================
# TELEGRAM
# =====================================================

def send_photo(image_file, caption=""):

    if not BOT_TOKEN or not CHANNEL_ID:
        print("TELEGRAM CONFIG MISSING")
        return False

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendPhoto"
    )

    try:
        with open(image_file, "rb") as photo:

            response = requests.post(
                url,
                data={
                    "chat_id": CHANNEL_ID,
                    "caption": caption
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

        return True

    except Exception as e:
        print("SEND PHOTO ERROR:", e)
        return False


def send_text(message):

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendMessage"
    )

    try:

        response = requests.post(
            url,
            data={
                "chat_id": CHANNEL_ID,
                "text": message
            },
            timeout=30
        )

        return response.json().get("ok", False)

    except Exception as e:
        print("SEND TEXT ERROR:", e)
        return False


# =====================================================
# BINANCE DATA
# =====================================================

def get_binance_data(symbol, interval, limit=150):

    try:

        url = f"{BINANCE_URL}/api/v3/klines"

        response = requests.get(
            url,
            params={
                "symbol": symbol,
                "interval": interval,
                "limit": limit
            },
            timeout=20
        )

        response.raise_for_status()

        data = response.json()

        df = pd.DataFrame(
            data,
            columns=[
                "time",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "close_time",
                "quote_volume",
                "trades",
                "taker_buy",
                "taker_quote",
                "ignore"
            ]
        )

        df["time"] = pd.to_datetime(
            df["time"],
            unit="ms",
            utc=True
        )

        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col])

        return df[
            ["time", "open", "high", "low", "close", "volume"]
        ]

    except Exception as e:

        print(
            "BINANCE DATA ERROR:",
            symbol,
            interval,
            e
        )

        return None


# =====================================================
# YAHOO DATA
# =====================================================

def get_yahoo_data(symbol, interval):

    try:

        period_map = {
            "1m": "1d",
            "5m": "5d",
            "15m": "30d",
            "1h": "60d",
            "4h": "60d"
        }

        yahoo_interval = interval

        if interval == "4h":
            yahoo_interval = "1h"

        period = period_map.get(interval, "60d")

        url = (
            f"https://query1.finance.yahoo.com/"
            f"v8/finance
