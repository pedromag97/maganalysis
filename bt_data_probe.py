"""Probe free data sources for multi-year intraday NASDAQ history.
Reports, per source: success/fail, oldest bar, newest bar, total bars, bar interval.
No API keys. Pure reachability + coverage test before building the backtest.
"""
import io
import sys
import datetime as dt

import requests

UA = {"User-Agent": "Mozilla/5.0 (research backtest data probe)"}


def line(s):
    print(s, flush=True)


def probe_yahoo():
    """yfinance backend: 1h limited to ~730d, 15m to ~60d. Test ^NDX and QQQ at 1h."""
    line("\n=== YAHOO (query1.finance.yahoo.com) ===")
    for sym in ("%5ENDX", "QQQ"):
        for interval, rng in (("1h", "730d"), ("15m", "60d")):
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
                   f"?interval={interval}&range={rng}")
            try:
                r = requests.get(url, headers=UA, timeout=15)
                j = r.json()
                res = j.get("chart", {}).get("result")
                if not res:
                    line(f"  {sym:8} {interval:4} -> no result ({j.get('chart',{}).get('error')})")
                    continue
                ts = res[0].get("timestamp") or []
                if not ts:
                    line(f"  {sym:8} {interval:4} -> 0 bars")
                    continue
                first = dt.datetime.utcfromtimestamp(ts[0]).date()
                last = dt.datetime.utcfromtimestamp(ts[-1]).date()
                line(f"  {sym:8} {interval:4} -> {len(ts):6} bars  {first} .. {last}")
            except Exception as e:
                line(f"  {sym:8} {interval:4} -> FAIL {type(e).__name__}: {str(e)[:60]}")


def probe_stooq():
    """Stooq free CSV. Daily history is long; intraday (i=5) is limited. Test ^ndx daily + 5m."""
    line("\n=== STOOQ (stooq.com) ===")
    tests = [
        ("^ndx daily", "https://stooq.com/q/d/l/?s=^ndx&i=d"),
        ("^ndx 5min", "https://stooq.com/q/d/l/?s=^ndx&i=5"),
        ("^spx 5min", "https://stooq.com/q/d/l/?s=^spx&i=5"),
    ]
    for name, url in tests:
        try:
            r = requests.get(url, headers=UA, timeout=15)
            txt = r.text.strip()
            rows = [x for x in txt.splitlines() if x and not x.lower().startswith("date")]
            if not rows or "exceeded" in txt.lower() or "no data" in txt.lower():
                line(f"  {name:12} -> empty/limited: {txt[:70]!r}")
                continue
            first = rows[0].split(",")[0]
            last = rows[-1].split(",")[0]
            line(f"  {name:12} -> {len(rows):6} rows  {first} .. {last}")
        except Exception as e:
            line(f"  {name:12} -> FAIL {type(e).__name__}: {str(e)[:60]}")


def probe_dukascopy():
    """Dukascopy free datafeed: bi5 files per hour. Test one recent hour for USA100/USATECHIDXUSD."""
    line("\n=== DUKASCOPY (datafeed.dukascopy.com) ===")
    # File path: /datafeed/{INSTRUMENT}/{YYYY}/{MM-1:02}/{DD:02}/{HH:02}h_ticks.bi5
    # Month is 0-indexed in Dukascopy URLs.
    now = dt.datetime.utcnow()
    probe_day = now - dt.timedelta(days=5)
    for inst in ("USATECHIDXUSD", "USA500IDXUSD"):
        url = (f"https://datafeed.dukascopy.com/datafeed/{inst}/"
               f"{probe_day.year}/{probe_day.month-1:02d}/{probe_day.day:02d}/10h_ticks.bi5")
        try:
            r = requests.get(url, headers=UA, timeout=15)
            line(f"  {inst:16} -> HTTP {r.status_code}, {len(r.content)} bytes "
                 f"({'has data' if len(r.content) > 0 else 'empty'})")
        except Exception as e:
            line(f"  {inst:16} -> FAIL {type(e).__name__}: {str(e)[:60]}")


if __name__ == "__main__":
    line("Data coverage probe — looking for MULTI-YEAR intraday NASDAQ history")
    line(f"now (UTC): {dt.datetime.utcnow().isoformat()}")
    probe_yahoo()
    probe_stooq()
    probe_dukascopy()
    line("\nDone.")
