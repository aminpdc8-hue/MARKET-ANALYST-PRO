import os
import time
import json
import requests
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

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

GREEN = "#006400"
PURPLE = "#D8B4FE"
RED = "#FF4444"
BLUE = "#00BFFF"
BG = "#101820"
WHITE = "#FFFFFF"
GRAY = "#9AA4AE"
GOLD = "#FFB300"

TIMEFRAMES = ["1m", "5m", "15m", "1h", "4h"]

LIMIT = 150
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

LEVERAGED_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")

SESSION = requests.Session()

SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 MARKET-ANALYST-PRO"
})


# =====================================================
# FOREX SESSIONS
# =====================================================

SESSIONS = [
    {
        "name": "SYDNEY",
        "timezone": "Australia/Sydney",
        "open_hour": 8,
        "open_minute": 0,
        "close_hour": 17,
        "color": "#FF9800"
    },
    {
        "name": "TOKYO",
        "timezone": "Asia/Tokyo",
        "open_hour": 9,
        "open_minute": 0,
        "close_hour": 18,
        "color": "#2196F3"
    },
    {
        "name": "LONDON",
        "timezone": "Europe/London",
        "open_hour": 8,
        "open_minute": 0,
        "close_hour": 17,
        "color": "#4CAF50"
    },
    {
        "name": "NEW YORK",
        "timezone": "America/New_York",
        "open_hour": 8,
        "open_minute": 0,
        "close_hour": 17,
        "color": "#9C27B0"
    }
]


# =====================================================
# STATE
# =====================================================

def load_state():

    default = {
        "session_alerts": {},
        "signal_alerts": {},
        "last_analysis_date": None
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
# BINANCE EXCHANGE INFO
# =====================================================

def get_binance_trading_symbols():

    try:

        url = f"{BINANCE_URL}/api/v3/exchangeInfo"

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

            base = item.get("baseAsset", "").upper()

            if not base:
                continue

            if base in STABLECOINS:
                continue

            if base.endswith(LEVERAGED_SUFFIXES):
                continue

            available.add(base)

        print("BINANCE USDT PAIRS:", len(available))

        return available

    except Exception as e:

        print("BINANCE EXCHANGE INFO ERROR:", e)

        return None


# =====================================================
# COINGECKO MARKET RANKING
# =====================================================

def get_coingecko_coins():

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

        return response.json()

    except Exception as e:

        print("COINGECKO ERROR:", e)

        return None


# =====================================================
# COINPAPRIKA FALLBACK
# =====================================================

def get_coinpaprika_coins():

    try:

        url = f"{COINPAPRIKA_URL}/tickers"

        response = SESSION.get(
            url,
            params={
                "quotes": "USD"
            },
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        data = response.json()

        return sorted(
            data,
            key=lambda x: x.get("rank") or 999999
        )

    except Exception as e:

        print("COINPAPRIKA ERROR:", e)

        return None


# =====================================================
# TOP 20 COINS
# =====================================================

def get_top_market_coins(available=None):

    print("GETTING TOP MARKET COINS...")

    if available is None:
        available = get_binance_trading_symbols()

    if available is None:

        print("CANNOT VERIFY BINANCE SYMBOLS")

        return {}

    coins = get_coingecko_coins()

    source = "COINGECKO"

    if not coins:

        coins = get_coinpaprika_coins()

        source = "COINPAPRIKA"

    if not coins:

        print("NO MARKET RANKING SOURCE")

        return {}

    selected = {}

    for coin in coins:

        symbol = coin.get("symbol", "").upper()

        if not symbol:
            continue

        if symbol in STABLECOINS:
            continue

        if symbol.endswith(LEVERAGED_SUFFIXES):
            continue

        if symbol not in available:
            continue

        if symbol in selected:
            continue

        selected[symbol] = f"{symbol}USDT"

        if len(selected) >= TOP_COINS_COUNT:
            break

    print("RANKING SOURCE:", source)

    print("SELECTED COINS:", list(selected.keys()))

    print("TOTAL SELECTED:", len(selected))

    return selected


# =====================================================
# ALL SYMBOLS
# =====================================================

def get_all_symbols():

    available = get_binance_trading_symbols()

    if available is None:

        print("BINANCE SYMBOL LIST UNAVAILABLE")

        return {}

    symbols = get_top_market_coins(available)

    if "HYPE" in available:

        symbols["HYPE"] = "HYPEUSDT"

    symbols["XAU"] = "GC=F"

    symbols["XAG"] = "SI=F"

    print("FINAL SYMBOL LIST:")

    print(list(symbols.keys()))

    return symbols


# =====================================================
# BINANCE MARKET DATA
# =====================================================

def get_binance_data(symbol, interval, limit=150):

    try:

        url = f"{BINANCE_URL}/api/v3/klines"

        response = SESSION.get(
            url,
            params={
                "symbol": symbol,
                "interval": interval,
                "limit": limit
            },
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, list) or len(data) < 60:
            return None

        df = pd.DataFrame(
            data,
            columns=[
                "time", "open", "high", "low",
                "close", "volume", "close_time",
                "quote_volume", "trades",
                "taker_buy", "taker_quote", "ignore"
            ]
        )

        df["time"] = pd.to_datetime(
            df["time"],
            unit="ms",
            utc=True
        )

        for col in [
            "open",
            "high",
            "low",
            "close",
            "volume"
        ]:

            df[col] = pd.to_numeric(
                df[col],
                errors="coerce"
            )

        df = df[
            [
                "time",
                "open",
                "high",
                "low",
                "close",
                "volume"
            ]
        ]

        return df.dropna().reset_index(drop=True)

    except Exception as e:

        print(
            "BINANCE DATA ERROR:",
            symbol,
            interval,
            e
        )

        return None


# =====================================================
# YAHOO MARKET DATA
# =====================================================

def get_yahoo_data(symbol, interval):

    period_map = {
        "1m": "1d",
        "5m": "5d",
        "15m": "30d",
        "1h": "60d",
        "4h": "60d"
    }

    yahoo_interval = (
        "1h"
        if interval == "4h"
        else interval
    )

    hosts = [
        "https://query1.finance.yahoo.com",
        "https://query2.finance.yahoo.com"
    ]

    for host in hosts:

        try:

            url = f"{host}/v8/finance/chart/{symbol}"

            response = SESSION.get(
                url,
                params={
                    "range": period_map[interval],
                    "interval": yahoo_interval
                },
                timeout=REQUEST_TIMEOUT
            )

            response.raise_for_status()

            payload = response.json()

            result = payload.get(
                "chart", {}
            ).get("result")

            if not result:
                continue

            item = result[0]

            timestamps = item.get("timestamp")

            if not timestamps:
                continue

            quote = item["indicators"]["quote"][0]

            df = pd.DataFrame({

                "time": pd.to_datetime(
                    timestamps,
                    unit="s",
                    utc=True
                ),

                "open": quote["open"],
                "high": quote["high"],
                "low": quote["low"],
                "close": quote["close"],

                "volume": quote.get(
                    "volume",
                    [0] * len(timestamps)
                )

            })

            df = df.dropna(
                subset=[
                    "open",
                    "high",
                    "low",
                    "close"
                ]
            )

            if interval == "4h":

                df = (
                    df.set_index("time")
                    .resample("4h")
                    .agg({
                        "open": "first",
                        "high": "max",
                        "low": "min",
                        "close": "last",
                        "volume": "sum"
                    })
                    .dropna()
                    .reset_index()
                )

            if len(df) >= 60:

                print(
                    "YAHOO DATA OK:",
                    symbol,
                    interval
                )

                return df.reset_index(drop=True)

        except Exception as e:

            print(
                "YAHOO ERROR:",
                symbol,
                interval,
                e
            )

    return None


# =====================================================
# MARKET DATA ROUTER
# =====================================================

def get_market_data(name, symbol, interval):

    if name not in ["XAU", "XAG"]:
        return get_binance_data(symbol, interval, LIMIT)

    if name == "XAU":
        candidates = ["GC=F", "XAUUSD=X"]
    else:
        candidates = ["SI=F", "XAGUSD=X"]

    for candidate in candidates:

        data = get_yahoo_data(candidate, interval)

        if data is not None and len(data) >= 60:
            return data

    return None
