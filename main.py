import os
import time
import json
import requests
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

from matplotlib.patches import Rectangle
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


# =====================================================
# CONFIG
# =====================================================

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID")

BINANCE_URL = "https://data-api.binance.vision"
BINANCE_API = "https://api.binance.com"
COINGECKO_URL = "https://api.coingecko.com/api/v3"

STATE_FILE = "state.json"

UTC = timezone.utc

GREEN = "#006400"
PURPLE = "#D8B4FE"
RED = "#FF4444"
BLUE = "#00BFFF"
BG = "#101820"
WHITE = "#FFFFFF"
GRAY = "#9AA4AE"

TIMEFRAMES = [
    "1m",
    "5m",
    "15m",
    "1h",
    "4h"
]

LIMIT = 150
MIN_RR = 1.5
TOP_COINS_COUNT = 20
MAX_LEVERAGE = 10
REQUEST_TIMEOUT = 25

STABLECOINS = {
    "USDT", "USDC", "BUSD", "FDUSD",
    "TUSD", "USDP", "DAI", "USDE",
    "USDD", "UST", "USTC", "FRAX",
    "PYUSD", "EURC", "USD1", "GUSD",
    "USDS", "RLUSD", "USDG"
}

LEVERAGED_SUFFIXES = (
    "UP", "DOWN", "BULL", "BEAR"
)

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

            json.dump(
                state,
                f,
                indent=4
            )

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

            response = SESSION.post(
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


# =====================================================
# BINANCE TRADING SYMBOLS
# =====================================================

def get_binance_trading_symbols():

    try:

        url = f"{BINANCE_API}/api/v3/exchangeInfo"

        response = SESSION.get(
            url,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        data = response.json()

        available = set()

        for item in data.get("symbols", []):

            if item.get("status") != "TRADING":
                continue

            if item.get("quoteAsset") != "USDT":
                continue

            if item.get("isSpotTradingAllowed") is False:
                continue

            base = item.get(
                "baseAsset",
                ""
            ).upper()

            if not base:
                continue

            if base in STABLECOINS:
                continue

            # حذف توکن‌های اهرمی
            if base.endswith(LEVERAGED_SUFFIXES):
                continue

            available.add(base)

        print(
            "BINANCE USDT PAIRS:",
            len(available)
        )

        return available

    except Exception as e:

        print(
            "BINANCE EXCHANGE INFO ERROR:",
            e
        )

        return None


# =====================================================
# TOP 20 MARKET CAP
# =====================================================

def get_top_market_coins():

    print("GETTING TOP MARKET COINS...")

    available = get_binance_trading_symbols()

    if available is None:

        print("CANNOT VERIFY BINANCE SYMBOLS")

        return {}

    try:

        url = f"{COINGECKO_URL}/coins/markets"

        response = SESSION.get(
            url,
            params={
                "vs_currency": "usd",
                "order": "market_cap_desc",
                "per_page": 250,
                "page": 1,
                "sparkline": "false"
            },
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        coins = response.json()

        selected = {}

        for coin in coins:

            symbol = coin.get(
                "symbol",
                ""
            ).upper()

            if not symbol:
                continue

            if symbol in STABLECOINS:
                continue

            if symbol.endswith(LEVERAGED_SUFFIXES):
                continue

            if symbol not in available:
                continue

            # جلوگیری از انتخاب نمادهای تکراری
            if symbol in selected:
                continue

            selected[symbol] = f"{symbol}USDT"

            if len(selected) >= TOP_COINS_COUNT:
                break

        print(
            "SELECTED TOP COINS:",
            list(selected
