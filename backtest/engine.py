"""Intraday backtest engine with FTMO-style risk controls.

Mechanics handled here (so strategies only declare *when* to enter):
- Fixed-fractional position sizing: risk a fixed % of current equity per trade,
  derived from the strategy's stop distance.
- ATR-based or structural stops, optional R-multiple target, forced flat at EOD
  (pure intraday — no overnight exposure, which also sidesteps gap risk).
- Daily-loss circuit breaker: if the day's loss (realized + open) breaches a buffer
  threshold BELOW the 5% FTMO hard limit, close and stop trading for the day.
- Realistic round-trip cost in bps on notional (spread + slippage + commission).

A Strategy implements .signal(day, i) -> Signal | None, where `day` is that day's
DataFrame slice (with precomputed indicators) and `i` is the bar index within the day.
"""
from __future__ import annotations

import dataclasses as dc
from typing import Callable, Optional

import numpy as np
import pandas as pd


@dc.dataclass
class Signal:
    direction: int          # +1 long, -1 short
    stop: float             # stop price
    target: Optional[float] = None  # optional take-profit price


@dc.dataclass
class Trade:
    day: object
    direction: int
    entry_ts: object
    entry: float
    exit_ts: object
    exit: float
    qty: float
    pnl: float              # net $ after costs
    pnl_pct: float          # net $ / equity-at-entry
    reason: str             # 'stop' | 'target' | 'eod' | 'breaker'


@dc.dataclass
class Params:
    risk_pct: float = 0.004        # 0.4% of equity risked per trade
    cost_rt_bps: float = 3.0       # round-trip cost (bps of notional): spread+slip+commission
    daily_breaker_pct: float = 0.035   # stop the day at -3.5% (buffer under 5% FTMO limit)
    initial_equity: float = 100_000.0
    last_entry_hour: int = 14      # no NEW entries at/after this ET hour (let trades develop)


class Backtest:
    def __init__(self, df: pd.DataFrame, strategy, params: Params):
        self.df = df.reset_index(drop=True)
        self.strategy = strategy
        self.p = params

    def run(self) -> dict:
        p = self.p
        equity = p.initial_equity
        trades: list[Trade] = []
        daily_returns = []          # (date, day_return_pct, intraday_min_return_pct)
        equity_curve = [equity]

        for day, day_df in self.df.groupby("date", sort=True):
            day_df = day_df.reset_index(drop=True)
            n = len(day_df)
            day_start_equity = equity
            realized_today = 0.0
            intraday_min_equity = equity
            breaker_tripped = False

            pos = None  # dict: direction, entry, stop, target, qty, entry_ts

            for i in range(n):
                bar = day_df.iloc[i]
                is_last = (i == n - 1)

                # --- manage an open position ---
                if pos is not None:
                    exit_price = None
                    reason = None
                    # stop check first (conservative on intrabar ambiguity)
                    if pos["direction"] == 1 and bar["low"] <= pos["stop"]:
                        exit_price, reason = pos["stop"], "stop"
                    elif pos["direction"] == -1 and bar["high"] >= pos["stop"]:
                        exit_price, reason = pos["stop"], "stop"
                    # target check
                    elif pos["target"] is not None and pos["direction"] == 1 and bar["high"] >= pos["target"]:
                        exit_price, reason = pos["target"], "target"
                    elif pos["target"] is not None and pos["direction"] == -1 and bar["low"] <= pos["target"]:
                        exit_price, reason = pos["target"], "target"

                    # mark-to-market for the breaker (use current close if still open)
                    mtm_price = exit_price if exit_price is not None else bar["close"]
                    open_pnl = pos["direction"] * (mtm_price - pos["entry"]) * pos["qty"]
                    cur_equity = day_start_equity + realized_today + open_pnl
                    intraday_min_equity = min(intraday_min_equity, cur_equity)

                    # breaker: if day loss breaches buffer, force-exit this bar
                    day_loss = (cur_equity - day_start_equity) / day_start_equity
                    force_breaker = day_loss <= -p.daily_breaker_pct
                    if exit_price is None and (is_last or force_breaker):
                        exit_price = bar["close"]
                        reason = "breaker" if force_breaker else "eod"

                    if exit_price is not None:
                        gross = pos["direction"] * (exit_price - pos["entry"]) * pos["qty"]
                        notional = pos["qty"] * (pos["entry"] + exit_price)  # ~2x avg notional
                        cost = notional * (p.cost_rt_bps / 1e4) / 2 * 2  # rt bps on each leg
                        # simpler & explicit: cost on entry leg + exit leg
                        cost = (pos["qty"] * pos["entry"] + pos["qty"] * exit_price) * (p.cost_rt_bps / 2 / 1e4)
                        pnl = gross - cost
                        realized_today += pnl
                        equity = day_start_equity + realized_today
                        trades.append(Trade(
                            day=day, direction=pos["direction"], entry_ts=pos["entry_ts"],
                            entry=pos["entry"], exit_ts=bar["et"], exit=exit_price,
                            qty=pos["qty"], pnl=pnl, pnl_pct=pnl / day_start_equity,
                            reason=reason,
                        ))
                        pos = None
                        if force_breaker:
                            breaker_tripped = True

                # --- consider a new entry ---
                if (pos is None and not breaker_tripped and not is_last
                        and bar["hour"] < p.last_entry_hour):
                    sig = self.strategy.signal(day_df, i)
                    if sig is not None and sig.direction != 0:
                        entry = bar["close"]
                        stop_dist = abs(entry - sig.stop)
                        if stop_dist > 1e-9:
                            risk_amt = equity * p.risk_pct
                            qty = risk_amt / stop_dist
                            pos = {
                                "direction": sig.direction, "entry": entry,
                                "stop": sig.stop, "target": sig.target,
                                "qty": qty, "entry_ts": bar["et"],
                            }

            # end of day bookkeeping
            day_ret = (equity - day_start_equity) / day_start_equity
            intraday_min_ret = (intraday_min_equity - day_start_equity) / day_start_equity
            daily_returns.append((day, day_ret, intraday_min_ret))
            equity_curve.append(equity)

        return self._metrics(trades, daily_returns, equity_curve)

    def _metrics(self, trades, daily_returns, equity_curve) -> dict:
        p = self.p
        eq = np.array(equity_curve)
        final = eq[-1]
        net_pct = (final / p.initial_equity - 1) * 100

        # months covered
        if daily_returns:
            d0 = pd.Timestamp(daily_returns[0][0])
            d1 = pd.Timestamp(daily_returns[-1][0])
            n_months = max(1.0, (d1 - d0).days / 30.4375)
            n_days = len(daily_returns)
        else:
            n_months, n_days = 1.0, 0

        monthly_comp = ((final / p.initial_equity) ** (1 / n_months) - 1) * 100

        pnls = np.array([t.pnl for t in trades]) if trades else np.array([])
        wins = pnls[pnls > 0]
        losses = pnls[pnls < 0]
        gross_profit = wins.sum() if len(wins) else 0.0
        gross_loss = -losses.sum() if len(losses) else 0.0
        pf = (gross_profit / gross_loss) if gross_loss > 0 else float("inf")
        win_rate = (len(wins) / len(pnls) * 100) if len(pnls) else 0.0
        expectancy_pct = (np.mean([t.pnl_pct for t in trades]) * 100) if trades else 0.0

        # max drawdown on equity curve
        peak = np.maximum.accumulate(eq)
        dd = (eq - peak) / peak
        max_dd_pct = -dd.min() * 100 if len(dd) else 0.0

        # worst day (intraday min — what FTMO actually measures)
        intraday_mins = [r[2] for r in daily_returns]
        worst_day_intraday_pct = -min(intraday_mins) * 100 if intraday_mins else 0.0
        day_closes = [r[1] for r in daily_returns]
        worst_day_close_pct = -min(day_closes) * 100 if day_closes else 0.0

        trades_per_day = len(trades) / n_days if n_days else 0.0

        return {
            "trades": trades,
            "n_trades": len(trades),
            "net_pct": net_pct,
            "monthly_comp_pct": monthly_comp,
            "n_months": n_months,
            "n_days": n_days,
            "profit_factor": pf,
            "win_rate": win_rate,
            "expectancy_pct": expectancy_pct,
            "max_dd_pct": max_dd_pct,
            "worst_day_intraday_pct": worst_day_intraday_pct,
            "worst_day_close_pct": worst_day_close_pct,
            "trades_per_day": trades_per_day,
            "final_equity": final,
            "equity_curve": eq,
        }


# ---------- indicator prep ----------

def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Precompute indicators used by strategies: ATR, EMAs, session VWAP,
    prior-day H/L, opening-range H/L, and bar-within-day index."""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date if df["date"].dtype == object else df["date"]

    # True range / ATR(14) on the 1h series
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()

    df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
    df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()

    # session VWAP (resets each day)
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = tp * df["volume"].fillna(0)
    df["_pv"] = pv
    df["_v"] = df["volume"].fillna(0)
    df["cum_pv"] = df.groupby("date")["_pv"].cumsum()
    df["cum_v"] = df.groupby("date")["_v"].cumsum()
    df["vwap"] = df["cum_pv"] / df["cum_v"].replace(0, np.nan)

    # opening-range (first bar of each day) high/low
    first_idx = df.groupby("date").head(1).index
    or_high = pd.Series(np.nan, index=df.index)
    or_low = pd.Series(np.nan, index=df.index)
    for day, g in df.groupby("date"):
        oh = g["high"].iloc[0]
        ol = g["low"].iloc[0]
        or_high.loc[g.index] = oh
        or_low.loc[g.index] = ol
    df["or_high"] = or_high
    df["or_low"] = or_low

    # prior-day high/low
    daily_hl = df.groupby("date").agg(dh=("high", "max"), dl=("low", "min"))
    daily_hl["pdh"] = daily_hl["dh"].shift(1)
    daily_hl["pdl"] = daily_hl["dl"].shift(1)
    df = df.merge(daily_hl[["pdh", "pdl"]], left_on="date", right_index=True, how="left")

    # bar index within day
    df["bar_in_day"] = df.groupby("date").cumcount()
    return df


def split_is_oos(df: pd.DataFrame, is_frac: float = 0.70):
    """Chronological split by trading day."""
    days = sorted(df["date"].unique())
    cut = days[int(len(days) * is_frac)]
    is_df = df[df["date"] < cut].reset_index(drop=True)
    oos_df = df[df["date"] >= cut].reset_index(drop=True)
    return is_df, oos_df, cut
