"""Candidate intraday edges for 1h NASDAQ-100. Long & short, one entry per day.

Each strategy is stateful only to enforce "first signal of the day wins" (caps at
~1 trade/day, matching the user's 'validated edge over frequency' preference). Few,
round parameters — no fine-tuning.
"""
from __future__ import annotations

from engine import Signal


class _OncePerDay:
    def __init__(self):
        self._fired = set()

    def _can_fire(self, day):
        return day not in self._fired

    def _mark(self, day):
        self._fired.add(day)

    def reset(self):
        self._fired = set()


class ORB(_OncePerDay):
    """Opening-range breakout. First 1h bar sets the range; trade the first close
    beyond it, in the direction of the EMA200 trend (optional)."""
    name = "ORB (opening-range breakout)"

    def __init__(self, stop_atr=1.5, target_r=1.5, trend_filter=True):
        super().__init__()
        self.stop_atr = stop_atr
        self.target_r = target_r
        self.trend_filter = trend_filter

    def signal(self, day, i):
        if i < 1:
            return None
        row = day.iloc[i]
        prev = day.iloc[i - 1]
        day_key = row["date"]
        if not self._can_fire(day_key) or row["atr"] != row["atr"]:  # NaN atr guard
            return None
        up_trend = row["close"] > row["ema200"]
        # long breakout
        if row["close"] > row["or_high"] and prev["close"] <= row["or_high"]:
            if self.trend_filter and not up_trend:
                return None
            self._mark(day_key)
            stop = row["close"] - self.stop_atr * row["atr"]
            target = row["close"] + self.target_r * self.stop_atr * row["atr"]
            return Signal(1, stop, target)
        # short breakout
        if row["close"] < row["or_low"] and prev["close"] >= row["or_low"]:
            if self.trend_filter and up_trend:
                return None
            self._mark(day_key)
            stop = row["close"] + self.stop_atr * row["atr"]
            target = row["close"] - self.target_r * self.stop_atr * row["atr"]
            return Signal(-1, stop, target)
        return None


class PriorDayBreakout(_OncePerDay):
    """Break of the prior day's high (long) or low (short)."""
    name = "Prior-day high/low breakout"

    def __init__(self, stop_atr=1.5, target_r=1.5, trend_filter=False):
        super().__init__()
        self.stop_atr = stop_atr
        self.target_r = target_r
        self.trend_filter = trend_filter

    def signal(self, day, i):
        if i < 1:
            return None
        row = day.iloc[i]
        prev = day.iloc[i - 1]
        day_key = row["date"]
        if not self._can_fire(day_key) or row["atr"] != row["atr"]:
            return None
        if row["pdh"] != row["pdh"] or row["pdl"] != row["pdl"]:
            return None
        up_trend = row["close"] > row["ema200"]
        if row["close"] > row["pdh"] and prev["close"] <= row["pdh"]:
            if self.trend_filter and not up_trend:
                return None
            self._mark(day_key)
            stop = row["close"] - self.stop_atr * row["atr"]
            target = row["close"] + self.target_r * self.stop_atr * row["atr"]
            return Signal(1, stop, target)
        if row["close"] < row["pdl"] and prev["close"] >= row["pdl"]:
            if self.trend_filter and up_trend:
                return None
            self._mark(day_key)
            stop = row["close"] + self.stop_atr * row["atr"]
            target = row["close"] - self.target_r * self.stop_atr * row["atr"]
            return Signal(-1, stop, target)
        return None


class VWAPReversion(_OncePerDay):
    """Mean-reversion: fade a stretch from session VWAP, but only WITH the daily
    trend (buy dips in uptrends, sell rips in downtrends). Target = VWAP."""
    name = "VWAP mean-reversion (trend-aligned)"

    def __init__(self, stretch_atr=1.0, stop_atr=1.5):
        super().__init__()
        self.stretch_atr = stretch_atr
        self.stop_atr = stop_atr

    def signal(self, day, i):
        if i < 1:
            return None
        row = day.iloc[i]
        day_key = row["date"]
        if not self._can_fire(day_key) or row["atr"] != row["atr"]:
            return None
        if row["vwap"] != row["vwap"]:
            return None
        up_trend = row["ema50"] > row["ema200"]
        stretch = self.stretch_atr * row["atr"]
        # buy a dip below VWAP in an uptrend
        if up_trend and row["close"] < row["vwap"] - stretch:
            self._mark(day_key)
            stop = row["close"] - self.stop_atr * row["atr"]
            return Signal(1, stop, target=row["vwap"])
        # sell a rip above VWAP in a downtrend
        if (not up_trend) and row["close"] > row["vwap"] + stretch:
            self._mark(day_key)
            stop = row["close"] + self.stop_atr * row["atr"]
            return Signal(-1, stop, target=row["vwap"])
        return None


ALL = {
    "orb": ORB,
    "orb_notrend": lambda: ORB(trend_filter=False),
    "pdb": PriorDayBreakout,
    "vwap": VWAPReversion,
}
