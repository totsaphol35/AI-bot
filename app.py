import os
import gc
import sys
import hmac
import time
import json
import datetime
import threading
import requests
import numpy as np
import pandas as pd
import yfinance as yf
from flask import Flask, request, abort, render_template, jsonify
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage

# ==========================================
# 0. ประวัติเวอร์ชัน (Version & Changelog)
# ==========================================
MODEL_VERSION = "1.13.0-snapshot-chrome-pro"

VERSION_HISTORY = [
    {
        "version": "1.13.0-snapshot-chrome-pro",
        "date": "2026-12-11",
        "added": "เพิ่ม Cache-First API (/api/snapshot, /api/settings, /api/force-scan, /api/test-alert) รองรับ Axion Chrome Extension และ Web Dashboard แบบเรียลไทม์, ระบบรันเลขออเดอร์ #Order พร้อม Entry/TP1/TP2/TP3/SL, Score %, ตัวนับถอยหลังหมดอายุสัญญาณ (Countdown), สวิตช์เปิด-ปิดโหมดเทรด, CORS Headers และคำสั่ง /dashboard ใน LINE",
        "changed": "ย้ายการโหลดข้อมูลหลักเป็น Cache-First ลดการยิง yfinance ซ้ำซ้อน ป้องกัน HTTP 429 และ RAM เต็มบน Render Free Tier พร้อมคำนวณระดับ Entry/TP/SL ให้สัญญาณ S/R Breakout ด้วย",
        "removed": "ไม่มี"
    },
    {
        "version": "1.12.1-stocks-only-ram-opt",
        "date": "2026-11-30",
        "added": "เพิ่มระบบคืนหน่วยความจำอัตโนมัติ (gc.collect และเคลียร์ DataFrame) หลังสแกนแต่ละสินทรัพย์เพื่อลดการใช้ RAM บน Render Free Tier",
        "changed": "ปรับค่าเริ่มต้น DEFAULT_WATCHLIST ให้เหลือเฉพาะหุ้น/ETF 4 ตัว (RKLB, QQQI, SCHG, JEPQ) เพื่อความรวดเร็วและประหยัดทรัพยากร",
        "removed": "เอา GOLD (GC=F), BITCOIN (BTC-USD), EUR/USD (EURUSD=X) และ USD/JPY (JPY=X) ออกจากค่าเริ่มต้น DEFAULT_WATCHLIST"
    },
    {
        "version": "1.12.0-watchlist-manager",
        "date": "2026-11-30",
        "added": "เพิ่มหุ้น RKLB, QQQI, SCHG, JEPQ เข้า Watchlist ถาวร, เพิ่มโปรไฟล์ STOCK/ETF, และเพิ่ม API /api/watchlist (GET/POST/DELETE) สำหรับเพิ่ม-ลบหุ้นจากหน้า Dashboard",
        "changed": "ปรับการแสดงทศนิยมให้หุ้น/ETF แสดง 2 ตำแหน่งและ Forex แสดง 4 ตำแหน่งอัตโนมัติ",
        "removed": "ไม่มี"
    },
    {
        "version": "1.10.1-security-hardening",
        "date": "2026-11-30",
        "added": "เพิ่มการตรวจ Passcode (check_passcode) บน Route /trigger-scan เพื่อป้องกันคนนอกยิงสแกนสแปมระบบ",
        "changed": "ยกระดับความปลอดภัย API ให้ทุก Endpoint ที่สั่งงานระบบต้องยืนยันตัวตนทั้งหมด (ยกเว้น / health check และ /callback ที่มี LINE Signature)",
        "removed": "เอาการเปิดเข้าถึง /trigger-scan แบบสาธารณะออก"
    },
    {
        "version": "1.10.0-gsheets-persistent-log",
        "date": "2026-11-30",
        "added": "เชื่อมต่อฐานข้อมูลถาวร Google Sheets (ผ่าน GSHEET_WEBHOOK_URL + GSHEET_SECRET_KEY) ไม่ให้ Log หายตอน Render รีสตาร์ท",
        "changed": "อัปเกรด load_touch_logs/save_touch_log ให้ซิงค์กับ Google Sheets (มี Local Fallback) และคง time.sleep(45) กัน Render Boot Timeout",
        "removed": "ไม่มี"
    }
]

# ==========================================
# 1. การตั้งค่าหลัก & Environment Variables (ห้ามเขียน Key ลงโค้ดเด็ดขาด)
# ==========================================
app = Flask(__name__)

LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET", "")
LINE_USER_ID = os.getenv("LINE_USER_ID", "")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
SCAN_INTERVAL_SEC = int(os.getenv("SCAN_INTERVAL_SEC", "900"))
DASHBOARD_PASSCODE = os.getenv("DASHBOARD_PASSCODE", "axion1234")
GSHEET_WEBHOOK_URL = os.getenv("GSHEET_WEBHOOK_URL", "")
GSHEET_SECRET_KEY = os.getenv("GSHEET_SECRET_KEY", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://ai-bot-ag5s.onrender.com").rstrip("/")
SIGNAL_LEAD_MIN = int(os.getenv("SIGNAL_LEAD_MIN", "15"))

line_bot_api = LineBotApi(LINE_CHANNEL_ACCESS_TOKEN) if LINE_CHANNEL_ACCESS_TOKEN else None
handler = WebhookHandler(LINE_CHANNEL_SECRET) if LINE_CHANNEL_SECRET else None

TH_TZ = datetime.timezone(datetime.timedelta(hours=7))

def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)

def now_th_str(dt_utc=None):
    d = (dt_utc or now_utc()).astimezone(TH_TZ)
    return d.strftime("%d/%m/%Y %H:%M:%S")

DEFAULT_WATCHLIST = [
    {"cmd": "/rklb", "symbol": "RKLB", "name": "Rocket Lab (RKLB)", "min_score": 75},
    {"cmd": "/qqqi", "symbol": "QQQI", "name": "NEOS Nasdaq-100 (QQQI)", "min_score": 75},
    {"cmd": "/schg", "symbol": "SCHG", "name": "Schwab US Large-Cap Growth (SCHG)", "min_score": 75},
    {"cmd": "/jepq", "symbol": "JEPQ", "name": "JPMorgan Nasdaq Equity (JEPQ)", "min_score": 75},
]

WATCHLIST_FILE = "watchlist_custom.json"
SETTINGS_FILE = "axion_settings.json"
LOG_FILE = "sr_touch_logs.json"

DEFAULT_MODES = {
    "smc_alerts": True,
    "sr_alerts": True,
    "ai_news": True,
    "auto_scan": True,
    "signal_lead_min": SIGNAL_LEAD_MIN
}

def load_watchlist():
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    return data
        except Exception:
            pass
    return [dict(item) for item in DEFAULT_WATCHLIST]

def save_watchlist(items):
    try:
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Watchlist save error: {e}")

def load_trade_modes():
    modes = dict(DEFAULT_MODES)
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    modes.update(saved)
        except Exception:
            pass
    return modes

def save_trade_modes(modes):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(modes, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Settings save error: {e}")

UNIVERSAL_WATCHLIST = load_watchlist()
TRADE_MODES = load_trade_modes()

# Cache-First Snapshot State (ป้องกัน yfinance 429 & ลด RAM บน Render Free Tier)
STATE_LOCK = threading.Lock()
SCAN_LOCK = threading.Lock()
SNAPSHOT_STATE = {
    "order_seq": 0,
    "active_orders": [],      # สูงสุด 20 ออเดอร์ล่าสุด (SMC + S/R Breakout + Test)
    "radar_items": [],        # ผลสแกน S/R + News + SMC Score ล่าสุด
    "last_scan_ts": 0.0,
    "last_scan_th": "ยังไม่ได้สแกน",
    "scanning": False
}

last_universal_alert = {}
last_sr_alert = {}
NEWS_CACHE = {}  # {symbol: {"ts": float, "summary": str}}

def record_snapshot_order(event_key, source, symbol, name, side, tag, score, entry, tp1, tp2, tp3, sl, trend, news, tf="M15", lead_min=None):
    with STATE_LOCK:
        for existing in SNAPSHOT_STATE["active_orders"]:
            if existing.get("event_key") == event_key:
                return existing

        SNAPSHOT_STATE["order_seq"] += 1
        order_no = SNAPSHOT_STATE["order_seq"]
        created_dt = now_utc()
        lm = int(lead_min if lead_min is not None else TRADE_MODES.get("signal_lead_min", SIGNAL_LEAD_MIN))
        expires_dt = created_dt + datetime.timedelta(minutes=max(1, lm))

        decimals = 4 if "=X" in symbol.upper() else 2
        def _r(v):
            return round(float(v), decimals) if v is not None else None

        order = {
            "order_no": order_no,
            "event_key": event_key,
            "source": source,
            "symbol": symbol,
            "name": name,
            "tf": tf,
            "side": str(side).upper(),
            "verdict": str(side).upper(),
            "tag": tag,
            "score": int(score) if score is not None else 75,
            "buy_pct": int(score) if str(side).upper() == "BUY" else max(0, 100 - int(score or 50)),
            "sell_pct": int(score) if str(side).upper() == "SELL" else max(0, 100 - int(score or 50)),
            "entry": _r(entry),
            "take_profit_1": _r(tp1),
            "take_profit_2": _r(tp2),
            "take_profit_3": _r(tp3),
            "stop_loss": _r(sl),
            "trend": trend or "-",
            "news": news or "-",
            "created_at": created_dt.isoformat(),
            "created_th": now_th_str(created_dt),
            "expires_at_utc": expires_dt.isoformat(),
            "lead_min": lm,
            "active": True
        }
        SNAPSHOT_STATE["active_orders"].insert(0, order)
        SNAPSHOT_STATE["active_orders"] = SNAPSHOT_STATE["active_orders"][:20]
        return order

def build_snapshot_payload():
    now_dt = now_utc()
    with STATE_LOCK:
        orders_out = []
        for o in SNAPSHOT_STATE["active_orders"]:
            item = dict(o)
            try:
                exp_dt = datetime.datetime.fromisoformat(item["expires_at_utc"])
                item["active"] = now_dt < exp_dt
            except Exception:
                item["active"] = False
            orders_out.append(item)

        return {
            "allowed": True,
            "version": MODEL_VERSION,
            "server_time_utc": now_dt.isoformat(),
            "server_time_th": now_th_str(now_dt),
            "last_scan_th": SNAPSHOT_STATE["last_scan_th"],
            "last_scan_ts": SNAPSHOT_STATE["last_scan_ts"],
            "scanning": SNAPSHOT_STATE["scanning"],
            "trade_modes": dict(TRADE_MODES),
            "watchlist": list(UNIVERSAL_WATCHLIST),
            "active_orders": orders_out,
            "radar_items": list(SNAPSHOT_STATE["radar_items"]),
            "changelog": VERSION_HISTORY[:5]
        }

# ==========================================
# 2. ระบบดึงข่าวรายตัว & AI วิเคราะห์ทิศทางข่าว
# ==========================================
def fetch_asset_news_sentiment(symbol, name):
    if not TRADE_MODES.get("ai_news", True):
        return "⚪ ปิดการดึงข่าว AI ชั่วคราว"

    now = time.time()
    cached = NEWS_CACHE.get(symbol)
    if cached and (now - cached["ts"]) < 1800:  # Cache 30 นาที
        return cached["summary"]

    headlines = []
    try:
        ticker = yf.Ticker(symbol)
        raw_news = ticker.news or []
        for item in raw_news[:3]:
            title = item.get("title") or (item.get("content") or {}).get("title")
            if title:
                headlines.append(title.strip())
    except Exception as e:
        print(f"News fetch error ({symbol}): {e}")

    if not headlines:
        summary = "⚪ กลาง — ยังไม่มีข่าวใหม่"
        NEWS_CACHE[symbol] = {"ts": now, "summary": summary}
        return summary

    if not GEMINI_API_KEY:
        summary = f"📰 {headlines[0][:65]}..."
        NEWS_CACHE[symbol] = {"ts": now, "summary": summary}
        return summary

    prompt = (
        f"วิเคราะห์ทิศทางข่าวล่าสุดของ {name} ({symbol}) จากหัวข้อข่าวนี้:\n"
        + "\n".join([f"- {h}" for h in headlines])
        + "\nตอบกลับสั้นๆ แค่ 1 บรรทัดตามรูปแบบนี้เป๊ะๆ: "
        "[🟢 บวก / 🔴 ลบ / ⚪ กลาง] — <สรุปใจความสำคัญภาษาไทยไม่เกิน 15 คำ>"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 80}
    }

    summary = f"📰 {headlines[0][:60]}..."
    for model_name in ["gemini-2.5-flash", "gemini-2.0-flash"]:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
            res = requests.post(url, json=payload, timeout=12)
            if res.ok:
                ai_txt = res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                summary = ai_txt.splitlines()[0][:120]
                break
        except Exception:
            continue

    NEWS_CACHE[symbol] = {"ts": now, "summary": summary}
    return summary

# ==========================================
# 3. ระบบบันทึก Log ถาวร (Google Sheets + Local Fallback) และสแกน S/R
# ==========================================
def load_touch_logs():
    if GSHEET_WEBHOOK_URL and GSHEET_SECRET_KEY:
        try:
            res = requests.get(
                GSHEET_WEBHOOK_URL,
                params={"secret": GSHEET_SECRET_KEY},
                timeout=12
            )
            if res.ok:
                data = res.json()
                if isinstance(data, dict) and "logs" in data:
                    return data["logs"]
        except Exception as e:
            print(f"Google Sheets load error: {e}")

    if not os.path.exists(LOG_FILE):
        return []
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_touch_log(entry):
    local_logs = []
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                local_logs = json.load(f)
        except Exception:
            local_logs = []

    for item in local_logs[:20]:
        if (item.get("symbol") == entry["symbol"] and
            item.get("bar_time") == entry["bar_time"] and
            item.get("zone_type") == entry["zone_type"]):
            return False

    local_logs.insert(0, entry)
    local_logs = local_logs[:200]
    try:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(local_logs, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    if GSHEET_WEBHOOK_URL and GSHEET_SECRET_KEY:
        def _push_gsheet():
            try:
                requests.post(
                    GSHEET_WEBHOOK_URL,
                    json={"secret": GSHEET_SECRET_KEY, "entry": entry},
                    timeout=15
                )
            except Exception as e:
                print(f"Google Sheets save error: {e}")
        threading.Thread(target=_push_gsheet, daemon=True).start()

    return True

def scan_support_resistance(symbol, name, interval="15m", period="5d", include_news=True):
    df = None
    df_closed = None
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=True)
        if df is None or df.empty or len(df) < 40:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()

        df_closed = df.iloc[:-1].copy()
        highs = df_closed['High'].values
        lows = df_closed['Low'].values
        closes = df_closed['Close'].values
        times = df_closed.index

        prev_close = df_closed['Close'].shift(1)
        tr = pd.concat([
            df_closed['High'] - df_closed['Low'],
            (df_closed['High'] - prev_close).abs(),
            (df_closed['Low'] - prev_close).abs()
        ], axis=1).max(axis=1)
        atr = float(tr.ewm(alpha=1/14, adjust=False).mean().iloc[-1])

        window = 5
        recent_h = highs[-101:-1] if len(highs) > 101 else highs[:-1]
        recent_l = lows[-101:-1] if len(lows) > 101 else lows[:-1]
        resistances, supports = [], []

        for i in range(window, len(recent_h) - window):
            if recent_h[i] == np.max(recent_h[i - window:i + window + 1]):
                resistances.append(float(recent_h[i]))
            if recent_l[i] == np.min(recent_l[i - window:i + window + 1]):
                supports.append(float(recent_l[i]))

        current_price = float(closes[-1])
        prev_bar_price = float(closes[-2])
        bar_time = str(times[-1])

        valid_sup = [s for s in supports if s <= prev_bar_price + (atr * 0.3)]
        valid_res = [r for r in resistances if r >= prev_bar_price - (atr * 0.3)]

        nearest_sup = max(valid_sup) if valid_sup else float(np.min(recent_l))
        nearest_res = min(valid_res) if valid_res else float(np.max(recent_h))

        tol = atr * 0.35
        sup_touches = int(np.sum(np.abs(recent_l - nearest_sup) <= tol))
        res_touches = int(np.sum(np.abs(recent_h - nearest_res) <= tol))

        dist_sup_pct = ((current_price - nearest_sup) / current_price) * 100
        dist_res_pct = ((nearest_res - current_price) / current_price) * 100

        status = "ปกติ (กลางกรอบ)"
        alert_type = None
        alert_side = None
        alert_tag = None
        alert_score = 72
        sl_lvl = tp1_lvl = tp2_lvl = tp3_lvl = None
        alert_triggered = False
        now_str = now_utc().astimezone(TH_TZ).strftime("%Y-%m-%d %H:%M")

        risk_unit = max(atr * 1.2, current_price * 0.002)

        if current_price < nearest_sup - (atr * 0.5):
            status = "🚨 BREAKDOWN / CUT-LOSS (หลุดแนวรับ)"
            alert_type = "BREAKDOWN (หลุดแนวรับ/Cut-Loss)"
            alert_side = "SELL"
            alert_tag = "[BREAKDOWN]"
            alert_score = min(92, 76 + sup_touches * 3)
            sl_lvl = nearest_sup + atr * 0.5
            r_dist = max(sl_lvl - current_price, risk_unit)
            tp1_lvl = current_price - r_dist * 1.2
            tp2_lvl = current_price - r_dist * 2.2
            tp3_lvl = current_price - r_dist * 3.0
            alert_triggered = True
            save_touch_log({
                "timestamp": now_str, "bar_time": bar_time, "symbol": symbol, "name": name,
                "zone_type": alert_type, "level": round(nearest_sup, 4),
                "price": round(current_price, 4), "touches": sup_touches
            })
        elif current_price > nearest_res + (atr * 0.5):
            status = "🚀 BREAKOUT (ทะลุแนวต้าน)"
            alert_type = "BREAKOUT (ทะลุแนวต้าน)"
            alert_side = "BUY"
            alert_tag = "[BREAKOUT]"
            alert_score = min(92, 76 + res_touches * 3)
            sl_lvl = nearest_res - atr * 0.5
            r_dist = max(current_price - sl_lvl, risk_unit)
            tp1_lvl = current_price + r_dist * 1.2
            tp2_lvl = current_price + r_dist * 2.2
            tp3_lvl = current_price + r_dist * 3.0
            alert_triggered = True
            save_touch_log({
                "timestamp": now_str, "bar_time": bar_time, "symbol": symbol, "name": name,
                "zone_type": alert_type, "level": round(nearest_res, 4),
                "price": round(current_price, 4), "touches": res_touches
            })
        elif abs(current_price - nearest_sup) <= (atr * 0.5):
            status = f"🟢 ใกล้แนวรับ (ชนครั้งที่ {sup_touches})"
            alert_type = "SUPPORT (แนวรับ)"
            alert_side = "BUY"
            alert_tag = f"[SUP {sup_touches}x]"
            alert_score = min(88, 70 + sup_touches * 3)
            sl_lvl = nearest_sup - atr * 0.8
            r_dist = max(current_price - sl_lvl, risk_unit)
            tp1_lvl = current_price + r_dist * 1.2
            tp2_lvl = max(nearest_res, current_price + r_dist * 2.0)
            tp3_lvl = current_price + r_dist * 3.0
            alert_triggered = True
            save_touch_log({
                "timestamp": now_str, "bar_time": bar_time, "symbol": symbol, "name": name,
                "zone_type": alert_type, "level": round(nearest_sup, 4),
                "price": round(current_price, 4), "touches": sup_touches
            })
        elif abs(nearest_res - current_price) <= (atr * 0.5):
            status = f"🔴 ใกล้แนวต้าน (ชนครั้งที่ {res_touches})"
            alert_type = "RESISTANCE (แนวต้าน)"
            alert_side = "SELL"
            alert_tag = f"[RES {res_touches}x]"
            alert_score = min(88, 70 + res_touches * 3)
            sl_lvl = nearest_res + atr * 0.8
            r_dist = max(sl_lvl - current_price, risk_unit)
            tp1_lvl = current_price - r_dist * 1.2
            tp2_lvl = min(nearest_sup, current_price - r_dist * 2.0)
            tp3_lvl = current_price - r_dist * 3.0
            alert_triggered = True
            save_touch_log({
                "timestamp": now_str, "bar_time": bar_time, "symbol": symbol, "name": name,
                "zone_type": alert_type, "level": round(nearest_res, 4),
                "price": round(current_price, 4), "touches": res_touches
            })

        news_sentiment = fetch_asset_news_sentiment(symbol, name) if include_news else "-"
        decimals = 4 if "=X" in symbol.upper() else 2

        return {
            "symbol": symbol,
            "name": name,
            "price": round(current_price, decimals),
            "support": round(nearest_sup, decimals),
            "resistance": round(nearest_res, decimals),
            "sup_touches": sup_touches,
            "res_touches": res_touches,
            "dist_sup_pct": round(dist_sup_pct, 2),
            "dist_res_pct": round(dist_res_pct, 2),
            "status": status,
            "alert_type": alert_type,
            "alert_side": alert_side,
            "alert_tag": alert_tag,
            "alert_score": alert_score,
            "sl": round(sl_lvl, decimals) if sl_lvl is not None else None,
            "tp1": round(tp1_lvl, decimals) if tp1_lvl is not None else None,
            "tp2": round(tp2_lvl, decimals) if tp2_lvl is not None else None,
            "tp3": round(tp3_lvl, decimals) if tp3_lvl is not None else None,
            "alert": alert_triggered,
            "news": news_sentiment,
            "bar_time": bar_time
        }
    except Exception as e:
        print(f"SR Scan error ({symbol}): {e}")
        return None
    finally:
        del df, df_closed
        gc.collect()

# ==========================================
# 4. ฟังก์ชันดึงข้อมูล & แกนวิเคราะห์ SMC M15
# ==========================================
def fetch_clean_history(symbol, period="1mo", interval="15m"):
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=True)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
        return df if len(df) > 20 else None
    except Exception as e:
        print(f"Fetch error ({symbol} {interval}): {e}")
        return None

def calculate_atr_series(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1/period, adjust=False).mean()

def calculate_wilder_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)

def get_asset_profile(symbol):
    s = symbol.upper()
    if "BTC" in s or "ETH" in s:
        return {"name": "CRYPTO", "use_dxy": False, "is_usd_dir": False, "sl_buf": 0.70, "body_lim": 1.90}
    if "GC=F" in s or "XAU" in s or "GOLD" in s:
        return {"name": "GOLD", "use_dxy": True, "is_usd_dir": False, "sl_buf": 0.50, "body_lim": 1.60}
    if s.startswith("JPY") or s.startswith("USD"):
        return {"name": "FX-DIR", "use_dxy": True, "is_usd_dir": True, "sl_buf": 0.40, "body_lim": 1.60}
    if "=X" in s:
        return {"name": "FX-INV", "use_dxy": True, "is_usd_dir": False, "sl_buf": 0.40, "body_lim": 1.60}
    return {"name": "STOCK/ETF", "use_dxy": False, "is_usd_dir": False, "sl_buf": 0.50, "body_lim": 1.70}

def analyze_universal_smc_m15(symbol="RKLB", interval="15m", min_score=75):
    df = None
    df_h1 = None
    df_closed = None
    try:
        df = fetch_clean_history(symbol, period="1mo", interval=interval)
        if df is None or len(df) < 210:
            return None

        prof = get_asset_profile(symbol)
        df_h1 = fetch_clean_history(symbol, period="1mo", interval="1h")
        htf_bull, htf_bear = True, False
        crt_high, crt_low = None, None
        if df_h1 is not None and len(df_h1) >= 55:
            h1_c = float(df_h1['Close'].iloc[-2])
            h1_e50 = float(df_h1['Close'].ewm(span=50, adjust=False).mean().iloc[-2])
            htf_bull = bool(h1_c > h1_e50)
            htf_bear = bool(h1_c < h1_e50)
            crt_high = float(df_h1['High'].iloc[-2])
            crt_low = float(df_h1['Low'].iloc[-2])

        dxy_support_buy, dxy_support_sell = True, True
        dxy_status = f"ปิดใช้งาน ({prof['name']})"
        if prof["use_dxy"]:
            df_dxy = fetch_clean_history("DX-Y.NYB", period="5d", interval=interval)
            if df_dxy is not None and len(df_dxy) >= 25:
                dxy_c = float(df_dxy['Close'].iloc[-2])
                dxy_e20 = float(df_dxy['Close'].ewm(span=20, adjust=False).mean().iloc[-2])
                dxy_bull = bool(dxy_c > dxy_e20)
                dxy_bear = bool(dxy_c < dxy_e20)
                dxy_support_buy = dxy_bull if prof["is_usd_dir"] else dxy_bear
                dxy_support_sell = dxy_bear if prof["is_usd_dir"] else dxy_bull
                dxy_status = "แข็งค่า (DXY▲)" if dxy_bull else "อ่อนค่า (DXY▼)"
            else:
                dxy_status = "Neutral"
            del df_dxy

        df_closed = df.iloc[:-1].copy()
        opens = df_closed['Open'].values
        highs = df_closed['High'].values
        lows = df_closed['Low'].values
        closes = df_closed['Close'].values
        times = df_closed.index

        ema50 = df_closed['Close'].ewm(span=50, adjust=False).mean().values
        ema200 = df_closed['Close'].ewm(span=200, adjust=False).mean().values
        atr = calculate_atr_series(df_closed, 14).values
        rsi_series = calculate_wilder_rsi(df_closed['Close'], 14).values

        bull_zones, bear_zones = [], []
        buy_side_liq, sell_side_liq = [], []
        last_piv_high, last_piv_low = None, None
        last_sell_sweep_idx, last_sell_sweep_eq = None, False
        last_buy_sweep_idx, last_buy_sweep_eq = None, False

        max_zones = 6
        piv_len = 5
        sweep_win = 5
        last_signal = None
        buy_score = sell_score = 0

        start_idx = max(len(df_closed) - 250, 15)
        for i in range(start_idx, len(df_closed)):
            o, h, l, c = opens[i], highs[i], lows[i], closes[i]
            cur_atr = atr[i]
            if not np.isfinite(cur_atr) or cur_atr <= 0:
                continue

            if i >= piv_len * 2:
                p_idx = i - piv_len
                win_h = highs[p_idx - piv_len: p_idx + piv_len + 1]
                win_l = lows[p_idx - piv_len: p_idx + piv_len + 1]
                if highs[p_idx] == np.max(win_h):
                    is_eqh = (last_piv_high is not None) and (abs(highs[p_idx] - last_piv_high) <= cur_atr * 0.25)
                    buy_side_liq.append({"price": float(highs[p_idx]), "is_eq": is_eqh})
                    if len(buy_side_liq) > 5: buy_side_liq.pop(0)
                    last_piv_high = float(highs[p_idx])
                if lows[p_idx] == np.min(win_l):
                    is_eql = (last_piv_low is not None) and (abs(lows[p_idx] - last_piv_low) <= cur_atr * 0.25)
                    sell_side_liq.append({"price": float(lows[p_idx]), "is_eq": is_eql})
                    if len(sell_side_liq) > 5: sell_side_liq.pop(0)
                    last_piv_low = float(lows[p_idx])

            new_sell_liq = []
            for liq in sell_side_liq:
                if l < liq["price"]:
                    last_sell_sweep_idx = i
                    last_sell_sweep_eq = liq["is_eq"]
                else:
                    new_sell_liq.append(liq)
            sell_side_liq = new_sell_liq

            new_buy_liq = []
            for liq in buy_side_liq:
                if h > liq["price"]:
                    last_buy_sweep_idx = i
                    last_buy_sweep_eq = liq["is_eq"]
                else:
                    new_buy_liq.append(liq)
            buy_side_liq = new_buy_liq

            tapped_bull, tapped_bull_bot, new_bull = False, None, []
            for z in bull_zones:
                if l <= z['top'] and c >= z['bot']:
                    tapped_bull = True
                    tapped_bull_bot = z['bot'] if tapped_bull_bot is None else min(tapped_bull_bot, z['bot'])
                if c >= z['bot']:
                    new_bull.append(z)
            bull_zones = new_bull

            tapped_bear, tapped_bear_top, new_bear = False, None, []
            for z in bear_zones:
                if h >= z['bot'] and c <= z['top']:
                    tapped_bear = True
                    tapped_bear_top = z['top'] if tapped_bear_top is None else max(tapped_bear_top, z['top'])
                if c <= z['top']:
                    new_bear.append(z)
            bear_zones = new_bear

            if i == len(df_closed) - 1:
                bar_range = h - l
                body_size = abs(c - o)
                lower_wick = min(o, c) - l
                upper_wick = h - max(o, c)
                prev_mid = (highs[i - 1] + lows[i - 1]) / 2.0

                is_normal_body = bar_range > 0 and (body_size <= cur_atr * prof["body_lim"])
                prev_not_dump = (opens[i - 1] - closes[i - 1]) <= cur_atr * prof["body_lim"]
                prev_not_pump = (closes[i - 1] - opens[i - 1]) <= cur_atr * prof["body_lim"]

                is_bull_candle = (c > o) and (c > prev_mid) and bar_range > 0 and (lower_wick / bar_range) >= 0.35
                is_bear_candle = (c < o) and (c < prev_mid) and bar_range > 0 and (upper_wick / bar_range) >= 0.35

                r_high = float(np.max(highs[max(0, i - 50): i + 1]))
                r_low = float(np.min(lows[max(0, i - 50): i + 1]))
                eq_lvl = (r_high + r_low) / 2.0
                is_discount = c <= eq_lvl
                is_premium = c >= eq_lvl

                not_over_buy = (c - ema50[i]) <= (cur_atr * 2.40)
                not_over_sell = (ema50[i] - c) <= (cur_atr * 2.40)

                bull_div = (l < np.min(lows[i - 10: i])) and (rsi_series[i] > np.min(rsi_series[i - 10: i]))
                bear_div = (h > np.max(highs[i - 10: i])) and (rsi_series[i] < np.max(rsi_series[i - 10: i]))

                recent_sell_sweep = (last_sell_sweep_idx is not None) and ((i - last_sell_sweep_idx) <= sweep_win)
                recent_buy_sweep = (last_buy_sweep_idx is not None) and ((i - last_buy_sweep_idx) <= sweep_win)

                setup_liq_buy = recent_sell_sweep and tapped_bull
                setup_crt_buy = (crt_low is not None) and (l < crt_low) and (c > crt_low)
                setup_pb_buy = tapped_bull and (c > ema200[i] and ema50[i] >= ema200[i]) and (abs(l - ema50[i]) <= cur_atr * 1.2)

                setup_liq_sell = recent_buy_sweep and tapped_bear
                setup_crt_sell = (crt_high is not None) and (h > crt_high) and (c < crt_high)
                setup_pb_sell = tapped_bear and (c < ema200[i] and ema50[i] <= ema200[i]) and (abs(h - ema50[i]) <= cur_atr * 1.2)

                any_buy_setup = setup_liq_buy or setup_crt_buy or setup_pb_buy
                any_sell_setup = setup_liq_sell or setup_crt_sell or setup_pb_sell

                buy_tag = "[LIQ]" if setup_liq_buy else ("[CRT]" if setup_crt_buy else "[PB]")
                sell_tag = "[LIQ]" if setup_liq_sell else ("[CRT]" if setup_crt_sell else "[PB]")

                buy_score = (
                    (15 if (c > ema200[i] and ema50[i] >= ema200[i]) else 0) +
                    (15 if htf_bull else 0) +
                    (15 if dxy_support_buy else 0) +
                    (15 if tapped_bull else 0) +
                    ((20 if last_sell_sweep_eq else 15) if (recent_sell_sweep or setup_crt_buy) else 0) +
                    (15 if is_discount else 0) +
                    (10 if bull_div else 5)
                )
                sell_score = (
                    (15 if (c < ema200[i] and ema50[i] <= ema200[i]) else 0) +
                    (15 if htf_bear else 0) +
                    (15 if dxy_support_sell else 0) +
                    (15 if tapped_bear else 0) +
                    ((20 if last_buy_sweep_eq else 15) if (recent_buy_sweep or setup_crt_sell) else 0) +
                    (15 if is_premium else 0) +
                    (10 if bear_div else 5)
                )

                if any_buy_setup and is_bull_candle and is_normal_body and prev_not_dump and not_over_buy and buy_score >= min_score:
                    base_sl = min(l, tapped_bull_bot) if tapped_bull_bot is not None else l
                    sl_p = base_sl - (prof["sl_buf"] * cur_atr)
                    risk = max(c - sl_p, cur_atr * 0.6)
                    last_signal = {
                        "type": "BUY", "tag": buy_tag, "score": min(buy_score, 100), "bar_time": str(times[i]),
                        "entry": c, "sl": sl_p,
                        "tp1": c + 1.5 * risk, "tp2": c + 2.5 * risk, "tp3": c + 3.5 * risk
                    }
                elif any_sell_setup and is_bear_candle and is_normal_body and prev_not_pump and not_over_sell and sell_score >= min_score:
                    base_sl = max(h, tapped_bear_top) if tapped_bear_top is not None else h
                    sl_p = base_sl + (prof["sl_buf"] * cur_atr)
                    risk = max(sl_p - c, cur_atr * 0.6)
                    last_signal = {
                        "type": "SELL", "tag": sell_tag, "score": min(sell_score, 100), "bar_time": str(times[i]),
                        "entry": c, "sl": sl_p,
                        "tp1": c - 1.5 * risk, "tp2": c - 2.5 * risk, "tp3": c - 3.5 * risk
                    }

            if i >= 2:
                if l > highs[i - 2] and (l - highs[i - 2]) >= cur_atr * 0.20:
                    bull_zones.append({"type": "FVG", "top": float(l), "bot": float(highs[i - 2])})
                if h < lows[i - 2] and (lows[i - 2] - h) >= cur_atr * 0.20:
                    bear_zones.append({"type": "FVG", "top": float(lows[i - 2]), "bot": float(h)})
            if i >= 1:
                if closes[i - 1] < opens[i - 1] and (c - o) >= cur_atr * 1.20 and c > highs[i - 1]:
                    bull_zones.append({"type": "OB", "top": float(highs[i - 1]), "bot": float(lows[i - 1])})
                if closes[i - 1] > opens[i - 1] and (o - c) >= cur_atr * 1.20 and c < lows[i - 1]:
                    bear_zones.append({"type": "OB", "top": float(highs[i - 1]), "bot": float(lows[i - 1])})

            if len(bull_zones) > max_zones: bull_zones = bull_zones[-max_zones:]
            if len(bear_zones) > max_zones: bear_zones = bear_zones[-max_zones:]

        return {
            "symbol": symbol,
            "profile": prof["name"],
            "price": float(closes[-1]),
            "trend": f"H1 {'ขาขึ้น 🟢' if htf_bull else 'ขาลง 🔴'} | DXY {dxy_status}",
            "buy_score": min(buy_score, 100),
            "sell_score": min(sell_score, 100),
            "bar_time": str(times[-1]),
            "signal": last_signal
        }
    finally:
        del df, df_h1, df_closed
        gc.collect()

# ==========================================
# 5. ระบบแจ้งเตือนอัตโนมัติ (Discord + Cache Snapshot สำหรับ Web & Chrome Extension)
# ==========================================
def send_discord_alert(text_msg):
    if not DISCORD_WEBHOOK_URL:
        return
    try:
        requests.post(DISCORD_WEBHOOK_URL, json={"content": text_msg[:1900]}, timeout=10)
    except Exception as e:
        print(f"Discord alert error: {e}")

def scan_universal_and_notify_all(notify_discord=True):
    if not SCAN_LOCK.acquire(blocking=False):
        return []

    results = []
    radar_cache = []
    with STATE_LOCK:
        SNAPSHOT_STATE["scanning"] = True

    try:
        smc_on = TRADE_MODES.get("smc_alerts", True)
        sr_on = TRADE_MODES.get("sr_alerts", True)
        news_on = TRADE_MODES.get("ai_news", True)

        for item in list(UNIVERSAL_WATCHLIST):
            sym = item["symbol"]
            res = analyze_universal_smc_m15(sym, interval="15m", min_score=item.get("min_score", 75))
            sr = scan_support_resistance(sym, item["name"], interval="15m", period="5d", include_news=news_on)

            if sr:
                if res:
                    sr["buy_score"] = res.get("buy_score", 0)
                    sr["sell_score"] = res.get("sell_score", 0)
                    sr["trend"] = res.get("trend", "-")
                radar_cache.append(sr)

            if smc_on and res and res.get("signal"):
                sig = res["signal"]
                news_txt = sr["news"] if sr else fetch_asset_news_sentiment(sym, item["name"])
                ev_key = f"SMC_{sym}_{sig['bar_time']}_{sig['type']}"
                order = record_snapshot_order(
                    event_key=ev_key, source="SMC M15", symbol=sym, name=item["name"],
                    side=sig["type"], tag=sig["tag"], score=sig["score"],
                    entry=sig["entry"], tp1=sig["tp1"], tp2=sig["tp2"], tp3=sig["tp3"], sl=sig["sl"],
                    trend=res["trend"], news=news_txt, tf="M15"
                )
                if notify_discord and sig["bar_time"] != last_universal_alert.get(sym):
                    last_universal_alert[sym] = sig["bar_time"]
                    icon = "🟢" if sig["type"] == "BUY" else "🔴"
                    fmt = ",.4f" if "=X" in sym else ",.2f"
                    discord_msg = (
                        f"{icon} **[AXION #{order['order_no']} • {item['name']} M15 {sig['type']} {sig['tag']} | SCORE {sig['score']}%]**\n"
                        f"• มหภาค: {res['trend']}\n"
                        f"• ข่าว AI: {news_txt}\n"
                        f"• Entry: `{sig['entry']:{fmt}}` | SL: `{sig['sl']:{fmt}}`\n"
                        f"• TP1: `{sig['tp1']:{fmt}}` | TP2: `{sig['tp2']:{fmt}}` | TP3: `{sig['tp3']:{fmt}}`"
                    )
                    send_discord_alert(discord_msg)
                results.append(res)

            if sr_on and sr and sr.get("alert") and sr.get("alert_side"):
                alert_key = f"SR_{sym}_{sr['bar_time']}_{sr['alert_type']}"
                order = record_snapshot_order(
                    event_key=alert_key, source="S/R RADAR", symbol=sym, name=item["name"],
                    side=sr["alert_side"], tag=sr.get("alert_tag") or "[S/R]",
                    score=sr.get("alert_score", 75),
                    entry=sr["price"], tp1=sr.get("tp1"), tp2=sr.get("tp2"), tp3=sr.get("tp3"), sl=sr.get("sl"),
                    trend=sr.get("trend", sr["status"]), news=sr["news"], tf="M15"
                )
                if notify_discord and last_sr_alert.get(sym) != alert_key:
                    last_sr_alert[sym] = alert_key
                    sr_msg = (
                        f"📡 **[AXION #{order['order_no']} S/R & BREAKOUT ALERT]**\n"
                        f"• สินทรัพย์: **{item['name']}** (`{sr['price']}`)\n"
                        f"• สถานะ: {sr['status']}\n"
                        f"• ทิศทาง: **{sr['alert_side']}** | TP1: `{sr.get('tp1')}` | SL: `{sr.get('sl')}`\n"
                        f"• แนวรับ: `{sr['support']}` ({sr['sup_touches']}x) | แนวต้าน: `{sr['resistance']}` ({sr['res_touches']}x)\n"
                        f"• ข่าว AI: {sr['news']}"
                    )
                    send_discord_alert(sr_msg)
            gc.collect()

        with STATE_LOCK:
            if radar_cache:
                SNAPSHOT_STATE["radar_items"] = radar_cache
            SNAPSHOT_STATE["last_scan_ts"] = time.time()
            SNAPSHOT_STATE["last_scan_th"] = now_th_str()
    finally:
        with STATE_LOCK:
            SNAPSHOT_STATE["scanning"] = False
        SCAN_LOCK.release()
        gc.collect()

    return results

def background_scanner_loop():
    time.sleep(45)  # รอให้ Render บูตเสร็จและผ่าน Health Check ก่อนเริ่มสแกน
    while True:
        try:
            if TRADE_MODES.get("auto_scan", True):
                print(f"[{time.strftime('%H:%M:%S')}] Running Axion v1.13.0 Cache-First Scan (Discord + Snapshot)...")
                scan_universal_and_notify_all(notify_discord=True)
        except Exception as e:
            print(f"Background scan error: {e}")
        finally:
            gc.collect()
        time.sleep(SCAN_INTERVAL_SEC)

# ==========================================
# 6. Flask Routes, CORS, Security & Snapshot API
# ==========================================
@app.after_request
def add_cors_headers(response):
    if request.path.startswith("/api/"):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Passcode"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    return response

def check_passcode():
    provided = request.headers.get("X-Passcode", "") or request.args.get("key", "")
    if not provided or not DASHBOARD_PASSCODE:
        return False
    return hmac.compare_digest(str(provided), str(DASHBOARD_PASSCODE))

def is_authorized_owner(uid):
    if not LINE_USER_ID or not uid:
        return False
    return hmac.compare_digest(uid, LINE_USER_ID)

@app.route("/", methods=["GET"])
def health_check():
    return f"Axion Quant Core {MODEL_VERSION} is running.", 200

@app.route("/dashboard", methods=["GET"])
def dashboard_page():
    return render_template("dashboard.html")

@app.route("/api/auth", methods=["GET", "POST", "OPTIONS"])
def api_auth():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"allowed": False, "error": "Unauthorized", "message": "รหัสผ่านไม่ถูกต้อง"}), 401
    return jsonify({"allowed": True, "ok": True, "version": MODEL_VERSION, "changelog": VERSION_HISTORY[:5]}), 200

@app.route("/api/snapshot", methods=["GET", "OPTIONS"])
def api_snapshot():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"allowed": False, "error": "Unauthorized", "message": "รหัสผ่านไม่ถูกต้อง"}), 401

    # ถ้าเพิ่งบูตและยังไม่มี Cache ให้สั่งสแกนเบื้องหลังทันทีโดยไม่บล็อก Response
    with STATE_LOCK:
        need_boot_scan = (len(SNAPSHOT_STATE["radar_items"]) == 0 and not SNAPSHOT_STATE["scanning"])
    if need_boot_scan:
        threading.Thread(target=scan_universal_and_notify_all, kwargs={"notify_discord": False}, daemon=True).start()

    return jsonify(build_snapshot_payload()), 200

@app.route("/api/settings", methods=["GET", "POST", "OPTIONS"])
def api_settings():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"allowed": False, "error": "Unauthorized"}), 401

    if request.method == "POST":
        body = request.json or {}
        for k in ["smc_alerts", "sr_alerts", "ai_news", "auto_scan"]:
            if k in body:
                TRADE_MODES[k] = bool(body[k])
        if "signal_lead_min" in body:
            try:
                val = int(body["signal_lead_min"])
                if 1 <= val <= 120:
                    TRADE_MODES["signal_lead_min"] = val
            except Exception:
                pass
        save_trade_modes(TRADE_MODES)

    return jsonify({"ok": True, "trade_modes": dict(TRADE_MODES)}), 200

@app.route("/api/force-scan", methods=["POST", "OPTIONS"])
def api_force_scan():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"allowed": False, "error": "Unauthorized"}), 401
    scan_universal_and_notify_all(notify_discord=True)
    return jsonify(build_snapshot_payload()), 200

@app.route("/api/test-alert", methods=["POST", "OPTIONS"])
def api_test_alert():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"allowed": False, "error": "Unauthorized"}), 401

    body = request.json or {}
    side = str(body.get("side", "BUY")).upper()
    if side not in ("BUY", "SELL"):
        side = "BUY"
    first_item = UNIVERSAL_WATCHLIST[0] if UNIVERSAL_WATCHLIST else {"symbol": "RKLB", "name": "Rocket Lab (RKLB)"}
    sym = first_item["symbol"]
    name = first_item["name"]

    base_price = 25.00
    with STATE_LOCK:
        for r in SNAPSHOT_STATE["radar_items"]:
            if r.get("symbol") == sym and r.get("price"):
                base_price = float(r["price"])
                break

    step = max(base_price * 0.01, 0.25)
    if side == "BUY":
        sl, tp1, tp2, tp3 = base_price - step, base_price + step * 1.5, base_price + step * 2.5, base_price + step * 3.5
    else:
        sl, tp1, tp2, tp3 = base_price + step, base_price - step * 1.5, base_price - step * 2.5, base_price - step * 3.5

    ev_key = f"TEST_{sym}_{int(time.time())}_{side}"
    order = record_snapshot_order(
        event_key=ev_key, source="TEST ALERT", symbol=sym, name=name,
        side=side, tag="[TEST]", score=88,
        entry=base_price, tp1=tp1, tp2=tp2, tp3=tp3, sl=sl,
        trend="H1 ทดสอบระบบแจ้งเตือน", news="🟢 ทดสอบระบบเสียง + ป๊อปอัป + นับถอยหลัง",
        tf="M15", lead_min=2
    )
    return jsonify({"ok": True, "message": f"✅ ส่งออเดอร์ทดสอบ #{order['order_no']} ({side} {sym}) แล้ว", "order": order}), 200

@app.route("/api/watchlist", methods=["GET", "POST", "DELETE", "OPTIONS"])
def api_watchlist():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"error": "Unauthorized"}), 401

    if request.method == "GET":
        return jsonify({"watchlist": UNIVERSAL_WATCHLIST}), 200

    body = request.json or {}
    symbol = str(body.get("symbol", "")).strip().upper()

    if request.method == "POST":
        if not symbol or len(symbol) > 15:
            return jsonify({"message": "❌ กรุณาระบุชื่อย่อสินทรัพย์ให้ถูกต้อง (เช่น NVDA, PTT.BK)"}), 400
        if any(w["symbol"].upper() == symbol for w in UNIVERSAL_WATCHLIST):
            return jsonify({"message": f"⚠️ มี {symbol} อยู่ใน Watchlist แล้ว"}), 400
        name = str(body.get("name", "")).strip() or symbol
        cmd = "/" + symbol.lower().replace("=f", "").replace("=x", "").replace("-usd", "").replace(".bk", "")
        UNIVERSAL_WATCHLIST.append({"cmd": cmd, "symbol": symbol, "name": name, "min_score": 75})
        save_watchlist(UNIVERSAL_WATCHLIST)
        return jsonify({"message": f"✅ เพิ่ม {name} ({symbol}) เข้า Watchlist แล้ว", "watchlist": UNIVERSAL_WATCHLIST}), 200

    if request.method == "DELETE":
        before = len(UNIVERSAL_WATCHLIST)
        UNIVERSAL_WATCHLIST[:] = [w for w in UNIVERSAL_WATCHLIST if w["symbol"].upper() != symbol]
        if len(UNIVERSAL_WATCHLIST) == before:
            return jsonify({"message": f"❌ ไม่พบ {symbol} ใน Watchlist"}), 404
        save_watchlist(UNIVERSAL_WATCHLIST)
        return jsonify({"message": f"🗑️ ลบ {symbol} ออกจาก Watchlist แล้ว", "watchlist": UNIVERSAL_WATCHLIST}), 200

@app.route("/api/sr-radar", methods=["GET", "OPTIONS"])
def api_sr_radar():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"error": "Unauthorized"}), 401
    force_fresh = request.args.get("fresh", "0") == "1"
    with STATE_LOCK:
        cached_items = list(SNAPSHOT_STATE["radar_items"])
        cache_age = time.time() - SNAPSHOT_STATE["last_scan_ts"]

    if not force_fresh and cached_items and cache_age < 600:
        return jsonify({"version": MODEL_VERSION, "items": cached_items, "cached": True}), 200

    scan_universal_and_notify_all(notify_discord=False)
    with STATE_LOCK:
        return jsonify({"version": MODEL_VERSION, "items": list(SNAPSHOT_STATE["radar_items"]), "cached": False}), 200

@app.route("/api/sr-logs", methods=["GET", "OPTIONS"])
def api_sr_logs():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify({"logs": load_touch_logs()}), 200

@app.route("/api/upgrade", methods=["POST", "OPTIONS"])
def api_upgrade():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"error": "Unauthorized"}), 401
    detail = (request.json or {}).get("detail", "").strip()
    if not detail or not GITHUB_TOKEN:
        return jsonify({"message": "❌ ข้อมูลไม่ครบหรือยังไม่ได้ตั้งค่าสิทธิ์ GitHub"}), 400
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    payload = {"title": f"[UPGRADE] {detail[:60]}", "body": detail}
    r = requests.post("https://api.github.com/repos/totsaphol35/AI-bot/issues", json=payload, headers=headers, timeout=15)
    if r.status_code in (200, 201):
        return jsonify({"message": f"✅ ส่งคำสั่งสำเร็จ (Issue #{r.json().get('number')})"}), 200
    return jsonify({"message": f"❌ GitHub Error (Status {r.status_code})"}), 500

@app.route("/api/merge", methods=["POST", "OPTIONS"])
def api_merge():
    if request.method == "OPTIONS":
        return "", 204
    if not check_passcode():
        return jsonify({"error": "Unauthorized"}), 401
    pr_num = str((request.json or {}).get("pr_number", "")).strip()
    if not pr_num.isdigit() or not GITHUB_TOKEN:
        return jsonify({"message": "❌ เลข PR ไม่ถูกต้องหรือยังไม่ได้ตั้งค่าสิทธิ์ GitHub"}), 400
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    r = requests.put(f"https://api.github.com/repos/totsaphol35/AI-bot/pulls/{pr_num}/merge", json={"merge_method": "merge"}, headers=headers, timeout=15)
    if r.status_code == 200:
        return jsonify({"message": f"🚀 Merge PR #{pr_num} สำเร็จแล้ว Render กำลังอัปเดตใน 1-2 นาที"}), 200
    return jsonify({"message": f"❌ Merge Error (Status {r.status_code})"}), 500

@app.route("/trigger-scan", methods=["GET"])
def manual_trigger_scan():
    if not check_passcode():
        return jsonify({"error": "Unauthorized"}), 401
    res = scan_universal_and_notify_all(notify_discord=True)
    return {"status": "ok", "version": MODEL_VERSION, "signals_found": len(res)}, 200

@app.route("/callback", methods=["POST"])
def callback():
    if not handler:
        abort(500)
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return "OK"

# ==========================================
# 7. LINE Webhook Commands (ตอบกลับเฉพาะเมื่อผู้ใช้พิมพ์คำสั่ง)
# ==========================================
def run_scan_support_async(target_uid):
    try:
        lines = ["🛡️ AXION S/R & BREAKOUT SCAN (M15)"]
        for item in list(UNIVERSAL_WATCHLIST):
            r = scan_support_resistance(item["symbol"], item["name"], interval="15m", period="5d", include_news=True)
            if r:
                lines.append(
                    f"\n• {item['name']} ({r['price']})\n"
                    f"  รับ: {r['support']} ({r['sup_touches']}x) | ต้าน: {r['resistance']} ({r['res_touches']}x)\n"
                    f"  สถานะ: {r['status']}\n"
                    f"  ข่าว: {r['news']}"
                )
        msg = "\n".join(lines) if len(lines) > 1 else "❌ ไม่สามารถดึงข้อมูลแนวรับ-แนวต้านได้ในขณะนี้"
        line_bot_api.push_message(target_uid, TextSendMessage(text=msg[:4900]))
    except Exception:
        try:
            line_bot_api.push_message(target_uid, TextSendMessage(text="❌ เกิดข้อผิดพลาดตอนสแกนแนวรับ-แนวต้าน กรุณาลองใหม่"))
        except Exception:
            pass
    finally:
        gc.collect()

def run_news_async(target_uid):
    try:
        lines = ["📰 AXION AI NEWS SENTIMENT"]
        for item in list(UNIVERSAL_WATCHLIST):
            sentiment = fetch_asset_news_sentiment(item["symbol"], item["name"])
            lines.append(f"\n• {item['name']}\n  {sentiment}")
        line_bot_api.push_message(target_uid, TextSendMessage(text="\n".join(lines)[:4900]))
    except Exception:
        try:
            line_bot_api.push_message(target_uid, TextSendMessage(text="❌ ดึงข่าวไม่สำเร็จ กรุณาลองใหม่"))
        except Exception:
            pass

if handler:
    @handler.add(MessageEvent, message=TextMessage)
    def handle_message(event):
        text_lower = event.message.text.strip().lower()
        user_id = getattr(event.source, "user_id", "")

        if text_lower == "/ping":
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="pong 🏓"))
            return

        if text_lower in ["/dashboard", "dashboard"]:
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"🌐 เปิด Axion Web Dashboard:\n{PUBLIC_BASE_URL}/dashboard"))
            return

        if text_lower == "/version":
            latest = VERSION_HISTORY[0]
            msg = (
                f"📌 Axion Quant Core: {MODEL_VERSION}\n"
                f"📅 อัปเดต: {latest['date']}\n"
                f"➕ เพิ่ม: {latest['added']}\n"
                f"🔄 แก้ไข: {latest['changed']}\n"
                f"➖ เอาออก: {latest['removed']}\n"
                f"(พิมพ์ /changelog เพื่อดูประวัติทุกเวอร์ชัน)"
            )
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=msg))
            return

        if text_lower == "/changelog":
            lines = ["📜 ประวัติการอัปเดต AXION QUANT CORE"]
            for v in VERSION_HISTORY[:5]:
                lines.append(
                    f"\n🔹 v{v['version']} ({v['date']})\n"
                    f"• เพิ่ม: {v['added']}\n"
                    f"• แก้ไข: {v['changed']}\n"
                    f"• เอาออก: {v['removed']}"
                )
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="\n".join(lines)[:4900]))
            return

        if text_lower == "myid":
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"LINE_USER_ID ของคุณคือ:\n{user_id}"))
            return

        if text_lower == "/news":
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📰 กำลังดึงข่าวและให้ AI วิเคราะห์ทิศทาง รอสักครู่ครับ..."))
            if user_id:
                threading.Thread(target=run_news_async, args=(user_id,), daemon=True).start()
            return

        if text_lower == "/summary":
            lines = ["📊 AXION V5.0 MARKET SUMMARY"]
            for item in list(UNIVERSAL_WATCHLIST):
                r = analyze_universal_smc_m15(item["symbol"], interval="15m", min_score=item.get("min_score", 75))
                if r:
                    fmt = ",.4f" if "=X" in item["symbol"] else ",.2f"
                    lines.append(f"• {item['name']}: {r['price']:{fmt}} | Trend: {r['trend']}")
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="\n".join(lines)))
            return

        if text_lower == "/scan_support":
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="⏳ กำลังสแกนแนวรับ-แนวต้านและข่าวล่าสุด รอสักครู่ครับ..."))
            if user_id:
                threading.Thread(target=run_scan_support_async, args=(user_id,), daemon=True).start()
            return

        if text_lower == "/list":
            list_txt = "📋 WATCHLIST รายการสินทรัพย์:\n" + "\n".join([f"• {i['name']} ({i['symbol']}) — {i['cmd']}" for i in UNIVERSAL_WATCHLIST])
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=list_txt))
            return

        if text_lower == "/scan":
            lines = ["📊 AXION V5.0 UNIVERSAL SCAN (M15)"]
            for item in list(UNIVERSAL_WATCHLIST):
                r = analyze_universal_smc_m15(item["symbol"], interval="15m", min_score=item.get("min_score", 75))
                if r:
                    fmt = ",.4f" if "=X" in item["symbol"] else ",.2f"
                    sig_txt = f"🔥 {r['signal']['type']} {r['signal']['tag']}" if r.get("signal") else "⏳ รอซิก"
                    lines.append(
                        f"\n• {item['name']} ({r['price']:{fmt}})\n"
                        f"  Score B/S: {r['buy_score']}% / {r['sell_score']}% | {sig_txt}"
                    )
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="\n".join(lines)[:4900]))
            return

        for item in list(UNIVERSAL_WATCHLIST):
            if text_lower == item["cmd"]:
                r = analyze_universal_smc_m15(item["symbol"], interval="15m", min_score=item.get("min_score", 75))
                if r:
                    fmt = ",.4f" if "=X" in item["symbol"] else ",.2f"
                    reply_txt = (
                        f"📌 {item['name']} [{r['profile']}] (M15)\n"
                        f"ราคาปัจจุบัน: {r['price']:{fmt}}\n"
                        f"มหภาค: {r['trend']}\n"
                        f"AI Score: Buy {r['buy_score']}% | Sell {r['sell_score']}%"
                    )
                    if r.get("signal"):
                        s = r["signal"]
                        reply_txt += (
                            f"\n━━━━━━━━━━━━━━\n"
                            f"🔥 สัญญาณ {s['type']} {s['tag']} ({s['score']}%)\n"
                            f"🎯 Entry: {s['entry']:{fmt}}\n"
                            f"🛑 SL: {s['sl']:{fmt}}\n"
                            f"✅ TP1: {s['tp1']:{fmt}} | TP2: {s['tp2']:{fmt}}"
                        )
                    else:
                        reply_txt += "\nสถานะ: ยังไม่ครบเงื่อนไขเข้าเทรด ⏳"
                else:
                    reply_txt = f"ไม่สามารถดึงข้อมูล {item['name']} ได้ในขณะนี้"
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text=reply_txt))
                return

        if text_lower.startswith("/upgrade"):
            if not is_authorized_owner(user_id):
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="❌ ปฏิเสธการเข้าถึง (เฉพาะเจ้าของระบบเท่านั้น)"))
                return
            detail = event.message.text[8:].strip()
            if not detail:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="⚠️ กรุณาระบุรายละเอียด เช่น /upgrade เพิ่มฟังก์ชัน..."))
                return
            if not GITHUB_TOKEN:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="❌ ยังไม่ได้ตั้งค่าสิทธิ์ GitHub บนเซิร์ฟเวอร์"))
                return
            headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
            payload = {"title": f"[UPGRADE] {detail[:60]}", "body": detail}
            try:
                r = requests.post("https://api.github.com/repos/totsaphol35/AI-bot/issues", json=payload, headers=headers, timeout=15)
                if r.status_code in (200, 201):
                    issue_num = r.json().get("number")
                    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"✅ รับคำสั่งอัปเกรดแล้ว (Issue #{issue_num}) รอรับแจ้งเตือนใน 1-2 นาทีครับ"))
                else:
                    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"❌ สร้าง Issue ไม่สำเร็จ (Status {r.status_code})"))
            except Exception:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="❌ ไม่สามารถเชื่อมต่อ GitHub ได้ในขณะนี้"))
            return

        if text_lower.startswith("/merge"):
            if not is_authorized_owner(user_id):
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="❌ ปฏิเสธการเข้าถึง (เฉพาะเจ้าของระบบเท่านั้น)"))
                return
            parts = event.message.text.strip().split()
            if len(parts) < 2 or not parts[1].isdigit():
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="⚠️ รูปแบบคำสั่งไม่ถูกต้อง กรุณาใช้ เช่น /merge 11"))
                return
            pr_number = parts[1]
            if not GITHUB_TOKEN:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="❌ ยังไม่ได้ตั้งค่าสิทธิ์ GitHub บนเซิร์ฟเวอร์"))
                return
            headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
            payload = {"merge_method": "merge"}
            try:
                r = requests.put(f"https://api.github.com/repos/totsaphol35/AI-bot/pulls/{pr_number}/merge", json=payload, headers=headers, timeout=15)
                if r.status_code == 200:
                    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"🚀 อนุมัติและ Merge PR #{pr_number} เรียบร้อยแล้ว Render กำลังอัปเดตใน 1-2 นาทีครับ"))
                else:
                    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"❌ Merge PR #{pr_number} ไม่สำเร็จ (Status {r.status_code})"))
            except Exception:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="❌ ไม่สามารถเชื่อมต่อ GitHub ได้ในขณะนี้"))
            return

        if text_lower in ["/help", "help", "คำสั่ง"]:
            cmds = ", ".join([i["cmd"] for i in UNIVERSAL_WATCHLIST])
            help_txt = (
                f"🤖 AXION QUANT CORE ({MODEL_VERSION})\n"
                "• /dashboard — ลิงก์เปิด Web Dashboard\n"
                "• /version — เช็กเวอร์ชันปัจจุบันและสิ่งที่แก้ล่าสุด\n"
                "• /changelog — ดูประวัติการแก้ไขทุกเวอร์ชัน\n"
                "• /news — สรุปทิศทางข่าว AI ทุกตัว\n"
                "• /scan_support — สแกนแนวรับ-แนวต้าน + Breakout\n"
                "• /summary — สรุปตลาดภาพรวม\n"
                "• /list — ดูรายชื่อสินทรัพย์\n"
                "• /scan — เช็กคะแนนทุกตัวพร้อมกัน\n"
                f"• เช็กรายตัว: {cmds}\n"
                "• /upgrade <รายละเอียด> — สั่ง AI อัปเกรดระบบ\n"
                "• /merge <เลข_PR> — อนุมัติ Merge PR"
            )
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=help_txt))

if os.getenv("AXION_DISABLE_BG", "0") != "1":
    scanner_thread = threading.Thread(target=background_scanner_loop, daemon=True)
    scanner_thread.start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
