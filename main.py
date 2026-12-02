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
                files={"photo": photo},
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
            params={"quotes": "USD"},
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

def get_top_market_coins():

    print("GETTING TOP MARKET COINS...")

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

    symbols = get_top_market_coins()

    available = get_binance_trading_symbols()

    if available and "HYPE" in available:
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

        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(
                df[col],
                errors="coerce"
            )

        df = df[
            ["time", "open", "high", "low", "close", "volume"]
        ]

        return df.dropna().reset_index(drop=True)

    except Exception as e:
        print("BINANCE DATA ERROR:", symbol, interval, e)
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

    yahoo_interval = "1h" if interval == "4h" else interval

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

            result = payload.get("chart", {}).get("result")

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
                subset=["open", "high", "low", "close"]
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
                print("YAHOO DATA OK:", symbol, interval)
                return df.reset_index(drop=True)

        except Exception as e:
            print("YAHOO ERROR:", symbol, interval, e)

    return None


# =====================================================
# MARKET DATA ROUTER
# =====================================================

def get_market_data(name, symbol, interval):

    if name not in ["XAU", "XAG"]:
        return get_binance_data(symbol, interval, LIMIT)

    candidates = (
        ["GC=F", "XAUUSD=X"]
        if name == "XAU"
        else ["SI=F", "XAGUSD=X"]
    )

    for candidate in candidates:

        data = get_yahoo_data(candidate, interval)

        if data is not None and len(data) >= 60:
            return data

    return None


# =====================================================
# INDICATORS
# =====================================================

def calculate_indicators(df):

    df = df.copy()

    df["EMA20"] = df["close"].ewm(
        span=20,
        adjust=False
    ).mean()

    df["EMA50"] = df["close"].ewm(
        span=50,
        adjust=False
    ).mean()

    previous_close = df["close"].shift(1)

    tr1 = df["high"] - df["low"]
    tr2 = (df["high"] - previous_close).abs()
    tr3 = (df["low"] - previous_close).abs()

    df["TR"] = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    df["ATR"] = df["TR"].rolling(14).mean()

    return df


# =====================================================
# LEVERAGE
# =====================================================

def calculate_leverage(entry, atr):

    if entry <= 0 or atr <= 0:
        return 1

    volatility = atr / entry * 100

    if volatility <= 0.25:
        leverage = 10
    elif volatility <= 0.50:
        leverage = 5
    elif volatility <= 1:
        leverage = 3
    elif volatility <= 2:
        leverage = 2
    else:
        leverage = 1

    return min(leverage, MAX_LEVERAGE)


# =====================================================
# ORDER BLOCK
# =====================================================

def detect_order_block(df, direction):

    recent = df.iloc[-13:-2]

    if direction == "LONG":
        candidates = recent[recent["close"] < recent["open"]]
    else:
        candidates = recent[recent["close"] > recent["open"]]

    if candidates.empty:
        return None

    candle = candidates.iloc[-1]

    return (
        float(candle["low"]),
        float(candle["high"])
    )


# =====================================================
# FAIR VALUE GAP
# =====================================================

def detect_fvg(df):

    if len(df) < 5:
        return None

    a = df.iloc[-4]
    c = df.iloc[-2]

    if a["high"] < c["low"]:
        return {
            "type": "BULLISH",
            "low": float(a["high"]),
            "high": float(c["low"])
        }

    if a["low"] > c["high"]:
        return {
            "type": "BEARISH",
            "low": float(c["high"]),
            "high": float(a["low"])
        }

    return None


# =====================================================
# SUPPORT AND RESISTANCE
# =====================================================

def get_support_resistance(df):

    recent = df.iloc[-51:-1]

    return (
        float(recent["low"].min()),
        float(recent["high"].max())
    )


# =====================================================
# SIGNAL DETECTION
# =====================================================

def detect_signal(df):

    if df is None or len(df) < 60:
        return None

    df = calculate_indicators(df)

    last = df.iloc[-2]
    history = df.iloc[-22:-2]

    atr = float(last["ATR"])

    if pd.isna(atr) or atr <= 0:
        return None

    entry = float(last["close"])

    if entry <= 0:
        return None

    previous_high = float(history["high"].max())
    previous_low = float(history["low"].min())

    body = abs(float(last["close"]) - float(last["open"]))

    if body < atr * 0.25:
        return None

    direction = None

    if (
        last["close"] > previous_high
        and last["EMA20"] > last["EMA50"]
        and last["close"] > last["open"]
    ):
        direction = "LONG"

    elif (
        last["close"] < previous_low
        and last["EMA20"] < last["EMA50"]
        and last["close"] < last["open"]
    ):
        direction = "SHORT"

    if direction is None:
        return None

    support, resistance = get_support_resistance(df)

    order_block = detect_order_block(df, direction)
    fvg = detect_fvg(df)

    if direction == "LONG":

        structural_stop = order_block[0] if order_block else support

        stop = min(
            structural_stop,
            entry - atr * 1.2
        )

        risk = entry - stop

        if risk <= 0:
            return None

        tp1 = entry + risk * 1.5
        tp2 = entry + risk * 2
        tp3 = entry + risk * 3

    else:

        structural_stop = order_block[1] if order_block else resistance

        stop = max(
            structural_stop,
            entry + atr * 1.2
        )

        risk = stop - entry

        if risk <= 0:
            return None

        tp1 = entry - risk * 1.5
        tp2 = entry - risk * 2
        tp3 = entry - risk * 3

    leverage = calculate_leverage(entry, atr)

    return {
        "direction": direction,
        "entry": entry,
        "stop": stop,
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "atr": atr,
        "leverage": leverage,
        "support": support,
        "resistance": resistance,
        "order_block": order_block,
        "fvg": fvg,
        "candle_time": str(last["time"])
    }


# =====================================================
# SIGNAL CHART
# =====================================================

def create_signal_chart(name, interval, df, signal):

    filename = f"signal_{name}_{interval}.png"

    df = calculate_indicators(df.tail(70).copy())

    fig, ax = plt.subplots(figsize=(15, 9))

    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)

    for i, (_, row) in enumerate(df.iterrows()):

        color = GREEN if row["close"] >= row["open"] else PURPLE

        ax.plot(
            [i, i],
            [row["low"], row["high"]],
            color=color,
            linewidth=1.2
        )

        bottom = min(row["open"], row["close"])
        height = abs(row["close"] - row["open"])

        if height == 0:
            height = 0.000001

        ax.add_patch(
            Rectangle(
                (i - 0.3, bottom),
                0.6,
                height,
                facecolor=color,
                edgecolor=color
            )
        )

    ax.plot(
        range(len(df)),
        df["EMA20"],
        color=BLUE,
        linewidth=1.2,
        label="EMA20"
    )

    ax.plot(
        range(len(df)),
        df["EMA50"],
        color=GOLD,
        linewidth=1.2,
        label="EMA50"
    )

    levels = [
        (signal["entry"], "ENTRY", BLUE),
        (signal["stop"], "STOP LOSS", RED),
        (signal["tp1"], "TP1", GREEN),
        (signal["tp2"], "TP2", GREEN),
        (signal["tp3"], "TP3", GREEN)
    ]

    for price, label, color in levels:

        ax.axhline(
            price,
            color=color,
            linestyle="--",
            linewidth=1.2
        )

        ax.text(
            len(df) + 1,
            price,
            f"{label}: {price:.6g}",
            color=WHITE,
            fontsize=9
        )

    if signal["order_block"]:

        ob = signal["order_block"]

        ax.axhspan(
            ob[0],
            ob[1],
            color="#FF9800",
            alpha=0.20
        )

        ax.text(
            2,
            ob[1],
            "ORDER BLOCK",
            color="#FF9800"
        )

    if signal["fvg"]:

        fvg = signal["fvg"]

        ax.axhspan(
            fvg["low"],
            fvg["high"],
            color="#00BCD4",
            alpha=0.20
        )

        ax.text(
            2,
            fvg["high"],
            "FVG",
            color="#00BCD4"
        )

    ax.axhline(
        signal["support"],
        color=GRAY,
        linestyle=":"
    )

    ax.axhline(
        signal["resistance"],
        color=GRAY,
        linestyle=":"
    )

    ax.set_title(
        f"{name} | {interval} | {signal['direction']}",
        color=WHITE,
        fontsize=20,
        fontweight="bold"
    )

    info = (
        f"ENTRY: {signal['entry']:.6g}\n"
        f"STOP LOSS: {signal['stop']:.6g}\n"
        f"TP1: {signal['tp1']:.6g}\n"
        f"TP2: {signal['tp2']:.6g}\n"
        f"TP3: {signal['tp3']:.6g}\n"
        f"LEVERAGE: {signal['leverage']}x"
    )

    ax.text(
        0.02,
        0.97,
        info,
        transform=ax.transAxes,
        verticalalignment="top",
        color=WHITE,
        fontsize=11,
        bbox={
            "facecolor": BG,
            "alpha": 0.9,
            "pad": 10
        }
    )

    ax.grid(
        True,
        color="#37474F",
        alpha=0.4
    )

    ax.tick_params(colors=WHITE)

    ax.set_xlim(-1, len(df) + 10)

    ax.set_ylabel("PRICE", color=WHITE)
    ax.set_xlabel("CANDLES", color=WHITE)

    plt.tight_layout()

    plt.savefig(
        filename,
        dpi=160,
        facecolor=BG
    )

    plt.close(fig)

    return filename


# =====================================================
# SIGNAL ENGINE
# =====================================================

def check_signals(state, symbols):

    for name, symbol in symbols.items():

        for interval in TIMEFRAMES:

            image_file = None

            try:
                print("CHECKING:", name, interval)

                df = get_market_data(name, symbol, interval)

                if df is None or len(df) < 60:
                    print("INSUFFICIENT DATA:", name, interval)
                    continue

                signal = detect_signal(df)

                if signal is None:
                    print("NO SIGNAL:", name, interval)
                    continue

                candle_key = (
                    f"{name}_{interval}_{signal['candle_time']}"
                )

                if state["signal_alerts"].get(candle_key):
                    print("DUPLICATE SIGNAL:", candle_key)
                    continue

                image_file = create_signal_chart(
                    name,
                    interval,
                    df,
                    signal
                )

                success = send_photo(image_file, "")

                if success:

                    state["signal_alerts"][candle_key] = True

                    save_state(state)

                    print(
                        "SIGNAL SENT:",
                        name,
                        interval,
                        signal["direction"],
                        "LEVERAGE:",
                        signal["leverage"]
                    )

                time.sleep(0.5)

            except Exception as e:
                print("SIGNAL ERROR:", name, interval, e)

            finally:

                if image_file and os.path.exists(image_file):
                    os.remove(image_file)


# =====================================================
# SESSION CLOCK HELPERS
# =====================================================

def get_next_open(session, now_utc):

    tz = ZoneInfo(session["timezone"])

    local_now = now_utc.astimezone(tz)

    opening = local_now.replace(
        hour=session["open_hour"],
        minute=session["open_minute"],
        second=0,
        microsecond=0
    )

    if opening <= local_now:
        opening = opening + timedelta(days=1)

    return opening


def draw_analog_clock(ax, local_time, color):

    ax.set_facecolor(BG)

    ax.set_xlim(-1.3, 1.3)
    ax.set_ylim(-1.3, 1.3)

    ax.set_aspect("equal")
    ax.axis("off")

    ax.add_patch(
        Circle(
            (0, 0),
            1,
            edgecolor=color,
            facecolor="#17232D",
            linewidth=3
        )
    )

    for i in range(12):

        angle = pi / 2 - i * 2 * pi / 12

        x1 = 0.88 * cos(angle)
        y1 = 0.88 * sin(angle)

        x2 = 0.96 * cos(angle)
        y2 = 0.96 * sin(angle)

        ax.plot(
            [x1, x2],
            [y1, y2],
            color=WHITE,
            linewidth=2
        )

        ax.text(
            0.75 * cos(angle),
            0.75 * sin(angle),
            str(12 if i == 0 else i),
            color=WHITE,
            ha="center",
            va="center",
            fontsize=9
        )

    hour = local_time.hour % 12
    minute = local_time.minute
    second = local_time.second

    hour_angle = pi / 2 - 2 * pi * (hour + minute / 60) / 12
    minute_angle = pi / 2 - 2 * pi * minute / 60
    second_angle = pi / 2 - 2 * pi * second / 60

    ax.plot(
        [0, 0.48 * cos(hour_angle)],
        [0, 0.48 * sin(hour_angle)],
        color=WHITE,
        linewidth=5,
        solid_capstyle="round"
    )

    ax.plot(
        [0, 0.70 * cos(minute_angle)],
        [0, 0.70 * sin(minute_angle)],
        color=color,
        linewidth=3,
        solid_capstyle="round"
    )

    ax.plot(
        [0, 0.82 * cos(second_angle)],
        [0, 0.82 * sin(second_angle)],
        color=RED,
        linewidth=1
    )

    ax.add_patch(
        Circle(
            (0, 0),
            0.045,
            color=WHITE
        )
    )


# =====================================================
# SESSION CLOCK IMAGE
# =====================================================

def create_session_clock(now_utc):

    filename = "session_clock.png"

    fig, axes = plt.subplots(
        2,
        2,
        figsize=(13, 10)
    )

    fig.patch.set_facecolor(BG)

    fig.suptitle(
        "GLOBAL FOREX MARKET SESSIONS",
        color=WHITE,
        fontsize=22,
        fontweight="bold",
        y=0.98
    )

    for ax, session in zip(axes.flatten(), SESSIONS):

        tz = ZoneInfo(session["timezone"])

        local_now = now_utc.astimezone(tz)

        next_open = get_next_open(session, now_utc)

        remaining = next_open - local_now

        total_seconds = max(0, int(remaining.total_seconds()))

        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        is_open = (
            session["open_hour"] <= local_now.hour
            < session["close_hour"]
        )

        status = "SESSION OPEN" if is_open else "SESSION CLOSED"

        draw_analog_clock(
            ax,
            local_now,
            session["color"]
        )

        ax.set_title(
            session["name"],
            color=session["color"],
            fontsize=16,
            fontweight="bold",
            pad=12
        )

        ax.text(
            0,
            -1.12,
            local_now.strftime("%H:%M:%S"),
            color=WHITE,
            ha="center",
            fontsize=16,
            fontweight="bold"
        )

        ax.text(
            0,
            -1.32,
            status,
            color=session["color"],
            ha="center",
            fontsize=10
        )

        ax.text(
            0,
            -1.49,
            f"NEXT OPEN: {hours:02d}:{minutes:02d}:{seconds:02d}",
            color=WHITE,
            ha="center",
            fontsize=9
        )

    plt.tight_layout(rect=[0, 0.02, 1, 0.94])

    plt.savefig(
        filename,
        dpi=170,
        facecolor=BG
    )

    plt.close(fig)

    return filename


# =====================================================
# SESSION ALERTS
# =====================================================

def check_session_alerts(state):

    now_utc = datetime.now(UTC)

    for session in SESSIONS:

        local_tz = ZoneInfo(session["timezone"])

        local_now = now_utc.astimezone(local_tz)

        opening = local_now.replace(
            hour=session["open_hour"],
            minute=session["open_minute"],
            second=0,
            microsecond=0
        )

        alert_time = opening - timedelta(minutes=30)

        opening_utc = opening.astimezone(UTC)
        alert_utc = alert_time.astimezone(UTC)

        if not (alert_utc <= now_utc < opening_utc):
            continue

        alert_key = (
            f"{session['name']}_"
            f"{local_now.date().isoformat()}"
        )

        if state["session_alerts"].get(alert_key):
            continue

        image_file = None

        try:

            image_file = create_session_clock(now_utc)

            remaining = opening_utc - now_utc

            total_seconds = max(0, int(remaining.total_seconds()))

            hours, remainder = divmod(total_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)

            caption = (
                f"⏰ {session['name']} SESSION\n\n"
                f"OPENING IN: {hours:02d}:{minutes:02d}:{seconds:02d}\n"
                f"LOCAL OPENING TIME: {opening.strftime('%H:%M')}\n"
                f"TIMEZONE: {session['timezone']}"
            )

                        success = send_photo(
                image_file,
                caption
            )

            if success:
                state["session_alerts"][alert_key] = True
                save_state(state)
