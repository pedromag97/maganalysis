"""Fetch full daily history for index proxies from Yahoo and cache to CSV.

Daily bars have no Yahoo range cap, so we get decades — a huge sample for robust
IS/OOS validation. ^NDX (NASDAQ-100, ~1985+) and ^GSPC (S&P 500) match the user's
US100 / US500 CFDs near-perfectly in percentage terms.
"""
import datetime as dt
import os
import sys

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (research backtest)"}
HERE = os.path.dirname(os.path.abspath(__file__))


def fetch_yahoo_daily(symbol: str) -> pd.DataFrame:
    p1 = 0  # 1970; Yahoo returns from the symbol's actual inception
    p2 = int(dt.datetime.now(dt.UTC).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?interval=1d&period1={p1}&period2={p2}")
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "ts": pd.to_datetime(ts, unit="s", utc=True),
        "open": q["open"], "high": q["high"], "low": q["low"],
        "close": q["close"], "volume": q["volume"],
    }).dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    df["date"] = df["ts"].dt.tz_convert("America/New_York").dt.date
    return df


def main():
    symbol = sys.argv[1] if len(sys.argv) > 1 else "^NDX"
    df = fetch_yahoo_daily(symbol)
    safe = symbol.replace("^", "").replace("=", "")
    out = os.path.join(HERE, f"{safe}_1d.csv")
    df.to_csv(out, index=False)
    print(f"Symbol : {symbol}")
    print(f"Bars   : {len(df)}")
    print(f"Range  : {df['date'].iloc[0]} .. {df['date'].iloc[-1]}")
    print(f"Years  : {(pd.Timestamp(df['date'].iloc[-1]) - pd.Timestamp(df['date'].iloc[0])).days/365.25:.1f}")
    print(f"Saved  : {out}")


if __name__ == "__main__":
    main()
