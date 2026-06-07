"""Diversified RSI(2) portfolio backtest. Runs the validated mean-reversion edge
across a basket of uncorrelated markets simultaneously, with account-level risk,
drawdown, worst-day and Calmar — the honest test of whether diversification lifts
the edge to ~1%/month at FTMO-safe drawdown.

Sizing: each position risks `risk_pct` of current account equity (ATR stop). Total
gross notional capped at `max_gross` x equity (leverage limit). Up to all basket
names can be held at once; uncorrelated entries smooth the equity curve.
"""
import os
import sys

import numpy as np
import pandas as pd

from daily_engine import prepare_daily

HERE = os.path.dirname(os.path.abspath(__file__))
BASKET_DIR = os.path.join(HERE, "basket")
FTMO_DAILY, FTMO_MAXDD = 5.0, 10.0


def load_basket():
    data = {}
    for fn in sorted(os.listdir(BASKET_DIR)):
        if not fn.endswith(".csv"):
            continue
        sym = fn[:-4]
        df = prepare_daily(pd.read_csv(os.path.join(BASKET_DIR, fn)))
        df["date"] = pd.to_datetime(df["date"])  # uniform Timestamp index
        df = df.set_index("date")
        data[sym] = df
    return data


def run_portfolio(data, risk_pct=0.005, max_gross=1.0, allow_short=False,
                  lo=10.0, hi=90.0, stop_atr=2.5, initial=100_000.0,
                  date_start=None, date_end=None):
    # unified, sorted date axis
    all_dates = sorted(set().union(*[set(df.index) for df in data.values()]))
    if date_start:
        all_dates = [d for d in all_dates if d >= date_start]
    if date_end:
        all_dates = [d for d in all_dates if d <= date_end]

    realized = initial
    positions = {}  # sym -> dict(direction, entry, stop, qty, mark)
    eq_curve, eq_dates, day_rets = [], [], []
    prev_equity = initial
    trades = []

    for d in all_dates:
        # 1) manage open positions
        for sym in list(positions.keys()):
            if d not in data[sym].index:
                continue
            r = data[sym].loc[d]
            pos = positions[sym]
            exit_price = None
            if pos["direction"] == 1:
                if r["open"] <= pos["stop"]:
                    exit_price = r["open"]
                elif r["low"] <= pos["stop"]:
                    exit_price = pos["stop"]
                elif r["close"] > r["sma5"]:
                    exit_price = r["close"]
            else:
                if r["open"] >= pos["stop"]:
                    exit_price = r["open"]
                elif r["high"] >= pos["stop"]:
                    exit_price = pos["stop"]
                elif r["close"] < r["sma5"]:
                    exit_price = r["close"]
            if exit_price is not None:
                gross = pos["direction"] * (exit_price - pos["entry"]) * pos["qty"]
                cost = (pos["qty"] * pos["entry"] + pos["qty"] * exit_price) * (3.0 / 2 / 1e4)
                realized += gross - cost
                trades.append(gross - cost)
                del positions[sym]

        # 2) mark-to-market + current equity
        unreal = 0.0
        for sym, pos in positions.items():
            if d in data[sym].index:
                pos["mark"] = data[sym].loc[d, "close"]
            unreal += pos["direction"] * (pos["mark"] - pos["entry"]) * pos["qty"]
        equity = realized + unreal
        day_ret = (equity - prev_equity) / prev_equity if prev_equity else 0.0
        day_rets.append(day_ret)
        eq_curve.append(equity)
        eq_dates.append(d)
        prev_equity = equity

        # current gross notional
        gross_notional = sum(p["qty"] * p["mark"] for p in positions.values())

        # 3) new entries
        for sym, df in data.items():
            if sym in positions or d not in df.index:
                continue
            r = df.loc[d]
            if r[["sma200", "sma5", "atr", "rsi2"]].isna().any():
                continue
            direction = 0
            if r["close"] > r["sma200"] and r["rsi2"] < lo:
                direction = 1
            elif allow_short and r["close"] < r["sma200"] and r["rsi2"] > hi:
                direction = -1
            if direction == 0:
                continue
            entry = r["close"]
            stop = entry - direction * stop_atr * r["atr"]
            stop_dist = abs(entry - stop)
            if stop_dist <= 1e-9:
                continue
            qty = (equity * risk_pct) / stop_dist
            notional = qty * entry
            if gross_notional + notional > max_gross * equity:
                continue  # leverage cap reached
            gross_notional += notional
            positions[sym] = {"direction": direction, "entry": entry, "stop": stop,
                              "qty": qty, "mark": entry}

    return metrics(eq_curve, eq_dates, day_rets, trades, initial)


def metrics(eq_curve, eq_dates, day_rets, trades, initial):
    eq = np.array(eq_curve)
    final = eq[-1]
    yrs = (pd.Timestamp(eq_dates[-1]) - pd.Timestamp(eq_dates[0])).days / 365.25
    cagr = (final / initial) ** (1 / yrs) - 1
    monthly = (final / initial) ** (1 / (yrs * 12)) - 1
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak) / peak
    maxdd = -dd.min()
    drets = np.array(day_rets)
    worst_day = -drets.min() if len(drets) else 0.0
    sharpe = (drets.mean() / drets.std() * np.sqrt(252)) if drets.std() > 0 else 0.0
    calmar = (cagr / maxdd) if maxdd > 0 else float("inf")
    pnls = np.array(trades)
    pf = (pnls[pnls > 0].sum() / -pnls[pnls < 0].sum()) if (pnls < 0).any() else float("inf")
    win = (pnls > 0).mean() * 100 if len(pnls) else 0.0
    return {
        "cagr": cagr * 100, "monthly": monthly * 100, "maxdd": maxdd * 100,
        "worst_day": worst_day * 100, "sharpe": sharpe, "calmar": calmar,
        "pf": pf, "win": win, "n_trades": len(pnls), "years": yrs,
        "tpm": len(pnls) / (yrs * 12), "eq": eq, "dates": eq_dates,
    }


def fmt(tag, m):
    cal = "inf" if m["calmar"] == float("inf") else f"{m['calmar']:.2f}"
    safe = "yes" if (m["maxdd"] < FTMO_MAXDD and m["worst_day"] < FTMO_DAILY) else \
           ("DD!" if m["maxdd"] >= FTMO_MAXDD else "day!")
    return (f"  {tag:22} | CAGR {m['cagr']:6.2f}% | mo {m['monthly']:5.2f}% | "
            f"DD {m['maxdd']:5.1f}% | wday {m['worst_day']:4.1f}% | Calmar {cal:>4} | "
            f"Sharpe {m['sharpe']:.2f} | PF {m['pf']:.2f} | win {m['win']:4.1f}% | "
            f"n {m['n_trades']:4d} | t/mo {m['tpm']:4.1f} | FTMO {safe}")


def main():
    data = load_basket()
    print(f"Basket: {', '.join(data.keys())}")
    # common in-sample/oos split by calendar (basket fully populated ~2006+)
    split = pd.Timestamp(2018, 1, 1)
    print("\nDIVERSIFIED RSI(2) PORTFOLIO — long-only, risk 0.5%/trade, gross cap 1.0x")
    print("-" * 130)
    full = run_portfolio(data, risk_pct=0.005, max_gross=1.0, allow_short=False)
    print(fmt("FULL", full))
    print(fmt("IN-SAMPLE (<2018)", run_portfolio(data, 0.005, 1.0, False, date_end=split)))
    print(fmt("OUT-SAMPLE (>=2018)", run_portfolio(data, 0.005, 1.0, False, date_start=split)))

    print("\nRISK / LEVERAGE SWEEP (full period, long-only):")
    print("-" * 130)
    for risk, gross in [(0.005, 1.0), (0.01, 1.0), (0.01, 2.0), (0.02, 2.0),
                        (0.02, 3.0), (0.03, 3.0), (0.03, 4.0)]:
        m = run_portfolio(data, risk_pct=risk, max_gross=gross, allow_short=False)
        print(fmt(f"risk {risk*100:.1f}% gross {gross:.0f}x", m))

    print("\n" + "=" * 130)
    print("Calmar ~1.2 is needed for sustained 1%/mo at <10% DD. See if diversification gets close.")
    print("=" * 130)


if __name__ == "__main__":
    main()
