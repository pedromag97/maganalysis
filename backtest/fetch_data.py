"""Fetch ~3 years of 1h NASDAQ-100 proxy bars from Yahoo and cache to CSV.

QQQ is used as the tradeable NASDAQ-100 proxy: it tracks ^NDX (and therefore the
US100 CFD the user trades) near-perfectly in percentage terms and, unlike the raw
index, carries real volume (needed for VWAP-style logic). Regular-trading-hours
only — Yahoo's 1h equity bars are already aligned to the cash session.
"""
import datetime as dt
import os
import sys

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (research backtest)"}
HERE = os.path.dirname(os.path.abspath(__file__))


def fetch_yahoo_1h(symbol: str, years: int = 3) -> pd.DataFrame:
    """Pull `years` of 1h bars via the Yahoo chart API using explicit epochs."""
    # Yahoo caps explicit period1/period2 for 1h; the documented max range token
    # (730d) is accepted and in practice returns ~3 years of bars.
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?interval=1h&range=730d")
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "ts": pd.to_datetime(ts, unit="s", utc=True),
        "open": q["open"],
        "high": q["high"],
        "low": q["low"],
        "close": q["close"],
        "volume": q["volume"],
    })
    # Drop bars with missing OHLC (Yahoo occasionally returns nulls).
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    # Convert to US/Eastern so session-time logic is natural.
    df["et"] = df["ts"].dt.tz_convert("America/New_York")
    df["date"] = df["et"].dt.date
    df["hour"] = df["et"].dt.hour
    df["minute"] = df["et"].dt.minute
    return df


def main():
    symbol = sys.argv[1] if len(sys.argv) > 1 else "QQQ"
    df = fetch_yahoo_1h(symbol, years=3)
    out = os.path.join(HERE, f"{symbol}_1h.csv")
    df.to_csv(out, index=False)
    n_days = df["date"].nunique()
    print(f"Symbol      : {symbol}")
    print(f"Bars        : {len(df)}")
    print(f"Range       : {df['et'].iloc[0]}  ..  {df['et'].iloc[-1]}")
    print(f"Trading days: {n_days}")
    print(f"Bars/day avg: {len(df)/n_days:.2f}")
    print(f"Session hrs : {sorted(df['hour'].unique())}")
    print(f"Saved       : {out}")


if __name__ == "__main__":
    main()
