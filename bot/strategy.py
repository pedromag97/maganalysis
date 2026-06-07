"""Strategy brain — pure, no I/O. IDENTICAL logic to the backtest so live == tested.

Entry: trend-aligned pullback (Connors-style)
  - long  when close > SMA200 and RSI(2) < rsi_low   (dip in an uptrend)
  - short when close < SMA200 and RSI(2) > rsi_high  (rip in a downtrend)
Exit is a fixed bracket: stop at 1R (stop_atr * ATR), target at rr * R.
Risk per trade is a fixed $ amount -> position size = risk_usd / stop_distance.

Kill-switch (the user's instinct, as a RULE): the bot tracks its OWN realised equity
curve; when equity falls below its N-trade moving average, new entries are paused
until equity recovers above the average. Backtests showed this cuts max drawdown
(~15%% -> ~10%%) on bear-inclusive data without hurting return.
"""
from __future__ import annotations

import dataclasses as dc
from typing import Optional

import numpy as np
import pandas as pd


@dc.dataclass
class StrategyConfig:
    signal: str = "trend_pullback"   # or "momentum"
    rsi_low: float = 30.0
    rsi_high: float = 70.0
    stop_atr: float = 1.0            # 1R = stop_atr * ATR
    rr: float = 2.0                  # reward:risk
    atr_len: int = 14
    sma_fast: int = 50
    sma_slow: int = 200
    rsi_len: int = 2
    allow_short: bool = True
    risk_usd: float = 500.0          # max loss per trade
    killswitch_ma: int = 20          # trades; 0 disables
    killswitch_band: float = 0.015   # hysteresis: alert only beyond +/-1.5% of the MA


@dc.dataclass
class Order:
    direction: int       # +1 long, -1 short
    entry: float
    stop: float
    target: float
    size: float          # units / lots-equivalent (risk_usd / stop_distance)
    reason: str


def add_indicators(df: pd.DataFrame, cfg: StrategyConfig) -> pd.DataFrame:
    """df needs columns: open, high, low, close. Returns a copy with indicators."""
    df = df.copy()
    c = df["close"]
    df["sma_fast"] = c.rolling(cfg.sma_fast).mean()
    df["sma_slow"] = c.rolling(cfg.sma_slow).mean()
    pc = c.shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.rolling(cfg.atr_len).mean()
    n = cfg.rsi_len
    delta = c.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    df["rsi"] = 100 - 100 / (1 + rs)
    return df


def signal_direction(row, cfg: StrategyConfig) -> int:
    """Return +1 / -1 / 0 for the latest CLOSED bar (row)."""
    if pd.isna(row.get("atr")) or pd.isna(row.get("sma_slow")):
        return 0
    if cfg.signal == "momentum":
        if pd.isna(row.get("sma_fast")):
            return 0
        if row["sma_fast"] > row["sma_slow"]:
            return 1
        return -1 if cfg.allow_short else 0
    # trend_pullback (default)
    if pd.isna(row.get("rsi")):
        return 0
    if row["close"] > row["sma_slow"] and row["rsi"] < cfg.rsi_low:
        return 1
    if cfg.allow_short and row["close"] < row["sma_slow"] and row["rsi"] > cfg.rsi_high:
        return -1
    return 0


def killswitch_on(equity_history: list[float], cfg: StrategyConfig) -> bool:
    """True = trading allowed. Equity history is the realised account equity after
    each closed trade (most recent last). ON when equity >= its N-trade MA."""
    if cfg.killswitch_ma <= 0 or len(equity_history) < 2:
        return True
    s = pd.Series(equity_history)
    ma = s.rolling(cfg.killswitch_ma, min_periods=1).mean().iloc[-1]
    return equity_history[-1] >= ma


class ShadowTracker:
    """Always-trading 'shadow' book used ONLY to drive the kill-switch, so the switch
    keeps updating even while real trading is paused (avoids the stuck-OFF deadlock).
    Mirrors the backtest's hypothetical trade stream bar-by-bar."""

    def __init__(self, cfg: StrategyConfig, start_equity: float = 100_000.0):
        self.cfg = cfg
        self.equity = start_equity
        self.equity_history = [start_equity]
        self._pos = None

    def update(self, bar):
        """Feed one CLOSED bar (a row with open/high/low/close + indicators)."""
        cfg = self.cfg
        # 1) manage a virtual position against THIS bar
        if self._pos is not None:
            p = self._pos
            exit_price = None
            if p["dir"] == 1:
                if bar["low"] <= p["stop"]:
                    exit_price = p["stop"]
                elif bar["high"] >= p["target"]:
                    exit_price = p["target"]
            else:
                if bar["high"] >= p["stop"]:
                    exit_price = p["stop"]
                elif bar["low"] <= p["target"]:
                    exit_price = p["target"]
            if exit_price is not None:
                self.equity += p["dir"] * (exit_price - p["entry"]) * p["size"]
                self.equity_history.append(self.equity)
                self._pos = None
        # 2) open a new virtual position on this bar's signal
        if self._pos is None:
            o = build_order(bar, cfg)
            if o:
                self._pos = {"dir": o.direction, "entry": o.entry, "stop": o.stop,
                             "target": o.target, "size": o.size}

    def allowed(self) -> bool:
        return killswitch_on(self.equity_history, self.cfg)

    def ma(self) -> float:
        """N-trade moving average of the shadow equity (the kill-switch reference)."""
        if self.cfg.killswitch_ma <= 0 or len(self.equity_history) < 2:
            return self.equity_history[-1]
        window = self.equity_history[-self.cfg.killswitch_ma:]
        return sum(window) / len(window)

    def health(self, current_state: bool) -> bool:
        """Hysteresis state machine for the ALERT. Degrade only when equity is more
        than `band` below the MA; recover only when more than `band` above it."""
        band = self.cfg.killswitch_band
        ref = self.ma()
        eq = self.equity_history[-1]
        if current_state and eq < ref * (1 - band):
            return False   # degraded
        if not current_state and eq > ref * (1 + band):
            return True    # recovered
        return current_state


def build_order(row, cfg: StrategyConfig) -> Optional[Order]:
    """Given the latest closed bar, produce a bracket order or None."""
    d = signal_direction(row, cfg)
    if d == 0:
        return None
    entry = float(row["close"])
    risk_dist = cfg.stop_atr * float(row["atr"])
    if risk_dist <= 0:
        return None
    stop = entry - d * risk_dist
    target = entry + d * cfg.rr * risk_dist
    size = cfg.risk_usd / risk_dist
    return Order(direction=d, entry=entry, stop=stop, target=target, size=size,
                 reason=cfg.signal)
