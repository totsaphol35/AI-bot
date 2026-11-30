import os
import json
import datetime
import numpy as np
import pandas as pd
import yfinance as yf

LOG_FILE = "sr_touch_logs.json"

def load_touch_logs():
    if not os.path.exists(LOG_FILE):
        return []
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_touch_log(entry):
    logs = load_touch_logs()
    for item in logs[:20]:
        if (item.get("symbol") == entry["symbol"] and
            item.get("bar_time") == entry["bar_time"] and
            item.get("zone_type") == entry["zone_type"]):
            return False
    logs.insert(0, entry)
    logs = logs[:200]
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)
    return True

def scan_support_resistance(symbol, name, interval="15m", period="1mo"):
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=True)
        if df is None or df.empty or len(df) < 60:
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
        recent_h = highs[-100:]
        recent_l = lows[-100:]
        resistances, supports = [], []

        for i in range(window, len(recent_h) - window):
            if recent_h[i] == np.max(recent_h[i - window:i + window + 1]):
                resistances.append(float(recent_h[i]))
            if recent_l[i] == np.min(recent_l[i - window:i + window + 1]):
                supports.append(float(recent_l[i]))

        current_price = float(closes[-1])
        bar_time = str(times[-1])

        valid_sup = [s for s in supports if s <= current_price + (atr * 0.2)]
        valid_res = [r for r in resistances if r >= current_price - (atr * 0.2)]

        nearest_sup = max(valid_sup) if valid_sup else float(np.min(recent_l))
        nearest_res = min(valid_res) if valid_res else float(np.max(recent_h))

        tol = atr * 0.35
        sup_touches = int(np.sum(np.abs(recent_l - nearest_sup) <= tol))
        res_touches = int(np.sum(np.abs(recent_h - nearest_res) <= tol))

        dist_sup_pct = ((current_price - nearest_sup) / current_price) * 100
        dist_res_pct = ((nearest_res - current_price) / current_price) * 100

        status = "ปกติ (กลางกรอบ)"
        alert_triggered = False
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

        if abs(current_price - nearest_sup) <= (atr * 0.5):
            status = f"🟢 ใกล้แนวรับ (ชนครั้งที่ {sup_touches})"
            alert_triggered = True
            save_touch_log({
                "timestamp": now_str,
                "bar_time": bar_time,
                "symbol": symbol,
                "name": name,
                "zone_type": "SUPPORT (แนวรับ)",
                "level": round(nearest_sup, 4),
                "price": round(current_price, 4),
                "touches": sup_touches
            })
        elif abs(nearest_res - current_price) <= (atr * 0.5):
            status = f"🔴 ใกล้แนวต้าน (ชนครั้งที่ {res_touches})"
            alert_triggered = True
            save_touch_log({
                "timestamp": now_str,
                "bar_time": bar_time,
                "symbol": symbol,
                "name": name,
                "zone_type": "RESISTANCE (แนวต้าน)",
                "level": round(nearest_res, 4),
                "price": round(current_price, 4),
                "touches": res_touches
            })

        return {
            "symbol": symbol,
            "name": name,
            "price": round(current_price, 4),
            "support": round(nearest_sup, 4),
            "resistance": round(nearest_res, 4),
            "sup_touches": sup_touches,
            "res_touches": res_touches,
            "dist_sup_pct": round(dist_sup_pct, 2),
            "dist_res_pct": round(dist_res_pct, 2),
            "status": status,
            "alert": alert_triggered,
            "bar_time": bar_time
        }
    except Exception as e:
        print(f"SR Scan error ({symbol}): {e}")
        return None
