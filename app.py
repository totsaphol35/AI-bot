import os
import re
import ast
import base64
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
MODEL_VERSION = "1.17.0-ict8-live-winrate"

VERSION_HISTORY = [
    {
        "version": "1.17.0-ict8-live-winrate",
        "date": "2026-12-13",
        "added": "แกะและสร้างระบบ ICT-8 เต็มรูปแบบสำหรับทองคำ M1: วิเคราะห์ 3 ไทม์เฟรม (M15/M5/M1 Bias), ตรวจจับ 1M Order Block (OB) + Fair Value Gap (FVG) + Liquidity Sweep (Sw) + กรอบกลาง (Equilibrium), ระบบคะแนน X/8 (ขั้นต่ำ 5/8 = 62%), วาง SL คงที่ 8 จุด + Smart Swing-Capped TP (5–10 จุด วางดักก่อน Swing M1 0.20 จุดพร้อมคำอธิบายอัตโนมัติ) และระบบติดตามผลสด Live Outcome Tracker รายงานผลชนะ/แพ้ + Win Rate จริงทันทีเมื่อราคาชน TP หรือ SL (พร้อมส่งรายงานเข้า Discord และ API สำหรับ MT5 EA)",
        "changed": "ปรับรอบสแกนทองคำ M1 ค่าเริ่มต้นเป็นทุก 60 วินาที (GOLD_SCAN_INTERVAL_SEC=60) เพื่อตรวจจับจุดเข้าและปิด TP/SL ได้ไวขึ้น",
        "removed": "ไม่มี"
    },
    {
        "version": "1.16.0-gold-reverse-lab",
        "date": "2026-12-12",
        "added": "เพิ่มห้องแล็บแกะเงื่อนไขสัญญาณ (/api/gold/reverse-analyze) วางข้อความออเดอร์จาก SIG เพื่อวิเคราะห์ระยะ SL/TP, สัดส่วน R:R, ช่วงเวลาข่าว, สภาพกราฟ EMA/RSI/ATR/Volume ณ แท่งเข้า และกดนำค่าที่แกะได้มาปรับจูนระบบทองคำทันที, เพิ่มการปรับจูนพารามิเตอร์ทองคำสด (min_pct, lead_min, sl_atr_mult, rr1, rr2, min_sl_usd), เพิ่มตัวกรอง Macro DXY + เทรนด์ M5 และรองรับ strong_news_play",
        "changed": "แก้บั๊ก URL ฮาร์ดโค้ดในคำสั่ง /merge ของ LINE และข้อความเวอร์ชันใน Log, ปรับ /api/gold/webhook ให้คำนวณ TP1/TP2/SL จาก ATR อัตโนมัติหาก TradingView ส่งมาเฉพาะ side+entry และบันทึกออเดอร์ทองคำลงไฟล์ axion_gold_orders.json",
        "removed": "ไม่มี"
    },
    {
        "version": "1.15.0-split-gold-stock",
        "date": "2026-12-12",
        "added": "แยกระบบเป็น 2 ส่วนอิสระ: (1) ระบบลงทุนหุ้น (Stocks M15 Watchlist/Radar/Logs แบบเดิม) และ (2) ระบบเทรดทองคำ Gold M1 (GC=F / XAUUSD) พร้อม API โครงสร้างเดียวกับ SIG_Chrome (/api/gold/snapshot, /api/gold/settings, /api/gold/force-scan, /api/gold/test-order, /api/gold/webhook) รองรับเลขออเดอร์, BUY/SELL %, TP1/TP2/SL และ Countdown 2 นาที",
        "changed": "แยก Background Thread และ Cache ของทองคำ (M1 ทุก 2 นาที) ออกจากหุ้น (M15 ทุก 15 นาที) เพื่อไม่ให้สัญญาณปะปนกันและคุม RAM บน Render Free Tier",
        "removed": "ไม่มี"
    },
    {
        "version": "1.14.0-direct-web-updater",
        "date": "2026-12-11",
        "added": "เพิ่มระบบ Direct Web Code & File Updater บนหน้า Dashboard (/api/repo-file, /api/validate-code, /api/deploy-file, /api/deploy-history, /api/rollback-file) รองรับการวางโค้ดหรืออัปโหลดไฟล์, ตรวจ Python Syntax/HTML/JSON ก่อนอัปเดต, ยืนยัน 2 ชั้นก่อน Commit ขึ้น GitHub เพื่อ Auto-Deploy บน Render และย้อนเวอร์ชัน (1-Click Rollback)",
        "changed": "อัปเกรดการจัดการโค้ดให้ยืดหยุ่นผ่านตัวแปร GITHUB_REPO / GITHUB_BRANCH และแจ้งเตือนเข้า Discord เมื่อมีการอัปเดตไฟล์จากหน้าเว็บ",
        "removed": "ไม่มี"
    },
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
GITHUB_REPO = os.getenv("GITHUB_REPO", "totsaphol35/AI-bot").strip()
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
SCAN_INTERVAL_SEC = int(os.getenv("SCAN_INTERVAL_SEC", "900"))
DASHBOARD_PASSCODE = os.getenv("DASHBOARD_PASSCODE", "axion1234")
GSHEET_WEBHOOK_URL = os.getenv("GSHEET_WEBHOOK_URL", "")
GSHEET_SECRET_KEY = os.getenv("GSHEET_SECRET_KEY", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://ai-bot-ag5s.onrender.com").rstrip("/")
SIGNAL_LEAD_MIN = int(os.getenv("SIGNAL_LEAD_MIN", "15"))
GOLD_SYMBOL = os.getenv("GOLD_SYMBOL", "GC=F").strip()
GOLD_SCAN_INTERVAL_SEC = int(os.getenv("GOLD_SCAN_INTERVAL_SEC", "60"))
GOLD_LEAD_MIN = int(os.getenv("GOLD_LEAD_MIN", "2"))
GOLD_MIN_PCT = int(os.getenv("GOLD_MIN_PCT", "62"))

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
                print(f"[{time.strftime('%H:%M:%S')}] Running Axion {MODEL_VERSION} Stock Cache-First Scan (Discord + Snapshot)...")
                scan_universal_and_notify_all(notify_discord=True)
        except Exception as e:
            print(f"Background scan error: {e}")
        finally:
            gc.collect()
        time.sleep(SCAN_INTERVAL_SEC)


# ==========================================
# 5.5 ระบบเทรดทองคำอิสระ ICT-8 + SMART TP/SL + LIVE OUTCOME & WIN-RATE TRACKER
# แยกจากระบบลงทุนหุ้น 100% ทั้ง Cache, Settings, Thread, Live Win-Rate และ API
# ==========================================
GOLD_SETTINGS_FILE = "axion_gold_settings.json"
GOLD_ORDERS_FILE = "axion_gold_orders.json"
GOLD_STATS_FILE = "axion_gold_stats.json"
GOLD_STATE_LOCK = threading.Lock()
GOLD_SCAN_LOCK = threading.Lock()

DEFAULT_GOLD_MODES = {
    "sig_ai_trade_enabled": True,
    "news_trade_enabled": True,
    "discord_enabled": True,
    "use_dxy_filter": True,
    "use_m5_filter": True,
    "use_m15_filter": True,
    "lead_min": GOLD_LEAD_MIN,       # นับถอยหลัง 2 นาที
    "min_score_8": 5,                # คะแนนขั้นต่ำ 5/8 = 62% (ตรงตาม SIG: 5/8=62%, 8/8=100%)
    "min_pct": 62,
    "fixed_sl_pts": 8.0,             # SL มาตรฐาน 8 จุด ($8.00)
    "target_tp_pts": 10.0,           # TP เป้าหมายเต็ม 10 จุด ($10.00)
    "min_tp_pts": 5.0,               # TP ขั้นต่ำเมื่อติด Swing M1 (5 จุด)
    "swing_front_run": 0.20,         # วาง TP1 ดักก่อนจุดสูง/ต่ำ M1 (0.20 จุด)
    "tp2_extra_pts": 0.55,           # ระยะเผื่อ TP2 เลยจุด Swing เล็กน้อย
    "max_open_orders": 1,            # เปิดทีละ 1 ออเดอร์ (รอปิด TP/SL ก่อนเข้าไม้ถัดไป)
    "sl_atr_mult": 1.5,
    "min_sl_usd": 8.0,
    "rr1": 1.25,
    "rr2": 1.25
}

def load_gold_modes():
    m = dict(DEFAULT_GOLD_MODES)
    if os.path.exists(GOLD_SETTINGS_FILE):
        try:
            with open(GOLD_SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    m.update(saved)
        except Exception:
            pass
    return m

def save_gold_modes(modes):
    try:
        with open(GOLD_SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(modes, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Gold settings save error: {e}")

def load_gold_orders():
    if os.path.exists(GOLD_ORDERS_FILE):
        try:
            with open(GOLD_ORDERS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("plans"), list):
                    return int(data.get("order_seq", len(data["plans"]))), data["plans"][-30:]
        except Exception:
            pass
    return 0, []

def save_gold_orders(order_seq, plans):
    try:
        with open(GOLD_ORDERS_FILE, "w", encoding="utf-8") as f:
            json.dump({"order_seq": order_seq, "plans": plans[-30:]}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Gold orders save error: {e}")

def load_gold_stats():
    base = {"wins": 0, "losses": 0, "net_points": 0.0, "closed_history": []}
    if os.path.exists(GOLD_STATS_FILE):
        try:
            with open(GOLD_STATS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    base.update(data)
        except Exception:
            pass
    return base

def save_gold_stats(stats):
    try:
        out = {
            "wins": int(stats.get("wins", 0)),
            "losses": int(stats.get("losses", 0)),
            "net_points": round(float(stats.get("net_points", 0.0)), 2),
            "closed_history": list(stats.get("closed_history", []))[:100]
        }
        with open(GOLD_STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Gold stats save error: {e}")

GOLD_MODES = load_gold_modes()
_init_g_seq, _init_g_plans = load_gold_orders()
GOLD_STATS = load_gold_stats()

GOLD_STATE = {
    "order_seq": _init_g_seq,
    "plans": _init_g_plans,    # รายการออเดอร์ทองคำ (เรียงเก่า -> ใหม่)
    "strong_news_play": None,
    "last_bar_time": None,
    "last_price": None,
    "last_atr": 1.80,
    "last_buy_pct": 50,
    "last_sell_pct": 50,
    "last_score_str": "0/8 WAIT",
    "last_trend": "WAIT",
    "last_bias_line": "M15 - · M5 - · M1 -",
    "last_zones_line": "กำลังสแกน OB / FVG...",
    "last_eq_level": None,
    "last_macro": "กำลังตรวจสอบ M15/M5/DXY...",
    "last_dxy_ts": 0.0,
    "last_dxy_bias": "NEUTRAL",
    "last_m5_ts": 0.0,
    "last_m5_bias": "NEUTRAL",
    "last_m5_zone": None,
    "last_m15_ts": 0.0,
    "last_m15_bias": "NEUTRAL",
    "last_scan_ts": 0.0,
    "last_scan_th": "ยังไม่ได้สแกน",
    "market_status": "CHECKING",
    "scanning": False
}

def _calc_live_win_rate():
    w = int(GOLD_STATS.get("wins", 0))
    l = int(GOLD_STATS.get("losses", 0))
    tot = w + l
    wr = round((w / tot) * 100.0, 1) if tot > 0 else 0.0
    return {
        "wins": w,
        "losses": l,
        "total_closed": tot,
        "win_rate": wr,
        "net_points": round(float(GOLD_STATS.get("net_points", 0.0)), 2),
        "closed_history": list(GOLD_STATS.get("closed_history", []))[:30]
    }

def _refresh_gold_htf_context():
    now_ts = time.time()
    dxy_bias = GOLD_STATE["last_dxy_bias"]
    m5_bias = GOLD_STATE["last_m5_bias"]
    m15_bias = GOLD_STATE["last_m15_bias"]

    if GOLD_MODES.get("use_dxy_filter", True) and (now_ts - GOLD_STATE["last_dxy_ts"] > 300):
        df_dxy = None
        try:
            df_dxy = fetch_clean_history("DX-Y.NYB", period="2d", interval="5m")
            if df_dxy is not None and len(df_dxy) >= 25:
                c_dxy = float(df_dxy['Close'].iloc[-2])
                e20 = float(df_dxy['Close'].ewm(span=20, adjust=False).mean().iloc[-2])
                dxy_bias = "BULL" if c_dxy > e20 else "BEAR"
                GOLD_STATE["last_dxy_bias"] = dxy_bias
                GOLD_STATE["last_dxy_ts"] = now_ts
        except Exception:
            pass
        finally:
            del df_dxy

    if GOLD_MODES.get("use_m5_filter", True) and (now_ts - GOLD_STATE["last_m5_ts"] > 180):
        df_m5 = None
        try:
            df_m5 = fetch_clean_history(GOLD_SYMBOL, period="2d", interval="5m")
            if df_m5 is not None and len(df_m5) >= 30:
                c_m5 = float(df_m5['Close'].iloc[-2])
                e21 = float(df_m5['Close'].ewm(span=21, adjust=False).mean().iloc[-2])
                e50 = float(df_m5['Close'].ewm(span=50, adjust=False).mean().iloc[-2])
                m5_bias = "BULL" if (c_m5 > e21 and e21 >= e50) else ("BEAR" if (c_m5 < e21 and e21 <= e50) else "NEUTRAL")
                GOLD_STATE["last_m5_bias"] = m5_bias
                GOLD_STATE["last_m5_zone"] = round(e21, 2)
                GOLD_STATE["last_m5_ts"] = now_ts
        except Exception:
            pass
        finally:
            del df_m5

    if GOLD_MODES.get("use_m15_filter", True) and (now_ts - GOLD_STATE["last_m15_ts"] > 300):
        df_m15 = None
        try:
            df_m15 = fetch_clean_history(GOLD_SYMBOL, period="5d", interval="15m")
            if df_m15 is not None and len(df_m15) >= 35:
                c_15 = float(df_m15['Close'].iloc[-2])
                e21 = float(df_m15['Close'].ewm(span=21, adjust=False).mean().iloc[-2])
                e50 = float(df_m15['Close'].ewm(span=50, adjust=False).mean().iloc[-2])
                m15_bias = "BULL" if (c_15 > e21 and e21 >= e50) else ("BEAR" if (c_15 < e21 and e21 <= e50) else "NEUTRAL")
                GOLD_STATE["last_m15_bias"] = m15_bias
                GOLD_STATE["last_m15_ts"] = now_ts
        except Exception:
            pass
        finally:
            del df_m15

    dxy_txt = "DXY แข็ง" if dxy_bias == "BULL" else ("DXY อ่อน" if dxy_bias == "BEAR" else "DXY กลาง")
    GOLD_STATE["last_macro"] = f"M15:{m15_bias} | M5:{m5_bias} | {dxy_txt}"
    return m15_bias, m5_bias, dxy_bias

def compute_smart_sig_tpsl(side, entry, recent_highs, recent_lows):
    """คำนวณ SL คงที่ (~8 จุด) และ Smart Swing-Capped TP (5–10 จุด ดักก่อน Swing M1 0.20 จุด)"""
    sl_pts = float(GOLD_MODES.get("fixed_sl_pts", 8.0))
    target_tp = float(GOLD_MODES.get("target_tp_pts", 10.0))
    min_tp = float(GOLD_MODES.get("min_tp_pts", 5.0))
    front_run = float(GOLD_MODES.get("swing_front_run", 0.20))
    tp2_extra = float(GOLD_MODES.get("tp2_extra_pts", 0.55))

    side_up = str(side).upper()
    if side_up == "BUY":
        sl_p = entry - sl_pts
        # หาจุดสูง M1 ที่อยู่เหนือจุดเข้าอย่างน้อย min_tp (5 จุด) แต่น้อยกว่า target_tp (10 จุด)
        cand_highs = [float(x) for x in recent_highs if (entry + min_tp) <= float(x) < (entry + target_tp)]
        if cand_highs:
            swing_h = min(cand_highs)
            tp1_p = swing_h - front_run
            tp2_p = swing_h + (tp2_extra - front_run)
            note = f"ระยะ {target_tp:g} จุดยังไม่ถึง จึงวาง TP1 {tp1_p:.2f} ก่อนจุดสูง M1 {swing_h:.2f} ซึ่งอยู่ห่างอย่างน้อย {min_tp:g} จุด"
        else:
            tp1_p = entry + target_tp
            tp2_p = entry + target_tp
            note = f"ทางโล่งถึงระยะเป้าหมายเต็ม +{target_tp:g} จุด (SL -{sl_pts:g} จุด)"
    else:
        sl_p = entry + sl_pts
        # หาจุดต่ำ M1 ที่อยู่ใต้จุดเข้าอย่างน้อย min_tp (5 จุด) แต่น้อยกว่า target_tp (10 จุด)
        cand_lows = [float(x) for x in recent_lows if (entry - target_tp) < float(x) <= (entry - min_tp)]
        if cand_lows:
            swing_l = max(cand_lows)
            tp1_p = swing_l + front_run
            tp2_p = swing_l - (tp2_extra - front_run)
            note = f"ระยะ {target_tp:g} จุดยังไม่ถึง จึงวาง TP1 {tp1_p:.2f} ก่อนจุดต่ำ M1 {swing_l:.2f} ซึ่งอยู่ห่างอย่างน้อย {min_tp:g} จุด"
        else:
            tp1_p = entry - target_tp
            tp2_p = entry - target_tp
            note = f"ทางโล่งถึงระยะเป้าหมายเต็ม +{target_tp:g} จุด (SL -{sl_pts:g} จุด)"

    return round(sl_p, 2), round(tp1_p, 2), round(tp2_p, 2), note

def evaluate_open_gold_outcomes(cur_price, bar_high, bar_low, bar_time_dt=None):
    """ตรวจสอบออเดอร์ทองคำที่ยัง OPEN อยู่แบบ Live จริง — หากชน TP/SL ปิดออเดอร์ + อัปเดต Win Rate + ส่งรายงาน"""
    closed_reports = []
    now_dt = now_utc()

    with GOLD_STATE_LOCK:
        changed = False
        for p in GOLD_STATE["plans"]:
            if p.get("trade_status", "OPEN") != "OPEN":
                continue
            if p.get("is_test"):
                continue

            # เช็กเฉพาะแท่งที่เกิดหลังจากเวลาเปิดออเดอร์
            if bar_time_dt is not None and p.get("created_at"):
                try:
                    c_dt = datetime.datetime.fromisoformat(p["created_at"])
                    if bar_time_dt < c_dt:
                        continue
                except Exception:
                    pass

            side = str(p.get("side", "")).upper()
            entry = float(p["entry"])
            sl = float(p["stop_loss"])
            tp1 = float(p["take_profit_1"])
            tp2 = float(p.get("take_profit_2") or tp1)

            outcome = None
            exit_px = None
            reason = ""
            pnl_pts = 0.0

            if side == "BUY":
                hit_sl = (bar_low <= sl) or (cur_price <= sl)
                hit_tp2 = (bar_high >= tp2) or (cur_price >= tp2)
                hit_tp1 = (bar_high >= tp1) or (cur_price >= tp1)
                if hit_sl:
                    outcome = "LOSS"
                    exit_px = sl
                    pnl_pts = round(sl - entry, 2)
                    reason = f"แพ้ เพราะชน SL @ {sl:.2f}"
                elif hit_tp2:
                    outcome = "WIN"
                    exit_px = tp2
                    pnl_pts = round(tp2 - entry, 2)
                    reason = f"ชนะ เพราะชน TP (TP2) @ {tp2:.2f}"
                elif hit_tp1 and abs(tp1 - tp2) < 0.05:
                    outcome = "WIN"
                    exit_px = tp1
                    pnl_pts = round(tp1 - entry, 2)
                    reason = f"ชนะ เพราะชน TP (TP1) @ {tp1:.2f}"
                elif hit_tp1 and not p.get("tp1_hit"):
                    p["tp1_hit"] = True
                    changed = True
            elif side == "SELL":
                hit_sl = (bar_high >= sl) or (cur_price >= sl)
                hit_tp2 = (bar_low <= tp2) or (cur_price <= tp2)
                hit_tp1 = (bar_low <= tp1) or (cur_price <= tp1)
                if hit_sl:
                    outcome = "LOSS"
                    exit_px = sl
                    pnl_pts = round(entry - sl, 2)
                    reason = f"แพ้ เพราะชน SL @ {sl:.2f}"
                elif hit_tp2:
                    outcome = "WIN"
                    exit_px = tp2
                    pnl_pts = round(entry - tp2, 2)
                    reason = f"ชนะ เพราะชน TP (TP2) @ {tp2:.2f}"
                elif hit_tp1 and abs(tp1 - tp2) < 0.05:
                    outcome = "WIN"
                    exit_px = tp1
                    pnl_pts = round(entry - tp1, 2)
                    reason = f"ชนะ เพราะชน TP (TP1) @ {tp1:.2f}"
                elif hit_tp1 and not p.get("tp1_hit"):
                    p["tp1_hit"] = True
                    changed = True

            if outcome:
                p["trade_status"] = outcome
                p["exit_price"] = round(exit_px, 2)
                p["pnl_points"] = pnl_pts
                p["close_reason"] = reason
                p["closed_th"] = now_th_str(now_dt)
                p["active"] = False
                changed = True

                if outcome == "WIN":
                    GOLD_STATS["wins"] = int(GOLD_STATS.get("wins", 0)) + 1
                else:
                    GOLD_STATS["losses"] = int(GOLD_STATS.get("losses", 0)) + 1
                GOLD_STATS["net_points"] = round(float(GOLD_STATS.get("net_points", 0.0)) + pnl_pts, 2)

                wr_info = _calc_live_win_rate()
                hist_rec = {
                    "order_no": p["order_no"],
                    "side": side,
                    "tf": p.get("tf", "M1"),
                    "outcome": outcome,
                    "entry": entry,
                    "sl": sl,
                    "tp1": tp1,
                    "tp2": tp2,
                    "exit_price": round(exit_px, 2),
                    "pnl_points": pnl_pts,
                    "win_rate_after": wr_info["win_rate"],
                    "reason": reason,
                    "opened_th": p.get("created_th", ""),
                    "closed_th": p["closed_th"]
                }
                GOLD_STATS.setdefault("closed_history", []).insert(0, hist_rec)
                GOLD_STATS["closed_history"] = GOLD_STATS["closed_history"][:100]
                closed_reports.append((hist_rec, cur_price, wr_info))

        if changed:
            save_gold_orders(GOLD_STATE["order_seq"], GOLD_STATE["plans"])
            save_gold_stats(GOLD_STATS)

    # ส่งรายงานผลแพ้/ชนะจริงเข้า Discord (สไตล์ SIG AI Report)
    if closed_reports and GOLD_MODES.get("discord_enabled", True):
        for rec, px_now, wr_info in closed_reports:
            icon = "🟢 ชนะ" if rec["outcome"] == "WIN" else "🔴 แพ้"
            sign = "+" if rec["pnl_points"] >= 0 else ""
            msg = (
                f"**AXION GOLD AI**\n"
                f"{icon} · ปิดออเดอร์ {rec['tf']} · {rec['side']}\n"
                f"เลขออเดอร์: #{rec['order_no']}\n"
                f"Win Rate จริง: **{wr_info['win_rate']}%** ({wr_info['wins']}W / {wr_info['losses']}L)\n"
                f"ราคาปัจจุบัน: `{px_now:.2f}`\n"
                f"ผล: {rec['reason']}\n"
                f"กำไร/ขาดทุน: **{sign}{rec['pnl_points']:.2f} จุด** (สะสม {wr_info['net_points']:+.2f} จุด)\n"
                f"Entry: `{rec['entry']:.2f}` | SL: `{rec['sl']:.2f}` | TP1: `{rec['tp1']:.2f}` | TP2: `{rec['tp2']:.2f}`"
            )
            send_discord_alert(msg)

    return closed_reports

def add_gold_plan(event_key, side, entry, tp1, tp2, sl, buy_pct, sell_pct, tf="M1", source="AXION GOLD ICT-8", tag="", tp_note="", score_ratio="", lead_min=None, is_strong=False, is_test=False, notify_discord=True):
    with GOLD_STATE_LOCK:
        for existing in GOLD_STATE["plans"]:
            if existing.get("event_key") == event_key:
                return existing, False

        GOLD_STATE["order_seq"] += 1
        order_no = GOLD_STATE["order_seq"]
        created_dt = now_utc()
        lm = int(lead_min if lead_min is not None else GOLD_MODES.get("lead_min", GOLD_LEAD_MIN))
        event_dt = created_dt + datetime.timedelta(minutes=max(1, lm))

        side_up = str(side).upper()
        tp1_f = round(float(tp1), 2) if tp1 is not None else None
        tp2_f = round(float(tp2), 2) if tp2 is not None else tp1_f
        entry_f = round(float(entry), 2) if entry is not None else None
        sl_f = round(float(sl), 2) if sl is not None else None

        plan = {
            "order_no": order_no,
            "event_key": event_key,
            "symbol": "XAUUSD",
            "feed_symbol": GOLD_SYMBOL,
            "source": source,
            "tag": tag,
            "score_ratio": score_ratio,
            "tp_note": tp_note,
            "tf": tf,
            "side": side_up,
            "verdict": side_up,
            "entry": entry_f,
            "take_profit_1": tp1_f,
            "take_profit_2": tp2_f,
            "stop_loss": sl_f,
            "buy_pct": int(buy_pct),
            "sell_pct": int(sell_pct),
            "created_at": created_dt.isoformat(),
            "created_th": now_th_str(created_dt),
            "event_time_utc": event_dt.isoformat(),
            "lead_min": lm,
            "is_strong": bool(is_strong),
            "is_test": bool(is_test),
            "trade_status": "TEST" if is_test else "OPEN",
            "tp1_hit": False,
            "exit_price": None,
            "pnl_points": None,
            "close_reason": "",
            "closed_th": "",
            "active": True
        }
        GOLD_STATE["plans"].append(plan)
        GOLD_STATE["plans"] = GOLD_STATE["plans"][-30:]
        if is_strong:
            GOLD_STATE["strong_news_play"] = dict(plan)
        if not is_test:
            save_gold_orders(GOLD_STATE["order_seq"], GOLD_STATE["plans"])

    if notify_discord and GOLD_MODES.get("discord_enabled", True):
        icon = "🔵" if side_up == "BUY" else "🔴"
        pct = buy_pct if side_up == "BUY" else sell_pct
        tp1_diff = abs(tp1_f - entry_f) if (tp1_f is not None and entry_f is not None) else 0.0
        tp2_diff = abs(tp2_f - entry_f) if (tp2_f is not None and entry_f is not None) else 0.0
        sl_diff = abs(sl_f - entry_f) if (sl_f is not None and entry_f is not None) else 0.0
        note_line = f"{tp_note}\n" if tp_note else ""
        send_discord_alert(
            f"{icon} **Axion Gold AI** {tag}\n"
            f"วันที่เวลาออเดอร์ : {plan['created_th']} น.\n"
            f"เลขออเดอร์: #{order_no}\n"
            f"ทิศทางออเดอร์ : **{side_up}** ({score_ratio or (str(pct) + '%')})\n"
            f"ไทม์เฟรม {tf}\n"
            f"จุดเข้า `{entry_f:.2f}`\n"
            f"TP1 `{tp1_f:.2f}` (+{tp1_diff:.2f})\n"
            f"TP2 `{tp2_f:.2f}` (+{tp2_diff:.2f})\n"
            f"{note_line}"
            f"SL `{sl_f:.2f}` (~{sl_diff:.1f})\n"
            f"{side_up} {pct}%"
        )
    return plan, True

def build_gold_snapshot():
    now_dt = now_utc()
    with GOLD_STATE_LOCK:
        plans_out = []
        open_count = 0
        for p in GOLD_STATE["plans"]:
            item = dict(p)
            if item.get("trade_status") == "OPEN":
                open_count += 1
            try:
                exp_dt = datetime.datetime.fromisoformat(item["event_time_utc"])
                item["active"] = (now_dt < exp_dt) and (item.get("trade_status", "OPEN") in ("OPEN", "TEST"))
            except Exception:
                item["active"] = False
            plans_out.append(item)

        snp = dict(GOLD_STATE["strong_news_play"]) if GOLD_STATE["strong_news_play"] else None
        if snp:
            try:
                snp["active"] = now_dt < datetime.datetime.fromisoformat(snp["event_time_utc"])
            except Exception:
                snp["active"] = False

        latest_plan = plans_out[-1] if plans_out else None
        live_stats = _calc_live_win_rate()
        live_stats["open_orders"] = open_count

        return {
            "allowed": True,
            "version": MODEL_VERSION,
            "server_time_utc": now_dt.isoformat(),
            "server_time_th": now_th_str(now_dt),
            "symbol": "XAUUSD",
            "feed_symbol": GOLD_SYMBOL,
            "last_price": GOLD_STATE["last_price"],
            "last_atr": GOLD_STATE["last_atr"],
            "last_buy_pct": GOLD_STATE["last_buy_pct"],
            "last_sell_pct": GOLD_STATE["last_sell_pct"],
            "last_score_str": GOLD_STATE["last_score_str"],
            "last_trend": GOLD_STATE["last_trend"],
            "last_bias_line": GOLD_STATE["last_bias_line"],
            "last_zones_line": GOLD_STATE["last_zones_line"],
            "last_eq_level": GOLD_STATE["last_eq_level"],
            "last_macro": GOLD_STATE["last_macro"],
            "last_scan_th": GOLD_STATE["last_scan_th"],
            "market_status": GOLD_STATE["market_status"],
            "scanning": GOLD_STATE["scanning"],
            "license": {"permanent": True, "name": "Axion Gold Private"},
            "trade_modes": dict(GOLD_MODES),
            "live_stats": live_stats,
            "news_play": latest_plan,
            "news_play_plans": plans_out[-15:],
            "strong_news_play": snp
        }

def analyze_gold_m1_and_update(notify_discord=True):
    if not GOLD_SCAN_LOCK.acquire(blocking=False):
        return None

    df = None
    df_closed = None
    with GOLD_STATE_LOCK:
        GOLD_STATE["scanning"] = True

    try:
        m15_bias, m5_bias, dxy_bias = _refresh_gold_htf_context()

        df = yf.download(GOLD_SYMBOL, period="1d", interval="1m", progress=False, auto_adjust=True)
        if df is None or df.empty or len(df) < 60:
            df = yf.download(GOLD_SYMBOL, period="2d", interval="1m", progress=False, auto_adjust=True)
        if df is None or df.empty or len(df) < 60:
            with GOLD_STATE_LOCK:
                GOLD_STATE["market_status"] = "NO_DATA"
                GOLD_STATE["last_scan_ts"] = time.time()
                GOLD_STATE["last_scan_th"] = now_th_str()
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
        if len(df) < 55:
            return None

        # แท่งล่าสุดที่ยังไม่ปิดใช้ตรวจจับ TP/SL สดทันที
        live_price = float(df['Close'].iloc[-1])
        live_high = float(df['High'].iloc[-1])
        live_low = float(df['Low'].iloc[-1])

        df_closed = df.iloc[:-1].copy()
        last_ts = df_closed.index[-1]
        bar_time_str = str(last_ts)

        ts_utc = None
        market_open = True
        try:
            ts_utc = last_ts.to_pydatetime()
            if ts_utc.tzinfo is None:
                ts_utc = ts_utc.replace(tzinfo=datetime.timezone.utc)
            else:
                ts_utc = ts_utc.astimezone(datetime.timezone.utc)
            if (now_utc() - ts_utc).total_seconds() / 60.0 > 20:
                market_open = False
        except Exception:
            market_open = True

        # 1) ตรวจผลแพ้/ชนะสดของออเดอร์ที่ยังเปิดค้างอยู่ก่อนเสมอ
        if market_open:
            evaluate_open_gold_outcomes(live_price, max(live_high, float(df_closed['High'].iloc[-1])), min(live_low, float(df_closed['Low'].iloc[-1])), ts_utc)

        closes = df_closed['Close'].values
        opens = df_closed['Open'].values
        highs = df_closed['High'].values
        lows = df_closed['Low'].values
        vols = df_closed['Volume'].values

        ema9 = df_closed['Close'].ewm(span=9, adjust=False).mean().values
        ema21 = df_closed['Close'].ewm(span=21, adjust=False).mean().values
        ema50 = df_closed['Close'].ewm(span=50, adjust=False).mean().values
        atr_s = calculate_atr_series(df_closed, 14).values
        rsi_s = calculate_wilder_rsi(df_closed['Close'], 14).values

        c = float(closes[-1])
        o = float(opens[-1])
        h = float(highs[-1])
        l = float(lows[-1])
        cur_atr = max(float(atr_s[-1]), 0.35)
        cur_rsi = float(rsi_s[-1])
        avg_vol = float(np.mean(vols[-21:-1])) if len(vols) >= 21 else float(np.mean(vols))
        cur_vol = float(vols[-1])
        vol_ratio = (cur_vol / avg_vol) if avg_vol > 0 else 1.0
        rng = max(h - l, 0.01)
        body = abs(c - o)
        u_wick = h - max(o, c)
        l_wick = min(o, c) - l

        # 2) หา ICT Zones บน M1: Order Block (OB), Fair Value Gap (FVG), Liquidity Sweep (Sw), กรอบกลาง (Equilibrium)
        look = min(80, len(df_closed) - 3)
        start_k = len(df_closed) - look
        bull_ob = bear_ob = bull_fvg = bear_fvg = None
        for k in range(start_k, len(df_closed) - 1):
            k_atr = max(float(atr_s[k]), 0.30)
            # Bullish / Bearish FVG (3-candle gap)
            if k >= 2:
                if lows[k] > highs[k - 2] and (lows[k] - highs[k - 2]) >= k_atr * 0.15:
                    bull_fvg = (float(highs[k - 2]), float(lows[k]))
                if highs[k] < lows[k - 2] and (lows[k - 2] - highs[k]) >= k_atr * 0.15:
                    bear_fvg = (float(highs[k]), float(lows[k - 2]))
            # Bullish / Bearish OB (last opposite candle before impulse)
            if k >= 1:
                if closes[k - 1] < opens[k - 1] and (closes[k] - opens[k]) >= k_atr * 1.10 and closes[k] > highs[k - 1]:
                    bull_ob = (float(lows[k - 1]), float(highs[k - 1]))
                if closes[k - 1] > opens[k - 1] and (opens[k] - closes[k]) >= k_atr * 1.10 and closes[k] < lows[k - 1]:
                    bear_ob = (float(lows[k - 1]), float(highs[k - 1]))

        eq_high = float(np.max(highs[-60:]))
        eq_low = float(np.min(lows[-60:]))
        eq_mid = round((eq_high + eq_low) / 2.0, 2)

        recent_20_h = float(np.max(highs[-21:-1]))
        recent_20_l = float(np.min(lows[-21:-1]))

        tapped_bull_ob = (bull_ob is not None) and (l <= bull_ob[1] + cur_atr * 0.45) and (c >= bull_ob[0] - cur_atr * 0.25)
        tapped_bear_ob = (bear_ob is not None) and (h >= bear_ob[0] - cur_atr * 0.45) and (c <= bear_ob[1] + cur_atr * 0.25)
        tapped_bull_fvg = (bull_fvg is not None) and (l <= bull_fvg[1] + cur_atr * 0.35) and (c >= bull_fvg[0] - cur_atr * 0.25)
        tapped_bear_fvg = (bear_fvg is not None) and (h >= bear_fvg[0] - cur_atr * 0.35) and (c <= bear_fvg[1] + cur_atr * 0.25)

        bull_sweep = (l < recent_20_l) and (c > recent_20_l) and (c > o)
        bear_sweep = (h > recent_20_h) and (c < recent_20_h) and (c < o)
        bull_candle = (c > o) and ((body / rng >= 0.38) or (l_wick / rng >= 0.45))
        bear_candle = (c < o) and ((body / rng >= 0.38) or (u_wick / rng >= 0.45))

        m1_bias = "BULL" if (ema9[-1] > ema21[-1]) else ("BEAR" if (ema9[-1] < ema21[-1]) else "FLAT")

        # 3) ระบบคะแนน ICT-8 เต็ม 8 ข้อ (ตรงตาม SIG: 5/8=62%, 6/8=75%, 7/8=87%, 8/8=100%)
        b_checks = [
            (not GOLD_MODES.get("use_m15_filter", True)) or (m15_bias == "BULL"),   # 1. M15 Bias
            (not GOLD_MODES.get("use_m5_filter", True)) or (m5_bias == "BULL"),     # 2. M5 Bias/Zone
            (m1_bias == "BULL") and (c >= ema50[-1] - cur_atr * 0.5),               # 3. M1 Structure
            tapped_bull_ob or (l <= ema21[-1] + cur_atr * 0.35 and c > ema21[-1]),  # 4. 1M OB / Dynamic S
            tapped_bull_fvg,                                                         # 5. 1M FVG
            bull_sweep or (l_wick / rng >= 0.40),                                    # 6. Liquidity Sweep / Rejection
            (c <= eq_mid + cur_atr * 1.2) or (cur_rsi <= 58),                        # 7. Equilibrium / Discount
            bull_candle and ((vol_ratio >= 1.10) or (dxy_bias != "BULL"))            # 8. Confirm Candle + Vol/DXY
        ]
        s_checks = [
            (not GOLD_MODES.get("use_m15_filter", True)) or (m15_bias == "BEAR"),   # 1. M15 Bias
            (not GOLD_MODES.get("use_m5_filter", True)) or (m5_bias == "BEAR"),     # 2. M5 Bias/Zone
            (m1_bias == "BEAR") and (c <= ema50[-1] + cur_atr * 0.5),               # 3. M1 Structure
            tapped_bear_ob or (h >= ema21[-1] - cur_atr * 0.35 and c < ema21[-1]),  # 4. 1M OB / Dynamic R
            tapped_bear_fvg,                                                         # 5. 1M FVG
            bear_sweep or (u_wick / rng >= 0.40),                                    # 6. Liquidity Sweep / Rejection
            (c >= eq_mid - cur_atr * 1.2) or (cur_rsi >= 42),                        # 7. Equilibrium / Premium
            bear_candle and ((vol_ratio >= 1.10) or (dxy_bias != "BEAR"))            # 8. Confirm Candle + Vol/DXY
        ]

        b_cnt = sum(1 for x in b_checks if x)
        s_cnt = sum(1 for x in s_checks if x)
        buy_pct = int((b_cnt / 8.0) * 100)
        sell_pct = int((s_cnt / 8.0) * 100)

        ob_txt = f"1M รับOB {bull_ob[1]:.2f}" if bull_ob else (f"1M ต้านOB {bear_ob[0]:.2f}" if bear_ob else "1M OB -")
        fvg_txt = f"1M รับFVG {bull_fvg[1]:.2f}" if bull_fvg else (f"1M ต้านFVG {bear_fvg[0]:.2f}" if bear_fvg else "1M FVG -")
        bias_line = f"1M:{m1_bias} / 5M:{m5_bias} / 15M:{m15_bias}"
        score_str = f"{b_cnt}/8 BULL ({buy_pct}%)" if b_cnt >= s_cnt else f"{s_cnt}/8 BEAR ({sell_pct}%)"
        trend_txt = "BULLISH 🟢" if m1_bias == "BULL" else ("BEARISH 🔴" if m1_bias == "BEAR" else "SIDEWAY ⚪")

        with GOLD_STATE_LOCK:
            already_seen_bar = (GOLD_STATE["last_bar_time"] == bar_time_str)
            open_cnt = sum(1 for p in GOLD_STATE["plans"] if p.get("trade_status") == "OPEN" and not p.get("is_test"))
            GOLD_STATE["last_price"] = round(live_price, 2)
            GOLD_STATE["last_atr"] = round(cur_atr, 2)
            GOLD_STATE["last_buy_pct"] = buy_pct
            GOLD_STATE["last_sell_pct"] = sell_pct
            GOLD_STATE["last_score_str"] = score_str
            GOLD_STATE["last_trend"] = trend_txt
            GOLD_STATE["last_bias_line"] = bias_line
            GOLD_STATE["last_zones_line"] = f"{ob_txt} | {fvg_txt} | กรอบกลาง {eq_mid:.2f}"
            GOLD_STATE["last_eq_level"] = eq_mid
            GOLD_STATE["market_status"] = "OPEN" if market_open else "CLOSED"
            GOLD_STATE["last_scan_ts"] = time.time()
            GOLD_STATE["last_scan_th"] = now_th_str()
            GOLD_STATE["last_bar_time"] = bar_time_str

        min_score_8 = int(GOLD_MODES.get("min_score_8", 5))
        max_open = int(GOLD_MODES.get("max_open_orders", 1))
        trade_on = bool(GOLD_MODES.get("news_trade_enabled", True)) and bool(GOLD_MODES.get("sig_ai_trade_enabled", True))

        if not market_open or already_seen_bar or not trade_on or open_cnt >= max_open:
            return None

        # เก็บรายการ Swing High/Low ย้อนหลัง 45 แท่ง M1 เพื่อคำนวณ Smart Swing-Capped TP (5–10 จุด)
        sw_highs, sw_lows = [], []
        for k in range(max(2, len(df_closed) - 45), len(df_closed) - 2):
            if highs[k] >= highs[k - 1] and highs[k] >= highs[k - 2] and highs[k] >= highs[k + 1] and highs[k] >= highs[k + 2]:
                sw_highs.append(float(highs[k]))
            if lows[k] <= lows[k - 1] and lows[k] <= lows[k - 2] and lows[k] <= lows[k + 1] and lows[k] <= lows[k + 2]:
                sw_lows.append(float(lows[k]))

        is_strong = (rng >= cur_atr * 1.80 and vol_ratio >= 1.5)

        if b_cnt >= min_score_8 and b_cnt > s_cnt and bull_candle:
            sl_p, tp1_p, tp2_p, tp_note = compute_smart_sig_tpsl("BUY", c, sw_highs, sw_lows)
            tag = "[ICT-8 SWEEP]" if bull_sweep else ("[ICT-8 OB+FVG]" if (tapped_bull_ob and tapped_bull_fvg) else "[ICT-8 ZONE]")
            ev_key = f"GOLD_ICT8_{bar_time_str}_BUY"
            plan, _ = add_gold_plan(
                event_key=ev_key, side="BUY", entry=c, tp1=tp1_p, tp2=tp2_p, sl=sl_p,
                buy_pct=buy_pct, sell_pct=max(0, 100 - buy_pct),
                tf="M1", source="AXION GOLD ICT-8", tag=tag, tp_note=tp_note,
                score_ratio=f"{b_cnt}/8", is_strong=is_strong, notify_discord=notify_discord
            )
            return plan

        if s_cnt >= min_score_8 and s_cnt > b_cnt and bear_candle:
            sl_p, tp1_p, tp2_p, tp_note = compute_smart_sig_tpsl("SELL", c, sw_highs, sw_lows)
            tag = "[ICT-8 SWEEP]" if bear_sweep else ("[ICT-8 OB+FVG]" if (tapped_bear_ob and tapped_bear_fvg) else "[ICT-8 ZONE]")
            ev_key = f"GOLD_ICT8_{bar_time_str}_SELL"
            plan, _ = add_gold_plan(
                event_key=ev_key, side="SELL", entry=c, tp1=tp1_p, tp2=tp2_p, sl=sl_p,
                buy_pct=max(0, 100 - sell_pct), sell_pct=sell_pct,
                tf="M1", source="AXION GOLD ICT-8", tag=tag, tp_note=tp_note,
                score_ratio=f"{s_cnt}/8", is_strong=is_strong, notify_discord=notify_discord
            )
            return plan

        return None
    except Exception as e:
        print(f"Gold M1 ICT-8 scan error: {e}")
        return None
    finally:
        with GOLD_STATE_LOCK:
            GOLD_STATE["scanning"] = False
        GOLD_SCAN_LOCK.release()
        del df, df_closed
        gc.collect()

def gold_scanner_loop():
    time.sleep(25)
    while True:
        try:
            if GOLD_MODES.get("news_trade_enabled", True):
                print(f"[{time.strftime('%H:%M:%S')}] Running Axion {MODEL_VERSION} Gold ICT-8 M1 Scan ({GOLD_SYMBOL})...")
                analyze_gold_m1_and_update(notify_discord=True)
        except Exception as e:
            print(f"Gold background loop error: {e}")
        finally:
            gc.collect()
        time.sleep(GOLD_SCAN_INTERVAL_SEC)

# ==========================================
# 5.6 Black-Box Signal Reverse-Engineering Analyzer (แกะเงื่อนไขจากสัญญาณตัวอย่าง)
# ==========================================
def parse_observed_signals_text(raw_text):
    """รองรับทั้งข้อความป๊อปอัปจาก SIG_Chrome (ทีละหลายออเดอร์), JSON list, หรือ CSV"""
    txt = str(raw_text or "").strip()
    if not txt:
        return []

    # Case 1: JSON array or object
    if txt.startswith("[") or txt.startswith("{"):
        try:
            parsed = json.loads(txt)
            items = parsed if isinstance(parsed, list) else (parsed.get("news_play_plans") or [parsed])
            out = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                side = str(it.get("side") or it.get("verdict") or "").upper()
                if side not in ("BUY", "SELL"):
                    continue
                entry = it.get("entry")
                sl = it.get("stop_loss") if it.get("stop_loss") is not None else it.get("sl")
                tp1 = it.get("take_profit_1") if it.get("take_profit_1") is not None else it.get("tp1")
                tp2 = it.get("take_profit_2") if it.get("take_profit_2") is not None else it.get("tp2")
                if entry is None or sl is None or tp1 is None:
                    continue
                out.append({
                    "time_th": str(it.get("created_th") or it.get("created_at") or ""),
                    "side": side,
                    "entry": float(entry),
                    "tp1": float(tp1),
                    "tp2": float(tp2) if tp2 is not None else None,
                    "sl": float(sl),
                    "pct": int(it.get("buy_pct") if side == "BUY" else it.get("sell_pct")) if (it.get("buy_pct") or it.get("sell_pct")) else None
                })
            if out:
                return out
        except Exception:
            pass

    # Case 2: SIG_Chrome copy-pasted alert blocks (split by blank line or "Sig Aurum" / "วันที่เวลาออเดอร์")
    blocks = re.split(r"\n\s*\n+|(?=Sig Aurum)|(?=Axion Gold)", txt, flags=re.IGNORECASE)
    signals = []
    for blk in blocks:
        b = blk.strip()
        if not b:
            continue
        side_m = re.search(r"\b(BUY|SELL)\b", b, flags=re.IGNORECASE)
        entry_m = re.search(r"(?:จุดเข้า|entry)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", b, flags=re.IGNORECASE)
        tp1_m = re.search(r"(?:TP1|TP)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", b, flags=re.IGNORECASE)
        tp2_m = re.search(r"TP2\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", b, flags=re.IGNORECASE)
        sl_m = re.search(r"(?:SL|ตัดขาดทุน)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", b, flags=re.IGNORECASE)
        pct_m = re.search(r"(?:BUY|SELL)\s+([0-9]{1,3})\s*%", b, flags=re.IGNORECASE)
        time_m = re.search(r"(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}(?::\d{2})?|\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)", b)

        if side_m and entry_m and sl_m and tp1_m:
            signals.append({
                "time_th": time_m.group(1) if time_m else "",
                "side": side_m.group(1).upper(),
                "entry": float(entry_m.group(1)),
                "tp1": float(tp1_m.group(1)),
                "tp2": float(tp2_m.group(1)) if tp2_m else None,
                "sl": float(sl_m.group(1)),
                "pct": int(pct_m.group(1)) if pct_m else None
            })

    # Case 3: Simple CSV lines: time,side,entry,tp1,tp2,sl,pct
    if not signals:
        for line in txt.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 5 and parts[1].upper() in ("BUY", "SELL"):
                try:
                    signals.append({
                        "time_th": parts[0],
                        "side": parts[1].upper(),
                        "entry": float(parts[2]),
                        "tp1": float(parts[3]),
                        "tp2": float(parts[4]) if len(parts) >= 6 and parts[4] else None,
                        "sl": float(parts[5] if len(parts) >= 6 else parts[4]),
                        "pct": int(parts[6]) if len(parts) >= 7 and parts[6].isdigit() else None
                    })
                except Exception:
                    continue
    return signals

def _parse_th_timestamp_to_utc(ts_str):
    s = str(ts_str or "").strip()
    if not s:
        return None
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt_local = datetime.datetime.strptime(s, fmt).replace(tzinfo=TH_TZ)
            return dt_local.astimezone(datetime.timezone.utc)
        except Exception:
            continue
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TH_TZ)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        return None

def reverse_engineer_gold_signals(raw_text, fetch_market_context=True):
    signals = parse_observed_signals_text(raw_text)
    if not signals:
        return {"ok": False, "message": "❌ ไม่พบออเดอร์ที่อ่านค่าได้ กรุณาวางข้อความแจ้งเตือนที่มี BUY/SELL, จุดเข้า, TP1, SL"}

    sl_dists, tp1_dists, tp2_dists, rr1_list, rr2_list, pct_list = [], [], [], [], [], []
    minutes_list = []
    sessions_count = {"ASIAN": 0, "LONDON": 0, "NEW YORK": 0, "OFF-PEAK": 0}
    side_counts = {"BUY": 0, "SELL": 0}

    # Optional: fetch recent 7d M1 gold data to inspect exact candle indicators at each signal timestamp
    df_m1 = None
    if fetch_market_context:
        try:
            df_m1 = yf.download(GOLD_SYMBOL, period="7d", interval="1m", progress=False, auto_adjust=True)
            if df_m1 is not None and not df_m1.empty:
                if isinstance(df_m1.columns, pd.MultiIndex):
                    df_m1.columns = df_m1.columns.get_level_values(0)
                df_m1 = df_m1[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
                df_m1['ema9'] = df_m1['Close'].ewm(span=9, adjust=False).mean()
                df_m1['ema21'] = df_m1['Close'].ewm(span=21, adjust=False).mean()
                df_m1['ema50'] = df_m1['Close'].ewm(span=50, adjust=False).mean()
                df_m1['atr14'] = calculate_atr_series(df_m1, 14)
                df_m1['rsi14'] = calculate_wilder_rsi(df_m1['Close'], 14)
                df_m1['vol_avg'] = df_m1['Volume'].rolling(20).mean()
        except Exception:
            df_m1 = None

    market_matches = 0
    ema_aligned = 0
    vol_spikes = 0
    atr_ratios = []
    rsi_buy_vals, rsi_sell_vals = [], []
    detailed_rows = []

    for s in signals:
        side = s["side"]
        side_counts[side] += 1
        entry, tp1, tp2, sl = s["entry"], s["tp1"], s["tp2"], s["sl"]
        sl_d = abs(entry - sl)
        tp1_d = abs(tp1 - entry)
        tp2_d = abs(tp2 - entry) if tp2 is not None else None

        if sl_d > 0:
            sl_dists.append(sl_d)
            tp1_dists.append(tp1_d)
            rr1_list.append(tp1_d / sl_d)
            if tp2_d is not None:
                tp2_dists.append(tp2_d)
                rr2_list.append(tp2_d / sl_d)
        if s["pct"] is not None:
            pct_list.append(s["pct"])

        dt_utc = _parse_th_timestamp_to_utc(s["time_th"])
        sess = "-"
        ctx_note = "ไม่มีข้อมูลแท่ง M1 ย้อนหลังช่วงนี้"
        if dt_utc is not None:
            dt_th = dt_utc.astimezone(TH_TZ)
            minutes_list.append(dt_th.minute)
            hr = dt_th.hour
            if 6 <= hr < 14: sess = "ASIAN"
            elif 14 <= hr < 19: sess = "LONDON"
            elif hr >= 19 or hr < 2: sess = "NEW YORK"
            else: sess = "OFF-PEAK"
            sessions_count[sess] += 1

            if df_m1 is not None and not df_m1.empty:
                try:
                    idx_utc = df_m1.index.tz_convert("UTC") if df_m1.index.tzinfo is not None else df_m1.index.tz_localize("UTC")
                    diffs = np.abs((idx_utc - dt_utc).total_seconds())
                    nearest_pos = int(np.argmin(diffs))
                    if diffs[nearest_pos] <= 180:
                        row = df_m1.iloc[nearest_pos]
                        market_matches += 1
                        is_bull_ema = float(row['ema9']) > float(row['ema21'])
                        if (side == "BUY" and is_bull_ema) or (side == "SELL" and not is_bull_ema):
                            ema_aligned += 1
                        c_atr = max(float(row['atr14']), 0.1)
                        atr_ratios.append(sl_d / c_atr)
                        c_rsi = float(row['rsi14'])
                        if side == "BUY": rsi_buy_vals.append(c_rsi)
                        else: rsi_sell_vals.append(c_rsi)
                        v_avg = float(row['vol_avg']) if np.isfinite(row['vol_avg']) and row['vol_avg'] > 0 else 1.0
                        v_rat = float(row['Volume']) / v_avg
                        if v_rat >= 1.25:
                            vol_spikes += 1
                        ctx_note = f"EMA9{'>' if is_bull_ema else '<'}21 | RSI {c_rsi:.1f} | ATR {c_atr:.2f} | SL={sl_d/c_atr:.2f}xATR | Vol {v_rat:.1f}x"
                except Exception:
                    pass

        detailed_rows.append({
            "time_th": s["time_th"] or "-",
            "side": side,
            "entry": round(entry, 2),
            "sl_dist": round(sl_d, 2),
            "tp1_dist": round(tp1_d, 2),
            "rr1": round(tp1_d / sl_d, 2) if sl_d > 0 else None,
            "rr2": round(tp2_d / sl_d, 2) if (sl_d > 0 and tp2_d is not None) else None,
            "session": sess,
            "pct": s["pct"],
            "market_ctx": ctx_note
        })

    if df_m1 is not None:
        del df_m1
        gc.collect()

    med_sl = float(np.median(sl_dists)) if sl_dists else 2.5
    std_sl = float(np.std(sl_dists)) if len(sl_dists) > 1 else 0.0
    med_rr1 = float(np.median(rr1_list)) if rr1_list else 1.2
    med_rr2 = float(np.median(rr2_list)) if rr2_list else round(med_rr1 * 1.8, 2)
    med_atr_mult = float(np.median(atr_ratios)) if atr_ratios else 1.5
    min_obs_pct = int(min(pct_list)) if pct_list else 75

    # Classify SL model (Fixed USD vs Dynamic ATR)
    if len(sl_dists) >= 3 and std_sl <= 0.35:
        sl_model_guess = f"SL คงที่ประมาณ ${med_sl:.2f} (ส่วนเบี่ยงเบนต่ำมาก ±${std_sl:.2f})"
    elif atr_ratios:
        sl_model_guess = f"SL ปรับตามความผันผวน ATR เฉลี่ย {med_atr_mult:.2f}×ATR (ค่ากลาง ${med_sl:.2f})"
    else:
        sl_model_guess = f"ระยะ SL ค่ากลาง ${med_sl:.2f} (เพิ่มตัวอย่างอย่างน้อย 10 ออเดอร์เพื่อแยก Fixed vs ATR)"

    # News-minute clustering check (e.g., :27-:31 or :57-:01)
    news_min_hits = sum(1 for m in minutes_list if m in (27, 28, 29, 30, 31, 57, 58, 59, 0, 1))
    timing_insight = (
        f"พบ {news_min_hits}/{len(minutes_list)} ออเดอร์เกิดใกล้นาทีข่าว (:28–:30 / :58–:00) — มีแนวโน้มอิงตารางข่าวเศรษฐกิจ"
        if minutes_list and (news_min_hits / len(minutes_list) >= 0.5)
        else (f"กระจายเวลาไม่กระจุกเฉพาะนาทีข่าว ({news_min_hits}/{len(minutes_list)} รอบนาทีข่าว) — มีแนวโน้มใช้กราฟ/โมเมนตัมร่วม" if minutes_list else "ไม่มีเวลาในข้อมูลตัวอย่าง")
    )

    ema_pct = int(round((ema_aligned / market_matches) * 100)) if market_matches > 0 else None
    vol_pct = int(round((vol_spikes / market_matches) * 100)) if market_matches > 0 else None

    insights = [
        f"โครงสร้าง SL: {sl_model_guess}",
        f"โครงสร้าง R:R: ค่ากลาง TP1 = {med_rr1:.2f}R, TP2 = {med_rr2:.2f}R",
        f"จังหวะเวลา: {timing_insight}"
    ]
    if ema_pct is not None:
        trend_word = "เข้าตามเทรนด์ EMA9/21" if ema_pct >= 65 else ("มักสวนเทรนด์ (Fade/Reversal)" if ema_pct <= 35 else "ผสมทั้งตามเทรนด์และกลับตัว")
        insights.append(f"พฤติกรรมเทียบกราฟจริง ({market_matches} ออเดอร์ที่จับคู่แท่ง M1 ได้): {trend_word} ({ema_pct}% ตรงทิศ EMA9/21) | Volume หนา {vol_pct}%")
    if rsi_buy_vals or rsi_sell_vals:
        b_rsi_s = f"{np.mean(rsi_buy_vals):.1f}" if rsi_buy_vals else "-"
        s_rsi_s = f"{np.mean(rsi_sell_vals):.1f}" if rsi_sell_vals else "-"
        insights.append(f"ค่า RSI เฉลี่ยตอนเข้า: BUY = {b_rsi_s} | SELL = {s_rsi_s}")

    recommended_settings = {
        "min_pct": max(55, min(90, min_obs_pct)),
        "sl_atr_mult": round(max(0.5, min(4.0, med_atr_mult)), 2),
        "min_sl_usd": round(max(0.5, min(15.0, med_sl * 0.7)), 2),
        "rr1": round(max(0.5, min(5.0, med_rr1)), 2),
        "rr2": round(max(1.0, min(8.0, med_rr2)), 2)
    }

    return {
        "ok": True,
        "count": len(signals),
        "side_counts": side_counts,
        "sessions": sessions_count,
        "market_matches": market_matches,
        "metrics": {
            "median_sl_usd": round(med_sl, 2),
            "std_sl_usd": round(std_sl, 2),
            "median_tp1_usd": round(float(np.median(tp1_dists)), 2) if tp1_dists else None,
            "median_rr1": round(med_rr1, 2),
            "median_rr2": round(med_rr2, 2),
            "median_atr_mult": round(med_atr_mult, 2) if atr_ratios else None,
            "ema_aligned_pct": ema_pct,
            "vol_spike_pct": vol_pct
        },
        "insights": insights,
        "recommended_settings": recommended_settings,
        "rows": detailed_rows
    }

# ==========================================
# 6. Flask Routes, CORS, Security & Snapshot API
# ==========================================
@app.after_request
def add_cors_headers(response):
    if request.path.startswith("/api/"):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Passcode, X-Axion-Key, X-Axion-Device"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    return response

def check_passcode():
    provided = request.headers.get("X-Passcode", "") or request.headers.get("X-Axion-Key", "") or request.args.get("key", "")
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
    r = requests.post(f"https://api.github.com/repos/{GITHUB_REPO}/issues", json=payload, headers=headers, timeout=15)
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
    r = requests.put(f"https://api.github.com/repos/{GITHUB_REPO}/pulls/{pr_num}/merge", json={"merge_method": "merge"}, headers=headers, timeout=15)
    if r.status_code == 200:
        return jsonify({"message": f"🚀 Merge PR #{pr_num} สำเร็จแล้ว Render กำลังอัปเดตใน 1-2 นาที"}), 200
    return jsonify({"message": f"❌ Merge Error (Status {r.status_code})"}), 500



# ==========================================
# 6.2 Gold Trading API (ICT-8 + Smart TP/SL + Live Win-Rate Tracker +
