import os
import json
import time
import math
import traceback
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import Rectangle

# ================= CONFIG =================

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()

STATE_FILE = "state.json"

BINANCE_URL = "https://data-api.binance.vision"

TIMEFRAMES = ["5m", "15m", "1h", "4h"]

LIMIT = 150
MIN_CANDLES = 60
MAX_LEVERAGE = 10

TEHRAN = ZoneInfo("Asia/Tehran")

# فقط چهار بازار موردنظر

MARKETS = [
    ("BTC", "BTCUSDT", None),
    ("ETH", "ETHUSDT", None),
    ("XAU", None, ["XAUUSD=X", "GC=F"]),
    ("XAG", None, ["XAGUSD=X", "SI=F"]),
]

# ساعات شروع سشن‌ها

SESSIONS = [
    ("Sydney", "Australia/Sydney", 8, 0),
    ("Tokyo", "Asia/Tokyo", 9, 0),
    ("London", "Europe/London", 8, 0),
    ("New York", "America/New_York", 8, 0),
]

http = requests.Session()
http.headers.update({
    "User-Agent": "MarketAnalystPro/2.0"
})

TIMEOUT = 20


# ================= STATE =================

def load_state():

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

            if not isinstance(data, dict):
                data = {}

    except (OSError, json.JSONDecodeError):
        data = {}

    data.setdefault("signals", [])
    data.setdefault("sent_windows", [])
    data.setdefault("sessions", [])

    return data


def save_state(state):

    tmp = STATE_FILE + ".tmp"

    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(
            state,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(tmp, STATE_FILE)


# ================= TELEGRAM =================

def send_photo(path, caption=None):

    if not BOT_TOKEN or not CHANNEL_ID:
        print("TELEGRAM CONFIG MISSING")
        return False

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendPhoto"
    )

    try:

        with open(path, "rb") as photo:

            response = http.post(
                url,
                data={
                    "chat_id": CHANNEL_ID,
                    "caption": (caption or "")[:1024]
                },
                files={
                    "photo": photo
                },
                timeout=35
            )

        response.raise_for_status()

        result = response.json()

        if result.get("ok"):

            print("TELEGRAM PHOTO SENT")
            return True

        print("TELEGRAM ERROR:", result)

    except Exception as exc:

        print("TELEGRAM ERROR:", repr(exc))

    return False


# ================= BINANCE DATA =================

def get_binance_data(symbol, interval):

    try:

        response = http.get(
            f"{BINANCE_URL}/api/v3/klines",
            params={
                "symbol": symbol,
                "interval": interval,
                "limit": LIMIT
            },
            timeout=TIMEOUT
        )

        response.raise_for_status()

        rows = response.json()

        if not rows:
            return None

        df = pd.DataFrame(
            rows,
            columns=[
                "open_time",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "close_time",
                "quote_volume",
                "trades",
                "taker_base",
                "taker_quote",
                "ignore"
            ]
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

        df["time"] = pd.to_datetime(
            df["open_time"],
            unit="ms",
            utc=True
        )

        df = df.dropna(
            subset=[
                "open",
                "high",
                "low",
                "close"
            ]
        )

        if len(df) < MIN_CANDLES:
            return None

        return df

    except Exception as exc:

        print(
            f"BINANCE DATA ERROR {symbol} {interval}:",
            exc
        )

        return None


# ================= YAHOO DATA =================

def get_yahoo_data(ticker, interval):

    interval_map = {

        "5m": ("5m", "5d"),
        "15m": ("15m", "5d"),
        "1h": ("60m", "1mo"),
        "4h": ("60m", "3mo")

    }

    yahoo_interval, period = interval_map[interval]

    try:

        response = http.get(
            f"https://query1.finance.yahoo.com/"
            f"v8/finance/chart/{ticker}",
            params={
                "range": period,
                "interval": yahoo_interval
            },
            timeout=TIMEOUT
        )

        response.raise_for_status()

        result = response.json()["chart"]["result"]

        if not result:
            return None

        item = result[0]

        quote = item["indicators"]["quote"][0]

        df = pd.DataFrame({

            "time": pd.to_datetime(
                item["timestamp"],
                unit="s",
                utc=True
            ),

            "open": quote["open"],
            "high": quote["high"],
            "low": quote["low"],
            "close": quote["close"],
            "volume": quote.get("volume")

        })

        df = df.dropna(
            subset=[
                "open",
                "high",
                "low",
                "close"
            ]
        )

        if interval == "4h" and not df.empty:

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

        if len(df) < MIN_CANDLES:
            return None

        return df

    except Exception as exc:

        print(
            f"YAHOO DATA ERROR {ticker} {interval}:",
            exc
        )

        return None


# ================= MARKET ROUTER =================

def get_market_data(
    symbol,
    pair,
    yahoo_tickers,
    timeframe
):

    if pair:

        return get_binance_data(
            pair,
            timeframe
        )

    for ticker in yahoo_tickers or []:

        df = get_yahoo_data(
            ticker,
            timeframe
        )

        if df is not None:
            return df

    return None


# ================= INDICATORS =================

def add_indicators(df):

    d = df.copy().reset_index(drop=True)

    d["ema20"] = d["close"].ewm(
        span=20,
        adjust=False
    ).mean()

    d["ema50"] = d["close"].ewm(
        span=50,
        adjust=False
    ).mean()

    previous = d["close"].shift(1)

    tr = pd.concat(
        [
            d["high"] - d["low"],
            (d["high"] - previous).abs(),
            (d["low"] - previous).abs()
        ],
        axis=1
    ).max(axis=1)

    d["atr"] = tr.rolling(14).mean()

    return d


# ================= TREND =================

def trend_direction(df):

    d = add_indicators(df)

    last = d.iloc[-1]

    if last["close"] > last["ema20"] > last["ema50"]:
        return "LONG"

    if last["close"] < last["ema20"] < last["ema50"]:
        return "SHORT"

    return None


# ================= SIGNAL ANALYSIS =================

def analyze_signal(df, direction):

    d = add_indicators(df)

    if len(d) < MIN_CANDLES:
        return None

    last = d.iloc[-1]

    atr = float(last["atr"]) if pd.notna(last["atr"]) else 0

    entry = float(last["close"])

    if atr <= 0 or entry <= 0:
        return None

    previous = d.iloc[-21:-1]

    if direction == "LONG":

        if entry <= float(previous["high"].max()):
            return None

        stop = entry - 1.5 * atr

        targets = [
            entry + 1.5 * (entry - stop),
            entry + 2.5 * (entry - stop),
            entry + 3.5 * (entry - stop)
        ]

    else:

        if entry >= float(previous["low"].min()):
            return None

        stop = entry + 1.5 * atr

        targets = [
            entry - 1.5 * (stop - entry),
            entry - 2.5 * (stop - entry),
            entry - 3.5 * (stop - entry)
        ]

    risk_fraction = abs(entry - stop) / entry

    leverage = min(
        MAX_LEVERAGE,
        max(1, int(0.01 / risk_fraction))
    )

    # Order Block

    ob = None

    for i in range(
        len(d) - 2,
        max(1, len(d) - 18),
        -1
    ):

        candle = d.iloc[i]
        nxt = d.iloc[i + 1]

        if (
            direction == "LONG"
            and candle["close"] < candle["open"]
            and nxt["close"] > candle["high"]
        ):

            ob = (
                float(candle["low"]),
                float(candle["high"])
            )

            break

        if (
            direction == "SHORT"
            and candle["close"] > candle["open"]
            and nxt["close"] < candle["low"]
        ):

            ob = (
                float(candle["low"]),
                float(candle["high"])
            )

            break

    # Fair Value Gap

    fvg = None

    if len(d) >= 3:

        a = d.iloc[-3]
        c = d.iloc[-1]

        if direction == "LONG" and c["low"] > a["high"]:

            fvg = (
                float(a["high"]),
                float(c["low"])
            )

        elif direction == "SHORT" and c["high"] < a["low"]:

            fvg = (
                float(c["high"]),
                float(a["low"])
            )

    body_strength = min(
        10.0,
        abs(
            float(last["close"]) -
            float(last["open"])
        ) / atr * 10
    )

    return {

        "direction": direction,
        "entry": entry,
        "stop": stop,
        "targets": targets,
        "atr": atr,
        "leverage": leverage,

        "support": float(
            d["low"].tail(30).min()
        ),

        "resistance": float(
            d["high"].tail(30).max()
        ),

        "ob": ob,
        "fvg": fvg,

        "candle_time": str(last["time"]),

        "body_strength": body_strength,

        "data": d

    }


# ================= SIGNAL CHART =================

def create_signal_chart(
    symbol,
    timeframe,
    result,
    score,
    aligned
):

    d = (
        result["data"]
        .tail(65)
        .reset_index(drop=True)
    )

    fig, ax = plt.subplots(
        figsize=(12, 7)
    )

    x = mdates.date2num(
        d["time"].dt.to_pydatetime()
    )

    width = (
        (x[-1] - x[0]) /
        max(1, len(x) - 1)
    ) * 0.62 if len(x) > 1 else 0.0005

    width = max(width, 0.00002)

    for i, row in d.iterrows():

        up = row["close"] >= row["open"]

        color = (
            "#176b3a"
            if up
            else "#b56ac7"
        )

        ax.vlines(
            x[i],
            row["low"],
            row["high"],
            color=color,
            linewidth=1
        )

        bottom = min(
            row["open"],
            row["close"]
        )

        height = max(
            abs(row["close"] - row["open"]),
            result["entry"] * 0.00001
        )

        ax.add_patch(
            Rectangle(
                (x[i] - width / 2, bottom),
                width,
                height,
                facecolor=color,
                edgecolor=color,
                linewidth=0.5
            )
        )

    ax.plot(
        x,
        d["ema20"],
        label="EMA 20",
        linewidth=1.2
    )

    ax.plot(
        x,
        d["ema50"],
        label="EMA 50",
        linewidth=1.2
    )

    levels = [

        (result["entry"], "ENTRY"),
        (result["stop"], "STOP LOSS"),
        (result["targets"][0], "TP1"),
        (result["targets"][1], "TP2"),
        (result["targets"][2], "TP3"),
        (result["support"], "SUPPORT"),
        (result["resistance"], "RESISTANCE")

    ]

    for price, label in levels:

        ax.axhline(
            price,
            linestyle="--",
            linewidth=0.85,
            label=f"{label}: {price:.6g}"
        )

    if result["ob"]:

        ax.axhspan(
            *result["ob"],
            alpha=0.15,
            label="Order Block"
        )

    if result["fvg"]:

        ax.axhspan(
            *result["fvg"],
            alpha=0.12,
            label="FVG"
        )

    ax.set_title(
        f"{symbol} | {timeframe} | "
        f"{result['direction']} | "
        f"Leverage {result['leverage']}x | "
        f"Score {score:.1f}",
        fontsize=13,
        weight="bold"
    )

    ax.set_ylabel("Price")

    ax.xaxis_date()

    ax.xaxis.set_major_formatter(
        mdates.DateFormatter(
            "%m-%d %H:%M",
            tz=timezone.utc
        )
    )

    ax.grid(True, alpha=0.2)

    ax.legend(
        loc="upper left",
        fontsize=7,
        ncol=2
    )

    fig.autofmt_xdate()

    fig.tight_layout()

    path = f"best_{symbol}_{timeframe}.png"

    fig.savefig(
        path,
        dpi=145
    )

    plt.close(fig)

    return path


# ================= TEHRAN TIME WINDOWS =================

def active_trading_window():

    now = datetime.now(TEHRAN)

    minute_of_day = (
        now.hour * 60 +
        now.minute
    )

    # 00:00 تا 03:00

    if 0 <= minute_of_day < 180:

        return f"{now.date()}|NIGHT"

    # 16:00 تا 20:00

    if 960 <= minute_of_day < 1200:

        return f"{now.date()}|EVENING"

    return None


# ================= SESSION CLOCKS =================

def get_upcoming_sessions():

    now_utc = datetime.now(timezone.utc)

    upcoming = []

    for name, tz_name, hour, minute in SESSIONS:

        tz = ZoneInfo(tz_name)

        local_now = now_utc.astimezone(tz)

        opening = local_now.replace(
            hour=hour,
            minute=minute,
            second=0,
            microsecond=0
        )

        if opening <= local_now:

            opening += timedelta(days=1)

        remaining = opening - local_now

        if (
            timedelta(0)
            <= remaining
            <= timedelta(minutes=30)
        ):

            upcoming.append(
                (
                    name,
                    tz,
                    local_now,
                    opening,
                    remaining
                )
            )

    return upcoming


def create_session_clock():

    now_utc = datetime.now(timezone.utc)

    fig, axes = plt.subplots(
        2,
        2,
        figsize=(10, 8)
    )

    fig.suptitle(
        "GLOBAL MARKET SESSION CLOCK",
        fontsize=16,
        weight="bold"
    )

    for ax, (
        name,
        tz_name,
        hour,
        minute
    ) in zip(axes.flat, SESSIONS):

        tz = ZoneInfo(tz_name)

        local_now = now_utc.astimezone(tz)

        opening = local_now.replace(
            hour=hour,
            minute=minute,
            second=0,
            microsecond=0
        )

        if opening <= local_now:

            opening += timedelta(days=1)

        remaining = max(
            0,
            int(
                (opening - local_now).total_seconds()
            )
        )

        countdown = (
            f"{remaining // 3600:02d}:"
            f"{(remaining % 3600) // 60:02d}:"
            f"{remaining % 60:02d}"
        )

        ax.set_aspect("equal")
        ax.axis("off")

        ax.add_patch(
            plt.Circle(
                (0.5, 0.57),
                0.32,
                fill=False,
                linewidth=2
            )
        )

        for h in range(12):

            angle = (
                math.pi / 2 -
                h * math.pi / 6
            )

            ax.text(
                0.5 + 0.26 * math.cos(angle),
                0.57 + 0.26 * math.sin(angle),
                str(12 if h == 0 else 12 - h),
                ha="center",
                va="center",
                fontsize=8
            )

        seconds = (
            local_now.hour * 3600
            + local_now.minute * 60
            + local_now.second
        )

        angle = (
            math.pi / 2 -
            seconds / 86400 * 2 * math.pi
        )

        ax.plot(
            [
                0.5,
                0.5 + 0.20 * math.cos(angle)
            ],
            [
                0.57,
                0.57 + 0.20 * math.sin(angle)
            ],
            linewidth=2
        )

        ax.text(
            0.5,
            0.12,
            name,
            ha="center",
            fontsize=13,
            weight="bold"
        )

        ax.text(
            0.5,
            0.02,
            local_now.strftime("%H:%M:%S %Z"),
            ha="center",
            fontsize=9
        )

        ax.text(
            0.5,
            -0.07,
            f"OPENS IN {countdown}",
            ha="center",
            fontsize=9
        )

        ax.set_xlim(0, 1)
        ax.set_ylim(-0.15, 1)

    fig.tight_layout(
        rect=[0, 0, 1, 0.94]
    )

    path = "session_clock.png"

    fig.savefig(
        path,
        dpi=140
    )

    plt.close(fig)

    return path


def check_session_alerts(state):

    upcoming = get_upcoming_sessions()

    if not upcoming:
        return

    sent = set(
        state.get("sessions", [])
    )

    path = create_session_clock()

    for (
        name,
        tz,
        local_now,
        opening,
        remaining
    ) in upcoming:

        key = (
            f"{name}|"
            f"{local_now.date().isoformat()}"
        )

        if key in sent:
            continue

        mins = int(
            remaining.total_seconds() // 60
        )

        caption = (
            f"⏰ {name} session opens soon\n"
            f"Local time: "
            f"{local_now.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
            f"Opening in: {mins} minutes"
        )

        if send_photo(path, caption):

            sent.add(key)

            state["sessions"] = list(sent)[-100:]

            save_state(state)

    try:
        os.remove(path)
    except OSError:
        pass


# ================= MAIN =================

def main():

    print("MAIN STARTED")

    if not BOT_TOKEN or not CHANNEL_ID:

        print("TELEGRAM CONFIG MISSING")
        return

    print("TELEGRAM CONFIG OK")

    state = load_state()

    # سشن‌ها مستقل از ساعات سیگنال بررسی می‌شوند.

    check_session_alerts(state)

    # بررسی ساعت مجاز تهران

    window_key = active_trading_window()

    if window_key is None:

        print(
            "OUTSIDE TEHRAN SIGNAL WINDOWS"
        )

        print("MAIN FINISHED")
        return

    print(
        "ACTIVE TEHRAN WINDOW:",
        window_key
    )

    # اگر در این بازه قبلاً سیگنال فرستاده شده

    if window_key in state.get("sent_windows", []):

        print(
            "ONE SIGNAL ALREADY SENT IN THIS WINDOW"
        )

        print("MAIN FINISHED")
        return

    candidates = []

    # بررسی چهار بازار

    for symbol, pair, yahoo_tickers in MARKETS:

        trend_by_tf = {}
        data_by_tf = {}

        for tf in TIMEFRAMES:

            df = get_market_data(
                symbol,
                pair,
                yahoo_tickers,
                tf
            )

            if df is None:

                print(
                    f"NO DATA: {symbol} {tf}"
                )

                continue

            print(
                f"DATA OK: {symbol} {tf} "
                f"({len(df)} candles)"
            )

            trend_by_tf[tf] = trend_direction(df)

            data_by_tf[tf] = df

            time.sleep(0.12)

        # تایم‌فریم ۱۵ دقیقه و یک ساعت باید هم‌جهت باشند

        direction = trend_by_tf.get("15m")

        if not direction:

            print(
                f"NO 15M TREND: {symbol}"
            )

            continue

        if trend_by_tf.get("1h") != direction:

            print(
                f"NO MULTI-TIMEFRAME AGREEMENT: {symbol}"
            )

            continue

        aligned = sum(
            1
            for tf in TIMEFRAMES
            if trend_by_tf.get(tf) == direction
        )

        if aligned < 2:
            continue

        # ساخت گزینه‌های سیگنال

        for tf, df in data_by_tf.items():

            result = analyze_signal(
                df,
                direction
            )

            if not result:
                continue

            key = (
                f"{symbol}|{tf}|"
                f"{direction}|"
                f"{result['candle_time']}"
            )

            if key in state.get("signals", []):
                continue

            weights = {
                "5m": 2,
                "15m": 8,
                "1h": 10,
                "4h": 7
            }

            score = (
                aligned * 20
                + weights.get(tf, 0)
                + result["body_strength"]
            )

            candidates.append({

                "symbol": symbol,
                "timeframe": tf,
                "result": result,
                "key": key,
                "score": score,
                "aligned": aligned

            })

    print(
        "QUALIFIED CANDIDATES:",
        len(candidates)
    )

    if not candidates:

        print(
            "NO QUALIFIED SIGNAL - WILL RETRY NEXT RUN"
        )

        print("MAIN FINISHED")
        return

    # انتخاب فقط بهترین سیگنال

    candidates.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    best = candidates[0]

    print(
        "BEST SIGNAL SELECTED:",
        best["symbol"],
        best["timeframe"],
        best["result"]["direction"],
        round(best["score"], 2)
    )

    path = create_signal_chart(
        best["symbol"],
        best["timeframe"],
        best["result"],
        best["score"],
        best["aligned"]
    )

    # ارسال فقط یک تصویر

    if send_photo(path):

        state.setdefault(
            "signals",
            []
        ).append(best["key"])

        state["signals"] = (
            state["signals"][-1000:]
        )

        state.setdefault(
            "sent_windows",
            []
        ).append(window_key)

        state["sent_windows"] = (
            state["sent_windows"][-100:]
        )

        save_state(state)

        print(
            "BEST SIGNAL SENT FOR WINDOW:",
            window_key
        )

    else:

        print(
            "SIGNAL SEND FAILED - WILL RETRY NEXT RUN"
        )

    try:
        os.remove(path)
    except OSError:
        pass

    print("MAIN FINISHED")


# ================= ENTRY POINT =================

if __name__ == "__main__":

    try:

        main()

    except Exception as exc:

        print(
            "FATAL ERROR:",
            repr(exc)
        )

        traceback.print_exc()

        raise
