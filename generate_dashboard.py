#####################################################################
#### Back end generator for Jacob's Stock Dashboard              ####
#####################################################################
import os, time, math, html, json, shutil, datetime, webbrowser, statistics, subprocess, requests
from zoneinfo import ZoneInfo

# ==========================================
# 🔑 FINNHUB API KEY & CUSTOM INDUSTRY MAPPINGS
# ==========================================
API_KEY = os.getenv("FINNHUB_API_KEY")
if not API_KEY:
    raise RuntimeError(
        "Missing FINNHUB_API_KEY environment variable. "
        "Export it locally or configure it as a GitHub Actions secret before running."
    )

try:
    NY_TZ = ZoneInfo("America/New_York")
except Exception:
    print("⚠️ Note: Install 'tzdata' (pip install tzdata) for accurate US Eastern DST handling.")
    NY_TZ = datetime.timezone(datetime.timedelta(hours=-5))

CUSTOM_INDUSTRY_MAP = {
    "REGN": "Biotech And Healthcare", "ISRG": "Biotech And Healthcare", "LLY": "Biotech And Healthcare", "VRTX": "Biotech And Healthcare",
    "JPM": "Financial Services", "V": "Financial Services", "BLK": "Financial Services", "COIN": "Financial Services", "GS": "Financial Services", "AXP": "Financial Services",
    "BE": "Engineering And Chips", "ETN": "Engineering And Chips", "GEV": "Engineering And Chips", "GLW": "Engineering And Chips", "CAT": "Engineering And Chips", "ANET": "Engineering And Chips", "VRT": "Engineering And Chips", "MRVL": "Engineering And Chips",
    "TSM": "Semiconductors",
    "AAPL": "Big Guys", "AMZN": "Big Guys", "MSFT": "Big Guys", "GOOGL": "Big Guys",
    "COST": "Consumer", "SPOT": "Consumer", "NFLX": "Consumer"
}

tickers = [
    "AAPL", "AMZN", "ANET", "AVGO", "AXON", "AXP", "BA", "BE", "BLK", "CAT", "COIN",
    "COST", "CRWD", "DDOG", "ETN", "GEV", "GLW", "GOOGL", "GS", "ISRG", "JPM",
    "LLY", "MRVL", "MSFT", "MU", "NFLX", "NVDA", "PLTR", "REGN", "SNOW", "SPOT",
    "TSM", "V", "VRT", "VRTX"
]

print("🚀 Starting Data Fetch (Jacob's Stock Dashboard - Patched & Hardened)...")

session = requests.Session()
YAHOO_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
FINNHUB_MIN_INTERVAL = 1.05  # Stay strictly under Finnhub's 60 calls/min free-tier limit
_last_finnhub_call = 0.0

def esc(val):
    return html.escape("" if val is None else str(val), quote=True)

def safe_url(url):
    if not isinstance(url, str):
        return "#"
    u = url.strip()
    if u.startswith("https://") or u.startswith("http://"):
        return html.escape(u, quote=True)
    return "#"

def is_valid_num(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)

def parse_iso_date(date_str):
    if not date_str or not isinstance(date_str, str):
        return None
    try:
        return datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return None

def safe_api_get(url, retries=3, delay=2, extra_headers=None, rate_limit_finnhub=False):
    global _last_finnhub_call
    for attempt in range(retries):
        try:
            if rate_limit_finnhub:
                elapsed = time.monotonic() - _last_finnhub_call
                if elapsed < FINNHUB_MIN_INTERVAL:
                    time.sleep(FINNHUB_MIN_INTERVAL - elapsed)
                _last_finnhub_call = time.monotonic()

            res = session.get(url, headers=extra_headers or {}, timeout=15)
            if res.status_code == 200:
                data = res.json()
                if isinstance(data, dict) and data.get("error"):
                    time.sleep(delay * (attempt + 1))
                    continue
                return data
            elif res.status_code == 429:
                retry_after = res.headers.get("Retry-After")
                try:
                    wait_s = max(float(retry_after), delay) if retry_after else delay * (attempt + 1)
                except ValueError:
                    wait_s = delay * (attempt + 1)
                time.sleep(wait_s)
            elif res.status_code == 403:
                time.sleep(delay * (attempt + 1))
            else:
                time.sleep(1)
        except Exception:
            time.sleep(1)
    return {}

def get_historical_data_yahoo(symbol, current_price, quote_ts=None):
    ret_10d = ret_30d = ret_3m = ret_6mo = 0.0
    p_10d = p_30d = p_3m = 0.0
    vol_ratio = 1.0
    ts_1y, closes_1y, lows_1y, highs_1y, vols_1y = [], [], [], [], []
    ts_6m, closes_6m, dates_6m, ma30_6m = [], [], [], []
    low52_yf = high52_yf = ma50_yf = ma200_yf = None

    try:
        yf_url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d"
        res = safe_api_get(yf_url, retries=2, delay=1.5, extra_headers=YAHOO_HEADERS)
        result = res.get("chart", {}).get("result", []) if isinstance(res, dict) else []
        if result:
            raw_ts = result[0].get("timestamp") or []
            quote = (result[0].get("indicators", {}).get("quote") or [{}])[0]
            raw_closes = quote.get("close") or []
            raw_lows = quote.get("low") or []
            raw_highs = quote.get("high") or []
            raw_vols = quote.get("volume") or []

            # Keep timestamps, closes, highs, lows, and volumes strictly aligned per bar
            for i, ts in enumerate(raw_ts):
                c = raw_closes[i] if i < len(raw_closes) else None
                if not is_valid_num(ts) or not is_valid_num(c) or c <= 0:
                    continue
                lo = raw_lows[i] if i < len(raw_lows) else None
                hi = raw_highs[i] if i < len(raw_highs) else None
                v = raw_vols[i] if i < len(raw_vols) else None

                ts_1y.append(int(ts))
                closes_1y.append(float(c))
                lows_1y.append(float(lo) if is_valid_num(lo) and lo > 0 else float(c))
                highs_1y.append(float(hi) if is_valid_num(hi) and hi > 0 else float(c))
                vols_1y.append(float(v) if is_valid_num(v) and v >= 0 else None)

            # Sync latest Finnhub quote by NY calendar date without creating duplicate same-day or weekend bars
            if closes_1y and is_valid_num(current_price) and current_price > 0:
                last_bar_date = datetime.datetime.fromtimestamp(ts_1y[-1], tz=NY_TZ).date()
                if is_valid_num(quote_ts) and quote_ts > 0:
                    q_ts = int(quote_ts)
                    q_date = datetime.datetime.fromtimestamp(q_ts, tz=NY_TZ).date()
                else:
                    now_ny = datetime.datetime.now(NY_TZ)
                    q_ts = int(now_ny.timestamp())
                    q_date = now_ny.date()

                if q_date == last_bar_date:
                    closes_1y[-1] = float(current_price)
                    lows_1y[-1] = min(lows_1y[-1], float(current_price))
                    highs_1y[-1] = max(highs_1y[-1], float(current_price))
                elif q_date > last_bar_date and q_date.weekday() < 5:
                    ts_1y.append(q_ts)
                    closes_1y.append(float(current_price))
                    lows_1y.append(float(current_price))
                    highs_1y.append(float(current_price))
                    vols_1y.append(None)

            # True USD 52W & Moving Average values derived from 1y Yahoo history
            if lows_1y:
                low52_yf = min(lows_1y)
            if highs_1y:
                high52_yf = max(highs_1y)
            if len(closes_1y) >= 50:
                ma50_yf = statistics.mean(closes_1y[-50:])
            if len(closes_1y) >= 200:
                ma200_yf = statistics.mean(closes_1y[-200:])

            # Precompute 30D MA across the full 1y series so early 6M chart points have no ramp-up bias
            ma30_all = [
                statistics.mean(closes_1y[max(0, i - 29): i + 1])
                for i in range(len(closes_1y))
            ]

            # Slice the trailing 6 calendar months for sparklines & returns
            cutoff_6mo = datetime.datetime.now(NY_TZ).date() - datetime.timedelta(days=183)
            slice_idx = 0
            for i, ts in enumerate(ts_1y):
                if datetime.datetime.fromtimestamp(ts, tz=NY_TZ).date() >= cutoff_6mo:
                    slice_idx = i
                    break

            if len(closes_1y) - slice_idx < 2:
                slice_idx = 0

            ts_6m = ts_1y[slice_idx:]
            closes_6m = closes_1y[slice_idx:]
            ma30_6m = ma30_all[slice_idx:]
            dates_6m = [
                datetime.datetime.fromtimestamp(ts, tz=NY_TZ).strftime("%b %d, %Y")
                for ts in ts_6m
            ]

            if closes_6m:
                p_10d = closes_6m[-11] if len(closes_6m) >= 11 else closes_6m[0]
                if p_10d > 0:
                    ret_10d = ((current_price - p_10d) / p_10d) * 100.0

                p_30d = closes_6m[-21] if len(closes_6m) >= 21 else closes_6m[0]
                if p_30d > 0:
                    ret_30d = ((current_price - p_30d) / p_30d) * 100.0

                p_3m = closes_6m[-63] if len(closes_6m) >= 63 else closes_6m[0]
                if p_3m > 0:
                    ret_3m = ((current_price - p_3m) / p_3m) * 100.0

                p_6mo = closes_6m[0]
                if p_6mo > 0:
                    ret_6mo = ((current_price - p_6mo) / p_6mo) * 100.0

            # Exclude today's volume from its own trailing 20-day baseline average
            valid_vols = [v for v in vols_1y if v is not None and v > 0]
            if len(valid_vols) >= 6:
                today_vol = valid_vols[-1]
                baseline_vols = valid_vols[-21:-1] if len(valid_vols) >= 21 else valid_vols[:-1]
                avg_vol = statistics.mean(baseline_vols) if baseline_vols else 0.0
                if avg_vol > 0:
                    vol_ratio = round(today_vol / avg_vol, 1)
    except Exception:
        pass

    return (
        ret_10d, p_10d, ret_30d, p_30d, ret_3m, p_3m, ret_6mo, vol_ratio,
        ts_1y, closes_1y, low52_yf, high52_yf, ma50_yf, ma200_yf,
        ts_6m, closes_6m, dates_6m, ma30_6m
    )

def get_earnings_move(earn_date_str, hour_timing, est_today, timestamps, closes):
    earn_date = parse_iso_date(earn_date_str)
    if earn_date is None or earn_date > est_today or not timestamps or not closes:
        return 0.0, False
    try:
        bar_dates = [datetime.datetime.fromtimestamp(ts, tz=NY_TZ).date() for ts in timestamps]
        closest_idx = min(range(len(bar_dates)), key=lambda i: abs((bar_dates[i] - earn_date).days))
        if abs((bar_dates[closest_idx] - earn_date).days) > 5:
            return 0.0, False

        if hour_timing == "AMC":
            if closest_idx + 1 >= len(closes):
                return 0.0, False
            p_before, p_after = closes[closest_idx], closes[closest_idx + 1]
        else:
            if closest_idx - 1 < 0:
                return 0.0, False
            p_before, p_after = closes[closest_idx - 1], closes[closest_idx]

        if is_valid_num(p_before) and is_valid_num(p_after) and p_before > 0:
            return round(((p_after - p_before) / p_before) * 100.0, 2), True
    except Exception:
        pass
    return 0.0, False

data_list, earnings_list, movers_list, master_list, news_list = [], [], [], [], []
stock_data_map = {}

now = datetime.datetime.now(NY_TZ)
generation_timestamp_str = now.strftime("%b %d, %Y at %H:%M:%S %Z")
today = now.date()
past_week_str = (today - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
today_str = today.strftime("%Y-%m-%d")
future_str = (today + datetime.timedelta(days=120)).strftime("%Y-%m-%d")

for idx, symbol in enumerate(tickers, 1):
    try:
        quote_url = f"https://finnhub.io/api/v1/quote?symbol={symbol}&token={API_KEY}"
        quote_res = safe_api_get(quote_url, retries=3, delay=5, rate_limit_finnhub=True)
        last_price = float(quote_res.get("c") or 0.0) if isinstance(quote_res, dict) else 0.0
        daily_return_pct = float(quote_res.get("dp") or 0.0) if isinstance(quote_res, dict) else 0.0
        quote_ts = quote_res.get("t") if isinstance(quote_res, dict) else None

        if not is_valid_num(last_price) or last_price <= 0:
            print(f"[{idx}/{len(tickers)}] ⚠️ Skipping {symbol}: invalid/empty quote")
            continue

        profile_url = f"https://finnhub.io/api/v1/stock/profile2?symbol={symbol}&token={API_KEY}"
        profile_res = safe_api_get(profile_url, retries=3, delay=5, rate_limit_finnhub=True)
        comp_name = (profile_res.get("name") or symbol) if isinstance(profile_res, dict) else symbol
        default_ind = (profile_res.get("finnhubIndustry") or "General Financial") if isinstance(profile_res, dict) else "General Financial"
        comp_industry = CUSTOM_INDUSTRY_MAP.get(symbol, default_ind).title()
        mkt_cap = profile_res.get("marketCapitalization", 0) if isinstance(profile_res, dict) else 0
        mkt_cap_str = f"${mkt_cap:,.0f}M" if is_valid_num(mkt_cap) and mkt_cap > 0 else "N/A"

        (
            return_10d_pct, price_10d, return_30d_pct, price_30d, return_3m_pct, price_3m,
            return_6mo_pct, vol_ratio, ts_1y, closes_1y, low52_yf, high52_yf, ma50_yf, ma200_yf,
            ts_6m, closes_6m, dates_6m, ma30_6m
        ) = get_historical_data_yahoo(symbol, last_price, quote_ts=quote_ts)

        # Fallback to Finnhub metrics only if Yahoo 1y data is missing any 52W / MA figure
        metrics = {}
        if low52_yf is None or high52_yf is None or ma50_yf is None or ma200_yf is None:
            metric_url = f"https://finnhub.io/api/v1/stock/metric?symbol={symbol}&metric=all&token={API_KEY}"
            metric_res = safe_api_get(metric_url, retries=3, delay=5, rate_limit_finnhub=True)
            metrics = metric_res.get("metric", {}) if isinstance(metric_res, dict) else {}

        fb_low52 = metrics.get("52WeekLow")
        fb_high52 = metrics.get("52WeekHigh")
        fb_ma50 = metrics.get("50DayMovingAverage")
        fb_ma200 = metrics.get("200DayMovingAverage")

        low52 = low52_yf if is_valid_num(low52_yf) else (float(fb_low52) if is_valid_num(fb_low52) else last_price * 0.70)
        high52 = high52_yf if is_valid_num(high52_yf) else (float(fb_high52) if is_valid_num(fb_high52) else last_price * 1.25)
        ma50 = ma50_yf if is_valid_num(ma50_yf) else (float(fb_ma50) if is_valid_num(fb_ma50) else last_price * 0.95)
        ma200 = ma200_yf if is_valid_num(ma200_yf) else (float(fb_ma200) if is_valid_num(fb_ma200) else last_price * 0.88)
        supp = ma50 * 0.98

        pct_range = max(0.0, min(100.0, ((last_price - low52) / (high52 - low52)) * 100.0)) if high52 > low52 else 50.0

        svg_points = ""
        ma30_svg_points = ""
        p_max = p_mid = p_min = round(last_price, 2)
        d_start, d_mid, d_end = "Start", "Mid", "End"
        is_pos = False
        start_y_pct = 50.0
        importance_notes = []
        month_end_x_coords = []
        ret_peak_curr_pct = 0.0

        if closes_6m and len(closes_6m) > 1:
            width, height = 320.0, 110.0
            min_c = min(closes_6m)
            max_c = max(closes_6m)
            min_idx = closes_6m.index(min_c)
            max_idx = closes_6m.index(max_c)

            if max_c > 0:
                ret_peak_curr_pct = ((last_price - max_c) / max_c) * 100.0

            if ts_6m and len(ts_6m) == len(closes_6m):
                d_start = datetime.datetime.fromtimestamp(ts_6m[0], tz=NY_TZ).strftime("%b %d")
                d_mid = datetime.datetime.fromtimestamp(ts_6m[len(ts_6m) // 2], tz=NY_TZ).strftime("%b %d")
                d_end = datetime.datetime.fromtimestamp(ts_6m[-1], tz=NY_TZ).strftime("%b %d")

                prev_month = None
                denom = max(1, len(closes_6m) - 1)
                for idx_t, ts in enumerate(ts_6m):
                    dt = datetime.datetime.fromtimestamp(ts, tz=NY_TZ)
                    if prev_month is not None and dt.month != prev_month:
                        x_pos = (idx_t / denom) * width
                        month_end_x_coords.append(round(x_pos, 1))
                    prev_month = dt.month

                low_date = datetime.datetime.fromtimestamp(ts_6m[min_idx], tz=NY_TZ).strftime("%b %d")
                high_date = datetime.datetime.fromtimestamp(ts_6m[max_idx], tz=NY_TZ).strftime("%b %d")
                importance_notes.append(f"📉 Trough: ${min_c:,.2f} ({low_date})")
                importance_notes.append(f"📈 Peak: ${max_c:,.2f} ({high_date})")

            is_pos = closes_6m[-1] > closes_6m[0]

            denom = max(1, len(closes_6m) - 1)
            if max_c == min_c:
                start_y_pct = 50.0
                pts = [f"{(i / denom) * width:.1f},{height / 2.0:.1f}" for i in range(len(closes_6m))]
                ma_pts = list(pts)
            else:
                c_range = max_c - min_c
                start_y_pct = ((closes_6m[0] - min_c) / c_range) * 100.0
                pts = []
                ma_pts = []
                for i, val in enumerate(closes_6m):
                    x = (i / denom) * width
                    y = height - ((val - min_c) / c_range) * (height - 20.0) - 10.0
                    pts.append(f"{x:.1f},{y:.1f}")
                    ma_val = ma30_6m[i]
                    y_ma = height - ((ma_val - min_c) / c_range) * (height - 20.0) - 10.0
                    ma_pts.append(f"{x:.1f},{y_ma:.1f}")

            svg_points = " ".join(pts)
            ma30_svg_points = " ".join(ma_pts)
            p_max = round(max_c, 2)
            p_mid = round((max_c + min_c) / 2.0, 2)
            p_min = round(min_c, 2)

            importance_notes.append(f"⚡ Peak->Curr: {ret_peak_curr_pct:+.2f}%")
            importance_notes.append(f"⚡ 6M: {return_6mo_pct:+.2f}%")

        notes_str = " | ".join(importance_notes) if importance_notes else "No 6M chart history available"

        stock_item = {
            "ticker": symbol, "name": comp_name, "industry": comp_industry,
            "last": round(last_price, 2), "price": round(last_price, 2), "supp": round(supp, 2),
            "ma50": round(ma50, 2), "ma200": round(ma200, 2), "low52": round(low52, 2),
            "high52": round(high52, 2), "pct": round(pct_range, 1), "mkt_cap": mkt_cap_str,
            "vol_ratio": vol_ratio, "svg_points": svg_points, "ma30_svg_points": ma30_svg_points,
            "p_max": p_max, "p_mid": p_mid, "p_min": p_min,
            "d_start": d_start, "d_mid": d_mid, "d_end": d_end,
            "is_pos": is_pos, "start_y_pct": round(start_y_pct, 2),
            "ret_1m": round(return_30d_pct, 2), "ret_3m": round(return_3m_pct, 2),
            "ret_6mo": round(return_6mo_pct, 2), "ret_peak_curr": round(ret_peak_curr_pct, 2),
            "importance_notes": notes_str, "month_ends": month_end_x_coords
        }

        stock_data_map[symbol] = {
            "ticker": symbol, "name": comp_name, "industry": comp_industry,
            "price": round(last_price, 2), "pct": round(pct_range, 1), "vol_ratio": vol_ratio,
            "svg_points": svg_points, "ma30_svg_points": ma30_svg_points,
            "p_max": p_max, "p_mid": p_mid, "p_min": p_min,
            "d_start": d_start, "d_mid": d_mid, "d_end": d_end,
            "is_pos": is_pos, "start_y_pct": round(start_y_pct, 2),
            "ret_1m": round(return_30d_pct, 2), "ret_3m": round(return_3m_pct, 2),
            "ret_6mo": round(return_6mo_pct, 2), "ret_peak_curr": round(ret_peak_curr_pct, 2),
            "importance_notes": notes_str, "month_ends": month_end_x_coords,
            "closes": closes_6m, "dates": dates_6m
        }

        data_list.append(stock_item)
        master_list.append(stock_item)

        earn_url = f"https://finnhub.io/api/v1/calendar/earnings?from={past_week_str}&to={future_str}&symbol={symbol}&token={API_KEY}"
        earn_res = safe_api_get(earn_url, retries=3, delay=5, rate_limit_finnhub=True)
        raw_earn_cal = earn_res.get("earningsCalendar", []) if isinstance(earn_res, dict) else []
        earn_cal = [e for e in raw_earn_cal if isinstance(e, dict)]

        if earn_cal:
            earn_cal.sort(key=lambda x: x.get("date") or "9999-99-99")
            next_earn = next((e for e in earn_cal if (e.get("date") or "") >= past_week_str), earn_cal[0])
            earn_date_str = next_earn.get("date") or "N/A"
            earn_date_obj = parse_iso_date(earn_date_str)
            eps_est = next_earn.get("epsEstimate")
            eps_act = next_earn.get("epsActual")
            hour_raw = (next_earn.get("hour") or "").upper()
            timing = "Before Open" if hour_raw == "BMO" else ("After Close" if hour_raw == "AMC" else "TBD")

            # Reuse already-fetched 1y Yahoo history (zero extra HTTP call)
            earn_move, has_moved = get_earnings_move(earn_date_str, hour_raw, today, ts_1y, closes_1y)
            if has_moved:
                move_cls = "badge-pos" if earn_move > 0 else ("badge-neg" if earn_move < 0 else "badge-neutral")
                earn_move_badge = f'<span class="return-badge {move_cls}">{earn_move:+.2f}%</span>'
            else:
                earn_move_badge = '<span style="color:var(--text-muted);">-</span>'

            if is_valid_num(eps_act) or (earn_date_obj is not None and earn_date_obj < today):
                status_class, status_text = "badge-reported", "Reported"
                if is_valid_num(eps_act):
                    eps_str = f"${eps_act:.2f}"
                elif is_valid_num(eps_est):
                    eps_str = f"${eps_est:.2f} (Est.)"
                else:
                    eps_str = "N/A"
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
                        status_class, status_text = "badge-upcoming", "Today"
                    elif days_away == 1:
                        status_class, status_text = "badge-upcoming", "1 day left"
                    else:
                        status_class, status_text = "badge-upcoming", f"{days_away} days left"
                elif earn_date_obj.year == next_year and earn_date_obj.month == next_month:
                    status_class, status_text = "badge-next-month", "Next Month"
                elif earn_date_obj.year == after_year and earn_date_obj.month == after_month:
                    status_class, status_text = "badge-month-after", "Month After"
                else:
                    status_class, status_text = "badge-unconfirmed", "Unconfirmed Est."
                eps_str = f"${eps_est:.2f}" if is_valid_num(eps_est) else "N/A"
            else:
                status_class, status_text, eps_str = "badge-unconfirmed", "Unconfirmed Est.", "N/A"

            earnings_list.append({
                "ticker": symbol, "date": earn_date_str, "eps_est": eps_str, "timing": timing,
                "status_class": status_class, "status_text": status_text,
                "price": round(last_price, 2), "earn_move": earn_move_badge
            })
        else:
            earnings_list.append({
                "ticker": symbol, "date": "TBD / Next Qtr", "eps_est": "N/A", "timing": "TBD",
                "status_class": "badge-unconfirmed", "status_text": "Unconfirmed Est.",
                "price": round(last_price, 2), "earn_move": '<span style="color:var(--text-muted);">-</span>'
            })

        news_url = f"https://finnhub.io/api/v1/company-news?symbol={symbol}&from={past_week_str}&to={today_str}&token={API_KEY}"
        news_res = safe_api_get(news_url, retries=3, delay=5, rate_limit_finnhub=True)
        if isinstance(news_res, list) and len(news_res) > 0:
            valid_news = [n for n in news_res if isinstance(n, dict)]
            if valid_news:
                valid_news.sort(key=lambda x: x.get("datetime") or 0, reverse=True)
                top_item = valid_news[0]
                dt_stamp = top_item.get("datetime")
                date_formatted = (
                    datetime.datetime.fromtimestamp(dt_stamp, tz=NY_TZ).strftime("%b %d, %H:%M")
                    if is_valid_num(dt_stamp) and dt_stamp > 0 else "Recent"
                )
                news_list.append({
                    "ticker": symbol,
                    "headline": top_item.get("headline") or "No Headline",
                    "source": top_item.get("source") or "News",
                    "url": top_item.get("url") or "#",
                    "date": date_formatted
                })

        if abs(daily_return_pct) >= 3.0 or abs(return_10d_pct) >= 5.0 or abs(return_30d_pct) >= 8.0 or vol_ratio >= 1.5:
            movers_list.append({
                "ticker": symbol, "price": round(last_price, 2), "daily_return": round(daily_return_pct, 2),
                "return_10d": round(return_10d_pct, 2), "price_10d": round(price_10d, 2),
                "return_30d": round(return_30d_pct, 2), "price_30d": round(price_30d, 2),
                "vol_ratio": vol_ratio
            })

        print(f"[{idx}/{len(tickers)}] ✅ Loaded {symbol}: ${last_price:.2f} [{comp_industry}]")
    except Exception as e:
        print(f"Error processing {symbol}: {e}")

total_tracked = len(data_list)
above_50_count = sum(1 for item in data_list if item["pct"] > 50.0)
hotness_pct = (above_50_count / total_tracked * 100.0) if total_tracked > 0 else 0.0
needle_rotation = -90.0 + (hotness_pct / 100.0) * 180.0

if hotness_pct >= 70:
    hotness_status = "🔥 Overheated / Bullish"
elif hotness_pct >= 50:
    hotness_status = "⚡ Strong Momentum"
elif hotness_pct >= 30:
    hotness_status = "⚖️ Neutral / Balanced"
else:
    hotness_status = "❄️ Oversold / Bearish"

if movers_list:
    r1d_vals = [m["daily_return"] for m in movers_list]
    r10d_vals = [m["return_10d"] for m in movers_list]
    r30d_vals = [m["return_30d"] for m in movers_list]

    mean_1d = statistics.mean(r1d_vals)
    mean_10d = statistics.mean(r10d_vals)
    mean_30d = statistics.mean(r30d_vals)
    std_1d = (statistics.stdev(r1d_vals) if len(r1d_vals) > 1 else 0.0) or 1.0
    std_10d = (statistics.stdev(r10d_vals) if len(r10d_vals) > 1 else 0.0) or 1.0
    std_30d = (statistics.stdev(r30d_vals) if len(r30d_vals) > 1 else 0.0) or 1.0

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

def build_watchlist_rows(items):
    rows = ""
    for item in items:
        calc_pct = lambda val: max(0.0, min(100.0, ((val - item["low52"]) / (item["high52"] - item["low52"])) * 100.0)) if item["high52"] > item["low52"] else 50.0
        p_last = calc_pct(item["last"])
        p_supp = calc_pct(item["supp"])
        p_ma50 = calc_pct(item["ma50"])
        p_ma200 = calc_pct(item["ma200"])
        pct_val = max(0.0, min(100.0, item["pct"]))

        # Smooth Green (0%) -> Yellow (50%) -> Red (100%) gradient with luminance-aware text color
        if pct_val <= 50.0:
            factor = pct_val / 50.0
            r_col = int(22 + (250 - 22) * factor)
            g_col = int(163 + (204 - 163) * factor)
            b_col = int(74 + (21 - 74) * factor)
        else:
            factor = (pct_val - 50.0) / 50.0
            r_col = int(250 + (239 - 250) * factor)
            g_col = int(204 + (68 - 204) * factor)
            b_col = int(21 + (68 - 21) * factor)

        lum = 0.299 * r_col + 0.587 * g_col + 0.114 * b_col
        text_col = "#0f172a" if lum > 155 else "#ffffff"
        t_safe = esc(item["ticker"])

        rows += f"""<tr class="watchlist-row">
            <td class="col-ticker clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span class="ticker-popup-link"><strong>${t_safe}</strong></span></td>
            <td class="col-bar clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><div class="range-bar-container"><div class="grid-line-33"></div><div class="grid-line-66"></div>
            <div class="marker-orange" style="left:{p_supp:.2f}%;" title="{t_safe} Support: ${item['supp']:,.2f}"></div>
            <div class="marker-yellow" style="left:{p_ma50:.2f}%;" title="{t_safe} 50d MA: ${item['ma50']:,.2f}"></div>
            <div class="marker-red" style="left:{p_ma200:.2f}%;" title="{t_safe} 200d MA: ${item['ma200']:,.2f}"></div>
            <div class="marker-cyan" style="left:{p_last:.2f}%;" title="{t_safe} Price: ${item['last']:,.2f}"></div></div></td>
            <td class="col-low52 clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)">${item['low52']:,.2f}</td>
            <td class="col-price clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)">${item['last']:,.2f}</td>
            <td class="col-high52 clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)">${item['high52']:,.2f}</td>
            <td class="col-mini-gauge clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)" style="background-color: rgba({r_col}, {g_col}, {b_col}, 0.88); color: {text_col}; font-weight: bold;"><span class="gauge-number">{item['pct']}%</span></td>
        </tr>"""
    return rows

def get_month_info(date_str):
    if not date_str or date_str == "TBD / Next Qtr" or len(date_str) < 7:
        return "m-shade-tbd", "TBD"
    month_names = {
        "01": ("m-shade-1", "JAN"), "02": ("m-shade-2", "FEB"), "03": ("m-shade-3", "MAR"),
        "04": ("m-shade-4", "APR"), "05": ("m-shade-1", "MAY"), "06": ("m-shade-2", "JUN"),
        "07": ("m-shade-3", "JUL"), "08": ("m-shade-1", "AUG"), "09": ("m-shade-2", "SEP"),
        "10": ("m-shade-3", "OCT"), "11": ("m-shade-4", "NOV"), "12": ("m-shade-1", "DEC")
    }
    return month_names.get(date_str[5:7], ("m-shade-tbd", "TBD"))

def build_earnings_rows(items):
    rows = ""
    for item in items:
        m_class, m_label = get_month_info(item["date"])
        t_safe = esc(item["ticker"])
        rows += f"""<tr class="earnings-row">
            <td class="col-earn-ticker clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span class="ticker-popup-link"><strong>${t_safe}</strong></span></td>
            <td class="col-earn-price price-col clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><strong>${item['price']:,.2f}</strong></td>
            <td class="col-earn-date clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span class="month-pill {m_class}">{m_label}</span> {esc(item['date'])}</td>
            <td class="col-earn-status clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span class="{item['status_class']}">{esc(item['status_text'])}</span></td>
            <td class="col-earn-eps clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><strong style="color:var(--accent-yellow);">{esc(item['eps_est'])}</strong></td>
            <td class="col-earn-move clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)">{item['earn_move']}</td>
        </tr>"""
    return rows

def get_return_badge_html(val, min_threshold=0.0):
    val_str = f"{val:+.2f}%" if val != 0 else "0.00%"
    if abs(val) <= min_threshold:
        return f'<span class="return-badge badge-neutral">{val_str}</span>'
    cls = "badge-strong-pos" if val >= 10.0 else ("badge-pos" if val > 0 else ("badge-strong-neg" if val <= -10.0 else "badge-neg"))
    return f'<span class="return-badge {cls}">{val_str}</span>'

def build_movers_rows(items):
    if not items:
        return """<tr><td colspan="5" style="text-align:center; color:var(--text-muted); padding:10px;">No significant movers detected.</td></tr>"""
    rows = ""
    for item in items:
        vol_badge = (
            f'<span class="vol-badge" title="Volume is {item["vol_ratio"]}x 20D avg volume">⚡{item["vol_ratio"]}x</span>'
            if item["vol_ratio"] >= 1.5
            else f'<span style="color:var(--text-muted); font-size:0.65rem;">{item["vol_ratio"]}x</span>'
        )
        t_safe = esc(item["ticker"])
        rows += f"""<tr class="movers-row">
            <td class="col-movers-ticker clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><strong>${t_safe}</strong> {vol_badge}</td>
            <td class="col-movers-score clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span style="color:var(--accent-cyan); font-weight:bold;">{item['composite_score']:+.2f}</span></td>
            <td class="col-movers-combined clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><div class="combined-cell">{get_return_badge_html(item['daily_return'], 2.0)}<span class="price-col">${item['price']:,.2f}</span></div></td>
            <td class="col-movers-combined clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><div class="combined-cell">{get_return_badge_html(item['return_10d'], 5.0)}<span class="price-col">${item['price_10d']:,.2f}</span></div></td>
            <td class="col-movers-combined clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><div class="combined-cell">{get_return_badge_html(item['return_30d'], 10.0)}<span class="price-col">${item['price_30d']:,.2f}</span></div></td>
        </tr>"""
    return rows

def build_news_rows(items):
    if not items:
        return """<tr><td colspan="4" style="text-align:center; color:var(--text-muted); padding:10px;">No recent company news found.</td></tr>"""
    rows = ""
    for item in items:
        rows += f"""<tr class="news-row">
            <td class="col-news-ticker"><strong>${esc(item['ticker'])}</strong></td>
            <td class="col-news-headline"><a href="{safe_url(item['url'])}" target="_blank" rel="noopener noreferrer" class="news-link">{esc(item['headline'])}</a></td>
            <td class="col-news-source"><span class="badge-confirmed">{esc(item['source'])}</span></td>
            <td class="col-news-date" style="color:var(--text-muted); font-size:0.65rem;">{esc(item['date'])}</td>
        </tr>"""
    return rows

def build_master_rows(items):
    rows = ""
    for item in items:
        t_safe = esc(item["ticker"])
        rows += f"""
        <tr class="master-row">
            <td class="col-master-ticker clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span class="ticker-popup-link"><strong>${t_safe}</strong></span></td>
            <td class="col-master-name clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)">{esc(item['name'])}</td>
            <td class="col-master-industry clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><span class="badge-confirmed">{esc(item['industry'])}</span></td>
            <td class="col-master-price price-col clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)"><strong>${item['price']:,.2f}</strong></td>
            <td class="col-master-cap price-col clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)">{esc(item['mkt_cap'])}</td>
            <td class="col-master-gauge clickable-cell" data-ticker="{t_safe}" onclick="showSidePopup(event, this.dataset.ticker)" style="color:var(--accent-cyan);font-weight:bold;"><span class="gauge-number">{item['pct']}%</span></td>
        </tr>"""
    return rows

def get_header_bg_color(val, min_val, max_val):
    # Kept as-is: green at >= -5% drawdown from 6M peak, orange-to-dark-red gradient below -5%
    if val >= -5.0:
        return "background: rgba(34, 197, 94, 0.85); border: 1px solid rgba(34, 197, 94, 1.0);"

    if min_val >= -5.0 or min_val == max_val:
        return "background: rgba(249, 115, 22, 0.85); border: 1px solid rgba(249, 115, 22, 1.0);"

    neg_min = min_val
    neg_max = min(-5.0, max_val)
    factor = max(0.0, min(1.0, (val - neg_min) / (neg_max - neg_min)))

    r = int(153 + (249 - 153) * factor)
    g = int(27 + (115 - 27) * factor)
    b = int(27 + (22 - 27) * factor)
    return f"background: rgba({r}, {g}, {b}, 0.85); border: 1px solid rgba({r}, {g}, {b}, 1.0);"

def get_card_badge_style(val):
    if val > 0:
        return "background: rgba(0, 0, 0, 0.65); color: #4ade80; border: 1px solid rgba(74, 222, 128, 0.6); font-weight: bold;"
    elif val < 0:
        return "background: rgba(0, 0, 0, 0.65); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.6); font-weight: bold;"
    return "background: rgba(0, 0, 0, 0.65); color: #f8fafc; border: 1px solid rgba(255, 255, 255, 0.3); font-weight: normal;"

def build_industry_grouped_grid(items):
    industry_dict = {}
    for item in items:
        industry_dict.setdefault(item["industry"], []).append(item)

    sections_html = ""
    for ind, stock_items in sorted(industry_dict.items()):
        group_slug = "".join(c for c in ind if c.isalnum())
        group_peak_rets = [s["ret_peak_curr"] for s in stock_items]
        min_ret = min(group_peak_rets)
        max_ret = max(group_peak_rets)

        cards_html = ""
        for item in stock_items:
            t_safe = esc(item["ticker"])
            name_safe = esc(item["name"])
            notes_safe = esc(item["importance_notes"])

            style_1m = get_card_badge_style(item["ret_1m"])
            style_3m = get_card_badge_style(item["ret_3m"])
            style_6m = get_card_badge_style(item["ret_6mo"])
            style_peak = get_card_badge_style(item["ret_peak_curr"])
            header_style = get_header_bg_color(item["ret_peak_curr"], min_ret, max_ret)

            # Match exact 10px top/bottom padding used by svg_points (range y=10..100 inside height=110)
            start_y_coord = round(110.0 - (item["start_y_pct"] / 100.0) * 90.0 - 10.0, 1)

            month_lines_svg = "".join(
                f'<line x1="{mx}" y1="0" x2="{mx}" y2="110" stroke="rgba(255,255,255,0.18)" stroke-dasharray="2,3" vector-effect="non-scaling-stroke"/>'
                for mx in item["month_ends"]
            )

            cards_html += f"""
            <div class="bottom-card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; font-family:monospace; font-size:0.75rem; {header_style} padding:3px 6px; border-radius:4px;">
                    <span style="color:#ffffff; font-weight:bold; text-shadow:0px 1px 2px rgba(0,0,0,0.9);">${t_safe}</span>
                    <span class="card-hover-display" style="color:#ffffff; font-weight:bold; font-size:0.65rem; text-shadow:0px 1px 2px rgba(0,0,0,0.9);">Hover chart</span>
                </div>
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px; gap:4px;">
                    <span style="font-size:0.65rem; color:var(--text-muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="{name_safe}">{name_safe}</span>
                    <div style="display:flex; gap:2px; flex-wrap:nowrap;">
                        <span class="return-badge" style="font-size:0.55rem; padding:1px 4px; {style_1m}" title="1 Month Return">{item['ret_1m']:+.1f}% 1M</span>
                        <span class="return-badge" style="font-size:0.55rem; padding:1px 4px; {style_3m}" title="3 Month Return">{item['ret_3m']:+.1f}% 3M</span>
                        <span class="return-badge" style="font-size:0.55rem; padding:1px 4px; {style_6m}" title="6 Month Return">{item['ret_6mo']:+.1f}% 6M</span>
                        <span class="return-badge" style="font-size:0.55rem; padding:1px 4px; {style_peak}" title="6M Highest Price to Current Return">{item['ret_peak_curr']:+.1f}% Peak</span>
                    </div>
                </div>
                <div style="display:flex; justify-content:space-between; align-items:center; font-family:monospace; font-size:0.7rem; margin-bottom:3px;">
                    <span>Price: <strong>${item['price']:,.2f}</strong></span>
                    <span style="color:var(--accent-yellow);">52W Pos: <strong>{item['pct']}%</strong></span>
                </div>
                <div class="inline-chart-wrap" style="position:relative; width:100%; height:110px; background:var(--bg-dark); border-radius:4px; border:1px solid var(--border-color); overflow:hidden;">
                    <svg class="inline-svg sync-group-{group_slug}" data-ticker="{t_safe}" viewBox="0 0 320 110" width="100%" height="100%" preserveAspectRatio="none" style="display:block; cursor: crosshair; touch-action: none;">
                        <line x1="0" y1="27.5" x2="320" y2="27.5" stroke="rgba(255,255,255,0.12)" stroke-dasharray="2,2" vector-effect="non-scaling-stroke"/>
                        <line x1="0" y1="55.0" x2="320" y2="55.0" stroke="rgba(255,255,255,0.18)" stroke-dasharray="2,2" vector-effect="non-scaling-stroke"/>
                        <line x1="0" y1="82.5" x2="320" y2="82.5" stroke="rgba(255,255,255,0.12)" stroke-dasharray="2,2" vector-effect="non-scaling-stroke"/>
                        {month_lines_svg}
                        <line x1="0" y1="{start_y_coord}" x2="320" y2="{start_y_coord}" stroke="rgba(255,255,255,0.55)" stroke-dasharray="3,3" stroke-width="1.2" vector-effect="non-scaling-stroke"/>
                        <polyline fill="none" stroke="rgba(250, 204, 21, 0.65)" stroke-width="1.5" stroke-dasharray="3,2" vector-effect="non-scaling-stroke" points="{item['ma30_svg_points']}"/>
                        <polyline fill="none" stroke="{'#22c55e' if item['is_pos'] else '#ef4444'}" stroke-width="2" vector-effect="non-scaling-stroke" points="{item['svg_points']}"/>
                        <line class="inline-line-x" x1="0" y1="0" x2="0" y2="110" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" vector-effect="non-scaling-stroke" style="display: none;"/>
                        <line class="inline-line-y" x1="0" y1="0" x2="320" y2="0" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" vector-effect="non-scaling-stroke" style="display: none;"/>
                    </svg>
                    <span class="chart-hl-label" style="top:3px; left:6px; color:#4ade80;">H: ${item['p_max']:,.2f}</span>
                    <span class="chart-hl-label" style="bottom:3px; left:6px; color:#f87171;">L: ${item['p_min']:,.2f}</span>
                    <div class="inline-dot"></div>
                </div>
                <div style="font-size:0.6rem; color:var(--text-muted); margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="{notes_safe}">
                    {notes_safe}
                </div>
            </div>
            """

        sections_html += f"""
        <div style="margin-bottom: 14px;">
            <div style="font-size: 0.9rem; color: var(--accent-cyan); font-weight: bold; margin-bottom: 6px; border-bottom: 1px solid var(--border-color); padding-bottom: 3px;">🏭 {esc(ind)} (Synchronized Group)</div>
            <div class="four-column-grid">{cards_html}</div>
        </div>
        """
    return sections_html

table_header_html = """<thead><tr class="watchlist-row"><th class="col-ticker">Ticker</th><th class="col-bar" style="text-align:center;">Range Bar (33% & 66% Grids)<div class="axis-labels"><span>0%</span><span style="color:#a78bfa;">33%</span><span style="color:#a78bfa;">66%</span><span>100%</span></div></th><th class="col-low52" style="text-align:right;">52W Low</th><th class="col-price" style="text-align:right;">Price</th><th class="col-high52" style="text-align:right;">52W High</th><th class="col-mini-gauge" style="text-align:center;">52W Pos</th></tr></thead>"""
earnings_header_html = """<thead><tr class="earnings-row"><th class="col-earn-ticker">Ticker</th><th class="col-earn-price" style="text-align:right;">Price</th><th class="col-earn-date">Date</th><th class="col-earn-status">Status</th><th class="col-earn-eps">EPS</th><th class="col-earn-move">Earnings Move ⚡</th></tr></thead>"""
movers_header_html = """<thead><tr class="movers-row"><th class="col-movers-ticker">Ticker & Vol</th><th class="col-movers-score">Score ↓</th><th class="col-movers-combined">1D Return / Price</th><th class="col-movers-combined">10D Return / Price</th><th class="col-movers-combined">30D Return / Price</th></tr></thead>"""
news_header_html = """<thead><tr class="news-row"><th class="col-news-ticker">Ticker</th><th class="col-news-headline">Latest Article Headline</th><th class="col-news-source">Source</th><th class="col-news-date">Published</th></tr></thead>"""
master_header_html = """<thead><tr class="master-row"><th class="col-master-ticker">Ticker</th><th class="col-master-name">Company Name</th><th class="col-master-industry">Industry</th><th class="col-master-price" style="text-align:right;">Price</th><th class="col-master-cap" style="text-align:right;">Market Cap</th><th class="col-master-gauge" style="text-align:center;">52W Pos</th></tr></thead>"""

condensed_css = f"""
:root{{--bg-dark:#130924;--bg-card:#21123b;--bg-row-alt:#190d30;--text-main:#f8fafc;--text-muted:#a78bfa;--accent-cyan:#38bdf8;--accent-orange:#fb923c;--accent-yellow:#facc15;--accent-red:#ef4444;--accent-green:#22c55e;--border-color:#3b2063;--channel-bar:#582f91;}}
*{{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;}}
body{{background-color:var(--bg-dark);color:var(--text-main);padding:8px 6px;font-size:0.72rem;line-height:1.15;}}
.container{{width:99.5%;max-width:1920px;margin:0 auto;}}
header{{padding-bottom:6px;border-bottom:1px solid var(--border-color);margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
h1{{font-size:1.2rem;color:var(--accent-cyan);}}
.header-meta{{display:flex;gap:16px;align-items:center;flex-wrap:wrap;}}
.timestamp-banner{{background-color:rgba(56,189,248,0.1);color:var(--accent-cyan);border:1px solid rgba(56,189,248,0.25);padding:4px 10px;border-radius:4px;font-size:0.68rem;font-weight:600;display:inline-block;}}

.speed-dial-card{{background-color:var(--bg-card);border:1px solid var(--border-color);border-radius:6px;padding:6px 12px;display:flex;align-items:center;gap:12px;}}
.speed-dial-container{{position:relative;width:60px;height:30px;overflow:hidden;}}
.speed-dial-arc{{position:absolute;top:0;left:0;width:60px;height:60px;border-radius:50%;background:conic-gradient(from 270deg at 50% 50%, #22c55e 0deg, #facc15 90deg, #ef4444 180deg);clip-path:polygon(0 0, 100% 0, 100% 50%, 0 50%);}}
.speed-dial-needle{{position:absolute;bottom:0;left:29px;width:2px;height:26px;background-color:#fff;transform-origin:bottom center;transform:rotate({needle_rotation:.1f}deg);transition:transform 0.5s ease;z-index:3;}}
.speed-dial-pin{{position:absolute;bottom:-2px;left:26px;width:8px;height:8px;background-color:var(--accent-cyan);border-radius:50%;border:1px solid #fff;z-index:4;}}
.speed-dial-info{{display:flex;flex-direction:column;font-size:0.68rem;font-weight:bold;}}

.legend-bar{{background-color:var(--bg-card);padding:5px 12px;border-radius:6px;border:1px solid var(--border-color);display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:8px;font-size:0.72rem;}}
.legend-item{{display:flex;align-items:center;gap:4px;font-weight:500;}}
.dot-cyan{{width:7px;height:7px;background-color:var(--accent-cyan);border-radius:50%;display:inline-block;}}
.bar-orange{{width:3px;height:9px;background-color:var(--accent-orange);display:inline-block;}}
.diamond-yellow{{width:6px;height:6px;background-color:var(--accent-yellow);transform:rotate(45deg);display:inline-block;}}
.line-dashed-yellow{{width:12px;height:0px;border-top:2px dashed rgba(250,204,21,0.85);display:inline-block;}}
.square-red{{width:6px;height:6px;background-color:var(--accent-red);display:inline-block;}}
.line-grid{{width:1px;height:10px;border-right:1px dashed var(--text-muted);display:inline-block;margin:0 1px;}}
.dual-grid-wrapper{{display:flex;gap:10px;align-items:flex-start;margin-bottom:10px;}}
.grid-column{{flex:1;background-color:var(--bg-card);border-radius:6px;border:1px solid var(--border-color);padding:3px;overflow-x:auto;}}

.four-column-grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;}}
.bottom-card{{background-color:var(--bg-card);border:1px solid var(--border-color);border-radius:6px;padding:8px;}}
@media (max-width:1400px){{.four-column-grid{{grid-template-columns:repeat(2,1fr);}}}}
@media (max-width:800px){{.four-column-grid{{grid-template-columns:1fr;}}}}

.chart-hl-label{{position:absolute;font-size:0.6rem;font-family:monospace;font-weight:bold;background:rgba(19,9,36,0.82);padding:0 4px;border-radius:2px;pointer-events:none;z-index:2;line-height:1.25;}}
.inline-dot{{position:absolute;width:7px;height:7px;border-radius:50%;background:var(--accent-cyan);border:1px solid #fff;transform:translate(-50%,-50%);pointer-events:none;display:none;z-index:3;}}

table{{width:100%;border-collapse:collapse;text-align:left;table-layout:fixed;}}
th{{background-color:#281545;padding:4px 6px;color:var(--text-muted);font-weight:600;border-bottom:1px solid var(--border-color);font-size:0.72rem;overflow:hidden;text-overflow:ellipsis;}}
td{{padding:4px 6px;border-bottom:1px solid var(--border-color);vertical-align:middle;white-space:nowrap;font-size:0.72rem;overflow:hidden;text-overflow:ellipsis;}}
tr:nth-child(even){{background-color:var(--bg-row-alt);}}

.clickable-cell{{cursor:pointer;}}
.clickable-cell:hover{{background-color:rgba(56,189,248,0.15);}}

.watchlist-row{{display:table;width:100%;table-layout:fixed;}}
.col-ticker{{width:70px;}}
.col-bar{{width:auto;}}
.col-low52{{width:85px;text-align:right;}}
.col-price{{width:85px;text-align:right;}}
.col-high52{{width:85px;text-align:right;}}
.col-mini-gauge{{width:75px;text-align:center;}}

.movers-row{{display:table;width:100%;table-layout:fixed;}}
.col-movers-ticker{{width:90px;}}
.col-movers-score{{width:55px;}}
.col-movers-combined{{width:135px;}}
.combined-cell{{display:flex;justify-content:space-between;align-items:center;width:100%;}}
.vol-badge{{background:rgba(250,204,21,0.18);color:#facc15;border:1px solid rgba(250,204,21,0.4);padding:0 3px;border-radius:3px;font-size:0.6rem;font-weight:bold;}}

.earnings-row{{display:table;width:100%;table-layout:fixed;}}
.col-earn-ticker{{width:65px;}}
.col-earn-price{{width:75px;text-align:right;}}
.col-earn-date{{width:125px;}}
.col-earn-status{{width:100px;}}
.col-earn-eps{{width:72px;}}
.col-earn-move{{width:auto;}}

.news-row{{display:table;width:100%;table-layout:fixed;}}
.col-news-ticker{{width:65px;}}
.col-news-headline{{width:auto;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.col-news-source{{width:100px;}}
.col-news-date{{width:90px;}}
.news-link{{color:var(--text-main);text-decoration:none;font-weight:500;}}
.news-link:hover{{color:var(--accent-cyan);text-decoration:underline;}}

.master-row{{display:table;width:100%;table-layout:fixed;}}
.col-master-ticker{{width:65px;}}
.col-master-name{{width:150px;overflow:hidden;text-overflow:ellipsis;}}
.col-master-industry{{width:150px;overflow:hidden;text-overflow:ellipsis;}}
.col-master-price{{width:85px;text-align:right;}}
.col-master-cap{{width:95px;text-align:right;}}
.col-master-gauge{{width:75px;text-align:center;}}

#sideSparklinePopup{{display:none;position:absolute;width:430px;background:var(--bg-card);border:1px solid var(--accent-cyan);border-radius:8px;padding:12px;box-shadow:0 8px 24px rgba(0,0,0,0.6);z-index:9999;}}

.range-bar-container{{position:relative;width:100%;height:5px;background-color:var(--channel-bar);border-radius:3px;margin:2px 0;overflow:visible;}}
.grid-line-33{{position:absolute;top:-3px;bottom:-3px;left:33.33%;border-left:1px dashed rgba(255,255,255,0.35);z-index:1;pointer-events:none;}}
.grid-line-66{{position:absolute;top:-3px;bottom:-3px;left:66.66%;border-left:1px dashed rgba(255,255,255,0.35);z-index:1;pointer-events:none;}}
.marker-cyan{{position:absolute;top:-2px;width:9px;height:9px;background-color:var(--accent-cyan);border-radius:50%;border:1px solid #fff;transform:translateX(-50%);z-index:4;cursor:pointer;}}
.marker-orange{{position:absolute;top:-2.5px;width:2.5px;height:10px;background-color:var(--accent-orange);transform:translateX(-50%);z-index:2;cursor:pointer;}}
.marker-yellow{{position:absolute;top:-1px;width:7px;height:7px;background-color:var(--accent-yellow);transform:rotate(45deg);z-index:3;cursor:pointer;border:1px solid #000;}}
.marker-red{{position:absolute;top:-1px;width:7px;height:7px;background-color:var(--accent-red);transform:translateX(-50%);z-index:3;cursor:pointer;border:1px solid #fff;}}

.gauge-number{{font-size:0.72rem;font-weight:bold;}}
.axis-labels{{display:flex;justify-content:space-between;color:var(--text-muted);font-size:0.62rem;margin-top:1px;font-weight:600;}}
.section-title{{font-size:1.05rem;color:var(--accent-yellow);margin-bottom:6px;display:flex;align-items:center;gap:6px;font-weight:bold;}}
.badge-reported{{background-color:rgba(74,222,128,0.2);color:var(--accent-green);padding:1px 4px;border-radius:3px;font-weight:bold;font-size:0.68rem;}}
.badge-confirmed{{background-color:rgba(56,189,248,0.2);color:var(--accent-cyan);padding:1px 4px;border-radius:3px;font-weight:bold;font-size:0.68rem;}}
.badge-unconfirmed{{background-color:rgba(251,146,60,0.2);color:var(--accent-orange);padding:1px 4px;border-radius:3px;font-weight:bold;font-size:0.68rem;}}
.badge-next-month{{background-color:rgba(250,204,21,0.25);color:#facc15;border:1px solid rgba(250,204,21,0.5);padding:1px 5px;border-radius:3px;font-weight:bold;font-size:0.68rem;}}
.badge-month-after{{background-color:rgba(74,222,128,0.25);color:#4ade80;border:1px solid rgba(74,222,128,0.5);padding:1px 5px;border-radius:3px;font-weight:bold;font-size:0.68rem;}}
.badge-upcoming{{background-color:rgba(244,63,94,0.25);color:#fb7185;border:1px solid rgba(244,63,94,0.5);padding:1px 5px;border-radius:3px;font-weight:bold;font-size:0.68rem;}}
.return-badge{{padding:1px 4px;border-radius:3px;font-size:0.68rem;font-weight:600;display:inline-block;min-width:45px;text-align:center;}}
.badge-pos{{background-color:rgba(74,222,128,0.18);color:var(--accent-green);border:1px solid rgba(74,222,128,0.3);}}
.badge-strong-pos{{background-color:rgba(74,222,128,0.35);color:#22c55e;border:1px solid #4ade80;font-weight:bold;}}
.badge-neg{{background-color:rgba(251,146,60,0.25);color:var(--accent-orange);border:1px solid rgba(251,146,60,0.4);}}
.badge-strong-neg{{background-color:rgba(239,68,68,0.3);color:#f87171;border:1px solid #ef4444;font-weight:bold;}}
.badge-neutral{{background:transparent;color:var(--text-main);border:1px solid transparent;font-weight:normal;}}
.price-col{{color:var(--text-muted);font-size:0.68rem;font-weight:500;font-family:monospace;text-align:right;}}
.month-pill{{display:inline-block;padding:1px 4px;border-radius:3px;font-size:0.62rem;font-weight:bold;margin-right:3px;text-transform:uppercase;}}
.month-pill.m-shade-1{{background-color:rgba(56,189,248,0.25);color:#38bdf8;border:1px solid rgba(56,189,248,0.4);}}
.month-pill.m-shade-2{{background-color:rgba(167,139,250,0.25);color:#a78bfa;border:1px solid rgba(167,139,250,0.4);}}
.month-pill.m-shade-3{{background-color:rgba(250,204,21,0.25);color:#facc15;border:1px solid rgba(250,204,21,0.4);}}
.month-pill.m-shade-4{{background-color:rgba(251,146,60,0.25);color:#fb923c;border:1px solid rgba(251,146,60,0.4);}}
.month-pill.m-shade-tbd{{background-color:rgba(100,116,139,0.25);color:#94a3b8;border:1px solid rgba(100,116,139,0.4);}}
"""

# Safe JSON embedding (no NaN/Infinity, prevent </script> breakouts)
safe_stock_data_json = json.dumps(stock_data_map, allow_nan=False).replace("</", "<\\/")

js_code = r"""
const STOCK_DATA = __STOCK_DATA_JSON__;
let popCloses = [];
let popDates = [];

function fmtPrice(val) {
    const num = Number(val);
    if (!Number.isFinite(num)) return '0.00';
    return num.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function getHighContrastBadgeStyle(pct) {
    if (pct > 0) {
        return { bg: 'rgba(0,0,0,0.65)', color: '#4ade80', border: '1px solid rgba(74,222,128,0.6)' };
    }
    if (pct < 0) {
        return { bg: 'rgba(0,0,0,0.65)', color: '#f87171', border: '1px solid rgba(248,113,113,0.6)' };
    }
    return { bg: 'rgba(0,0,0,0.65)', color: '#f8fafc', border: '1px solid rgba(255,255,255,0.3)' };
}

function createBadgeEl(val, label) {
    const num = Number(val) || 0;
    const sign = num > 0 ? '+' : '';
    const span = document.createElement('span');
    span.className = 'return-badge ' + (num > 0 ? 'badge-pos' : (num < 0 ? 'badge-neg' : 'badge-neutral'));
    span.style.fontSize = '0.58rem';
    span.style.padding = '1px 4px';
    span.textContent = sign + num.toFixed(1) + '% ' + label;
    return span;
}

function showSidePopup(event, ticker) {
    event.stopPropagation();
    const d = STOCK_DATA[ticker];
    if (!d) return;

    const popup = document.getElementById('sideSparklinePopup');
    popCloses = Array.isArray(d.closes) ? d.closes : [];
    popDates = Array.isArray(d.dates) ? d.dates : [];

    document.getElementById('popTicker').textContent = '$' + d.ticker + ' (' + d.name + ')';

    // Safe DOM assembly (no untrusted innerHTML)
    const infoEl = document.getElementById('popInfo');
    infoEl.textContent = '';
    infoEl.appendChild(document.createTextNode('Ind: '));
    const indB = document.createElement('b');
    indB.textContent = d.industry;
    infoEl.appendChild(indB);
    infoEl.appendChild(document.createElement('br'));
    infoEl.appendChild(document.createTextNode('Price: '));
    const priceB = document.createElement('b');
    priceB.textContent = '$' + fmtPrice(d.price);
    infoEl.appendChild(priceB);
    infoEl.appendChild(document.createTextNode(' | 52W: '));
    const pctB = document.createElement('b');
    pctB.textContent = d.pct + '%';
    infoEl.appendChild(pctB);
    infoEl.appendChild(document.createTextNode(' | Vol: '));
    const volB = document.createElement('b');
    volB.textContent = d.vol_ratio + 'x';
    infoEl.appendChild(volB);

    document.getElementById('popHoverTip').textContent = 'Hover or Tap chart for price & date';

    const impEl = document.getElementById('popImportance');
    impEl.textContent = '';
    const impB = document.createElement('b');
    impB.textContent = 'Importance Highlights:';
    impEl.appendChild(impB);
    impEl.appendChild(document.createElement('br'));
    impEl.appendChild(document.createTextNode(d.importance_notes));

    const retContainer = document.getElementById('popReturnsContainer');
    retContainer.textContent = '';
    retContainer.appendChild(createBadgeEl(d.ret_1m, '1M'));
    retContainer.appendChild(createBadgeEl(d.ret_3m, '3M'));
    retContainer.appendChild(createBadgeEl(d.ret_6mo, '6M'));
    retContainer.appendChild(createBadgeEl(d.ret_peak_curr, 'Peak'));

    // Render monthly boundary dividers inside popup SVG
    const monthLinesG = document.getElementById('popMonthLines');
    if (monthLinesG) {
        monthLinesG.textContent = '';
        const ns = 'http://www.w3.org/2000/svg';
        (d.month_ends || []).forEach(mx => {
            const line = document.createElementNS(ns, 'line');
            line.setAttribute('x1', mx);
            line.setAttribute('y1', '0');
            line.setAttribute('x2', mx);
            line.setAttribute('y2', '110');
            line.setAttribute('stroke', 'rgba(255,255,255,0.18)');
            line.setAttribute('stroke-dasharray', '2,3');
            monthLinesG.appendChild(line);
        });
    }

    // Match 10px top/bottom padding used by Python svg_points
    const chartHeight = 110;
    const lineY = chartHeight - (parseFloat(d.start_y_pct) / 100) * (chartHeight - 20) - 10;
    const baseLine = document.getElementById('popBaseLine');
    if (baseLine) {
        baseLine.setAttribute('y1', lineY.toFixed(1));
        baseLine.setAttribute('y2', lineY.toFixed(1));
    }

    const polyline = document.getElementById('popPolyline');
    if (polyline) {
        polyline.setAttribute('points', d.svg_points || '');
        polyline.setAttribute('stroke', d.is_pos ? '#22c55e' : '#ef4444');
    }

    const maPolyline = document.getElementById('popMAPolyline');
    if (maPolyline) {
        maPolyline.setAttribute('points', d.ma30_svg_points || '');
    }

    document.getElementById('labelMax').textContent = '$' + fmtPrice(d.p_max);
    document.getElementById('labelMid').textContent = '$' + fmtPrice(d.p_mid);
    document.getElementById('labelMin').textContent = '$' + fmtPrice(d.p_min);
    document.getElementById('popLabelHighIn').textContent = 'H: $' + fmtPrice(d.p_max);
    document.getElementById('popLabelLowIn').textContent = 'L: $' + fmtPrice(d.p_min);
    document.getElementById('labelStart').textContent = d.d_start;
    document.getElementById('labelMidDate').textContent = d.d_mid;
    document.getElementById('labelEnd').textContent = d.d_end;
    document.getElementById('popYahooLink').href = 'https://finance.yahoo.com/quote/' + encodeURIComponent(d.ticker);

    document.getElementById('hoverLineX').style.display = 'none';
    document.getElementById('hoverLineY').style.display = 'none';
    document.getElementById('hoverDot').style.display = 'none';

    popup.style.display = 'block';

    const cellRect = event.currentTarget.getBoundingClientRect();
    const popupWidth = popup.offsetWidth || 430;
    let leftPos = window.scrollX + cellRect.right + 12;
    if (leftPos + popupWidth > window.innerWidth + window.scrollX) {
        leftPos = window.scrollX + cellRect.left - popupWidth - 12;
        if (leftPos < window.scrollX) {
            leftPos = window.scrollX + 12;
        }
    }
    popup.style.top = (window.scrollY + cellRect.top) + 'px';
    popup.style.left = leftPos + 'px';
}

function updatePopCrosshair(clientX) {
    const svg = document.getElementById('popSvg');
    const hoverLineX = document.getElementById('hoverLineX');
    const hoverLineY = document.getElementById('hoverLineY');
    const hoverDot = document.getElementById('hoverDot');
    const hoverTip = document.getElementById('popHoverTip');

    if (!svg || !popCloses || popCloses.length === 0) return;
    const rect = svg.getBoundingClientRect();
    if (rect.width === 0) return;

    const svgWidth = 320;
    const svgHeight = 110;
    const mouseX = Math.max(0, Math.min(clientX - rect.left, rect.width));
    const xRatio = mouseX / rect.width;
    const denom = Math.max(1, popCloses.length - 1);
    const index = Math.max(0, Math.min(Math.round(xRatio * denom), popCloses.length - 1));

    const val = popCloses[index];
    if (typeof val !== 'number' || !Number.isFinite(val)) return;

    const dateStr = popDates[index] || 'Recent';
    const currentPrice = popCloses[popCloses.length - 1];
    const retToCurrent = val > 0 ? ((currentPrice - val) / val) * 100 : 0.0;
    const retSign = retToCurrent >= 0 ? '+' : '';
    const colorVar = retToCurrent >= 0 ? 'var(--accent-green)' : 'var(--accent-orange)';

    // Use unrounded closes min/max so dot tracks the SVG polyline exactly
    const minVal = Math.min(...popCloses);
    const maxVal = Math.max(...popCloses);
    const xCoord = (index / denom) * svgWidth;
    const yCoord = (maxVal === minVal)
        ? (svgHeight / 2)
        : (svgHeight - ((val - minVal) / (maxVal - minVal)) * (svgHeight - 20) - 10);

    hoverLineX.setAttribute('x1', xCoord);
    hoverLineX.setAttribute('x2', xCoord);
    hoverLineX.style.display = 'block';

    hoverLineY.setAttribute('y1', yCoord);
    hoverLineY.setAttribute('y2', yCoord);
    hoverLineY.style.display = 'block';

    hoverDot.setAttribute('cx', xCoord);
    hoverDot.setAttribute('cy', yCoord);
    hoverDot.style.display = 'block';

    hoverTip.textContent = '';
    hoverTip.appendChild(document.createTextNode(dateStr + ' : '));
    const valB = document.createElement('b');
    valB.textContent = '$' + fmtPrice(val);
    hoverTip.appendChild(valB);
    hoverTip.appendChild(document.createTextNode(' (Return to Current: '));
    const retSpan = document.createElement('span');
    retSpan.style.color = colorVar;
    retSpan.textContent = retSign + retToCurrent.toFixed(2) + '%';
    hoverTip.appendChild(retSpan);
    hoverTip.appendChild(document.createTextNode(')'));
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
            if (hoverTip) hoverTip.textContent = 'Hover or Tap chart for price & date';
        });
        svg.addEventListener('touchstart', function(e) { if (e.touches.length > 0) updatePopCrosshair(e.touches[0].clientX); }, { passive: true });
        svg.addEventListener('touchmove', function(e) { if (e.touches.length > 0) updatePopCrosshair(e.touches[0].clientX); }, { passive: true });
    }

    const groupMap = {};
    document.querySelectorAll('.inline-svg').forEach(svgEl => {
        const groupClass = Array.from(svgEl.classList).find(c => c.startsWith('sync-group-'));
        if (groupClass) {
            if (!groupMap[groupClass]) groupMap[groupClass] = [];
            groupMap[groupClass].push(svgEl);
        }
    });

    Object.keys(groupMap).forEach(groupKey => {
        const groupSvgs = groupMap[groupKey];

        groupSvgs.forEach(svgEl => {
            const ticker = svgEl.getAttribute('data-ticker');
            const srcData = STOCK_DATA[ticker];
            const closes = (srcData && Array.isArray(srcData.closes)) ? srcData.closes : [];
            const dates = (srcData && Array.isArray(srcData.dates)) ? srcData.dates : [];

            function applySync(clientX) {
                if (!closes || closes.length === 0) return;
                const rect = svgEl.getBoundingClientRect();
                if (rect.width === 0) return;

                const mouseX = Math.max(0, Math.min(clientX - rect.left, rect.width));
                const xRatio = mouseX / rect.width;
                const srcDenom = Math.max(1, closes.length - 1);
                const srcIdx = Math.max(0, Math.min(Math.round(xRatio * srcDenom), closes.length - 1));
                const targetDate = dates[srcIdx] || null;

                groupSvgs.forEach(otherSvg => {
                    const oTicker = otherSvg.getAttribute('data-ticker');
                    const oData = STOCK_DATA[oTicker];
                    const oCloses = (oData && Array.isArray(oData.closes)) ? oData.closes : [];
                    const oDates = (oData && Array.isArray(oData.dates)) ? oData.dates : [];
                    if (oCloses.length === 0) return;

                    const oWrap = otherSvg.closest('.inline-chart-wrap');
                    const oCardBox = otherSvg.closest('.bottom-card');
                    if (!oWrap || !oCardBox) return;

                    // Prefer exact trading date alignment across group members; fall back to ratio
                    const oDenom = Math.max(1, oCloses.length - 1);
                    let mappedIdx = (targetDate && oDates.length === oCloses.length) ? oDates.indexOf(targetDate) : -1;
                    if (mappedIdx === -1) {
                        mappedIdx = Math.max(0, Math.min(Math.round(xRatio * oDenom), oCloses.length - 1));
                    }

                    const oVal = oCloses[mappedIdx];
                    if (typeof oVal !== 'number' || !Number.isFinite(oVal)) return;

                    const oDateStr = oDates[mappedIdx] || 'Recent';
                    const endVal = oCloses[oCloses.length - 1];
                    const pctChange = oVal > 0 ? ((endVal - oVal) / oVal) * 100 : 0.0;
                    const retSign = pctChange >= 0 ? '+' : '';
                    const pill = getHighContrastBadgeStyle(pctChange);

                    const svgWidth = 320;
                    const svgHeight = 110;
                    const oMin = Math.min(...oCloses);
                    const oMax = Math.max(...oCloses);
                    const xCoord = (mappedIdx / oDenom) * svgWidth;
                    const yCoord = (oMax === oMin)
                        ? (svgHeight / 2)
                        : (svgHeight - ((oVal - oMin) / (oMax - oMin)) * (svgHeight - 20) - 10);

                    const oLineX = otherSvg.querySelector('.inline-line-x');
                    const oLineY = otherSvg.querySelector('.inline-line-y');
                    const oDot = oWrap.querySelector('.inline-dot');
                    const oDisplayHeader = oCardBox.querySelector('.card-hover-display');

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
                        oDot.style.left = (xCoord / svgWidth * 100) + '%';
                        oDot.style.top = (yCoord / svgHeight * 100) + '%';
                        oDot.style.display = 'block';
                    }
                    if (oDisplayHeader) {
                        oDisplayHeader.textContent = '';
                        oDisplayHeader.style.color = '#ffffff';
                        oDisplayHeader.appendChild(document.createTextNode(oDateStr + ' : $' + fmtPrice(oVal) + ' '));
                        const badge = document.createElement('span');
                        badge.className = 'return-badge';
                        badge.style.fontSize = '0.58rem';
                        badge.style.padding = '0 4px';
                        badge.style.minWidth = 'auto';
                        badge.style.background = pill.bg;
                        badge.style.color = pill.color;
                        badge.style.border = pill.border;
                        badge.textContent = retSign + pctChange.toFixed(1) + '%';
                        oDisplayHeader.appendChild(badge);
                    }
                });
            }

            svgEl.addEventListener('mousemove', function(e) { applySync(e.clientX); });
            svgEl.addEventListener('mouseleave', function() {
                groupSvgs.forEach(otherSvg => {
                    const lx = otherSvg.querySelector('.inline-line-x');
                    const ly = otherSvg.querySelector('.inline-line-y');
                    const wrap = otherSvg.closest('.inline-chart-wrap');
                    const dot = wrap ? wrap.querySelector('.inline-dot') : null;
                    if (lx) lx.style.display = 'none';
                    if (ly) ly.style.display = 'none';
                    if (dot) dot.style.display = 'none';
                    const card = otherSvg.closest('.bottom-card');
                    const headerEl = card ? card.querySelector('.card-hover-display') : null;
                    if (headerEl) {
                        headerEl.textContent = 'Hover chart';
                        headerEl.style.color = '#ffffff';
                    }
                });
            });
            svgEl.addEventListener('touchstart', function(e) { if (e.touches.length > 0) applySync(e.touches[0].clientX); }, { passive: true });
            svgEl.addEventListener('touchmove', function(e) { if (e.touches.length > 0) applySync(e.touches[0].clientX); }, { passive: true });
        });
    });
});

function closeSidePopup() {
    document.getElementById('sideSparklinePopup').style.display = 'none';
}

window.addEventListener('click', function(e) {
    const popup = document.getElementById('sideSparklinePopup');
    if (popup && !popup.contains(e.target)) {
        popup.style.display = 'none';
    }
});
""".replace("__STOCK_DATA_JSON__", safe_stock_data_json)

mid_news = (len(news_list) + 1) // 2
news_left, news_right = news_list[:mid_news], news_list[mid_news:]

html_content = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>Jacob's Stock Dashboard - {today.strftime('%b %d, %Y')}</title><style>{condensed_css}</style></head>
<body><div class="container"><header>
    <div><h1>📊 Jacob's Technical Watchlist & Market Dashboard</h1></div>
    <div class="header-meta">
        <div class="timestamp-banner">⏱️ {esc(generation_timestamp_str)}</div>
        <div class="speed-dial-card">
            <div class="speed-dial-container">
                <div class="speed-dial-arc"></div>
                <div class="speed-dial-needle"></div>
                <div class="speed-dial-pin"></div>
            </div>
            <div class="speed-dial-info">
                <span>🌡️ Market Hotness</span>
                <span style="color:var(--accent-cyan);">{hotness_pct:.1f}% ({above_50_count}/{total_tracked})</span>
                <span style="font-size:0.62rem;color:var(--text-muted);">{esc(hotness_status)}</span>
            </div>
        </div>
    </div>
</header>
<div class="legend-bar"><span style="color:var(--text-muted);font-weight:600;">Indicator Key:</span><div class="legend-item"><span class="dot-cyan"></span> Live Price</div><div class="legend-item"><span class="bar-orange"></span> Support Level</div><div class="legend-item"><span class="line-dashed-yellow"></span> 30D Moving Avg (Sparkline Overlay)</div><div class="legend-item"><span class="diamond-yellow"></span> 50-Day Moving Avg</div><div class="legend-item"><span class="square-red"></span> 200-Day Moving Avg</div><div class="legend-item"><span class="line-grid"></span> 33% / 66% Range Dividers</div></div>

<!-- Section 1: Technical Watchlist Dual Grid -->
<div class="dual-grid-wrapper">
    <div class="grid-column">
        <div class="section-title">⚡ Technical Watchlist (Grid 1)</div>
        <table>{table_header_html}<tbody>{build_watchlist_rows(data_left)}</tbody></table>
    </div>
    <div class="grid-column">
        <div class="section-title">⚡ Technical Watchlist (Grid 2)</div>
        <table>{table_header_html}<tbody>{build_watchlist_rows(data_right)}</tbody></table>
    </div>
</div>

<!-- Section 2: Significant Movers & Quarterly Results Schedule -->
<div class="dual-grid-wrapper">
    <div class="grid-column">
        <div class="section-title">🚀 Significant Movers & Volume Spikes</div>
        <table>{movers_header_html}<tbody>{build_movers_rows(movers_list)}</tbody></table>
    </div>
    <div class="grid-column">
        <div class="section-title">📅 Quarterly Results Schedule</div>
        <table>{earnings_header_html}<tbody>{build_earnings_rows(earnings_list)}</tbody></table>
    </div>
</div>

<!-- Section 3: Critical Company News Grid -->
<div class="dual-grid-wrapper">
    <div class="grid-column">
        <div class="section-title">📰 Critical Company News (Grid 1)</div>
        <table>{news_header_html}<tbody>{build_news_rows(news_left)}</tbody></table>
    </div>
    <div class="grid-column">
        <div class="section-title">📰 Critical Company News (Grid 2)</div>
        <table>{news_header_html}<tbody>{build_news_rows(news_right)}</tbody></table>
    </div>
</div>

<!-- Section 4: Side-by-Side Master Tables -->
<div class="dual-grid-wrapper" style="margin-top:6px;">
    <div class="grid-column">
        <div class="section-title">📋 Tracked Tickers (Click Any Cell for Sparkline)</div>
        <table>{master_header_html}<tbody>{build_master_rows(master_by_ticker)}</tbody></table>
    </div>
    <div class="grid-column">
        <div class="section-title">🏭 Tracked Tickers (Sorted by Industry)</div>
        <table>{master_header_html}<tbody>{build_master_rows(master_by_industry)}</tbody></table>
    </div>
</div>

<!-- Section 5: Industry-Grouped 4-Column Grid with Synchronized Group Crosshairs -->
<div class="section-title" style="margin-top: 14px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
    <span>🏭 Industry-Grouped 6-Month History & Highlights (Synchronized Group Crosshairs)</span>
    <span style="font-size: 0.68rem; font-weight: normal; color: var(--text-muted); background: var(--bg-card); padding: 3px 8px; border-radius: 4px; border: 1px solid var(--border-color);">
        <span style="color: var(--accent-yellow); font-weight: bold;">-- -</span> Yellow Dotted Line: 30D Moving Avg &nbsp;|&nbsp;
        <span style="color: rgba(255,255,255,0.7); font-weight: bold;">---</span> White Dotted Line: Start Price Line &nbsp;|&nbsp;
        <span style="color: rgba(255,255,255,0.6);">┆</span> Monthly Boundaries &nbsp;|&nbsp;
        <span style="color: rgba(255,255,255,0.4);">┄</span> Price Grid Levels
    </span>
</div>
{build_industry_grouped_grid(data_list)}

</div>

<!-- Floating Side Dual-Axis Crosshair Sparkline Popup (For Tables Only) -->
<div id="sideSparklinePopup" onclick="event.stopPropagation()">
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
        <span id="popTicker" style="color: var(--accent-cyan); font-weight: bold; font-size: 0.9rem;"></span>
        <span style="cursor: pointer; font-size: 1rem; color: var(--text-muted);" onclick="closeSidePopup()">&times;</span>
    </div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; gap: 4px;">
        <div id="popInfo" style="font-size: 0.7rem; line-height: 1.3;"></div>
        <div id="popReturnsContainer" style="display: flex; gap: 3px; flex-wrap: wrap; justify-content: flex-end;"></div>
    </div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
        <div id="popHoverTip" style="font-size: 0.68rem; color: var(--accent-yellow); font-family: monospace; font-weight: bold; background: rgba(250,204,21,0.1); padding: 2px 6px; border-radius: 4px; border: 1px solid rgba(250,204,21,0.3); width: 100%; text-align: center;">Hover or Tap chart for price & date</div>
    </div>
    <div style="display: flex; align-items: center; gap: 8px;">
        <div style="display: flex; flex-direction: column;">
            <svg id="popSvg" viewBox="0 0 320 110" width="320" height="110" style="background:var(--bg-dark); border-radius:6px; border:1px solid var(--border-color); cursor: crosshair; touch-action: none;">
                <line x1="0" y1="27.5" x2="320" y2="27.5" stroke="rgba(255,255,255,0.12)" stroke-dasharray="2,2"/>
                <line x1="0" y1="55" x2="320" y2="55" stroke="rgba(255,255,255,0.12)" stroke-dasharray="2,2"/>
                <line x1="0" y1="82.5" x2="320" y2="82.5" stroke="rgba(255,255,255,0.12)" stroke-dasharray="2,2"/>
                <g id="popMonthLines"></g>
                <line id="popBaseLine" x1="0" y1="55" x2="320" y2="55" stroke="rgba(255,255,255,0.55)" stroke-dasharray="3,3" stroke-width="1.2"/>
                <text id="popLabelHighIn" x="6" y="13" fill="#4ade80" font-size="10" font-family="monospace" font-weight="bold" style="paint-order: stroke; stroke: rgba(19,9,36,0.9); stroke-width: 3px; pointer-events: none;"></text>
                <text id="popLabelLowIn" x="6" y="103" fill="#f87171" font-size="10" font-family="monospace" font-weight="bold" style="paint-order: stroke; stroke: rgba(19,9,36,0.9); stroke-width: 3px; pointer-events: none;"></text>
                <polyline id="popMAPolyline" fill="none" stroke="rgba(250, 204, 21, 0.65)" stroke-width="1.5" stroke-dasharray="3,2" points=""/>
                <polyline id="popPolyline" fill="none" stroke-width="2" points=""/>
                <line id="hoverLineX" x1="0" y1="0" x2="0" y2="110" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" style="display: none;"/>
                <line id="hoverLineY" x1="0" y1="0" x2="320" y2="0" stroke="var(--accent-cyan)" stroke-width="1" stroke-dasharray="1,1" style="display: none;"/>
                <circle id="hoverDot" cx="0" cy="0" r="4" fill="var(--accent-cyan)" stroke="#fff" stroke-width="1" style="display: none;"/>
            </svg>
            <div style="display: flex; justify-content: space-between; font-size: 0.62rem; color: var(--text-muted); font-weight: 600; margin-top: 3px; padding: 0 2px;">
                <span id="labelStart"></span>
                <span id="labelMidDate"></span>
                <span id="labelEnd"></span>
            </div>
        </div>
        <div style="display: flex; flex-direction: column; justify-content: space-between; height: 110px; font-size: 0.65rem; font-family: monospace; color: var(--text-muted); font-weight: bold; margin-bottom: 14px;">
            <span id="labelMax"></span>
            <span id="labelMid"></span>
            <span id="labelMin"></span>
        </div>
    </div>
    <div id="popImportance" style="font-size: 0.68rem; color: var(--text-main); margin-top: 6px; padding: 4px; background: rgba(56,189,248,0.1); border-radius: 4px; border: 1px solid rgba(56,189,248,0.3);"></div>
    <div style="margin-top: 6px; text-align: center;">
        <a id="popYahooLink" href="#" target="_blank" rel="noopener noreferrer" style="color:var(--accent-cyan); text-decoration:underline; font-size:0.68rem; font-weight:bold;">Yahoo Finance ↗</a>
    </div>
</div>

<script>{js_code}</script>

</body></html>"""

date_filename_str = today.strftime("%Y.%m.%d")
output_filename = f"JacobsStockDashboard.{date_filename_str}.html"
output_path = os.path.join(os.getcwd(), output_filename)
index_path = os.path.join(os.getcwd(), "index.html")

with open(output_path, "w", encoding="utf-8") as f:
    f.write(html_content)

shutil.copyfile(output_path, index_path)

print(f"\n🌐 Dashboard successfully generated and saved to: {output_filename}")
print(f"📄 Mirrored copy created at: index.html")
print(f"⏱️ Timestamp included: {generation_timestamp_str}")

try:
    print("\n🔄 Syncing and pushing dashboard to GitHub...")
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(["git", "config", "user.email", "github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "add", output_path], check=True)
    subprocess.run(["git", "add", index_path], check=True)
    if "__file__" in globals():
        subprocess.run(["git", "add", os.path.abspath(__file__)], check=True)
    has_changes = subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0
    if has_changes:
        commit_message = f"Auto-update stock dashboard for {today.strftime('%b %d, %Y')}"
        subprocess.run(["git", "commit", "-m", commit_message], check=True)
        subprocess.run(["git", "push", "origin", "main"], check=True)
        print("🚀 Successfully pushed files to GitHub!")
    else:
        print("ℹ️ No changes detected; skipping commit/push.")
except Exception as e:
    print(f"⚠️ Git auto-push skipped or failed: {e}")

if "GITHUB_ACTIONS" not in os.environ:
    webbrowser.open(f"file://{os.path.abspath(output_path)}")

print("\n🎉 ALL TASKS COMPLETE: Patched dashboard generated!")
