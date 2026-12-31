import datetime
import html
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import webbrowser
from zoneinfo import ZoneInfo

import requests

# ==========================================
# 🔑 FINNHUB API KEY & UNIFIED WATCHLIST
# ==========================================
API_KEY = os.getenv("FINNHUB_API_KEY", "d9rihopr01qoo7o4k3igd9rihopr01qoo7o4k3j0")

# Single source of truth: Ticker -> Custom Industry (40 tickers total)
WATCHLIST = {
    "AAPL": "Big Guys",
    "AMZN": "Big Guys",
    "ANET": "Engineering And Chips",
    "AVGO": "Semiconductors",
    "AXON": "Aerospace & Defense",
    "BA": "Aerospace & Defense",
    "BE": "Engineering And Chips",
    "BLK": "Financial Services",
    "CAT": "Engineering And Chips",
    "COIN": "Financial Services",
    "COST": "Consumer",
    "CRWD": "Software & Cyber",
    "DDOG": "Software & Cyber",
    "ETN": "Engineering And Chips",
    "GEV": "Engineering And Chips",
    "GLW": "Engineering And Chips",
    "GOOGL": "Big Guys",
    "GS": "Financial Services",
    "ISRG": "Biotech And Healthcare",
    "JPM": "Financial Services",
    "LLY": "Biotech And Healthcare",
    "META": "Big Guys",
    "MRVL": "Engineering And Chips",
    "MSFT": "Big Guys",
    "MU": "Semiconductors",
    "NFLX": "Consumer",
    "NOC": "Aerospace & Defense",
    "NVDA": "Semiconductors",
    "PLTR": "Software & Cyber",
    "QQQ": "Market ETFs",
    "REGN": "Biotech And Healthcare",
    "RMD": "Biotech And Healthcare",
    "RTX": "Aerospace & Defense",
    "SNOW": "Software & Cyber",
    "SPOT": "Consumer",
    "SPY": "Market ETFs",
    "TSM": "Semiconductors",
    "V": "Financial Services",
    "VRT": "Engineering And Chips",
    "VRTX": "Biotech And Healthcare",
}

tickers = list(WATCHLIST.keys())

# Explicit UTC -> America/New_York conversion (EST/EDT DST-safe)
NY_TZ = ZoneInfo("America/New_York")
utc_now = datetime.datetime.now(datetime.timezone.utc)
now = utc_now.astimezone(NY_TZ)
generation_timestamp_str = now.strftime("%b %d, %Y at %H:%M:%S %Z")
today = now.date()

print(f"DEBUG UTC: {utc_now.isoformat()}")
print(f"DEBUG NY : {now.isoformat()} -> {generation_timestamp_str}")
print("🚀 Starting Data Fetch (Jacob's Stock Dashboard)...")

session = requests.Session()
headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def safe_api_get(url, retries=4, delay=5, timeout=60, extra_headers=None):
    for attempt in range(retries):
        try:
            res = session.get(url, headers=extra_headers or {}, timeout=timeout)
            if res.status_code == 200:
                data = res.json()
                if isinstance(data, dict) and data.get("error"):
                    time.sleep(delay * (attempt + 1))
                    continue
                return data
            elif res.status_code in (429, 403):
                wait_time = delay * (attempt + 1)
                print(f"   ⏳ Rate limited ({res.status_code}). Waiting {wait_time}s before retry {attempt + 1}/{retries}...")
                time.sleep(wait_time)
            else:
                time.sleep(2)
        except Exception as e:
            if attempt == retries - 1:
                print(f"   ⚠️ Request failed after {retries} attempts: {e}")
            time.sleep(2)
    return {}


def calc_pct_change(latest, past):
    if past and past > 0:
        return ((latest - past) / past) * 100.0
    return 0.0


def get_historical_data_yahoo(symbol, current_price):
    ret_10d, p_10d = 0.0, current_price
    ret_1m = 0.0
    ret_30d, p_30d = 0.0, current_price
    ret_3m = 0.0
    ret_6mo = 0.0
    ret_peak_curr = 0.0
    vol_ratio = 1.0
    closes = []
    timestamps = []
    formatted_dates = []
    ny_dates = []

    try:
        yf_url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=6mo&interval=1d"
        res = safe_api_get(yf_url, retries=3, delay=2, timeout=60, extra_headers=headers)
        result = res.get("chart", {}).get("result", [])
        if result:
            raw_ts = result[0].get("timestamp", []) or []
            quote = result[0].get("indicators", {}).get("quote", [{}])[0]
            raw_closes = quote.get("close", []) or []
            raw_volumes = quote.get("volume", []) or []

            valid_volumes = []
            for i in range(min(len(raw_ts), len(raw_closes))):
                c = raw_closes[i]
                if c is None:
                    continue
                ts = raw_ts[i]
                v = raw_volumes[i] if i < len(raw_volumes) else None
                closes.append(round(float(c), 4))
                timestamps.append(ts)
                ny_dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).astimezone(NY_TZ)
                ny_dates.append(ny_dt.date())
                formatted_dates.append(ny_dt.strftime("%b %d"))
                if v is not None and v > 0:
                    valid_volumes.append(v)

            if closes:
                latest_c = current_price if current_price > 0 else closes[-1]

                # 10 trading sessions ago
                idx_10d = max(0, len(closes) - 11)
                p_10d = closes[idx_10d]
                ret_10d = calc_pct_change(latest_c, p_10d)

                # ~1 calendar month (~21 trading sessions)
                idx_1m = max(0, len(closes) - 22)
                ret_1m = calc_pct_change(latest_c, closes[idx_1m])

                # 30 trading sessions ago
                idx_30d = max(0, len(closes) - 31)
                p_30d = closes[idx_30d]
                ret_30d = calc_pct_change(latest_c, p_30d)

                # ~3 months (~63 trading sessions)
                idx_3m = max(0, len(closes) - 64)
                ret_3m = calc_pct_change(latest_c, closes[idx_3m])

                # 6 months (start of series)
                ret_6mo = calc_pct_change(latest_c, closes[0])

                # 6-month peak-to-current return
                peak_6mo = max(max(closes), latest_c)
                ret_peak_curr = calc_pct_change(latest_c, peak_6mo)

                # Volume spike vs prior 30 sessions average
                if len(valid_volumes) >= 2:
                    hist_vols = valid_volumes[-31:-1] if len(valid_volumes) > 31 else valid_volumes[:-1]
                    avg_vol = sum(hist_vols) / len(hist_vols) if hist_vols else 0
                    if avg_vol > 0:
                        vol_ratio = round(valid_volumes[-1] / avg_vol, 2)
    except Exception:
        pass

    return (
        ret_10d, p_10d, ret_1m, ret_30d, p_30d,
        ret_3m, ret_6mo, ret_peak_curr, vol_ratio,
        closes, timestamps, formatted_dates, ny_dates,
    )


def get_earnings_move_yahoo(symbol, earn_date_str, hour_timing, ny_today):
    if not earn_date_str or earn_date_str == "N/A":
        return 0.0, False
    try:
        earn_date = datetime.datetime.strptime(earn_date_str, "%Y-%m-%d").date()
        if earn_date > ny_today:
            return 0.0, False

        yf_url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=3mo&interval=1d"
        res = safe_api_get(yf_url, retries=2, delay=2, timeout=60, extra_headers=headers)
        result = res.get("chart", {}).get("result", [])
        if result:
            raw_ts = result[0].get("timestamp", []) or []
            quote = result[0].get("indicators", {}).get("quote", [{}])[0]
            raw_closes = quote.get("close", []) or []

            pairs = []
            for i in range(min(len(raw_ts), len(raw_closes))):
                c = raw_closes[i]
                if c is None:
                    continue
                d = datetime.datetime.fromtimestamp(raw_ts[i], tz=datetime.timezone.utc).astimezone(NY_TZ).date()
                pairs.append((d, float(c)))

            if len(pairs) >= 3:
                closest_idx = min(
                    range(len(pairs)),
                    key=lambda i: abs((pairs[i][0] - earn_date).days),
                )
                if 0 < closest_idx < len(pairs) - 1:
                    if hour_timing == "AMC":
                        p_before = pairs[closest_idx][1]
                        p_after = pairs[closest_idx + 1][1]
                    else:
                        p_before = pairs[closest_idx - 1][1]
                        p_after = pairs[closest_idx][1]
                    if p_before > 0:
                        return round(((p_after - p_before) / p_before) * 100.0, 2), True
    except Exception:
        pass
    return 0.0, False


def get_month_info(date_str):
    try:
        dt = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
        m_shade = f"m-shade-{((dt.month - 1) % 4) + 1}"
        return m_shade, dt.strftime("%b").upper()
    except Exception:
        return "m-shade-4", "TBD"


def get_gauge_bg_color(pct):
    p = max(0.0, min(100.0, float(pct)))
    if p <= 40.0:
        t = p / 40.0
        r = int(34 + (250 - 34) * t)
        g = int(197 + (204 - 197) * t)
        b = int(94 + (21 - 94) * t)
        text_color = "#0f172a"
    elif p <= 60.0:
        r, g, b = 250, 204, 21
        text_color = "#0f172a"
    else:
        t = (p - 60.0) / 40.0
        r = int(250 + (239 - 250) * t)
        g = int(204 + (68 - 204) * t)
        b = int(21 + (68 - 21) * t)
        text_color = "#ffffff" if p >= 80.0 else "#0f172a"
    return f"background-color: rgb({r}, {g}, {b}); color: {text_color};"


def get_return_badge_html(val, min_threshold=0.0):
    val_str = f"+{val:.2f}%" if val > 0 else f"{val:.2f}%"
    if abs(val) <= min_threshold:
        return f'<span class="return-badge badge-neutral">{val_str}</span>'
    if val >= 10.0:
        cls = "badge-strong-pos"
    elif val > 0:
        cls = "badge-pos"
    elif val <= -10.0:
        cls = "badge-strong-neg"
    else:
        cls = "badge-neg"
    return f'<span class="return-badge {cls}">{val_str}</span>'


def get_header_bg_color(val, min_val, max_val):
    if val >= -5.0:
        return "background: rgba(22, 163, 74, 0.9); border: 1px solid rgba(34, 197, 94, 1.0);"

    if max_val == min_val:
        return "background: rgba(56, 189, 248, 0.25); border: 1px solid rgba(56, 189, 248, 0.45);"

    factor = max(0.0, min(1.0, (val - min_val) / (max_val - min_val)))
    r = int(153 + (22 - 153) * factor)
    g = int(27 + (163 - 27) * factor)
    b = int(27 + (74 - 27) * factor)
    return f"background: rgba({r}, {g}, {b}, 0.85); border: 1px solid rgba({r}, {g}, {b}, 1.0);"


def _ret_class(val):
    if val > 0:
        return "stats-val-pos"
    if val < 0:
        return "stats-val-neg"
    return "stats-val-flat"


# ==========================================
# 📡 FETCH & PROCESS DATA
# ==========================================
data_list, earnings_list, movers_list, master_list, news_list = [], [], [], [], []
popup_data_map = {}

past_earnings_str = (today - datetime.timedelta(days=30)).strftime("%Y-%m-%d")
past_week_str = (today - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
six_mo_cutoff = (today - datetime.timedelta(days=183)).strftime("%Y-%m-%d")
today_str = today.strftime("%Y-%m-%d")
future_str = (today + datetime.timedelta(days=180)).strftime("%Y-%m-%d")

SVG_WIDTH, SVG_HEIGHT = 200, 200
FINNHUB_PACE = 1.5

for idx, symbol in enumerate(tickers, 1):
    try:
        quote_url = f"https://finnhub.io/api/v1/quote?symbol={symbol}&token={API_KEY}"
        quote_res = safe_api_get(quote_url, retries=4, delay=5, timeout=60)
        last_price = float(quote_res.get("c", 0) or 0) if isinstance(quote_res, dict) else 0.0
        daily_return_pct = float(quote_res.get("dp", 0) or 0) if isinstance(quote_res, dict) else 0.0
        time.sleep(FINNHUB_PACE)

        if not last_price:
            print(f"[{idx}/{len(tickers)}] ⚠️ Skipping {symbol}: no quote data returned from Finnhub")
            continue

        profile_url = f"https://finnhub.io/api/v1/stock/profile2?symbol={symbol}&token={API_KEY}"
        profile_res = safe_api_get(profile_url, retries=4, delay=5, timeout=60)
        comp_name = (profile_res.get("name") or symbol) if isinstance(profile_res, dict) else symbol
        default_ind = (profile_res.get("finnhubIndustry") or "General Financial") if isinstance(profile_res, dict) else "General Financial"
        comp_industry = WATCHLIST.get(symbol, default_ind).title()
        mkt_cap = float(profile_res.get("marketCapitalization", 0) or 0) if isinstance(profile_res, dict) else 0.0
        mkt_cap_str = f"${mkt_cap:,.0f}M" if mkt_cap else "N/A"
        time.sleep(FINNHUB_PACE)

        metric_url = f"https://finnhub.io/api/v1/stock/metric?symbol={symbol}&metric=all&token={API_KEY}"
        metric_res = safe_api_get(metric_url, retries=4, delay=5, timeout=60)
        metrics = metric_res.get("metric", {}) if isinstance(metric_res, dict) else {}
        time.sleep(FINNHUB_PACE)

        # Historical P/E series from Finnhub — filtered to the last 6 months (~183 days)
        series_q = metric_res.get("series", {}).get("quarterly", {}) if isinstance(metric_res, dict) else {}
        series_a = metric_res.get("series", {}).get("annual", {}) if isinstance(metric_res, dict) else {}
        pe_ttm = metrics.get("peTTM") or metrics.get("peBasicExclExtraTTM")

        pe_raw = series_q.get("pe") or series_a.get("pe") or []
        pe_raw = sorted(
            [
                pt for pt in pe_raw
                if pt.get("v") is not None
                and float(pt["v"]) > 0
                and pt.get("period", "") >= six_mo_cutoff
            ],
            key=lambda x: x.get("period", ""),
        )
        pe_values = [round(float(pt["v"]), 2) for pt in pe_raw]
        pe_dates = [pt["period"][:7] for pt in pe_raw]  # YYYY-MM

        # Build 200x200 SVG polyline for 6M P/E chart
        pe_svg_points = ""
        pe_min_raw, pe_max_raw = 0.0, 0.0
        pe_d_start, pe_d_mid, pe_d_end = "N/A", "", "N/A"
        if len(pe_values) > 1:
            pe_min_raw = min(pe_values)
            pe_max_raw = max(pe_values)
            pe_range = (pe_max_raw - pe_min_raw) if pe_max_raw != pe_min_raw else 1.0
            pe_pts = []
            for i, pv in enumerate(pe_values):
                px = (i / (len(pe_values) - 1)) * SVG_WIDTH
                py = SVG_HEIGHT - ((pv - pe_min_raw) / pe_range) * (SVG_HEIGHT - 30) - 15
                pe_pts.append(f"{px:.1f},{py:.1f}")
            pe_svg_points = " ".join(pe_pts)
            pe_d_start = pe_dates[0]
            pe_d_mid = pe_dates[len(pe_dates) // 2]
            pe_d_end = pe_dates[-1]

        raw_low52 = metrics.get("52WeekLow")
        raw_high52 = metrics.get("52WeekHigh")
        raw_ma50 = metrics.get("50DayMovingAverage")
        raw_ma200 = metrics.get("200DayMovingAverage")

        # Currency/ADR scaling protection
        scale_factor = 1.0
        if raw_high52 and raw_high52 > 0:
            ratio = raw_high52 / last_price
            if ratio > 3.0 or ratio < 0.33:
                denom = (raw_high52 + (raw_low52 or raw_high52)) / 2.0
                if denom > 0:
                    scale_factor = last_price / denom

        low52 = (raw_low52 * scale_factor) if raw_low52 else (last_price * 0.70)
        high52 = (raw_high52 * scale_factor) if raw_high52 else (last_price * 1.25)
        ma50 = (raw_ma50 * scale_factor) if raw_ma50 else (last_price * 0.95)
        ma200 = (raw_ma200 * scale_factor) if raw_ma200 else (last_price * 0.88)
        supp = ma50 * 0.98
        pct_range = max(0.0, min(100.0, ((last_price - low52) / (high52 - low52)) * 100.0)) if high52 > low52 else 50.0

        (
            return_10d_pct, price_10d, return_1m_pct, return_30d_pct, price_30d,
            return_3m_pct, return_6mo_pct, ret_peak_curr, vol_ratio,
            closes, timestamps, formatted_dates, ny_dates,
        ) = get_historical_data_yahoo(symbol, last_price)

        # Build 200x200 square SVG polylines, 30D MA overlay, and vertical month boundary lines
        svg_points = ""
        ma30_svg_points = ""
        month_ends_x = []
        p_max, p_mid, p_min = round(last_price, 2), round(last_price, 2), round(last_price, 2)
        p_min_raw, p_max_raw = float(last_price), float(last_price)
        d_start, d_mid, d_end = "Start", "Mid", "End"
        is_pos = False
        start_y = SVG_HEIGHT / 2.0

        if len(closes) > 1:
            if formatted_dates:
                d_start = formatted_dates[0]
                d_mid = formatted_dates[len(formatted_dates) // 2]
                d_end = formatted_dates[-1]

            is_pos = closes[-1] >= closes[0]
            min_c = min(closes)
            max_c = max(closes)
            p_min_raw = float(min_c)
            p_max_raw = float(max_c)
            c_range = (max_c - min_c) if max_c != min_c else 1.0

            def to_y(val):
                return SVG_HEIGHT - ((val - min_c) / c_range) * (SVG_HEIGHT - 20) - 10

            start_y = round(to_y(closes[0]), 1)
            pts = []
            ma_pts = []
            n = len(closes)
            for i, val in enumerate(closes):
                x = (i / (n - 1)) * SVG_WIDTH
                pts.append(f"{x:.1f},{to_y(val):.1f}")

                window = closes[max(0, i - 29): i + 1]
                ma_val = sum(window) / len(window)
                ma_pts.append(f"{x:.1f},{to_y(ma_val):.1f}")

                if i > 0 and i < len(ny_dates) and ny_dates[i].month != ny_dates[i - 1].month:
                    month_ends_x.append(round(x, 1))

            svg_points = " ".join(pts)
            ma30_svg_points = " ".join(ma_pts)
            p_max = round(max_c, 2)
            p_mid = round((max_c + min_c) / 2.0, 2)
            p_min = round(min_c, 2)

        # Generate concise technical summary notes
        ma50_diff = calc_pct_change(last_price, ma50)
        ma200_diff = calc_pct_change(last_price, ma200)
        supp_diff = calc_pct_change(last_price, supp)
        vol_note = f" | Vol Spike: {vol_ratio}x" if vol_ratio >= 1.5 else f" | Vol: {vol_ratio}x"
        peak_note = " (Near 6M Peak)" if ret_peak_curr >= -5.0 else ""
        importance_notes = (
            f"6M Peak: {ret_peak_curr:+.1f}%{peak_note} | "
            f"vs 50D MA: {ma50_diff:+.1f}% | vs 200D MA: {ma200_diff:+.1f}% | "
            f"vs Supp: {supp_diff:+.1f}%{vol_note}"
        )

        stock_item = {
            "ticker": symbol,
            "name": comp_name,
            "industry": comp_industry,
            "price": round(last_price, 2),
            "supp": round(supp, 2),
            "ma50": round(ma50, 2),
            "ma200": round(ma200, 2),
            "low52": round(low52, 2),
            "high52": round(high52, 2),
            "pct": round(pct_range, 1),
            "mkt_cap": mkt_cap_str,
            "vol_ratio": vol_ratio,
            "svg_points": svg_points,
            "ma30_svg_points": ma30_svg_points,
            "p_max": p_max,
            "p_mid": p_mid,
            "p_min": p_min,
            "p_min_raw": p_min_raw,
            "p_max_raw": p_max_raw,
            "d_start": d_start,
            "d_mid": d_mid,
            "d_end": d_end,
            "is_pos": is_pos,
            "start_y": start_y,
            "ret_1m": round(return_1m_pct, 2),
            "ret_3m": round(return_3m_pct, 2),
            "ret_6mo": round(return_6mo_pct, 2),
            "ret_peak_curr": round(ret_peak_curr, 2),
            "month_ends": month_ends_x,
            "chart_closes": closes,
            "chart_dates": formatted_dates,
            "importance_notes": importance_notes,
            "pe_ttm": round(float(pe_ttm), 2) if pe_ttm else None,
            "pe_svg_points": pe_svg_points,
            "pe_values": pe_values,
            "pe_dates": pe_dates,
            "pe_min_raw": pe_min_raw,
            "pe_max_raw": pe_max_raw,
            "pe_d_start": pe_d_start,
            "pe_d_mid": pe_d_mid,
            "pe_d_end": pe_d_end,
        }

        popup_data_map[symbol] = {
            "ticker": symbol,
            "name": comp_name,
            "industry": comp_industry,
            "price": f"{round(last_price, 2):,.2f}",
            "pct": round(pct_range, 1),
            "vol": vol_ratio,
            "svgPoints": svg_points,
            "ma30SvgPoints": ma30_svg_points,
            "pMax": f"{p_max:,.2f}",
            "pMid": f"{p_mid:,.2f}",
            "pMin": f"{p_min:,.2f}",
            "pMinRaw": p_min_raw,
            "pMaxRaw": p_max_raw,
            "dStart": d_start,
            "dMid": d_mid,
            "dEnd": d_end,
            "isPos": is_pos,
            "startY": start_y,
            "ret1m": round(return_1m_pct, 2),
            "ret3m": round(return_3m_pct, 2),
            "ret6mo": round(return_6mo_pct, 2),
            "retPeakCurr": round(ret_peak_curr, 2),
            "closes": closes,
            "dates": formatted_dates,
            "monthEnds": month_ends_x,
            "importanceNotes": importance_notes,
        }

        data_list.append(stock_item)
        master_list.append(stock_item)

        # Quarterly Earnings Schedule (-30 days to +180 days)
        earn_url = f"https://finnhub.io/api/v1/calendar/earnings?from={past_earnings_str}&to={future_str}&symbol={symbol}&token={API_KEY}"
        earn_res = safe_api_get(earn_url, retries=4, delay=5, timeout=60)
        earn_cal = earn_res.get("earningsCalendar", []) if isinstance(earn_res, dict) else []
        time.sleep(FINNHUB_PACE)

        if earn_cal:
            earn_cal.sort(key=lambda x: x.get("date", "9999-99-99"))
            upcoming = [e for e in earn_cal if e.get("date", "") >= today_str]
            next_earn = upcoming[0] if upcoming else earn_cal[-1]
            earn_date_str = next_earn.get("date", "N/A")
            eps_est = next_earn.get("epsEstimate")
            eps_act = next_earn.get("epsActual")
            hour_raw = (next_earn.get("hour") or "").upper()
            timing = "Before Open" if hour_raw == "BMO" else ("After Close" if hour_raw == "AMC" else "TBD")

            earn_move, has_moved = get_earnings_move_yahoo(symbol, earn_date_str, hour_raw, today)
            if has_moved:
                em_cls = "badge-pos" if earn_move > 0 else ("badge-neg" if earn_move < 0 else "badge-neutral")
                em_str = f"+{earn_move:.2f}%" if earn_move > 0 else f"{earn_move:.2f}%"
                earn_move_badge = f'<span class="return-badge {em_cls}">{em_str}</span>'
            else:
                earn_move_badge = '<span style="color:var(--text-muted);">-</span>'

            earn_date_obj = None
            if earn_date_str != "N/A":
                try:
                    earn_date_obj = datetime.datetime.strptime(earn_date_str, "%Y-%m-%d").date()
                except Exception:
                    earn_date_obj = None

            if eps_act is not None or (earn_date_obj is not None and earn_date_obj < today):
                status_class, status_text = "badge-reported", "Reported"
                eps_str = f"${eps_act:.2f}" if eps_act is not None else (f"${eps_est:.2f}" if eps_est is not None else "N/A")
            elif earn_date_obj is not None:
                cur_year, cur_month = today.year, today.month
                next_month = cur_month + 1 if cur_month < 12 else 1
                next_year = cur_year if cur_month < 12 else cur_year + 1
                after_month = next_month + 1 if next_month < 12 else 1
                after_year = next_year if next_month < 12 else next_year + 1
                days_away = (earn_date_obj - today).days

                if days_away < 0:
                    status_class, status_text = "badge-reported", "Reported"
                elif 0 <= days_away <= 30:
                    if days_away == 0:
                        status_class, status_text = "badge-upcoming", "Upcoming (Today)"
                    elif days_away == 1:
                        status_class, status_text = "badge-upcoming", "Upcoming (1 day left)"
                    else:
                        status_class, status_text = "badge-upcoming", f"Upcoming ({days_away} days left)"
                elif earn_date_obj.year == next_year and earn_date_obj.month == next_month:
                    status_class, status_text = "badge-next-month", "Next Month"
                elif earn_date_obj.year == after_year and earn_date_obj.month == after_month:
                    status_class, status_text = "badge-month-after", "Month After"
                else:
                    status_class, status_text = "badge-unconfirmed", "Unconfirmed Est."
                eps_str = f"${eps_est:.2f}" if eps_est is not None else "N/A"
            else:
                status_class, status_text, eps_str = "badge-unconfirmed", "Unconfirmed Est.", "N/A"

            earnings_list.append({
                "ticker": symbol,
                "date": earn_date_str,
                "eps_est": eps_str,
                "timing": timing,
                "status_class": status_class,
                "status_text": status_text,
                "price": round(last_price, 2),
                "earn_move": earn_move_badge,
            })
        else:
            earnings_list.append({
                "ticker": symbol,
                "date": "TBD / Next Qtr",
                "eps_est": "N/A",
                "timing": "TBD",
                "status_class": "badge-unconfirmed",
                "status_text": "Unconfirmed Est.",
                "price": round(last_price, 2),
                "earn_move": '<span style="color:var(--text-muted);">-</span>',
            })

        # Recent Company News (past 7 days)
        news_url = f"https://finnhub.io/api/v1/company-news?symbol={symbol}&from={past_week_str}&to={today_str}&token={API_KEY}"
        news_res = safe_api_get(news_url, retries=4, delay=5, timeout=60)
        if isinstance(news_res, list) and len(news_res) > 0:
            top_item = news_res[0]
            dt_stamp = top_item.get("datetime", 0)
            if dt_stamp:
                news_dt = datetime.datetime.fromtimestamp(dt_stamp, tz=datetime.timezone.utc).astimezone(NY_TZ)
                date_formatted = news_dt.strftime("%b %d, %H:%M")
            else:
                date_formatted = "Recent"
            news_list.append({
                "ticker": symbol,
                "headline": top_item.get("headline") or "No Headline",
                "source": top_item.get("source") or "News",
                "url": top_item.get("url") or "#",
                "date": date_formatted,
            })
        time.sleep(FINNHUB_PACE)

        # Significant Movers Filter
        if abs(daily_return_pct) >= 3.0 or abs(return_10d_pct) >= 5.0 or abs(return_30d_pct) >= 8.0 or vol_ratio >= 1.5:
            movers_list.append({
                "ticker": symbol,
                "price": round(last_price, 2),
                "daily_return": round(daily_return_pct, 2),
                "return_10d": round(return_10d_pct, 2),
                "price_10d": round(price_10d, 2),
                "return_30d": round(return_30d_pct, 2),
                "price_30d": round(price_30d, 2),
                "vol_ratio": vol_ratio,
                "composite_score": 0.0,
            })

        print(f"[{idx}/{len(tickers)}] ✅ Loaded {symbol}: ${last_price:.2f} [{comp_industry}] (6M Peak: {ret_peak_curr:+.1f}%)")
    except Exception as e:
        print(f"[{idx}/{len(tickers)}] ❌ Error processing {symbol}: {e}")

print(f"\n✅ Data processing complete! Loaded {len(data_list)}/{len(tickers)} tickers. Building Purple Dashboard...")

# ==========================================
# 🧮 MARKET HOTNESS SPEED DIAL & SORTING
# ==========================================
total_tracked = len(data_list)
above_50_count = sum(1 for item in data_list if item["pct"] > 50.0)
hotness_pct = (above_50_count / total_tracked * 100.0) if total_tracked > 0 else 0.0
needle_rotation = -90.0 + (hotness_pct / 100.0) * 180.0

if hotness_pct >= 70.0:
    hotness_status = "🔥 Overheated / Bullish"
elif hotness_pct >= 50.0:
    hotness_status = "⚡ Strong Momentum"
elif hotness_pct >= 30.0:
    hotness_status = "⚖️ Neutral / Balanced"
else:
    hotness_status = "❄️ Oversold / Bearish"

if movers_list:
    r1d_vals = [m["daily_return"] for m in movers_list]
    r10d_vals = [m["return_10d"] for m in movers_list]
    r30d_vals = [m["return_30d"] for m in movers_list]

    def stats_pair(vals):
        mu = statistics.mean(vals)
        sd = statistics.stdev(vals) if len(vals) > 1 else 1.0
        return mu, (sd if sd > 0 else 1.0)

    mean_1d, std_1d = stats_pair(r1d_vals)
    mean_10d, std_10d = stats_pair(r10d_vals)
    mean_30d, std_30d = stats_pair(r30d_vals)

    for m in movers_list:
        z_1d = (m["daily_return"] - mean_1d) / std_1d
        z_10d = (m["return_10d"] - mean_10d) / std_10d
        z_30d = (m["return_30d"] - mean_30d) / std_30d
        m["composite_score"] = round((0.50 * z_1d) + (0.30 * z_10d) + (0.20 * z_30d), 3)

    movers_list.sort(key=lambda x: x["composite_score"], reverse=True)

data_list.sort(key=lambda x: x["pct"], reverse=True)
mid_idx = (len(data_list) + 1) // 2
data_left, data_right = data_list[:mid_idx], data_list[mid_idx:]

earnings_list.sort(key=lambda x: x["date"] if x["date"] != "TBD / Next Qtr" else "9999-99-99")
master_by_ticker = sorted(master_list, key=lambda x: x["ticker"])
master_by_industry = sorted(master_list, key=lambda x: (x["industry"], x["ticker"]))


# ==========================================
# 🧱 HTML ROW & GRID BUILDERS
# ==========================================
def build_watchlist_rows(items):
    rows = ""
    for item in items:
        calc_pct = lambda val: max(0.0, min(100.0, ((val - item["low52"]) / (item["high52"] - item["low52"])) * 100.0)) if item["high52"] > item["low52"] else 50.0
        pct_last = calc_pct(item["price"])
        pct_supp = calc_pct(item["supp"])
        pct_ma50 = calc_pct(item["ma50"])
        pct_ma200 = calc_pct(item["ma200"])
        gauge_style = get_gauge_bg_color(item["pct"])
        t = html.escape(item["ticker"])

        rows += f"""
        <tr class="watchlist-row">
            <td class="col-ticker clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="ticker-popup-link"><strong>${t}</strong></span></td>
            <td class="col-bar clickable-cell" onclick="showSidePopup(event, '{t}')">
                <div class="range-bar-container">
                    <div class="grid-line-33"></div>
                    <div class="grid-line-66"></div>
                    <div class="marker-orange" style="left: {pct_supp:.1f}%;" title="${t} Support: ${item['supp']:,.2f}"></div>
                    <div class="marker-yellow" style="left: {pct_ma50:.1f}%;" title="${t} 50d MA: ${item['ma50']:,.2f}"></div>
                    <div class="marker-red" style="left: {pct_ma200:.1f}%;" title="${t} 200d MA: ${item['ma200']:,.2f}"></div>
                    <div class="marker-cyan" style="left: {pct_last:.1f}%;" title="${t} Price: ${item['price']:,.2f}"></div>
                </div>
            </td>
            <td class="col-low52 clickable-cell" onclick="showSidePopup(event, '{t}')">${item['low52']:,.2f}</td>
            <td class="col-price clickable-cell" onclick="showSidePopup(event, '{t}')"><strong>${item['price']:,.2f}</strong></td>
            <td class="col-high52 clickable-cell" onclick="showSidePopup(event, '{t}')">${item['high52']:,.2f}</td>
            <td class="col-mini-gauge clickable-cell" onclick="showSidePopup(event, '{t}')" style="{gauge_style} border-radius:3px;">
                <span class="gauge-number">{item['pct']:.1f}%</span>
            </td>
        </tr>
        """
    return rows


def build_movers_rows(items):
    if not items:
        return '<tr><td colspan="5" style="text-align:center; color:var(--text-muted); padding:10px;">No significant movers detected.</td></tr>'
    rows = ""
    for item in items:
        t = html.escape(item["ticker"])
        if item["vol_ratio"] >= 1.5:
            vol_badge = f'<span class="vol-badge" title="Volume is {item["vol_ratio"]}x normal">⚡{item["vol_ratio"]}x</span>'
        else:
            vol_badge = f'<span style="color:var(--text-muted); font-size:0.62rem;">{item["vol_ratio"]}x</span>'

        rows += f"""
        <tr class="movers-row">
            <td class="col-movers-ticker clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="ticker-popup-link"><strong>${t}</strong></span> {vol_badge}</td>
            <td class="col-movers-score clickable-cell" onclick="showSidePopup(event, '{t}')"><span style="color:var(--accent-cyan); font-weight:bold;">{item['composite_score']:+.2f}</span></td>
            <td class="col-movers-combined clickable-cell" onclick="showSidePopup(event, '{t}')"><div class="combined-cell">{get_return_badge_html(item['daily_return'], 2.0)}<span class="price-col">${item['price']:,.2f}</span></div></td>
            <td class="col-movers-combined clickable-cell" onclick="showSidePopup(event, '{t}')"><div class="combined-cell">{get_return_badge_html(item['return_10d'], 5.0)}<span class="price-col">${item['price_10d']:,.2f}</span></div></td>
            <td class="col-movers-combined clickable-cell" onclick="showSidePopup(event, '{t}')"><div class="combined-cell">{get_return_badge_html(item['return_30d'], 10.0)}<span class="price-col">${item['price_30d']:,.2f}</span></div></td>
        </tr>
        """
    return rows


def build_earnings_rows(items):
    rows = ""
    for item in items:
        t = html.escape(item["ticker"])
        m_class, m_label = get_month_info(item["date"])
        rows += f"""
        <tr class="earnings-row">
            <td class="col-earn-ticker clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="ticker-popup-link"><strong>${t}</strong></span></td>
            <td class="col-earn-price price-col clickable-cell" onclick="showSidePopup(event, '{t}')"><strong>${item['price']:,.2f}</strong></td>
            <td class="col-earn-date clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="month-pill {m_class}">{m_label}</span> {html.escape(item['date'])}</td>
            <td class="col-earn-status clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="{item['status_class']}">{html.escape(item['status_text'])}</span></td>
            <td class="col-earn-eps clickable-cell" onclick="showSidePopup(event, '{t}')"><strong style="color:var(--accent-yellow);">{html.escape(item['eps_est'])}</strong></td>
            <td class="col-earn-move clickable-cell" onclick="showSidePopup(event, '{t}')" title="{html.escape(item['timing'])}">{item['earn_move']}</td>
        </tr>
        """
    return rows


def build_news_rows(items):
    if not items:
        return '<tr><td colspan="4" style="text-align:center; color:var(--text-muted); padding:10px;">No recent company news found.</td></tr>'
    rows = ""
    for item in items:
        t = html.escape(item["ticker"])
        headline = html.escape(item["headline"])
        source = html.escape(item["source"])
        url = html.escape(item["url"], quote=True)
        date_txt = html.escape(item["date"])
        rows += f"""
        <tr class="news-row">
            <td class="col-news-ticker clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="ticker-popup-link"><strong>${t}</strong></span></td>
            <td class="col-news-headline"><a href="{url}" target="_blank" rel="noopener noreferrer" class="news-link" title="{headline}">{headline}</a></td>
            <td class="col-news-source"><span class="badge-confirmed">{source}</span></td>
            <td class="col-news-date" style="color:var(--text-muted); font-size:0.65rem;">{date_txt}</td>
        </tr>
        """
    return rows


def build_master_rows(items):
    rows = ""
    for item in items:
        t = html.escape(item["ticker"])
        name = html.escape(item["name"])
        ind = html.escape(item["industry"])
        gauge_style = get_gauge_bg_color(item["pct"])
        rows += f"""
        <tr class="master-row">
            <td class="col-master-ticker clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="ticker-popup-link"><strong>${t}</strong></span></td>
            <td class="col-master-name clickable-cell" onclick="showSidePopup(event, '{t}')" title="{name}">{name}</td>
            <td class="col-master-industry clickable-cell" onclick="showSidePopup(event, '{t}')"><span class="badge-confirmed">{ind}</span></td>
            <td class="col-master-price price-col clickable-cell" onclick="showSidePopup(event, '{t}')"><strong>${item['price']:,.2f}</strong></td>
            <td class="col-master-cap price-col clickable-cell" onclick="showSidePopup(event, '{t}')">{html.escape(item['mkt_cap'])}</td>
            <td class="col-master-gauge clickable-cell" onclick="showSidePopup(event, '{t}')" style="{gauge_style} border-radius:3px;"><span class="gauge-number">{item['pct']:.1f}%</span></td>
        </tr>
        """
    return rows


def build_industry_grouped_grid(items):
    industry_dict = {}
    for item in items:
        ind = item["industry"]
        industry_dict.setdefault(ind, []).append(item)

    sections_html = ""
    for ind, stock_items in sorted(industry_dict.items()):
        group_slug = "".join(c for c in ind if c.isalnum())
        group_peak_rets = [s["ret_peak_curr"] for s in stock_items]
        non_peak_rets = [r for r in group_peak_rets if r < -5.0]
        scale_rets = non_peak_rets if non_peak_rets else group_peak_rets
        min_ret = min(scale_rets)
        max_ret = max(scale_rets)

        sorted_items = sorted(stock_items, key=lambda x: x["ret_peak_curr"], reverse=True)

        cards_html = ""
        for item in sorted_items:
            t = html.escape(item["ticker"])
            name = html.escape(item["name"])
            notes = html.escape(item["importance_notes"])
            closes_json = html.escape(json.dumps(item["chart_closes"]), quote=True)
            dates_json = html.escape(json.dumps(item["chart_dates"]), quote=True)
            header_style = get_header_bg_color(item["ret_peak_curr"], min_ret, max_ret)

            has_pe = len(item["pe_values"]) > 1
            pe_values_json = html.escape(json.dumps(item["pe_values"]), quote=True)
            pe_dates_json = html.escape(json.dumps(item["pe_dates"]), quote=True)

            month_lines_svg = "".join(
                f'<line x1="{mx}" y1="0" x2="{mx}" y2="200" stroke="rgba(255,255,255,0.22)" stroke-dasharray="2,3"/>'
                for mx in item["month_ends"]
            )
            line_color = "#22c55e" if item["is_pos"] else "#ef4444"

            if has_pe:
                pe_col_html = f"""
                    <div class="chart-col">
                        <div class="pe-chart-wrap square-chart-wrap">
                            <svg class="pe-svg" data-values="{pe_values_json}" data-dates="{pe_dates_json}" data-min="{item['pe_min_raw']}" data-max="{item['pe_max_raw']}" viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" style="display:block; cursor:crosshair; touch-action:none;">
                                <text x="6" y="13" fill="#c084fc" font-size="8.5" font-family="monospace" font-weight="bold">6M P/E</text>
                                <line x1="0" y1="50" x2="200" y2="50" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,2"/>
                                <line x1="0" y1="100" x2="200" y2="100" stroke="rgba(255,255,255,0.20)" stroke-dasharray="2,2"/>
                                <line x1="0" y1="150" x2="200" y2="150" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,2"/>
                                <polyline fill="none" stroke="#c084fc" stroke-width="2" points="{item['pe_svg_points']}"/>
                                <line class="pe-line-x" x1="0" y1="0" x2="0" y2="200" stroke="var(--accent-yellow)" stroke-width="1" stroke-dasharray="1,1" style="display:none;"/>
                                <line class="pe-line-y" x1="0" y1="0" x2="200" y2="0" stroke="var(--accent-yellow)" stroke-width="1" stroke-dasharray="1,1" style="display:none;"/>
                                <circle class="pe-dot" cx="0" cy="0" r="3.5" fill="var(--accent-yellow)" stroke="#0f172a" stroke-width="1" style="display:none;"/>
                                <g class="pe-date-tag" style="display:none; pointer-events:none;">
                                    <rect x="-26" y="0" width="52" height="14" rx="2" fill="rgba(250, 204, 21, 0.95)"/>
                                    <text class="pe-date-tag-text" x="0" y="10" text-anchor="middle" fill="#0f172a" font-size="8.5" font-family="monospace" font-weight="bold"></text>
                                </g>
                                <g class="pe-val-tag" style="display:none; pointer-events:none;">
                                    <rect x="0" y="-7" width="46" height="14" rx="2" fill="rgba(250, 204, 21, 0.95)"/>
                                    <text class="pe-val-tag-text" x="23" y="3" text-anchor="middle" fill="#0f172a" font-size="8.5" font-family="monospace" font-weight="bold"></text>
                                </g>
                            </svg>
                        </div>
                        <div class="chart-date-axis">
                            <span>{item['pe_d_start']}</span>
                            <span>{item['pe_d_mid']}</span>
                            <span>{item['pe_d_end']}</span>
                        </div>
                    </div>
                """
            else:
                pe_col_html = """
                    <div class="chart-col">
                        <div class="pe-chart-empty">P/E: N/A</div>
                        <div class="chart-date-axis"><span>-</span><span>No Data</span><span>-</span></div>
                    </div>
                """

            cards_html += f"""
            <div class="bottom-card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px; font-family:monospace; font-size:0.78rem; {header_style} padding:3px 6px; border-radius:4px;">
                    <span style="color:#ffffff; font-weight:bold; text-shadow:0px 1px 2px rgba(0,0,0,0.85);">${t}</span>
                    <span style="font-size:0.64rem; color:rgba(255,255,255,0.88);">Hover either chart</span>
                </div>
                <div class="card-company-line" data-default-name="{name}" style="font-size:0.66rem; color:var(--text-muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-bottom:5px;" title="{name}">{name}</div>

                <div class="chart-stats-row">
                    <!-- LEFT: 6-Month Price Chart -->
                    <div class="chart-col">
                        <div class="inline-chart-wrap square-chart-wrap">
                            <svg class="inline-svg sync-group-{group_slug}" data-closes="{closes_json}" data-dates="{dates_json}" data-min="{item['p_min_raw']}" data-max="{item['p_max_raw']}" viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" style="display:block; cursor:crosshair; touch-action:none;">
                                <text x="6" y="13" fill="#38bdf8" font-size="8.5" font-family="monospace" font-weight="bold">6M Price</text>
                                <line x1="0" y1="50" x2="200" y2="50" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,2"/>
                                <line x1="0" y1="100" x2="200" y2="100" stroke="rgba(255,255,255,0.20)" stroke-dasharray="2,2"/>
                                <line x1="0" y1="150" x2="200" y2="150" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,2"/>
                                {month_lines_svg}
                                <polyline fill="none" stroke="rgba(250, 204, 21, 0.75)" stroke-width="1.5" stroke-dasharray="3,2" points="{item['ma30_svg_points']}"/>
                                <polyline fill="none" stroke="{line_color}" stroke-width="2" points="{item['svg_points']}"/>
                                <line class="inline-line-x" x1="0" y1="0" x2="0" y2="200" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" style="display:none;"/>
                                <line class="inline-line-y" x1="0" y1="0" x2="200" y2="0" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" style="display:none;"/>
                                <circle class="inline-dot" cx="0" cy="0" r="3.5" fill="var(--accent-cyan)" stroke="#fff" stroke-width="1" style="display:none;"/>
                                <g class="inline-date-tag" style="display:none; pointer-events:none;">
                                    <rect x="-24" y="0" width="48" height="14" rx="2" fill="rgba(56, 189, 248, 0.95)"/>
                                    <text class="inline-date-tag-text" x="0" y="10" text-anchor="middle" fill="#0f172a" font-size="8.5" font-family="monospace" font-weight="bold"></text>
                                </g>
                                <g class="inline-price-tag" style="display:none; pointer-events:none;">
                                    <rect x="0" y="-7" width="46" height="14" rx="2" fill="rgba(56, 189, 248, 0.95)"/>
                                    <text class="inline-price-tag-text" x="23" y="3" text-anchor="middle" fill="#0f172a" font-size="8.5" font-family="monospace" font-weight="bold"></text>
                                </g>
                            </svg>
                        </div>
                        <div class="chart-date-axis">
                            <span>{item['d_start']}</span>
                            <span>{item['d_mid']}</span>
                            <span>{item['d_end']}</span>
                        </div>
                    </div>

                    <!-- MIDDLE: Stats Table -->
                    <table class="stats-table">
                        <tbody>
                            <tr class="row-hl"><th>Price</th><td>${item['price']:,.2f}</td></tr>
                            <tr><th>52W Pos</th><td class="stats-val-52w">{item['pct']:.1f}%</td></tr>
                            <tr><th>Vol Ratio</th><td>{item['vol_ratio']}x</td></tr>
                            <tr class="row-hl"><th>6M High</th><td class="stats-val-high">${item['p_max']:,.2f}</td></tr>
                            <tr><th>6M Mid</th><td>${item['p_mid']:,.2f}</td></tr>
                            <tr class="row-hl"><th>6M Low</th><td class="stats-val-low">${item['p_min']:,.2f}</td></tr>
                            <tr><th>1M Ret</th><td class="{_ret_class(item['ret_1m'])}">{item['ret_1m']:+.1f}%</td></tr>
                            <tr><th>3M Ret</th><td class="{_ret_class(item['ret_3m'])}">{item['ret_3m']:+.1f}%</td></tr>
                            <tr><th>6M Ret</th><td class="{_ret_class(item['ret_6mo'])}">{item['ret_6mo']:+.1f}%</td></tr>
                            <tr><th>Peak &rarr; Curr</th><td class="{_ret_class(item['ret_peak_curr'])}">{item['ret_peak_curr']:+.1f}%</td></tr>
                            <tr class="hover-row"><th>Hover Date</th><td class="stat-hover-date">-</td></tr>
                            <tr class="hover-row"><th>Hover Val</th><td class="stat-hover-price">-</td></tr>
                            <tr class="hover-row"><th>To Current</th><td class="stat-hover-ret">-</td></tr>
                        </tbody>
                    </table>

                    <!-- RIGHT: 6-Month P/E Ratio Chart -->
                    {pe_col_html}
                </div>

                <div style="font-size:0.62rem; color:var(--text-muted); margin-top:5px; padding-top:4px; border-top:1px solid rgba(255,255,255,0.08); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="{notes}">
                    {notes}
                </div>
            </div>
            """

        sections_html += f"""
        <div style="margin-bottom: 16px;">
            <div style="font-size: 0.9rem; color: var(--accent-cyan); font-weight: bold; margin-bottom: 6px; border-bottom: 1px solid var(--border-color); padding-bottom: 3px;">🏭 {html.escape(ind)} (Synchronized Group)</div>
            <div class="four-column-grid">{cards_html}</div>
        </div>
        """
    return sections_html


rows_left = build_watchlist_rows(data_left)
rows_right = build_watchlist_rows(data_right)
movers_rows = build_movers_rows(movers_list)
earnings_rows = build_earnings_rows(earnings_list)
news_rows = build_news_rows(news_list)
master_ticker_rows = build_master_rows(master_by_ticker)
master_industry_rows = build_master_rows(master_by_industry)
industry_grid_html = build_industry_grouped_grid(master_list)

table_header_html = '<thead><tr class="watchlist-row"><th class="col-ticker">Ticker</th><th class="col-bar" style="text-align:center;">Range Bar (33% &amp; 66% Grids)<div class="axis-labels"><span>0%</span><span style="color:#a78bfa;">33%</span><span style="color:#a78bfa;">66%</span><span>100%</span></div></th><th class="col-low52" style="text-align:right;">52W Low</th><th class="col-price" style="text-align:right;">Price</th><th class="col-high52" style="text-align:right;">52W High</th><th class="col-mini-gauge" style="text-align:center;">52W Pos</th></tr></thead>'
movers_header_html = '<thead><tr class="movers-row"><th class="col-movers-ticker">Ticker &amp; Vol</th><th class="col-movers-score">Score ↓</th><th class="col-movers-combined">1D Return / Price</th><th class="col-movers-combined">10D Return / Price</th><th class="col-movers-combined">30D Return / Price</th></tr></thead>'
earnings_header_html = '<thead><tr class="earnings-row"><th class="col-earn-ticker">Ticker</th><th class="col-earn-price" style="text-align:right;">Price</th><th class="col-earn-date">Date</th><th class="col-earn-status">Status</th><th class="col-earn-eps">EPS</th><th class="col-earn-move">Earnings Move ⚡</th></tr></thead>'
news_header_html = '<thead><tr class="news-row"><th class="col-news-ticker">Ticker</th><th class="col-news-headline">Latest Article Headline</th><th class="col-news-source">Source</th><th class="col-news-date">Published (ET)</th></tr></thead>'
master_header_html = '<thead><tr class="master-row"><th class="col-master-ticker">Ticker</th><th class="col-master-name">Company Name</th><th class="col-master-industry">Industry</th><th class="col-master-price" style="text-align:right;">Price</th><th class="col-master-cap" style="text-align:right;">Market Cap</th><th class="col-master-gauge" style="text-align:center;">52W Pos</th></tr></thead>'

stock_data_js = json.dumps(popup_data_map).replace("</", "<\\/")

css_block = """
:root {
    --bg-dark: #130924;
    --bg-card: #21123b;
    --bg-row-alt: #190d30;
    --text-main: #f8fafc;
    --text-muted: #a78bfa;
    --accent-cyan: #38bdf8;
    --accent-orange: #fb923c;
    --accent-yellow: #facc15;
    --accent-red: #ef4444;
    --accent-green: #22c55e;
    --border-color: #3b2063;
    --channel-bar: #582f91;
}
* {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}
body {
    background-color: var(--bg-dark);
    color: var(--text-main);
    padding: 8px 6px;
    font-size: 0.72rem;
    line-height: 1.15;
}
.container {
    width: 99.5%;
    max-width: 1920px;
    margin: 0 auto;
}
header {
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border-color);
    margin-bottom: 8px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
}
h1 {
    font-size: 1.2rem;
    color: var(--accent-cyan);
}
.header-meta {
    display: flex;
    gap: 16px;
    align-items: center;
    flex-wrap: wrap;
}
.timestamp-banner {
    background-color: rgba(56, 189, 248, 0.1);
    color: var(--accent-cyan);
    border: 1px solid rgba(56, 189, 248, 0.25);
    padding: 4px 10px;
    border-radius: 4px;
    font-size: 0.68rem;
    font-weight: 600;
    display: inline-block;
}
.speed-dial-card {
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 6px;
    padding: 6px 12px;
    display: flex;
    align-items: center;
    gap: 12px;
}
.speed-dial-container {
    position: relative;
    width: 60px;
    height: 30px;
    overflow: hidden;
}
.speed-dial-arc {
    position: absolute;
    top: 0;
    left: 0;
    width: 60px;
    height: 60px;
    border-radius: 50%;
    background: conic-gradient(from 270deg at 50% 50%, #22c55e 0deg, #facc15 90deg, #ef4444 180deg);
    clip-path: polygon(0 0, 100% 0, 100% 50%, 0 50%);
}
.speed-dial-needle {
    position: absolute;
    bottom: 0;
    left: 29px;
    width: 2px;
    height: 26px;
    background-color: #fff;
    transform-origin: bottom center;
    transition: transform 0.5s ease;
    z-index: 3;
}
.speed-dial-pin {
    position: absolute;
    bottom: -2px;
    left: 26px;
    width: 8px;
    height: 8px;
    background-color: var(--accent-cyan);
    border-radius: 50%;
    border: 1px solid #fff;
    z-index: 4;
}
.speed-dial-info {
    display: flex;
    flex-direction: column;
    font-size: 0.68rem;
    font-weight: bold;
    gap: 2px;
}
.legend-bar {
    background-color: var(--bg-card);
    padding: 5px 12px;
    border-radius: 6px;
    border: 1px solid var(--border-color);
    display: flex;
    gap: 12px;
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: 8px;
    font-size: 0.72rem;
}
.legend-item { display: flex; align-items: center; gap: 4px; font-weight: 500; }
.dot-cyan { width: 7px; height: 7px; background-color: var(--accent-cyan); border-radius: 50%; display: inline-block; }
.bar-orange { width: 3px; height: 9px; background-color: var(--accent-orange); display: inline-block; }
.diamond-yellow { width: 6px; height: 6px; background-color: var(--accent-yellow); transform: rotate(45deg); display: inline-block; }
.square-red { width: 6px; height: 6px; background-color: var(--accent-red); display: inline-block; }
.line-grid { width: 1px; height: 10px; border-right: 1px dashed var(--text-muted); display: inline-block; margin: 0 1px; }

.dual-grid-wrapper {
    display: flex;
    gap: 10px;
    align-items: flex-start;
    margin-bottom: 10px;
}
.grid-column {
    flex: 1;
    min-width: 0;
    background-color: var(--bg-card);
    border-radius: 6px;
    border: 1px solid var(--border-color);
    padding: 3px;
    overflow-x: auto;
}
@media (max-width: 1100px) {
    .dual-grid-wrapper { flex-direction: column; }
    .grid-column { width: 100%; }
}

table { width: 100%; border-collapse: collapse; text-align: left; table-layout: fixed; }
th {
    background-color: #281545;
    padding: 4px 6px;
    color: var(--text-muted);
    font-weight: 600;
    border-bottom: 1px solid var(--border-color);
    font-size: 0.72rem;
    overflow: hidden;
    text-overflow: ellipsis;
}
td {
    padding: 4px 6px;
    border-bottom: 1px solid var(--border-color);
    vertical-align: middle;
    white-space: nowrap;
    font-size: 0.72rem;
    overflow: hidden;
    text-overflow: ellipsis;
}
tr:nth-child(even) { background-color: var(--bg-row-alt); }
.clickable-cell { cursor: pointer; }
.clickable-cell:hover { background-color: rgba(56, 189, 248, 0.15); }
.ticker-popup-link { color: var(--accent-cyan); text-decoration: none; }

.watchlist-row { display: table; width: 100%; table-layout: fixed; }
.col-ticker { width: 70px; }
.col-bar { width: auto; }
.col-low52 { width: 85px; text-align: right; }
.col-price { width: 85px; text-align: right; }
.col-high52 { width: 85px; text-align: right; }
.col-mini-gauge { width: 75px; text-align: center; }

.movers-row { display: table; width: 100%; table-layout: fixed; }
.col-movers-ticker { width: 95px; }
.col-movers-score { width: 55px; }
.col-movers-combined { width: 135px; }
.combined-cell { display: flex; justify-content: space-between; align-items: center; width: 100%; gap: 4px; }

.earnings-row { display: table; width: 100%; table-layout: fixed; }
.col-earn-ticker { width: 65px; }
.col-earn-price { width: 75px; text-align: right; }
.col-earn-date { width: 125px; }
.col-earn-status { width: 135px; }
.col-earn-eps { width: 55px; }
.col-earn-move { width: auto; }

.news-row { display: table; width: 100%; table-layout: fixed; }
.col-news-ticker { width: 65px; }
.col-news-headline { width: auto; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.col-news-source { width: 110px; }
.col-news-date { width: 100px; }
.news-link { color: var(--text-main); text-decoration: none; font-weight: 500; }
.news-link:hover { color: var(--accent-cyan); text-decoration: underline; }

.master-row { display: table; width: 100%; table-layout: fixed; }
.col-master-ticker { width: 65px; }
.col-master-name { width: 150px; overflow: hidden; text-overflow: ellipsis; }
.col-master-industry { width: 150px; overflow: hidden; text-overflow: ellipsis; }
.col-master-price { width: 85px; text-align: right; }
.col-master-cap { width: 95px; text-align: right; }
.col-master-gauge { width: 75px; text-align: center; }

.range-bar-container {
    position: relative;
    width: 100%;
    height: 5px;
    background-color: var(--channel-bar);
    border-radius: 3px;
    margin: 2px 0;
    overflow: visible;
}
.grid-line-33 { position: absolute; top: -3px; bottom: -3px; left: 33.33%; border-left: 1px dashed rgba(255,255,255,0.35); z-index: 1; pointer-events: none; }
.grid-line-66 { position: absolute; top: -3px; bottom: -3px; left: 66.66%; border-left: 1px dashed rgba(255,255,255,0.35); z-index: 1; pointer-events: none; }
.marker-cyan { position: absolute; top: -2px; width: 9px; height: 9px; background-color: var(--accent-cyan); border-radius: 50%; border: 1px solid #fff; transform: translateX(-50%); z-index: 4; }
.marker-orange { position: absolute; top: -2.5px; width: 2.5px; height: 10px; background-color: var(--accent-orange); transform: translateX(-50%); z-index: 2; }
.marker-yellow { position: absolute; top: -1px; width: 7px; height: 7px; background-color: var(--accent-yellow); transform: translateX(-50%) rotate(45deg); z-index: 3; border: 1px solid #000; }
.marker-red { position: absolute; top: -1px; width: 7px; height: 7px; background-color: var(--accent-red); transform: translateX(-50%); z-index: 3; border: 1px solid #fff; }

.gauge-number { font-size: 0.72rem; font-weight: bold; }
.axis-labels { display: flex; justify-content: space-between; color: var(--text-muted); font-size: 0.62rem; margin-top: 1px; font-weight: 600; }
.section-title { font-size: 1.0rem; color: var(--accent-yellow); margin-bottom: 6px; display: flex; align-items: center; gap: 6px; font-weight: bold; }

.badge-reported { background-color: rgba(74,222,128,0.2); color: var(--accent-green); padding: 1px 5px; border-radius: 3px; font-weight: bold; font-size: 0.66rem; }
.badge-confirmed { background-color: rgba(56,189,248,0.2); color: var(--accent-cyan); padding: 1px 5px; border-radius: 3px; font-weight: bold; font-size: 0.66rem; }
.badge-unconfirmed { background-color: rgba(251,146,60,0.2); color: var(--accent-orange); padding: 1px 5px; border-radius: 3px; font-weight: bold; font-size: 0.66rem; }
.badge-next-month { background-color: rgba(250,204,21,0.25); color: #facc15; border: 1px solid rgba(250,204,21,0.5); padding: 1px 5px; border-radius: 3px; font-weight: bold; font-size: 0.66rem; }
.badge-month-after { background-color: rgba(74,222,128,0.25); color: #4ade80; border: 1px solid rgba(74,222,128,0.5); padding: 1px 5px; border-radius: 3px; font-weight: bold; font-size: 0.66rem; }
.badge-upcoming {
    background-color: rgba(244,63,94,0.28);
    color: #fb7185;
    border: 1px solid rgba(244,63,94,0.6);
    padding: 1px 5px;
    border-radius: 3px;
    font-weight: bold;
    font-size: 0.66rem;
    animation: pulse-badge 1.8s infinite;
}
@keyframes pulse-badge {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.65; }
}

.vol-badge {
    background-color: rgba(250,204,21,0.2);
    color: var(--accent-yellow);
    border: 1px solid rgba(250,204,21,0.45);
    border-radius: 3px;
    padding: 0 3px;
    font-size: 0.6rem;
    font-weight: bold;
}
.return-badge {
    padding: 1px 4px;
    border-radius: 3px;
    font-size: 0.66rem;
    font-weight: 600;
    display: inline-block;
    min-width: 56px;
    text-align: center;
}
.badge-pos { background-color: rgba(0, 0, 0, 0.45); color: #4ade80; border: 1px solid rgba(74, 222, 128, 0.5); font-weight: bold; }
.badge-strong-pos { background-color: rgba(74, 222, 128, 0.35); color: #4ade80; border: 1px solid #4ade80; font-weight: bold; }
.badge-neg { background-color: rgba(248, 113, 113, 0.18); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.35); }
.badge-strong-neg { background-color: rgba(248, 113, 113, 0.35); color: #ef4444; border: 1px solid #f87171; font-weight: bold; }
.badge-neutral { background: transparent; color: var(--text-main); border: 1px solid transparent; font-weight: normal; }
.price-col { color: var(--text-muted); font-size: 0.68rem; font-weight: 500; font-family: monospace; text-align: right; }

.month-pill { display: inline-block; padding: 1px 4px; border-radius: 3px; font-size: 0.62rem; font-weight: bold; margin-right: 3px; text-transform: uppercase; }
.month-pill.m-shade-1 { background-color: rgba(56,189,248,0.25); color: #38bdf8; border: 1px solid rgba(56,189,248,0.4); }
.month-pill.m-shade-2 { background-color: rgba(167,139,250,0.25); color: #a78bfa; border: 1px solid rgba(167,139,250,0.4); }
.month-pill.m-shade-3 { background-color: rgba(250,204,21,0.25); color: #facc15; border: 1px solid rgba(250,204,21,0.4); }
.month-pill.m-shade-4 { background-color: rgba(251,146,60,0.25); color: #fb923c; border: 1px solid rgba(251,146,60,0.4); }

/* 3-Column Bottom Cards: [6M Price Chart] [Stats Table] [6M P/E Ratio Chart] */
.four-column-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(560px, 1fr));
    gap: 10px;
    margin-bottom: 12px;
}
.bottom-card {
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 6px;
    padding: 8px;
    min-width: 0;
}
.chart-stats-row {
    display: grid;
    grid-template-columns: 185px 1fr 185px;
    gap: 8px;
    align-items: start;
}
.chart-col {
    display: flex;
    flex-direction: column;
    gap: 2px;
}
.square-chart-wrap {
    position: relative;
    width: 185px;
    height: 185px;
    aspect-ratio: 1 / 1;
    background: var(--bg-dark);
    border-radius: 4px;
    border: 1px solid var(--border-color);
    overflow: hidden;
}
.pe-chart-empty {
    width: 185px;
    height: 185px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--text-muted);
    font-family: monospace;
    font-size: 0.72rem;
    background: var(--bg-dark);
    border: 1px solid var(--border-color);
    border-radius: 4px;
}
.chart-date-axis {
    display: flex;
    justify-content: space-between;
    font-family: monospace;
    font-size: 0.62rem;
    color: var(--text-muted);
    padding: 0 2px;
}
.stats-table {
    width: 100%;
    min-height: 185px;
    height: auto;
    border-collapse: collapse;
    table-layout: fixed;
    background: rgba(19, 9, 36, 0.85);
    border: 1px solid var(--border-color);
    border-radius: 4px;
    overflow: hidden;
    font-family: monospace;
}
.stats-table tr {
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    background: transparent !important;
}
.stats-table tr:last-child { border-bottom: none; }
.stats-table th {
    width: 48%;
    background: transparent;
    text-align: left;
    padding: 1px 5px;
    font-size: 0.66rem;
    font-weight: 600;
    color: #cbd5e1;
    border-bottom: none;
    white-space: nowrap;
}
.stats-table td {
    width: 52%;
    text-align: right;
    padding: 1px 5px;
    font-size: 0.70rem;
    font-weight: 700;
    color: #f8fafc;
    border-bottom: none;
    white-space: nowrap;
}
.stats-table tr.row-hl th { color: #e2e8f0; font-weight: 700; }
.stats-table tr.row-hl td { font-size: 0.76rem; font-weight: 800; letter-spacing: 0.2px; }
.stats-val-high { color: #86efac !important; }
.stats-val-low  { color: #fca5a5 !important; }
.stats-val-pos  { color: #4ade80 !important; }
.stats-val-neg  { color: #f87171 !important; }
.stats-val-flat { color: #e2e8f0 !important; }
.stats-val-52w  { color: var(--accent-yellow) !important; }
.stats-table tr.hover-row {
    background: rgba(56, 189, 248, 0.08) !important;
}
.stats-table tr.hover-row th {
    color: var(--accent-cyan);
}

/* Floating Side Popup Card (2-column) */
#sideSparklinePopup {
    display: none;
    position: absolute;
    width: 440px;
    max-width: calc(100vw - 24px);
    background: var(--bg-card);
    border: 1px solid var(--accent-cyan);
    border-radius: 8px;
    padding: 12px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.7);
    z-index: 9999;
}
#sideSparklinePopup .chart-stats-row { grid-template-columns: 200px 1fr; gap: 10px; }
#sideSparklinePopup .square-chart-wrap { width: 200px; height: 200px; }
#sideSparklinePopup .stats-table { height: 200px; }

@media (max-width: 640px) {
    .four-column-grid { grid-template-columns: 1fr; }
    .chart-stats-row { grid-template-columns: 1fr; }
    .square-chart-wrap,
    .pe-chart-empty { width: 100%; height: auto; aspect-ratio: 1 / 1; }
    .stats-table { height: auto; }
}
@media (max-width: 520px) {
    #sideSparklinePopup { width: calc(100vw - 24px); }
    #sideSparklinePopup .chart-stats-row { grid-template-columns: 1fr; }
    #sideSparklinePopup .square-chart-wrap { width: 100%; height: auto; aspect-ratio: 1 / 1; }
    #sideSparklinePopup .stats-table { height: auto; }
}
"""

js_block = """
<script>
const STOCK_DATA = __STOCK_DATA_JSON__;

let popCloses = [];
let popDates = [];
let popMin = 0;
let popMax = 0;

function setRetCell(id, val) {
    const el = document.getElementById(id);
    if (!el) return;
    const num = parseFloat(val);
    if (isNaN(num)) {
        el.innerText = 'N/A';
        el.className = 'stats-val-flat';
        return;
    }
    const sign = num > 0 ? '+' : '';
    el.innerText = sign + num.toFixed(1) + '%';
    el.className = num > 0 ? 'stats-val-pos' : (num < 0 ? 'stats-val-neg' : 'stats-val-flat');
}

function showSidePopup(event, ticker) {
    event.stopPropagation();
    const d = STOCK_DATA[ticker];
    if (!d) return;

    const popup = document.getElementById('sideSparklinePopup');
    popCloses = Array.isArray(d.closes) ? d.closes : [];
    popDates = Array.isArray(d.dates) ? d.dates : [];
    popMin = parseFloat(d.pMinRaw) || 0;
    popMax = parseFloat(d.pMaxRaw) || 0;

    document.getElementById('popTicker').innerText = '$' + d.ticker + ' (' + d.name + ')';
    document.getElementById('popIndustry').innerHTML = 'Industry: <b>' + d.industry + '</b>';
    document.getElementById('popHoverTip').innerText = 'Hover or Tap chart for price & date';
    document.getElementById('popImportance').innerHTML = '<b>Technical Highlights:</b><br>' + d.importanceNotes;

    document.getElementById('popStatPrice').innerText = '$' + d.price;
    document.getElementById('popStatPct').innerText = d.pct + '%';
    document.getElementById('popStatVol').innerText = d.vol + 'x';
    document.getElementById('popStatMax').innerText = '$' + d.pMax;
    document.getElementById('popStatMid').innerText = '$' + d.pMid;
    document.getElementById('popStatMin').innerText = '$' + d.pMin;
    setRetCell('popStat1m', d.ret1m);
    setRetCell('popStat3m', d.ret3m);
    setRetCell('popStat6m', d.ret6mo);
    setRetCell('popStatPeak', d.retPeakCurr);

    const baseLine = document.getElementById('popBaseLine');
    if (baseLine) {
        baseLine.setAttribute('y1', d.startY);
        baseLine.setAttribute('y2', d.startY);
    }

    const monthGroup = document.getElementById('popMonthLines');
    if (monthGroup) {
        let lines = '';
        (d.monthEnds || []).forEach(function(mx) {
            lines += '<line x1="' + mx + '" y1="0" x2="' + mx + '" y2="200" stroke="rgba(255,255,255,0.22)" stroke-dasharray="2,3"/>';
        });
        monthGroup.innerHTML = lines;
    }

    const polyline = document.getElementById('popPolyline');
    if (polyline) {
        polyline.setAttribute('points', d.svgPoints || '');
        polyline.setAttribute('stroke', d.isPos ? '#22c55e' : '#ef4444');
    }

    const maPolyline = document.getElementById('popMAPolyline');
    if (maPolyline) {
        maPolyline.setAttribute('points', d.ma30SvgPoints || '');
    }

    document.getElementById('labelStart').innerText = d.dStart;
    document.getElementById('labelMidDate').innerText = d.dMid;
    document.getElementById('labelEnd').innerText = d.dEnd;
    document.getElementById('popYahooLink').href = 'https://finance.yahoo.com/quote/' + encodeURIComponent(d.ticker);

    const hoverLineX = document.getElementById('hoverLineX');
    const hoverLineY = document.getElementById('hoverLineY');
    const hoverDot = document.getElementById('hoverDot');
    if (hoverLineX) hoverLineX.style.display = 'none';
    if (hoverLineY) hoverLineY.style.display = 'none';
    if (hoverDot) hoverDot.style.display = 'none';

    popup.style.display = 'block';

    const cellRect = event.currentTarget.getBoundingClientRect();
    const popupWidth = popup.offsetWidth || 440;
    const popupHeight = popup.offsetHeight || 330;

    let leftPos = window.scrollX + cellRect.right + 12;
    if (leftPos + popupWidth > window.innerWidth + window.scrollX) {
        leftPos = window.scrollX + cellRect.left - popupWidth - 12;
        if (leftPos < window.scrollX + 8) {
            leftPos = window.scrollX + Math.max(8, (window.innerWidth - popupWidth) / 2);
        }
    }

    let topPos = window.scrollY + cellRect.top;
    const maxTop = window.scrollY + window.innerHeight - popupHeight - 12;
    if (topPos > maxTop) {
        topPos = Math.max(window.scrollY + 8, maxTop);
    }

    popup.style.top = topPos + 'px';
    popup.style.left = leftPos + 'px';
}

function updatePopCrosshair(clientX) {
    const svg = document.getElementById('popSvg');
    const hoverLineX = document.getElementById('hoverLineX');
    const hoverLineY = document.getElementById('hoverLineY');
    const hoverDot = document.getElementById('hoverDot');
    const hoverTip = document.getElementById('popHoverTip');

    if (!svg || !popCloses || popCloses.length < 2) return;

    const rect = svg.getBoundingClientRect();
    if (rect.width === 0) return;

    const mouseX = Math.max(0, Math.min(clientX - rect.left, rect.width));
    const svgWidth = 200;
    const svgHeight = 200;

    let index = Math.round((mouseX / rect.width) * (popCloses.length - 1));
    index = Math.max(0, Math.min(index, popCloses.length - 1));

    const val = popCloses[index];
    const dateStr = popDates[index] || 'Recent';
    const currentPrice = popCloses[popCloses.length - 1];
    const retToCurrent = val > 0 ? ((currentPrice - val) / val) * 100 : 0.0;
    const retSign = retToCurrent >= 0 ? '+' : '';
    const diffToCurrent = currentPrice - val;
    const diffSign = diffToCurrent >= 0 ? '+' : '-';
    const diffStr = diffSign + '$' + Math.abs(diffToCurrent).toFixed(2);
    const colorVar = retToCurrent >= 0 ? 'var(--accent-green)' : 'var(--accent-red)';

    const xCoord = (index / (popCloses.length - 1)) * svgWidth;
    const cRange = (popMax !== popMin) ? (popMax - popMin) : 1.0;
    const yCoord = svgHeight - ((val - popMin) / cRange) * (svgHeight - 20) - 10;

    if (hoverLineX) {
        hoverLineX.setAttribute('x1', xCoord);
        hoverLineX.setAttribute('x2', xCoord);
        hoverLineX.style.display = 'block';
    }
    if (hoverLineY) {
        hoverLineY.setAttribute('y1', yCoord);
        hoverLineY.setAttribute('y2', yCoord);
        hoverLineY.style.display = 'block';
    }
    if (hoverDot) {
        hoverDot.setAttribute('cx', xCoord);
        hoverDot.setAttribute('cy', yCoord);
        hoverDot.style.display = 'block';
    }
    if (hoverTip) {
        hoverTip.innerHTML =
            dateStr + ' : <b>$' + val.toFixed(2) + '</b> (Return to Current: <span style="color:' +
            colorVar + '">' + retSign + retToCurrent.toFixed(2) + '% / ' + diffStr + '</span>)';
    }
}

document.addEventListener('DOMContentLoaded', function() {
    const svg = document.getElementById('popSvg');
    const hoverLineX = document.getElementById('hoverLineX');
    const hoverLineY = document.getElementById('hoverLineY');
    const hoverDot = document.getElementById('hoverDot');
    const hoverTip = document.getElementById('popHoverTip');

    if (svg) {
        svg.addEventListener('mousemove', function(e) { updatePopCrosshair(e.clientX); });
        svg.addEventListener('mouseleave', function() {
            if (hoverLineX) hoverLineX.style.display = 'none';
            if (hoverLineY) hoverLineY.style.display = 'none';
            if (hoverDot) hoverDot.style.display = 'none';
            if (hoverTip) hoverTip.innerText = 'Hover or Tap chart for price & date';
        });
        svg.addEventListener('touchstart', function(e) {
            if (e.touches.length > 0) updatePopCrosshair(e.touches[0].clientX);
        }, { passive: true });
        svg.addEventListener('touchmove', function(e) {
            if (e.touches.length > 0) updatePopCrosshair(e.touches[0].clientX);
        }, { passive: true });
    }

    const allInlineSvgs = document.querySelectorAll('.inline-svg');
    const groupMap = {};
    allInlineSvgs.forEach(function(svgEl) {
        const groupClass = Array.from(svgEl.classList).find(function(c) { return c.startsWith('sync-group-'); });
        if (groupClass) {
            if (!groupMap[groupClass]) groupMap[groupClass] = [];
            groupMap[groupClass].push(svgEl);
        }
    });

    Object.keys(groupMap).forEach(function(groupKey) {
        const groupSvgs = groupMap[groupKey];

        groupSvgs.forEach(function(svgEl) {
            let closes = [];
            try {
                closes = JSON.parse(svgEl.getAttribute('data-closes') || '[]');
            } catch (e) {}

            function applySync(clientX) {
                if (!closes || closes.length < 2) return;
                const rect = svgEl.getBoundingClientRect();
                if (rect.width === 0) return;

                const mouseX = Math.max(0, Math.min(clientX - rect.left, rect.width));
                let index = Math.round((mouseX / rect.width) * (closes.length - 1));
                index = Math.max(0, Math.min(index, closes.length - 1));

                groupSvgs.forEach(function(otherSvg) {
                    let oCloses = [];
                    let oDates = [];
                    const oMin = parseFloat(otherSvg.getAttribute('data-min')) || 0;
                    const oMax = parseFloat(otherSvg.getAttribute('data-max')) || 0;
                    try {
                        oCloses = JSON.parse(otherSvg.getAttribute('data-closes') || '[]');
                        oDates = JSON.parse(otherSvg.getAttribute('data-dates') || '[]');
                    } catch (e) {}
                    if (oCloses.length < 2) return;

                    const oLineX = otherSvg.querySelector('.inline-line-x');
                    const oLineY = otherSvg.querySelector('.inline-line-y');
                    const oDot = otherSvg.querySelector('.inline-dot');
                    const oDateTag = otherSvg.querySelector('.inline-date-tag');
                    const oDateTagText = otherSvg.querySelector('.inline-date-tag-text');
                    const oPriceTag = otherSvg.querySelector('.inline-price-tag');
                    const oPriceTagText = otherSvg.querySelector('.inline-price-tag-text');
                    const oCardBox = otherSvg.closest('.bottom-card');
                    const oCompanyLine = oCardBox ? oCardBox.querySelector('.card-company-line') : null;
                    const oHoverDate = oCardBox ? oCardBox.querySelector('.stat-hover-date') : null;
                    const oHoverPrice = oCardBox ? oCardBox.querySelector('.stat-hover-price') : null;
                    const oHoverRet = oCardBox ? oCardBox.querySelector('.stat-hover-ret') : null;

                    const mappedIdx = Math.min(index, oCloses.length - 1);
                    const oVal = oCloses[mappedIdx];
                    const oDateStr = oDates[mappedIdx] || 'Recent';
                    const endVal = oCloses[oCloses.length - 1];
                    const pctChange = oVal > 0 ? ((endVal - oVal) / oVal) * 100 : 0.0;
                    const retSign = pctChange >= 0 ? '+' : '';
                    const retStr = retSign + pctChange.toFixed(1) + '%';
                    const diffToCurrent = endVal - oVal;
                    const diffSign = diffToCurrent >= 0 ? '+' : '-';
                    const diffStr = diffSign + '$' + Math.abs(diffToCurrent).toFixed(2);
                    const combinedRetStr = retStr + ' (' + diffStr + ')';
                    const fillCol = pctChange > 0 ? '#86efac' : (pctChange < 0 ? '#fca5a5' : '#f8fafc');

                    const xCoord = (mappedIdx / (oCloses.length - 1)) * 200;
                    const cRange = (oMax !== oMin) ? (oMax - oMin) : 1.0;
                    const yCoord = 200 - ((oVal - oMin) / cRange) * 180 - 10;

                    if (oLineX) {
                        oLineX.setAttribute('x1', xCoord);
                        oLineX.setAttribute('x2', xCoord);
                        oLineX.style.display = 'block';
                    }
                    if (oLineY) {
                        oLineY.setAttribute('y1', yCoord);
                        oLineY.setAttribute('y2', yCoord);
                        oLineY.style.display = 'block';
                    }
                    if (oDot) {
                        oDot.setAttribute('cx', xCoord);
                        oDot.setAttribute('cy', yCoord);
                        oDot.style.display = 'block';
                    }
                    if (oHoverDate) oHoverDate.textContent = oDateStr;
                    if (oHoverPrice) oHoverPrice.textContent = '$' + oVal.toFixed(2);
                    if (oHoverRet) {
                        oHoverRet.textContent = combinedRetStr;
                        oHoverRet.style.color = fillCol;
                    }
                    if (oDateTag && oDateTagText) {
                        const clampedX = Math.max(24, Math.min(xCoord, 176));
                        oDateTag.setAttribute('transform', 'translate(' + clampedX + ', 186)');
                        oDateTagText.textContent = oDateStr;
                        oDateTag.style.display = 'block';
                    }
                    if (oPriceTag && oPriceTagText) {
                        const clampedY = Math.max(8, Math.min(yCoord, 178));
                        const priceTagX = (xCoord > 140) ? 2 : 152;
                        oPriceTag.setAttribute('transform', 'translate(' + priceTagX + ', ' + clampedY + ')');
                        oPriceTagText.textContent = '$' + oVal.toFixed(2);
                        oPriceTag.style.display = 'block';
                    }
                    if (oCompanyLine) {
                        oCompanyLine.innerHTML =
                            'Return to Current: <span style="font-weight:bold; color:' + fillCol + ';">' + combinedRetStr + '</span>' +
                            ' &nbsp;|&nbsp; ' + oDateStr + ' @ $' + oVal.toFixed(2);
                    }
                });
            }

            svgEl.addEventListener('mousemove', function(e) { applySync(e.clientX); });
            svgEl.addEventListener('mouseleave', function() {
                groupSvgs.forEach(function(otherSvg) {
                    const lx = otherSvg.querySelector('.inline-line-x');
                    const ly = otherSvg.querySelector('.inline-line-y');
                    const dot = otherSvg.querySelector('.inline-dot');
                    const dt = otherSvg.querySelector('.inline-date-tag');
                    const pt = otherSvg.querySelector('.inline-price-tag');
                    if (lx) lx.style.display = 'none';
                    if (ly) ly.style.display = 'none';
                    if (dot) dot.style.display = 'none';
                    if (dt) dt.style.display = 'none';
                    if (pt) pt.style.display = 'none';

                    const cardBox = otherSvg.closest('.bottom-card');
                    if (cardBox) {
                        const cl = cardBox.querySelector('.card-company-line');
                        if (cl) cl.textContent = cl.getAttribute('data-default-name') || '';
                        const hd = cardBox.querySelector('.stat-hover-date');
                        const hp = cardBox.querySelector('.stat-hover-price');
                        const hr = cardBox.querySelector('.stat-hover-ret');
                        if (hd) hd.textContent = '-';
                        if (hp) hp.textContent = '-';
                        if (hr) {
                            hr.textContent = '-';
                            hr.style.color = '';
                        }
                    }
                });
            });
            svgEl.addEventListener('touchstart', function(e) {
                if (e.touches.length > 0) applySync(e.touches[0].clientX);
            }, { passive: true });
            svgEl.addEventListener('touchmove', function(e) {
                if (e.touches.length > 0) applySync(e.touches[0].clientX);
            }, { passive: true });
        });
    });

    document.querySelectorAll('.pe-svg').forEach(function(svgEl) {
        let vals = [];
        let dates = [];
        const pMin = parseFloat(svgEl.getAttribute('data-min')) || 0;
        const pMax = parseFloat(svgEl.getAttribute('data-max')) || 0;
        try {
            vals = JSON.parse(svgEl.getAttribute('data-values') || '[]');
            dates = JSON.parse(svgEl.getAttribute('data-dates') || '[]');
        } catch (e) {}

        function updatePeCrosshair(clientX) {
            if (vals.length < 2) return;
            const rect = svgEl.getBoundingClientRect();
            if (rect.width === 0) return;

            const mouseX = Math.max(0, Math.min(clientX - rect.left, rect.width));
            let idx = Math.round((mouseX / rect.width) * (vals.length - 1));
            idx = Math.max(0, Math.min(idx, vals.length - 1));

            const val = vals[idx];
            const dateStr = dates[idx] || '';
            const xCoord = (idx / (vals.length - 1)) * 200;
            const range = (pMax !== pMin) ? (pMax - pMin) : 1.0;
            const yCoord = 200 - ((val - pMin) / range) * 170 - 15;

            const lx = svgEl.querySelector('.pe-line-x');
            const ly = svgEl.querySelector('.pe-line-y');
            const dot = svgEl.querySelector('.pe-dot');
            const dt = svgEl.querySelector('.pe-date-tag');
            const dtt = svgEl.querySelector('.pe-date-tag-text');
            const vt = svgEl.querySelector('.pe-val-tag');
            const vtt = svgEl.querySelector('.pe-val-tag-text');

            if (lx) { lx.setAttribute('x1', xCoord); lx.setAttribute('x2', xCoord); lx.style.display = 'block'; }
            if (ly) { ly.setAttribute('y1', yCoord); ly.setAttribute('y2', yCoord); ly.style.display = 'block'; }
            if (dot) { dot.setAttribute('cx', xCoord); dot.setAttribute('cy', yCoord); dot.style.display = 'block'; }
            if (dt && dtt) {
                const cx = Math.max(26, Math.min(xCoord, 174));
                dt.setAttribute('transform', 'translate(' + cx + ', 186)');
                dtt.textContent = dateStr;
                dt.style.display = 'block';
            }
            if (vt && vtt) {
                const cy = Math.max(10, Math.min(yCoord, 178));
                const vx = (xCoord > 140) ? 2 : 152;
                vt.setAttribute('transform', 'translate(' + vx + ', ' + cy + ')');
                vtt.textContent = val.toFixed(1) + 'x';
                vt.style.display = 'block';
            }

            const cardBox = svgEl.closest('.bottom-card');
            if (cardBox) {
                const cl = cardBox.querySelector('.card-company-line');
                if (cl) cl.innerHTML = 'P/E Ratio: <span style="font-weight:bold; color:#c084fc;">' + val.toFixed(2) + 'x</span> &nbsp;|&nbsp; ' + dateStr;
                const hd = cardBox.querySelector('.stat-hover-date');
                const hp = cardBox.querySelector('.stat-hover-price');
                const hr = cardBox.querySelector('.stat-hover-ret');
                if (hd) hd.textContent = dateStr;
                if (hp) hp.textContent = val.toFixed(2) + 'x';
                if (hr) {
                    hr.textContent = '-';
                    hr.style.color = '';
                }
            }
        }

        svgEl.addEventListener('mousemove', function(e) { updatePeCrosshair(e.clientX); });
        svgEl.addEventListener('mouseleave', function() {
            ['.pe-line-x', '.pe-line-y', '.pe-dot', '.pe-date-tag', '.pe-val-tag'].forEach(function(sel) {
                const el = svgEl.querySelector(sel);
                if (el) el.style.display = 'none';
            });
            const cardBox = svgEl.closest('.bottom-card');
            if (cardBox) {
                const cl = cardBox.querySelector('.card-company-line');
                if (cl) cl.textContent = cl.getAttribute('data-default-name') || '';
                const hd = cardBox.querySelector('.stat-hover-date');
                const hp = cardBox.querySelector('.stat-hover-price');
                const hr = cardBox.querySelector('.stat-hover-ret');
                if (hd) hd.textContent = '-';
                if (hp) hp.textContent = '-';
                if (hr) {
                    hr.textContent = '-';
                    hr.style.color = '';
                }
            }
        });
        svgEl.addEventListener('touchstart', function(e) {
            if (e.touches.length > 0) updatePeCrosshair(e.touches[0].clientX);
        }, { passive: true });
        svgEl.addEventListener('touchmove', function(e) {
            if (e.touches.length > 0) updatePeCrosshair(e.touches[0].clientX);
        }, { passive: true });
    });
});

function closeSidePopup() {
    document.getElementById('sideSparklinePopup').style.display = 'none';
}

window.addEventListener('click', function(e) {
    const popup = document.getElementById('sideSparklinePopup');
    if (popup && popup.style.display === 'block' && !popup.contains(e.target)) {
        popup.style.display = 'none';
    }
});
</script>
""".replace("__STOCK_DATA_JSON__", stock_data_js)

html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Jacob's Stock Dashboard — {today.strftime('%Y-%m-%d')}</title>
    <style>{css_block}</style>
</head>
<body>
<div class="container">
    <header>
        <div>
            <h1>📈 Jacob's Stock Watchlist &amp; Technical Dashboard</h1>
            <div class="header-meta" style="margin-top:4px;">
                <span class="timestamp-banner">🕒 Generated: {generation_timestamp_str}</span>
                <span style="color:var(--text-muted); font-size:0.68rem;">{total_tracked} Tickers Tracked | Click any row/cell for 6-Month Sparkline</span>
            </div>
        </div>
        <div class="speed-dial-card" title="Percentage of watched stocks trading above 50% of their 52-week range">
            <div class="speed-dial-container">
                <div class="speed-dial-arc"></div>
                <div class="speed-dial-needle" style="transform: rotate({needle_rotation:.1f}deg);"></div>
                <div class="speed-dial-pin"></div>
            </div>
            <div class="speed-dial-info">
                <span style="color:var(--text-muted); font-size:0.62rem;">MARKET HOTNESS (&gt;50% 52W)</span>
                <span style="font-size:0.82rem; color:var(--text-main);">{hotness_pct:.1f}% ({above_50_count}/{total_tracked})</span>
                <span style="color:var(--accent-yellow); font-size:0.66rem;">{hotness_status}</span>
            </div>
        </div>
    </header>

    <div class="legend-bar">
        <span class="legend-item"><span class="dot-cyan"></span> Live Price</span>
        <span class="legend-item"><span class="bar-orange"></span> Support (50D MA -2%)</span>
        <span class="legend-item"><span class="diamond-yellow"></span> 50D MA</span>
        <span class="legend-item"><span class="square-red"></span> 200D MA</span>
        <span class="legend-item"><span class="line-grid"></span> 33% / 66% Channel Grids</span>
    </div>

    <!-- Section 1: Technical Watchlist -->
    <div class="section-title">📊 Technical Watchlist (Sorted by 52W Channel Position)</div>
    <div class="dual-grid-wrapper">
        <div class="grid-column">
            <table>{table_header_html}<tbody>{rows_left}</tbody></table>
        </div>
        <div class="grid-column">
            <table>{table_header_html}<tbody>{rows_right}</tbody></table>
        </div>
    </div>

    <!-- Section 2: Significant Movers & Quarterly Results -->
    <div class="dual-grid-wrapper">
        <div class="grid-column">
            <div class="section-title" style="padding:4px 6px 2px;">🚀 Significant Movers (Z-Score Weighted: 50% 1D / 30% 10D / 20% 30D)</div>
            <table>{movers_header_html}<tbody>{movers_rows}</tbody></table>
        </div>
        <div class="grid-column">
            <div class="section-title" style="padding:4px 6px 2px;">📅 Quarterly Results Schedule (-30d to +180d)</div>
            <table>{earnings_header_html}<tbody>{earnings_rows}</tbody></table>
        </div>
    </div>

    <!-- Section 3: Company News -->
    <div class="section-title">📰 Recent Company News (Past 7 Days)</div>
    <div class="grid-column" style="margin-bottom:10px;">
        <table>{news_header_html}<tbody>{news_rows}</tbody></table>
    </div>

    <!-- Section 4: Master Tables -->
    <div class="dual-grid-wrapper">
        <div class="grid-column">
            <div class="section-title" style="padding:4px 6px 2px;">📋 Master Watchlist (Sorted by Ticker)</div>
            <table>{master_header_html}<tbody>{master_ticker_rows}</tbody></table>
        </div>
        <div class="grid-column">
            <div class="section-title" style="padding:4px 6px 2px;">🏷️ Master Watchlist (Sorted by Industry)</div>
            <table>{master_header_html}<tbody>{master_industry_rows}</tbody></table>
        </div>
    </div>

    <!-- Section 5: Industry-Grouped Square Chart + Stats Table + 6M P/E Chart Grid -->
    <div class="section-title" style="margin-top:14px; justify-content:space-between; flex-wrap:wrap; gap:8px;">
        <span>🏭 Industry-Grouped 6-Month Price, Stats &amp; 6M P/E History (Synchronized Group Crosshairs)</span>
        <span style="font-size:0.68rem; font-weight:normal; color:var(--text-muted); background:var(--bg-card); padding:3px 8px; border-radius:4px; border:1px solid var(--border-color);">
            <span style="color:var(--accent-yellow); font-weight:bold;">-- -</span> Yellow Dotted Line: 30D Moving Avg &nbsp;|&nbsp;
            <span style="color:#c084fc; font-weight:bold;">—</span> Purple Line: 6M P/E Ratio &nbsp;|&nbsp;
            <span style="color:#4ade80; font-weight:bold;">Green Header:</span> &ge;-5% Peak or Group Leader
        </span>
    </div>
    {industry_grid_html}
</div>

<!-- Floating Sparkline Popup (Square Chart + Right-Side Stats Table) -->
<div id="sideSparklinePopup" onclick="event.stopPropagation();">
    <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:4px;">
        <div style="min-width:0;">
            <div id="popTicker" style="font-size:0.92rem; font-weight:bold; color:var(--accent-cyan);"></div>
            <div id="popIndustry" style="font-size:0.68rem; color:var(--text-muted);"></div>
        </div>
        <button type="button" onclick="closeSidePopup()" style="background:transparent; border:1px solid var(--border-color); color:var(--text-main); border-radius:4px; padding:2px 6px; cursor:pointer;">✕</button>
    </div>

    <div id="popHoverTip" style="font-size:0.68rem; font-family:monospace; color:var(--text-main); background:var(--bg-dark); border:1px solid var(--border-color); border-radius:4px; padding:4px 6px; margin-bottom:6px;">Hover or Tap chart for price &amp; date</div>

    <div class="chart-stats-row">
        <div class="chart-col">
            <div class="square-chart-wrap">
                <svg id="popSvg" viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" style="display:block; cursor:crosshair; touch-action:none;">
                    <line x1="0" y1="50" x2="200" y2="50" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,2"/>
                    <line x1="0" y1="100" x2="200" y2="100" stroke="rgba(255,255,255,0.20)" stroke-dasharray="2,2"/>
                    <line x1="0" y1="150" x2="200" y2="150" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,2"/>
                    <g id="popMonthLines"></g>
                    <line id="popBaseLine" x1="0" y1="100" x2="200" y2="100" stroke="rgba(255,255,255,0.28)" stroke-dasharray="3,3"/>
                    <polyline id="popMAPolyline" fill="none" stroke="rgba(250,204,21,0.75)" stroke-width="1.5" stroke-dasharray="3,2" points=""/>
                    <polyline id="popPolyline" fill="none" stroke="#22c55e" stroke-width="2" points=""/>
                    <line id="hoverLineX" x1="0" y1="0" x2="0" y2="200" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" style="display:none;"/>
                    <line id="hoverLineY" x1="0" y1="0" x2="200" y2="0" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" style="display:none;"/>
                    <circle id="hoverDot" cx="0" cy="0" r="3.5" fill="var(--accent-cyan)" stroke="#fff" stroke-width="1" style="display:none;"/>
                </svg>
            </div>
            <div class="chart-date-axis">
                <span id="labelStart"></span>
                <span id="labelMidDate"></span>
                <span id="labelEnd"></span>
            </div>
        </div>

        <table class="stats-table">
            <tbody id="popStatsBody">
                <tr class="row-hl"><th>Price</th><td id="popStatPrice"></td></tr>
                <tr><th>52W Pos</th><td id="popStatPct" class="stats-val-52w"></td></tr>
                <tr><th>Vol Ratio</th><td id="popStatVol"></td></tr>
                <tr class="row-hl"><th>6M High</th><td id="popStatMax" class="stats-val-high"></td></tr>
                <tr><th>6M Mid</th><td id="popStatMid"></td></tr>
                <tr class="row-hl"><th>6M Low</th><td id="popStatMin" class="stats-val-low"></td></tr>
                <tr><th>1M Ret</th><td id="popStat1m"></td></tr>
                <tr><th>3M Ret</th><td id="popStat3m"></td></tr>
                <tr><th>6M Ret</th><td id="popStat6m"></td></tr>
                <tr><th>Peak &rarr; Curr</th><td id="popStatPeak"></td></tr>
            </tbody>
        </table>
    </div>

    <div id="popImportance" style="font-size:0.65rem; color:var(--text-muted); margin-top:6px; padding-top:5px; border-top:1px solid rgba(255,255,255,0.08); line-height:1.3;"></div>
    <div style="margin-top:6px; text-align:right;">
        <a id="popYahooLink" href="#" target="_blank" rel="noopener noreferrer" style="color:var(--accent-cyan); font-size:0.68rem; font-weight:bold; text-decoration:none;">Open on Yahoo Finance ↗</a>
    </div>
</div>

{js_block}
</body>
</html>
"""

# ==========================================
# 💾 SAVE, MIRROR INDEX.HTML, GIT PUSH & OPEN
# ==========================================
script_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
filename = f"JacobsStockDashboard.{today.strftime('%Y.%m.%d')}.html"
output_path = os.path.join(script_dir, filename)
index_path = os.path.join(script_dir, "index.html")

with open(output_path, "w", encoding="utf-8") as f:
    f.write(html_content)

shutil.copyfile(output_path, index_path)
print(f"\n🌐 Dashboard saved to: {output_path}")
print(f"🔁 Mirrored to: {index_path}")
print(f"⏱️ Timestamp included: {generation_timestamp_str}")

# Auto-commit and push dashboard HTML to GitHub (main branch)
try:
    print("\n🔄 Syncing and pushing dashboard to GitHub...")
    subprocess.run(["git", "add", output_path, index_path], cwd=script_dir, check=True)
    diff_check = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=script_dir)
    if diff_check.returncode != 0:
        commit_message = f"Auto-update stock dashboard for {today.strftime('%b %d, %Y')}"
        subprocess.run(["git", "commit", "-m", commit_message], cwd=script_dir, check=True)
        subprocess.run(["git", "push", "origin", "main"], cwd=script_dir, check=True)
        print("🚀 Successfully pushed files to GitHub!")
    else:
        print("ℹ️ No staged changes to commit.")
except Exception as e:
    print(f"⚠️ Git auto-push skipped or failed: {e}")

is_ci = os.getenv("GITHUB_ACTIONS") == "true" or os.getenv("CI") == "true"
has_display = bool(
    os.name == "nt"
    or sys.platform == "darwin"
    or os.environ.get("DISPLAY")
    or os.environ.get("WAYLAND_DISPLAY")
)

if not is_ci and has_display:
    webbrowser.open(f"file://{os.path.abspath(output_path)}")
else:
    print("ℹ️ Headless/CI environment detected — skipping browser launch.")

print("\n🎉 ALL TASKS COMPLETE!")
