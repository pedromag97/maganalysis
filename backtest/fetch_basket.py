"""Fetch a basket of liquid, deliberately *uncorrelated* ETFs (daily, full history)
to test whether diversifying the RSI(2) edge across markets lifts the Calmar ratio
enough to reach ~1%/month at FTMO-safe drawdown.

Mix: US large/tech/small, intl developed, emerging, Japan, gold, long treasuries,
REITs, broad commodities. Treasuries/gold are the key diversifiers (often rise when
equities fall), which is what can shrink portfolio drawdown.
"""
import datetime as dt
import os

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (research backtest)"}
HERE = os.path.dirname(os.path.abspath(__file__))

BASKET = {
    "SPY": "S&P 500", "QQQ": "Nasdaq-100", "IWM": "US small-cap",
    "EFA": "Intl developed", "EEM": "Emerging mkts", "EWJ": "Japan",
    "GLD": "Gold", "TLT": "Long treasuries", "IYR": "US REITs", "DBC": "Commodities",
}


def fetch(symbol):
    p2 = int(dt.datetime.now(dt.UTC).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?interval=1d&period1=0&period2={p2}")
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "ts": pd.to_datetime(res["timestamp"], unit="s", utc=True),
        "open": q["open"], "high": q["high"], "low": q["low"],
        "close": q["close"], "volume": q["volume"],
    }).dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    df["date"] = df["ts"].dt.tz_convert("America/New_York").dt.date
    return df


def main():
    os.makedirs(os.path.join(HERE, "basket"), exist_ok=True)
    for sym, name in BASKET.items():
        try:
            df = fetch(sym)
            df.to_csv(os.path.join(HERE, "basket", f"{sym}.csv"), index=False)
            print(f"{sym:5} {name:16} | {len(df):5} bars | {df['date'].iloc[0]} .. {df['date'].iloc[-1]}")
        except Exception as e:
            print(f"{sym:5} FAILED: {type(e).__name__}: {str(e)[:60]}")


if __name__ == "__main__":
    main()
