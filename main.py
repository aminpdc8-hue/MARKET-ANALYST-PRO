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

STATE_FILE = "state.json"

UTC = timezone.utc
TEHRAN = ZoneInfo("Asia/Tehran")

GREEN = "#006400"
PURPLE = "#D8B4FE"
RED = "#FF4444"
BLUE = "#00BFFF"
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

    if not BOT_TOKEN or not CHANNEL_ID:
        return False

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
            timeout=25
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, list):
            return None

        if len(data) < 60:
            return None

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

        period = period_map.get(
            interval,
            "60d"
        )

        # آدرس اصلاح‌شده Yahoo Finance

        url = (
            f"https://query1.finance.yahoo.com/"
            f"v8/finance/chart/{symbol}"
        )

        response = requests.get(
            url,
            params={
                "range": period,
                "interval": yahoo_interval
            },
            headers={
                "User-Agent": "Mozilla/5.0"
            },
            timeout=30
        )

        response.raise_for_status()

        result = response.json()["chart"]["result"]

        if not result:
            return None

        item = result[0]

        timestamps = item.get("timestamp")

        if not timestamps:
            return None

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

        return df.reset_index(drop=True)

    except Exception as e:

        print(
            "YAHOO DATA ERROR:",
            symbol,
            interval,
            e
        )

        return None


# =====================================================
# MARKET DATA ROUTER
# =====================================================

def get_market_data(name, interval):

    if name in ["BTC", "ETH", "HYPE"]:

        symbol = SYMBOLS[name]

        data = get_binance_data(
            symbol,
            interval,
            LIMIT
        )

        if data is not None and len(data) >= 60:
            return data

        yahoo_symbols = {
            "BTC": "BTC-USD",
            "ETH": "ETH-USD",
            "HYPE": "HYPE-USD"
        }

        data = get_yahoo_data(
            yahoo_symbols[name],
            interval
        )

        if data is not None and len(data) >= 60:
            return data

        return None

    if name == "XAU":

        yahoo_symbols = [
            "XAUUSD=X",
            "GC=F"
        ]

    elif name == "XAG":

        yahoo_symbols = [
            "XAGUSD=X",
            "SI=F"
        ]

    else:

        return None

    for symbol in yahoo_symbols:

        data = get_yahoo_data(
            symbol,
            interval
        )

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

    tr2 = (
        df["high"] - previous_close
    ).abs()

    tr3 = (
        df["low"] - previous_close
    ).abs()

    df["TR"] = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    df["ATR"] = df["TR"].rolling(14).mean()

    return df


# =====================================================
# ORDER BLOCK
# =====================================================

def detect_order_block(df, direction):

    recent = df.iloc[-13:-1]

    if direction == "LONG":

        candidates = recent[
            recent["close"] < recent["open"]
        ]

    else:

        candidates = recent[
            recent["close"] > recent["open"]
        ]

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

    if len(df) < 3:
        return None

    a = df.iloc[-3]

    c = df.iloc[-1]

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

    recent = df.iloc[-50:]

    support = float(
        recent["low"].min()
    )

    resistance = float(
        recent["high"].max()
    )

    return support, resistance


# =====================================================
# SIGNAL DETECTION
# =====================================================

def detect_signal(df):

    if df is None or len(df) < 60:
        return None

    df = calculate_indicators(df)

    # آخرین کندل بسته‌شده

    last = df.iloc[-2]

    history = df.iloc[-22:-2]

    atr = float(last["ATR"])

    if pd.isna(atr) or atr <= 0:
        return None

    price = float(last["close"])

    if price <= 0:
        return None

    previous_high = float(
        history["high"].max()
    )

    previous_low = float(
        history["low"].min()
    )

    body = abs(
        float(last["close"]) -
        float(last["open"])
    )

    if body < atr * 0.25:
        return None

    direction = None

    # LONG

    if (
        last["close"] > previous_high
        and last["EMA20"] > last["EMA50"]
        and last["close"] > last["open"]
    ):

        direction = "LONG"

    # SHORT

    elif (
        last["close"] < previous_low
        and last["EMA20"] < last["EMA50"]
        and last["close"] < last["open"]
    ):

        direction = "SHORT"

    if direction is None:
        return None

    support, resistance = get_support_resistance(df)

    order_block = detect_order_block(
        df,
        direction
    )

    fvg = detect_fvg(df)

    entry = price

    if direction == "LONG":

        structural_stop = (
            order_block[0]
            if order_block
            else support
        )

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

        structural_stop = (
            order_block[1]
            if order_block
            else resistance
        )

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

    rr = abs(tp1 - entry) / abs(entry - stop)

    if rr < MIN_RR:
        return None

    return {
        "direction": direction,
        "entry": entry,
        "stop": stop,
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "atr": atr,
        "support": support,
        "resistance": resistance,
        "order_block": order_block,
        "fvg": fvg,
        "candle_time": str(last["time"])
    }


# =====================================================
# CHART
# =====================================================

def create_signal_chart(
    name,
    interval,
    df,
    signal
):

    filename = f"signal_{name}_{interval}.png"

    df = df.tail(70).copy()

    df = calculate_indicators(df)

    fig, ax = plt.subplots(
        figsize=(15, 9)
    )

    fig.patch.set_facecolor(BG)

    ax.set_facecolor(BG)

    # CANDLESTICKS

    for i, (_, row) in enumerate(df.iterrows()):

        color = (
            GREEN
            if row["close"] >= row["open"]
            else PURPLE
        )

        ax.plot(
            [i, i],
            [row["low"], row["high"]],
            color=color,
            linewidth=1.2
        )

        body_bottom = min(
            row["open"],
            row["close"]
        )

        body_height = abs(
            row["close"] -
            row["open"]
        )

        if body_height == 0:
            body_height = 0.000001

        candle = Rectangle(
            (i - 0.3, body_bottom),
            0.6,
            body_height,
            facecolor=color,
            edgecolor=color
        )

        ax.add_patch(candle)

    # EMA

    ax.plot(
        range(len(df)),
        df["EMA20"],
        color=BLUE,
        linewidth=1.2,
        label="EMA 20"
    )

    ax.plot(
        range(len(df)),
        df["EMA50"],
        color="#FFA500",
        linewidth=1.2,
        label="EMA 50"
    )

    # SIGNAL LEVELS

    levels = [
        (
            signal["entry"],
            "ENTRY",
            BLUE
        ),
        (
            signal["stop"],
            "STOP LOSS",
            RED
        ),
        (
            signal["tp1"],
            "TP1",
            GREEN
        ),
        (
            signal["tp2"],
            "TP2",
            GREEN
        ),
        (
            signal["tp3"],
            "TP3",
            GREEN
        )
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
            f"{label}: {price:.5f}",
            color=WHITE,
            fontsize=9,
            va="center"
        )

    # ORDER BLOCK

    ob = signal["order_block"]

    if ob:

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
            color="#FF9800",
            fontsize=9
        )

    # FVG

    fvg = signal["fvg"]

    if fvg:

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
            color="#00BCD4",
            fontsize=9
        )

    # SUPPORT / RESISTANCE

    ax.axhline(
        signal["support"],
        color="#607D8B",
        linestyle=":",
        alpha=0.8
    )

    ax.axhline(
        signal["resistance"],
        color="#607D8B",
        linestyle=":",
        alpha=0.8
    )

    # TITLE

    direction = signal["direction"]

    ax.set_title(
        f"{name}  |  {interval}  |  {direction}",
        color=WHITE,
        fontsize=20,
        fontweight="bold",
        pad=20
    )

    # INFORMATION BOX

    info = (
        f"ENTRY: {signal['entry']:.5f}\n"
        f"STOP LOSS: {signal['stop']:.5f}\n"
        f"TP1: {signal['tp1']:.5f}\n"
        f"TP2: {signal['tp2']:.5f}\n"
        f"TP3: {signal['tp3']:.5f}"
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

    ax.tick_params(
        colors=WHITE
    )

    ax.set_xlim(
        -1,
        len(df) + 10
    )

    ax.set_ylabel(
        "PRICE",
        color=WHITE
    )

    ax.set_xlabel(
        "CANDLES",
        color=WHITE
    )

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

def check_signals(state):

    for name in SYMBOLS:

        for interval in TIMEFRAMES:

            image_file = None

            try:

                print(
                    "CHECKING:",
                    name,
                    interval
                )

                df = get_market_data(
                    name,
                    interval
                )

                if df is None or len(df) < 60:

                    print(
                        "INSUFFICIENT DATA:",
                        name,
                        interval
                    )

                    continue

                df = calculate_indicators(df)

                signal = detect_signal(df)

                if signal is None:

                    print(
                        "NO SIGNAL:",
                        name,
                        interval
                    )

                    continue

                candle_key = (
                    f"{name}_{interval}_"
                    f"{signal['candle_time']}"
                )

                if state["signal_alerts"].get(candle_key):

                    print(
                        "DUPLICATE SIGNAL:",
                        candle_key
                    )

                    continue

                image_file = create_signal_chart(
                    name,
                    interval,
                    df,
                    signal
                )

                # فقط تصویر، بدون متن جداگانه

                success = send_photo(
                    image_file,
                    ""
                )

                if success:

                    state["signal_alerts"][candle_key] = True

                    save_state(state)

                    print(
                        "SIGNAL SENT:",
                        name,
                        interval,
                        signal["direction"]
                    )

                if image_file and os.path.exists(image_file):

                    os.remove(image_file)

                time.sleep(1)

            except Exception as e:

                print(
                    "SIGNAL ERROR:",
                    name,
                    interval,
                    e
                )

                if image_file and os.path.exists(image_file):

                    os.remove(image_file)


# =====================================================
# SESSION CLOCK
# =====================================================

def create_session_clock(now_utc):

    filename = "session_clock.png"

    fig, ax = plt.subplots(
        figsize=(12, 6)
    )

    fig.patch.set_facecolor(BG)

    ax.set_facecolor(BG)

    sessions = [
        ("SYDNEY", 21, 6, "#FF9800"),
        ("TOKYO", 0, 9, "#2196F3"),
        ("LONDON", 7, 16, "#4CAF50"),
        ("NEW YORK", 12, 21, "#9C27B0")
    ]

    for i, (name, start, end, color) in enumerate(sessions):

        if end < start:

            ax.barh(
                i,
                24 - start,
                left=start,
                color=color
            )

            ax.barh(
                i,
                end,
                left=0,
                color=color
            )

        else:

            ax.barh(
                i,
                end - start,
                left=start,
                color=color
            )

        ax.text(
            12,
            i,
            name,
            color=WHITE,
            ha="center",
            va="center",
            fontweight="bold"
        )

    ax.set_xlim(0, 24)

    ax.set_xticks(
        range(0, 25, 2)
    )

    ax.set_yticks([])

    ax.set_xlabel(
        "UTC TIME",
        color=WHITE
    )

    ax.set_title(
        "FOREX MARKET SESSIONS",
        color=WHITE,
        fontsize=18
    )

    ax.tick_params(
        colors=WHITE
    )

    ax.grid(
        axis="x",
        color=GRAY,
        alpha=0.3
    )

    plt.tight_layout()

    plt.savefig(
        filename,
        dpi=150,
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

        local_tz = ZoneInfo(
            session["timezone"]
        )

        local_now = now_utc.astimezone(
            local_tz
        )

        opening = local_now.replace(
            hour=session["open_hour"],
            minute=session["open_minute"],
            second=0,
            microsecond=0
        )

        alert_time = opening - timedelta(
            minutes=30
        )

        opening_utc = opening.astimezone(UTC)

        alert_utc = alert_time.astimezone(UTC)

        if not (
            alert_utc <= now_utc < opening_utc
        ):

            continue

        alert_key = (
            f"{session['name']}_"
            f"{local_now.date().isoformat()}"
        )

        if state["session_alerts"].get(alert_key):

            continue

        image_file = create_session_clock(
            now_utc
        )

        caption = (
            f"⏰ {session['name']} SESSION STARTS IN 30 MINUTES\n\n"
            f"Opening Time: {opening.strftime('%H:%M')}\n"
            f"Timezone: {session['timezone']}\n"
            f"Current Local Time: {local_now.strftime('%H:%M')}\n\n"
            f"FOREX MARKET SESSIONS"
        )

        success = send_photo(
            image_file,
            caption
        )

        if success:

            state["session_alerts"][alert_key] = True

            save_state(state)

            print(
                "SESSION ALERT SENT:",
                session["name"],
                alert_key
            )

        if os.path.exists(image_file):

            os.remove(image_file)


# =====================================================
# DAILY CLEANUP
# =====================================================

def cleanup_old_signals(state):

    signals = state.get(
        "signal_alerts",
        {}
    )

    if len(signals) > 3000:

        keys = list(signals.keys())

        for key in keys[:-1500]:

            signals.pop(key, None)

        state["signal_alerts"] = signals

        save_state(state)


# =====================================================
# MAIN
# =====================================================

def main():

    print("====================================")

    print("MARKET ANALYST PRO STARTED")

    print("====================================")

    if not BOT_TOKEN or not CHANNEL_ID:

        print("ERROR: TELEGRAM SECRETS MISSING")

        return

    state = load_state()

    check_session_alerts(state)

    check_signals(state)

    cleanup_old_signals(state)

    print("====================================")

    print("MARKET ANALYST PRO FINISHED")

    print("====================================")


if __name__ == "__main__":

    main()
