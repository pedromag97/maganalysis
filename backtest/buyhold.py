"""Buy-and-hold reality check: the index ALREADY returns ~12%/yr. The obstacle for a
prop account is not the return — it's the drawdown the return comes with."""
import os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def stats(f, label):
    df = pd.read_csv(os.path.join(HERE, f))
    c = df["close"].values
    yrs = (pd.Timestamp(df["date"].iloc[-1]) - pd.Timestamp(df["date"].iloc[0])).days / 365.25
    cagr = (c[-1] / c[0]) ** (1 / yrs) - 1
    peak = np.maximum.accumulate(c)
    dd = (c - peak) / peak
    maxdd = -dd.min()
    # worst single day
    rets = np.diff(c) / c[:-1]
    worst_day = -rets.min()
    print(f"{label:14} | {yrs:4.0f}y | CAGR {cagr*100:5.1f}%/yr | max DD {maxdd*100:5.1f}% | "
          f"worst day {worst_day*100:4.1f}%")


print("BUY & HOLD (just hold the index, no trading):")
print("-" * 78)
stats("NDX_1d.csv", "NASDAQ-100")
stats("GSPC_1d.csv", "S&P 500")
print("-" * 78)
print("FTMO hard limits: max DD 10%, max daily loss 5%.")
print("=> The index BEATS 12%/yr easily, but its drawdown is 3-8x the FTMO limit.")
print("   The wall is the 10% drawdown cap, not the 12% return.")
