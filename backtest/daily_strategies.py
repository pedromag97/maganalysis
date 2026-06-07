"""Daily swing edges for index proxies. Long & short. Few, round parameters.

Each carries a catastrophic ATR stop (for position sizing + gap protection) plus
its own rule-based exit. The RSI-2 mean-reversion is the classic Connors edge that
has a genuine documented track record on equity indices.
"""
from __future__ import annotations

from daily_engine import Signal


class RSI2Reversion:
    """Connors-style: buy short-term oversold dips ABOVE the 200-SMA (and short
    overbought rips below it). Exit when price reverts past the 5-SMA."""
    name = "RSI(2) mean-reversion (Connors)"

    def __init__(self, lo=10.0, hi=90.0, stop_atr=2.5, allow_short=True):
        self.lo, self.hi, self.stop_atr, self.allow_short = lo, hi, stop_atr, allow_short

    def entry(self, df, i):
        r = df.iloc[i]
        if r[["sma200", "sma5", "atr", "rsi2"]].isna().any():
            return None
        if r["close"] > r["sma200"] and r["rsi2"] < self.lo:
            return Signal(1, r["close"] - self.stop_atr * r["atr"])
        if self.allow_short and r["close"] < r["sma200"] and r["rsi2"] > self.hi:
            return Signal(-1, r["close"] + self.stop_atr * r["atr"])
        return None

    def manage(self, df, i, pos):
        r = df.iloc[i]
        if pos["direction"] == 1:
            return None, bool(r["close"] > r["sma5"])
        return None, bool(r["close"] < r["sma5"])


class MACrossTrend:
    """50/200 SMA crossover, long & short. Enter on the fresh cross, exit on the
    opposite cross. Classic slow trend-follower (few trades, long holds)."""
    name = "50/200 SMA crossover trend"

    def __init__(self, stop_atr=3.0, allow_short=True):
        self.stop_atr, self.allow_short = stop_atr, allow_short

    def entry(self, df, i):
        r, pr = df.iloc[i], df.iloc[i - 1]
        if r[["sma50", "sma200", "atr"]].isna().any() or pr[["sma50", "sma200"]].isna().any():
            return None
        cross_up = pr["sma50"] <= pr["sma200"] and r["sma50"] > r["sma200"]
        cross_dn = pr["sma50"] >= pr["sma200"] and r["sma50"] < r["sma200"]
        if cross_up:
            return Signal(1, r["close"] - self.stop_atr * r["atr"])
        if self.allow_short and cross_dn:
            return Signal(-1, r["close"] + self.stop_atr * r["atr"])
        return None

    def manage(self, df, i, pos):
        r = df.iloc[i]
        if pos["direction"] == 1:
            return None, bool(r["sma50"] < r["sma200"])
        return None, bool(r["sma50"] > r["sma200"])


class DonchianTrail:
    """20-day Donchian breakout in the direction of the 200-SMA, with a chandelier
    ATR trailing stop and a 10-day opposite-channel exit."""
    name = "Donchian breakout + ATR trail"

    def __init__(self, stop_atr=3.0, allow_short=True):
        self.stop_atr, self.allow_short = stop_atr, allow_short

    def entry(self, df, i):
        r = df.iloc[i]
        if r[["dc_hi", "dc_lo", "sma200", "atr"]].isna().any():
            return None
        if r["close"] > r["dc_hi"] and r["close"] > r["sma200"]:
            return Signal(1, r["close"] - self.stop_atr * r["atr"])
        if self.allow_short and r["close"] < r["dc_lo"] and r["close"] < r["sma200"]:
            return Signal(-1, r["close"] + self.stop_atr * r["atr"])
        return None

    def manage(self, df, i, pos):
        r = df.iloc[i]
        # chandelier trail off the running extreme since entry
        if pos["direction"] == 1:
            pos["hh"] = max(pos.get("hh", pos["entry"]), r["high"])
            trail = pos["hh"] - self.stop_atr * r["atr"]
            return trail, bool(r["close"] < r["dc_lo10"])
        pos["ll"] = min(pos.get("ll", pos["entry"]), r["low"])
        trail = pos["ll"] + self.stop_atr * r["atr"]
        return trail, bool(r["close"] > r["dc_hi10"])
