"""Diagnose what really drives the QQQ 1h bracket numbers: skill or just the bull
market? Compares the strategy to simply holding QQQ, and breaks P&L down by year.
"""
import os
import numpy as np
import pandas as pd

from daily_engine import prepare_daily
from bracket_bot import backtest, SIGNALS, ACCOUNT

HERE = os.path.dirname(os.path.abspath(__file__))

df = prepare_daily(pd.read_csv(os.path.join(HERE, "QQQ_1h.csv")))
df["year"] = pd.to_datetime(df["ts"]).dt.year

print("QQQ 1h window:", df["date"].iloc[0], "->", df["date"].iloc[-1], f"({len(df)} bars)\n")

# 1) Buy & hold QQQ over the same window, and per year
print("=== JUST HOLDING QQQ (buy & hold) — the benchmark to beat ===")
full_ret = (df["close"].iloc[-1] / df["close"].iloc[0] - 1) * 100
print(f"  Full window total return: {full_ret:+.1f}%")
for y, g in df.groupby("year"):
    r = (g["close"].iloc[-1] / g["close"].iloc[0] - 1) * 100
    print(f"    {y}: QQQ {r:+6.1f}%   (price {g['close'].iloc[0]:.0f} -> {g['close'].iloc[-1]:.0f})")

# 2) IS/OOS price behaviour (the split bracket_bot uses)
cut = int(len(df) * 0.70)
is_df, oos_df = df.iloc[:cut], df.iloc[cut:]
for nm, seg in (("IN-SAMPLE", is_df), ("OUT-SAMPLE", oos_df)):
    r = (seg["close"].iloc[-1] / seg["close"].iloc[0] - 1) * 100
    print(f"  {nm}: {seg['date'].iloc[0]} .. {seg['date'].iloc[-1]} | QQQ {r:+.1f}%")

# 3) Strategy P&L per calendar year vs always-long, momentum 1:3
print("\n=== STRATEGY P&L BY YEAR (risk $500, R:R 1:3) — is it skill or drift? ===")
print(f"  {'year':6} | {'QQQ %':>7} | {'momentum $':>11} | {'always_long $':>13}")
for y, g in df.groupby("year"):
    g = g.reset_index(drop=True)
    if len(g) < 30:
        continue
    qret = (g["close"].iloc[-1] / g["close"].iloc[0] - 1) * 100
    m_mom = backtest(g, SIGNALS["momentum"], rr=3.0)
    m_al = backtest(g, SIGNALS["always_long"], rr=3.0)
    print(f"  {y:6} | {qret:+6.1f}% | {m_mom['net_usd']:10,.0f} | {m_al['net_usd']:12,.0f}")

# 4) momentum long vs short legs: where does the money come from?
print("\n=== momentum: long-only vs short-only (R:R 1:2, full window) ===")
m_long = backtest(df.reset_index(drop=True), SIGNALS["momentum"], rr=2.0, allow_short=False)
print(f"  long trades only : win {m_long['win_rate']:.1f}% | PF {m_long['pf']:.2f} | "
      f"${m_long['net_usd']:,.0f} total | n {m_long['n']}")

print("\nIf 'always_long' ~= the signal, and profit lands in the up years, it's BETA")
print("(the market rising), not ALPHA (the entry being smart). Beta reverses in a bear.")
