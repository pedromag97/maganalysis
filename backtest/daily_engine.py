"""Daily swing backtest engine with FTMO-style risk controls and overnight-gap
handling. One bar = one trading day; positions are held across days.

Strategy interface:
  .entry(df, i)        -> Signal(direction, stop) | None   (decision at close of bar i)
  .manage(df, i, pos)  -> (new_stop|None, exit_now: bool)   (trailing / rule-based exit)

Gap realism: if a day OPENS beyond the stop, the fill is at the open (worse than the
stop) — this is exactly the overnight-gap risk that can blow a prop daily limit, so
it must be modelled, not assumed away.
"""
from __future__ import annotations

import dataclasses as dc
from typing import Optional

import numpy as np
import pandas as pd


@dc.dataclass
class Signal:
    direction: int
    stop: float


@dc.dataclass
class Trade:
    direction: int
    entry_date: object
    entry: float
    exit_date: object
    exit: float
    qty: float
    pnl: float
    pnl_pct: float
    bars_held: int
    reason: str


@dc.dataclass
class Params:
    risk_pct: float = 0.005        # 0.5% equity risk per trade
    cost_rt_bps: float = 3.0       # round-trip cost (bps of notional)
    initial_equity: float = 100_000.0
    max_risk_frac: float = 0.95    # never deploy more notional than this fraction of equity (leverage cap)
    warmup: int = 200              # bars before trading (indicator stabilisation)


class DailyBacktest:
    def __init__(self, df: pd.DataFrame, strategy, params: Params):
        self.df = df.reset_index(drop=True)
        self.strategy = strategy
        self.p = params

    def run(self) -> dict:
        p = self.p
        df = self.df
        equity = p.initial_equity
        prev_equity = equity
        trades: list[Trade] = []
        eq_dates, eq_vals, day_rets = [], [equity], []
        pos = None

        for i in range(len(df)):
            bar = df.iloc[i]
            if i < p.warmup:
                eq_vals.append(equity)
                eq_dates.append(bar["date"])
                day_rets.append((bar["date"], 0.0))
                prev_equity = equity
                continue

            realized = 0.0
            if pos is not None:
                # 1) trailing / rule management
                new_stop, exit_now = self.strategy.manage(df, i, pos)
                if new_stop is not None:
                    if pos["direction"] == 1:
                        pos["stop"] = max(pos["stop"], new_stop)
                    else:
                        pos["stop"] = min(pos["stop"], new_stop)

                exit_price = None
                reason = None
                # 2) gap-aware intraday stop
                if pos["direction"] == 1:
                    if bar["open"] <= pos["stop"]:
                        exit_price, reason = bar["open"], "gap-stop"
                    elif bar["low"] <= pos["stop"]:
                        exit_price, reason = pos["stop"], "stop"
                else:
                    if bar["open"] >= pos["stop"]:
                        exit_price, reason = bar["open"], "gap-stop"
                    elif bar["high"] >= pos["stop"]:
                        exit_price, reason = pos["stop"], "stop"

                # 3) rule-based exit at close
                if exit_price is None and exit_now:
                    exit_price, reason = bar["close"], "rule"

                if exit_price is not None:
                    gross = pos["direction"] * (exit_price - pos["entry"]) * pos["qty"]
                    cost = (pos["qty"] * pos["entry"] + pos["qty"] * exit_price) * (p.cost_rt_bps / 2 / 1e4)
                    pnl = gross - cost
                    realized += pnl
                    equity += pnl
                    trades.append(Trade(
                        direction=pos["direction"], entry_date=pos["entry_date"],
                        entry=pos["entry"], exit_date=bar["date"], exit=exit_price,
                        qty=pos["qty"], pnl=pnl, pnl_pct=pnl / prev_equity,
                        bars_held=i - pos["entry_i"], reason=reason,
                    ))
                    pos = None

            # mark-to-market for the day (open position revalued at close)
            mtm = equity
            if pos is not None:
                mtm = equity + pos["direction"] * (bar["close"] - pos["mark"]) * pos["qty"]
                pos["mark"] = bar["close"]  # carry running mark for next-day delta
            # daily return uses prev close equity vs today's MtM
            day_ret = (mtm - prev_equity) / prev_equity if prev_equity else 0.0
            day_rets.append((bar["date"], day_ret))
            eq_vals.append(mtm)
            eq_dates.append(bar["date"])
            prev_equity = mtm

            # consider new entry (only when flat)
            if pos is None:
                sig = self.strategy.entry(df, i)
                if sig is not None and sig.direction != 0:
                    entry = bar["close"]
                    stop_dist = abs(entry - sig.stop)
                    if stop_dist > 1e-9:
                        qty = (equity * p.risk_pct) / stop_dist
                        # leverage cap
                        max_qty = (equity * p.max_risk_frac) / entry
                        qty = min(qty, max_qty)
                        pos = {
                            "direction": sig.direction, "entry": entry, "stop": sig.stop,
                            "qty": qty, "entry_date": bar["date"], "entry_i": i,
                            "mark": entry,
                        }

        return self._metrics(trades, eq_vals, eq_dates, day_rets)

    def _metrics(self, trades, eq_vals, eq_dates, day_rets) -> dict:
        p = self.p
        eq = np.array(eq_vals)
        final = eq[-1]
        net_pct = (final / p.initial_equity - 1) * 100

        d0, d1 = pd.Timestamp(eq_dates[0]), pd.Timestamp(eq_dates[-1])
        n_years = max(0.5, (d1 - d0).days / 365.25)
        n_months = n_years * 12
        cagr = ((final / p.initial_equity) ** (1 / n_years) - 1) * 100
        monthly_comp = ((final / p.initial_equity) ** (1 / n_months) - 1) * 100

        pnls = np.array([t.pnl for t in trades]) if trades else np.array([])
        wins = pnls[pnls > 0]
        losses = pnls[pnls < 0]
        gp = wins.sum() if len(wins) else 0.0
        gl = -losses.sum() if len(losses) else 0.0
        pf = (gp / gl) if gl > 0 else float("inf")
        win_rate = (len(wins) / len(pnls) * 100) if len(pnls) else 0.0
        expectancy_pct = (np.mean([t.pnl_pct for t in trades]) * 100) if trades else 0.0
        avg_hold = np.mean([t.bars_held for t in trades]) if trades else 0.0

        peak = np.maximum.accumulate(eq)
        dd = (eq - peak) / peak
        max_dd_pct = -dd.min() * 100 if len(dd) else 0.0

        drets = [r[1] for r in day_rets]
        worst_day_pct = -min(drets) * 100 if drets else 0.0

        # trades per month
        tpm = len(trades) / n_months if n_months else 0.0

        # Sharpe (daily returns, annualised)
        dr = np.array(drets)
        sharpe = (dr.mean() / dr.std() * np.sqrt(252)) if dr.std() > 0 else 0.0

        return {
            "trades": trades, "n_trades": len(trades), "net_pct": net_pct,
            "cagr": cagr, "monthly_comp_pct": monthly_comp, "n_years": n_years,
            "profit_factor": pf, "win_rate": win_rate, "expectancy_pct": expectancy_pct,
            "avg_hold": avg_hold, "max_dd_pct": max_dd_pct, "worst_day_pct": worst_day_pct,
            "trades_per_month": tpm, "sharpe": sharpe, "final_equity": final,
            "equity_curve": eq,
        }


def prepare_daily(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if df["date"].dtype == object:
        df["date"] = pd.to_datetime(df["date"]).dt.date
    c = df["close"]
    df["sma5"] = c.rolling(5).mean()
    df["sma50"] = c.rolling(50).mean()
    df["sma200"] = c.rolling(200).mean()
    df["ema50"] = c.ewm(span=50, adjust=False).mean()
    df["ema200"] = c.ewm(span=200, adjust=False).mean()

    # ATR(14)
    pc = c.shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()

    # RSI(2) and RSI(14) (Wilder)
    for n in (2, 14):
        delta = c.diff()
        up = delta.clip(lower=0)
        dn = -delta.clip(upper=0)
        roll_up = up.ewm(alpha=1 / n, adjust=False).mean()
        roll_dn = dn.ewm(alpha=1 / n, adjust=False).mean()
        rs = roll_up / roll_dn.replace(0, np.nan)
        df[f"rsi{n}"] = 100 - 100 / (1 + rs)

    # Donchian channels (prior 20-day, excluding today)
    df["dc_hi"] = df["high"].rolling(20).max().shift(1)
    df["dc_lo"] = df["low"].rolling(20).min().shift(1)
    df["dc_hi10"] = df["high"].rolling(10).max().shift(1)
    df["dc_lo10"] = df["low"].rolling(10).min().shift(1)
    return df


def split_is_oos(df: pd.DataFrame, is_frac: float = 0.70):
    n = len(df)
    cut = int(n * is_frac)
    return df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True), df.iloc[cut]["date"]
