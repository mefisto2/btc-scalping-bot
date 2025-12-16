import requests
import time
import numpy as np
import csv
import os
from datetime import datetime

# ==============================
# CONFIGURACIÓN
# ==============================

TELEGRAM_TOKEN = "8513143100:AAFXR4U-fnGjCIxkv2JwvwC0fFzkC61mWAc"
TELEGRAM_CHAT_ID = 7189401333

SYMBOL = "BTCUSDT"
INTERVAL = "5m"
CHECK_EVERY_SECONDS = 60
BINANCE_BASE_URL = "https://api.binance.us"

MAX_TRADES_PER_DAY = 2
TRADES_FILE = "trades.csv"

# RR dinámico
RR = 3.0
RR_MIN = 2.0
RR_MAX = 4.0

# DEBUG
DEBUG_MODE = True
DEBUG_EVERY_SECONDS = 3600  # 1 hora
last_debug_time = 0

# ==============================
# ESTADO
# ==============================

last_alert = None
trades_today = 0
current_day = datetime.utcnow().date()

# ==============================
# INICIALIZAR CSV
# ==============================

if not os.path.exists(TRADES_FILE):
    with open(TRADES_FILE, mode="w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "datetime",
            "type",
            "entry",
            "stop_loss",
            "take_profit",
            "rr",
            "result",
            "r_multiple"
        ])

# ==============================
# FUNCIONES
# ==============================

def reset_daily():
    global trades_today, current_day
    today = datetime.utcnow().date()
    if today != current_day:
        trades_today = 0
        current_day = today

def get_candles():
    url = f"{BINANCE_BASE_URL}/api/v3/klines?symbol={SYMBOL}&interval={INTERVAL}&limit=210"
    r = requests.get(url, timeout=10)
    data = r.json()
    if not isinstance(data, list):
        raise Exception("Respuesta inválida Binance")
    closes = [float(c[4]) for c in data]
    volumes = [float(c[5]) for c in data]
    highs = [float(c[2]) for c in data]
    lows = [float(c[3]) for c in data]
    return closes, volumes, highs, lows

def ema(prices, period):
    prices = np.array(prices)
    weights = np.exp(np.linspace(-1., 0., period))
    weights /= weights.sum()
    return np.convolve(prices, weights, mode="valid")[-1]

def rsi(prices, period=14):
    deltas = np.diff(prices)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains[-period:])
    avg_loss = np.mean(losses[-period:])
    if avg_loss == 0:
        return 100
    return 100 - (100 / (1 + avg_gain / avg_loss))

def atr(highs, lows, closes, period=14):
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i-1]),
            abs(lows[i] - closes[i-1])
        )
        trs.append(tr)
    return np.mean(trs[-period:])

def vwap(closes, volumes):
    return np.sum(np.array(closes) * np.array(volumes)) / np.sum(volumes)

def higher_low(lows):
    return lows[-1] > lows[-5]

def lower_high(highs):
    return highs[-1] < highs[-5]

def send(msg):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg})

def log_trade(trade_type, entry, sl, tp, rr):
    with open(TRADES_FILE, mode="a", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            datetime.utcnow().isoformat(),
            trade_type,
            round(entry, 2),
            round(sl, 2),
            round(tp, 2),
            rr,
            "OPEN",
            ""
        ])

def adjust_rr():
    global RR
    with open(TRADES_FILE, newline="") as f:
        rows = list(csv.reader(f))[1:]

    closed = [r for r in rows if r[6] in ("TP", "SL")]
    if len(closed) < 10 or len(closed) % 10 != 0:
        return

    wins = sum(1 for r in closed[-10:] if r[6] == "TP")
    winrate = wins / 10

    if winrate > 0.6:
        RR = min(RR + 0.25, RR_MAX)
    elif winrate < 0.45:
        RR = max(RR - 0.25, RR_MIN)

# ==============================
# DEBUG
# ==============================

def send_debug(price, rsi_val, ema200, vwap_val, vol_now, vol_avg, atr_val, highs, lows):
    msg = f"""
🛠 DEBUG BTC 5m

Precio: {price:.2f}

🟢 LONG
RSI <= 32: {"✅" if rsi_val <= 32 else "❌"} ({rsi_val:.1f})
Precio > EMA200: {"✅" if price > ema200 else "❌"}
Precio > VWAP: {"✅" if price > vwap_val else "❌"}
Higher Low: {"✅" if higher_low(lows) else "❌"}
Volumen: {"✅" if vol_now > vol_avg else "❌"}
ATR OK: {"✅" if atr_val > 0 else "❌"}

🔴 SHORT
RSI >= 68: {"✅" if rsi_val >= 68 else "❌"} ({rsi_val:.1f})
Precio < EMA200: {"✅" if price < ema200 else "❌"}
Precio < VWAP: {"✅" if price < vwap_val else "❌"}
Lower High: {"✅" if lower_high(highs) else "❌"}
Volumen: {"✅" if vol_now > vol_avg else "❌"}
ATR OK: {"✅" if atr_val > 0 else "❌"}
"""
    send(msg)

# ==============================
# LOOP PRINCIPAL
# ==============================

print("🤖 BTC Scalping PRO con estadísticas + DEBUG iniciado")

while True:
    try:
        reset_daily()
        adjust_rr()

        closes, volumes, highs, lows = get_candles()
        price = closes[-1]

        rsi_val = rsi(closes)
        ema50 = ema(closes, 50)
        ema200 = ema(closes, 200)
        atr_val = atr(highs, lows, closes)
        vwap_val = vwap(closes, volumes)

        vol_now = volumes[-1]
        vol_avg = np.mean(volumes[-20:])

        current_time = time.time()
        if DEBUG_MODE and current_time - last_debug_time >= DEBUG_EVERY_SECONDS:
            send_debug(price, rsi_val, ema200, vwap_val, vol_now, vol_avg, atr_val, highs, lows)
            last_debug_time = current_time

        if trades_today >= MAX_TRADES_PER_DAY:
            time.sleep(300)
            continue

        alert = None

        # ===== LONG =====
        if (
            rsi_val <= 32
            and price > ema200
            and price > vwap_val
            and higher_low(lows)
            and vol_now > vol_avg
        ):
            entry = ema50
            sl = min(lows[-10:])
            risk = entry - sl
            tp = entry + risk * RR

            if (tp - entry) >= atr_val * 1.5:
                alert = f"""🟢 BTC LONG
Entrada: {entry:.2f}
SL: {sl:.2f}
TP: {tp:.2f}
RR: {RR:.2f}"""
                log_trade("LONG", entry, sl, tp, RR)
                trades_today += 1

        # ===== SHORT =====
        elif (
            rsi_val >= 68
            and price < ema200
            and price < vwap_val
            and lower_high(highs)
            and vol_now > vol_avg
        ):
            entry = ema50
            sl = max(highs[-10:])
            risk = sl - entry
            tp = entry - risk * RR

            if (entry - tp) >= atr_val * 1.5:
                alert = f"""🔴 BTC SHORT
Entrada: {entry:.2f}
SL: {sl:.2f}
TP: {tp:.2f}
RR: {RR:.2f}"""
                log_trade("SHORT", entry, sl, tp, RR)
                trades_today += 1

        if alert and alert != last_alert:
            send(alert)
            last_alert = alert

        time.sleep(CHECK_EVERY_SECONDS)

    except Exception as e:
        print("Error:", e)
        time.sleep(30)