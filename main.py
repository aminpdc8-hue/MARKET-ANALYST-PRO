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

# ===================== CONFIG =====================
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
STATE_FILE = "state.json"
BINANCE = "https://data-api.binance.vision"
COINGECKO = "https://api.coingecko.com/api/v3"
TIMEFRAMES = ["1m", "5m", "15m", "1h", "4h"]
LIMIT = 150
TOP_N = 20
MAX_LEVERAGE = 10
MIN_DATA = 60

STABLES = {
    "USDT", "USDC", "BUSD", "FDUSD", "TUSD", "DAI",
    "USDE", "USDS", "USDD", "UST", "USTC", "EUR",
    "EURT", "PYUSD", "USDP"
}

SESSION_LIST = [
    ("Sydney", "Australia/Sydney", 8, 0),
    ("Tokyo", "Asia/Tokyo", 9, 0),
    ("London", "Europe/London", 8, 0),
    ("New York", "America/New_York", 8, 0),
]

session = requests.Session()
session.headers.update({"User-Agent": "MarketAnalystPro/1.0"})
session_timeout = 20


# ===================== STATE / TELEGRAM =====================

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {"signals": [], "sessions": []}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def telegram_photo(path, caption=None):
    if not BOT_TOKEN or not CHANNEL_ID:
        print("TELEGRAM CONFIG MISSING")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"

    try:
        with open(path, "rb") as photo:
            files = {"photo": photo}
            data = {"chat_id": CHANNEL_ID}

            if caption:
                data["caption"] = caption[:1024]

            response = session.post(
                url,
                data=data,
                files=files,
                timeout=30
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


# ===================== MARKET UNIVERSE =====================

def get_binance_symbols():
    try:
        r = session.get(
            f"{BINANCE}/api/v3/exchangeInfo",
            timeout=session_timeout
        )
        r.raise_for_status()

        items = r.json().get("symbols", [])

        return {
            x["symbol"]
            for x in items
            if x.get("status") == "TRADING"
            and x.get("quoteAsset") == "USDT"
            and x.get("isSpotTradingAllowed", True)
        }

    except Exception as exc:
        print("BINANCE SYMBOL ERROR:", repr(exc))
        return set()


def get_top_coins():
    try:
        r = session.get(
            f"{COINGECKO}/coins/markets",
            params={
                "vs_currency": "usd",
                "order": "market_cap_desc",
                "per_page": 100,
                "page": 1,
                "sparkline": "false"
            },
            timeout=session_timeout
        )

        r.raise_for_status()
        coins = r.json()

        output = []

        for coin in coins:
            symbol = str(coin.get("symbol", "")).upper()

            if not symbol or symbol in STABLES:
                continue

            if symbol.endswith(
                ("BULL", "BEAR", "3L", "3S", "UP", "DOWN")
            ):
                continue

            output.append((symbol, coin.get("name", symbol)))

            if len(output) >= TOP_N * 2:
                break

        return output

    except Exception as exc:
        print("COINGECKO ERROR:", repr(exc))
        return []


def build_universe(binance_symbols):

    coins = get_top_coins()

    selected = []
    seen = set()

    for symbol, name in coins:

        pair = symbol + "USDT"

        if pair in binance_symbols and symbol not in seen:
            selected.append((symbol, pair, name))
            seen.add(symbol)

        if len(selected) >= TOP_N:
            break

    # Add HYPE if tradable.
    if "HYPEUSDT" in binance_symbols and "HYPE" not in seen:
        selected.append(("HYPE", "HYPEUSDT", "Hyperliquid"))

    # Precious metals.
    selected.extend([
        ("XAU", "XAUUSD", "Gold"),
        ("XAG", "XAGUSD", "Silver")
    ])

    print(
        "SYMBOLS FOUND:",
        len(selected),
        [x[0] for x in selected]
    )

    return selected


# ===================== MARKET DATA =====================

def get_binance_data(symbol, interval):

    try:
        r = session.get(
            f"{BINANCE}/api/v3/klines",
            params={
                "symbol": symbol,
                "interval": interval,
                "limit": LIMIT
            },
            timeout=session_timeout
        )

        r.raise_for_status()
        rows = r.json()

        if not rows:
            return None

        df = pd.DataFrame(
            rows,
            columns=[
                "open_time", "open", "high", "low",
                "close", "volume", "close_time",
                "quote_volume", "trades", "taker_base",
                "taker_quote", "ignore"
            ]
        )

        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df["time"] = pd.to_datetime(
            df["open_time"],
            unit="ms",
            utc=True
        )

        df = df.dropna(
            subset=["open", "high", "low", "close"]
        )

        return df if len(df) >= MIN_DATA else None

    except Exception as exc:
        print(
            f"DATA ERROR {symbol} {interval}:",
            str(exc)[:180]
        )
        return None


def get_yahoo_data(ticker, interval):

    mapping = {
        "1m": ("1m", "1d"),
        "5m": ("5m", "5d"),
        "15m": ("15m", "5d"),
        "1h": ("60m", "1mo"),
        "4h": ("60m", "3mo")
    }

    iv, period = mapping[interval]

    try:
        url = (
            "https://query1.finance.yahoo.com/"
            f"v8/finance/chart/{ticker}"
        )

        r = session.get(
            url,
            params={
                "range": period,
                "interval": iv
            },
            timeout=session_timeout
        )

        r.raise_for_status()

        result = r.json()["chart"]["result"]

        if not result:
            return None

        item = result[0]
        q = item["indicators"]["quote"][0]

        df = pd.DataFrame({
            "time": pd.to_datetime(
                item["timestamp"],
                unit="s",
                utc=True
            ),
            "open": q["open"],
            "high": q["high"],
            "low": q["low"],
            "close": q["close"],
            "volume": q.get("volume")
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

        return df if len(df) >= MIN_DATA else None

    except Exception as exc:
        print(
            f"YAHOO ERROR {ticker} {interval}:",
            str(exc)[:150]
        )
        return None


def get_market_data(symbol, pair, interval):

    if symbol == "XAU":

        for ticker in ["GC=F", "XAUUSD=X"]:

            df = get_yahoo_data(ticker, interval)

            if df is not None:
                return df

        return None

    if symbol == "XAG":

        for ticker in ["SI=F", "XAGUSD=X"]:

            df = get_yahoo_data(ticker, interval)

            if df is not None:
                return df

        return None

    return get_binance_data(pair, interval)


# ===================== ANALYSIS =====================

def analyze(df):

    d = df.copy().reset_index(drop=True)

    d["ema20"] = d["close"].ewm(
        span=20,
        adjust=False
    ).mean()

    d["ema50"] = d["close"].ewm(
        span=50,
        adjust=False
    ).mean()

    prev_close = d["close"].shift(1)

    tr = pd.concat([
        d["high"] - d["low"],
        (d["high"] - prev_close).abs(),
        (d["low"] - prev_close).abs()
    ], axis=1).max(axis=1)

    d["atr"] = tr.rolling(14).mean()

    last = d.iloc[-1]
    prior = d.iloc[-2]

    atr = float(last["atr"]) if pd.notna(last["atr"]) else 0

    if not atr or atr <= 0:
        return None

    direction = None

    recent = d.iloc[-21:-1]

    if (
        last["close"] > last["ema20"] > last["ema50"]
        and last["close"] > recent["high"].max()
        and last["close"] > prior["close"]
    ):
        direction = "LONG"

    elif (
        last["close"] < last["ema20"] < last["ema50"]
        and last["close"] < recent["low"].min()
        and last["close"] < prior["close"]
    ):
        direction = "SHORT"

    if not direction:
        return None

    entry = float(last["close"])

    risk_distance = max(
        atr * 1.5,
        entry * 0.001
    )

    if direction == "LONG":

        stop = entry - risk_distance

        targets = [
            entry + risk_distance * 1.5,
            entry + risk_distance * 2.5,
            entry + risk_distance * 3.5
        ]

    else:

        stop = entry + risk_distance

        targets = [
            entry - risk_distance * 1.5,
            entry - risk_distance * 2.5,
            entry - risk_distance * 3.5
        ]

    leverage = min(
        MAX_LEVERAGE,
        max(1, int((entry * 0.01) / risk_distance))
    )

    support = float(d["low"].tail(30).min())
    resistance = float(d["high"].tail(30).max())

    ob = None

    for i in range(
        len(d) - 3,
        max(2, len(d) - 18),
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

    return {
        "direction": direction,
        "entry": entry,
        "stop": stop,
        "targets": targets,
        "atr": atr,
        "leverage": leverage,
        "support": support,
        "resistance": resistance,
        "ob": ob,
        "fvg": fvg,
        "candle_time": str(last["time"]),
        "data": d
    }


# ===================== CHART =====================

def make_chart(symbol, timeframe, result):

    d = (
        result["data"]
        .tail(65)
        .copy()
        .reset_index(drop=True)
    )

    fig, ax = plt.subplots(figsize=(12, 7))

    fig.subplots_adjust(
        left=0.08,
        right=0.97,
        top=0.86,
        bottom=0.13
    )

    x = mdates.date2num(
        d["time"].dt.to_pydatetime()
    )

    if len(x) > 1:
        width = max(
            (x[-1] - x[0]) / (len(x) - 1) * 0.62,
            0.00002
        )
    else:
        width = 0.0005

    for i, row in d.iterrows():

        body_low = min(
            row["open"],
            row["close"]
        )

        body_h = max(
            abs(row["close"] - row["open"]),
            result["entry"] * 0.00002
        )

        ax.vlines(
            x[i],
            row["low"],
            row["high"],
            linewidth=1
        )

        ax.add_patch(
            Rectangle(
                (x[i] - width / 2, body_low),
                width,
                body_h,
                fill=True,
                alpha=0.85
            )
        )

    ax.plot(
        x,
        d["ema20"],
        linewidth=1.3,
        label="EMA 20"
    )

    ax.plot(
        x,
        d["ema50"],
        linewidth=1.3,
        label="EMA 50"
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
            linewidth=0.9,
            label=f"{label}: {price:.6g}"
        )

    if result["ob"]:
        ax.axhspan(
            *result["ob"],
            alpha=0.16,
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
        f"Estimated leverage: {result['leverage']}x",
        fontsize=14,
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

    ax.text(
        0.99,
        0.02,
        f"ENTRY {result['entry']:.6g} | "
        f"SL {result['stop']:.6g}",
        transform=ax.transAxes,
        ha="right",
        fontsize=9
    )

    path = f"signal_{symbol}_{timeframe}.png"

    fig.savefig(path, dpi=140)
    plt.close(fig)

    return path


# ===================== SESSION CLOCKS =====================

def session_status():

    now_utc = datetime.now(timezone.utc)

    upcoming = []

    for name, tz_name, hour, minute in SESSION_LIST:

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

        delta = opening - local_now

        if timedelta(0) <= delta <= timedelta(minutes=30):
            upcoming.append(
                (name, tz, local_now, opening, delta)
            )

    return upcoming


def make_session_clock():

    now_utc = datetime.now(timezone.utc)

    fig, axes = plt.subplots(
        2,
        2,
        figsize=(10, 8)
    )

    fig.suptitle(
        "GLOBAL MARKET SESSION OPENINGS",
        fontsize=16,
        weight="bold"
    )

    for ax, (name, tz_name, hour, minute) in zip(
        axes.flat,
        SESSION_LIST
    ):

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

        remain = opening - local_now

        ax.set_aspect("equal")
        ax.axis("off")

        circle = plt.Circle(
            (0.5, 0.54),
            0.34,
            fill=False,
            linewidth=2
        )

        ax.add_patch(circle)

        for h in range(12):

            angle = math.pi / 2 - h * math.pi / 6

            ax.text(
                0.5 + 0.28 * math.cos(angle),
                0.54 + 0.28 * math.sin(angle),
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
            math.pi / 2
            - (seconds / 86400) * 2 * math.pi
        )

        ax.plot(
            [
                0.5,
                0.5 + 0.22 * math.cos(angle)
            ],
            [
                0.54,
                0.54 + 0.22 * math.sin(angle)
            ],
            linewidth=2
        )

        total = max(
            0,
            int(remain.total_seconds())
        )

        countdown = (
            f"{total // 3600:02d}:"
            f"{(total % 3600) // 60:02d}:"
            f"{total % 60:02d}"
        )

        ax.text(
            0.5,
            0.08,
            name,
            ha="center",
            fontsize=13,
            weight="bold"
        )

        ax.text(
            0.5,
            -0.02,
            local_now.strftime("%H:%M:%S %Z"),
            ha="center",
            fontsize=9
        )

        ax.text(
            0.5,
            -0.11,
            "OPENS IN " + countdown,
            ha="center",
            fontsize=9
        )

        ax.set_xlim(0, 1)
        ax.set_ylim(-0.2, 1)

    path = "session_clock.png"

    fig.tight_layout(
        rect=[0, 0.02, 1, 0.94]
    )

    fig.savefig(path, dpi=140)
    plt.close(fig)

    return path


def check_session_alerts(state):

    upcoming = session_status()

    if not upcoming:
        return

    sent = set(state.get("sessions", []))

    path = make_session_clock()

    for name, tz, local_now, opening, delta in upcoming:

        key = f"{name}|{local_now.date().isoformat()}"

        if key in sent:
            continue

        caption = (
            f"⏰ {name} market session opens soon\n"
            f"Local time: "
            f"{local_now.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
            f"Opening in: "
            f"{int(delta.total_seconds() // 60)} minutes"
        )

        if telegram_photo(path, caption):

            sent.add(key)

            state["sessions"] = list(sent)

            save_state(state)

    try:
        os.remove(path)
    except OSError:
        pass


# ===================== MAIN =====================

def main():

    print("MAIN STARTED")

    if BOT_TOKEN and CHANNEL_ID:
        print("TELEGRAM CONFIG OK")
    else:
        print("TELEGRAM CONFIG MISSING")

    state = load_state()

    state.setdefault("signals", [])
    state.setdefault("sessions", [])

    if not BOT_TOKEN or not CHANNEL_ID:
        print("Missing Telegram secrets; stopping.")
        return

    check_session_alerts(state)

    binance_symbols = get_binance_symbols()

    if not binance_symbols:
        print("No Binance symbols received; stopping.")
        return

    universe = build_universe(binance_symbols)

    if not universe:
        print("No eligible market symbols.")
        print("MAIN FINISHED")
        return

    sent_keys = set(state.get("signals", []))

    analyzed = 0
    signals = 0

    for symbol, pair, name in universe:

        for timeframe in TIMEFRAMES:

            df = get_market_data(
                symbol,
                pair,
                timeframe
            )

            if df is None or len(df) < MIN_DATA:

                print(
                    f"DATA NO DATA: {symbol} {timeframe}"
                )

                continue

            analyzed += 1

            print(
                f"DATA OK: {symbol} {timeframe} "
                f"({len(df)} candles)"
            )

            result = analyze(df)

            if not result:

                print(
                    f"NO SIGNAL: {symbol} {timeframe}"
                )

                continue

            key = (
                f"{symbol}|{timeframe}|"
                f"{result['direction']}|"
                f"{result['candle_time']}"
            )

            if key in sent_keys:

                print(
                    f"DUPLICATE SKIPPED: {key}"
                )

                continue

            signals += 1

            print("SIGNAL DETECTED:", key)

            path = make_chart(
                symbol,
                timeframe,
                result
            )

            if telegram_photo(path):

                sent_keys.add(key)

                state["signals"] = list(sent_keys)[-1000:]

                save_state(state)

            try:
                os.remove(path)
            except OSError:
                pass

            time.sleep(0.15)

    print(
        f"ANALYSIS SUMMARY: "
        f"candlesets={analyzed}, "
        f"new_signals={signals}"
    )

    if signals == 0:
        print("NO NEW SIGNALS FOUND")

    print("MAIN FINISHED")


if __name__ == "__main__":

    try:
        main()

    except Exception as exc:

        print("FATAL ERROR:", repr(exc))

        traceback.print_exc()

        raise
