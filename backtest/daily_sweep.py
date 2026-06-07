"""Risk sweep for the robust RSI(2) edge: how much return can we extract before
FTMO limits (daily 5% / max DD 10%) bind? Reports CAGR, monthly %, max DD and
worst single day at each risk-per-trade level, on both indices, IS and OOS.

This isolates the one question that matters now: the achievable FTMO-safe return of
a *validated* edge — no re-tuning of the edge itself, only the bet size.
"""
import os

import pandas as pd

from daily_engine import DailyBacktest, Params, prepare_daily, split_is_oos
import daily_strategies as DS

HERE = os.path.dirname(os.path.abspath(__file__))
DD_BUFFER = 8.0     # stay under this (buffer below 10% hard limit)
DAY_BUFFER = 4.0    # stay under this (buffer below 5% hard limit)


def run(df, factory, risk):
    p = Params(risk_pct=risk)
    return DailyBacktest(df, factory(), p).run()


def sweep(symbol_file, label, factory, fac_name):
    df = prepare_daily(pd.read_csv(os.path.join(HERE, symbol_file)))
    is_df, oos_df, cut = split_is_oos(df, 0.70)
    print("\n" + "=" * 110)
    print(f"{label} — {fac_name}  (split {cut})")
    print("=" * 110)
    print(f"{'risk/tr':>7} | {'win CAGR':>8} {'mo%':>6} {'DD%':>6} {'wday%':>6} | "
          f"{'OOS CAGR':>8} {'mo%':>6} {'DD%':>6} {'wday%':>6} | FTMO-safe?")
    best = None
    for risk in (0.005, 0.0075, 0.01, 0.015, 0.02, 0.03):
        fm = run(df, factory, risk)
        om = run(oos_df, factory, risk)
        safe = fm["max_dd_pct"] < DD_BUFFER and fm["worst_day_pct"] < DAY_BUFFER
        flag = "yes" if safe else ("DD!" if fm["max_dd_pct"] >= DD_BUFFER else "day!")
        print(f"{risk*100:6.2f}% | {fm['cagr']:7.2f}% {fm['monthly_comp_pct']:5.2f}% "
              f"{fm['max_dd_pct']:5.1f}% {fm['worst_day_pct']:5.1f}% | "
              f"{om['cagr']:7.2f}% {om['monthly_comp_pct']:5.2f}% {om['max_dd_pct']:5.1f}% "
              f"{om['worst_day_pct']:5.1f}% | {flag}")
        if safe:
            best = (risk, fm)
    if best:
        r, m = best
        print(f"  -> max FTMO-safe risk ~{r*100:.2f}%/trade gives ~{m['monthly_comp_pct']:.2f}%/mo "
              f"({m['cagr']:.2f}%/yr), DD {m['max_dd_pct']:.1f}%, worst day {m['worst_day_pct']:.1f}%")
    else:
        print("  -> even the smallest risk breaches an FTMO buffer (unlikely) — check data")


def main():
    for sym, lab in (("NDX_1d.csv", "NASDAQ-100"), ("GSPC_1d.csv", "S&P 500")):
        sweep(sym, lab, lambda: DS.RSI2Reversion(allow_short=False), "RSI2 long-only")
        sweep(sym, lab, DS.RSI2Reversion, "RSI2 long&short")


if __name__ == "__main__":
    main()
