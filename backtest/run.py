"""Run each candidate strategy through a chronological IS/OOS split and print an
honest comparison. Same parameters on both windows — no per-window tuning.
"""
import os

import pandas as pd

from engine import Backtest, Params, prepare, split_is_oos
import strategies as S

HERE = os.path.dirname(os.path.abspath(__file__))

# FTMO hard limits (for the compliance verdict)
FTMO_DAILY = 5.0
FTMO_MAXDD = 10.0
FTMO_TARGET = 10.0


def fmt_pf(pf):
    return "inf" if pf == float("inf") else f"{pf:.2f}"


def run_window(df, strat_factory, params):
    strat = strat_factory()
    return Backtest(df, strat, params).run()


def row(label, m):
    months_to_target = (FTMO_TARGET / m["monthly_comp_pct"]) if m["monthly_comp_pct"] > 0 else float("inf")
    mtt = "never" if months_to_target == float("inf") else f"{months_to_target:.0f}"
    return (
        f"  {label:10} | net {m['net_pct']:7.2f}% | mo {m['monthly_comp_pct']:5.2f}% | "
        f"PF {fmt_pf(m['profit_factor']):>4} | win {m['win_rate']:4.1f}% | "
        f"n {m['n_trades']:4d} | t/d {m['trades_per_day']:.2f} | "
        f"DD {m['max_dd_pct']:4.1f}% | worstday {m['worst_day_intraday_pct']:4.1f}% | ~{mtt}mo to +10%"
    )


def main():
    df = pd.read_csv(os.path.join(HERE, "QQQ_1h.csv"))
    df = prepare(df)
    is_df, oos_df, cut = split_is_oos(df, 0.70)

    params = Params()
    print("=" * 120)
    print(f"QQQ 1h | full {df['date'].min()} .. {df['date'].max()} | "
          f"IS/OOS split at {cut} | risk {params.risk_pct*100:.2f}%/trade | "
          f"cost {params.cost_rt_bps:.1f}bps RT | breaker -{params.daily_breaker_pct*100:.1f}%")
    print(f"IS days {is_df['date'].nunique()} | OOS days {oos_df['date'].nunique()}")
    print("=" * 120)

    candidates = [
        ("ORB+trend", S.ORB),
        ("ORB notrend", lambda: S.ORB(trend_filter=False)),
        ("PriorDayBO", S.PriorDayBreakout),
        ("VWAP-MR", S.VWAPReversion),
    ]

    summary = []
    for name, factory in candidates:
        is_m = run_window(is_df, factory, params)
        oos_m = run_window(oos_df, factory, params)
        print(f"\n{name} — {factory().name if not callable(getattr(factory(),'name',None)) else name}")
        print(row("IN-SAMPLE", is_m))
        print(row("OUT-SAMPLE", oos_m))
        # FTMO compliance flags on the FULL period
        full_m = run_window(df, factory, params)
        comply = []
        comply.append("dailyOK" if full_m["worst_day_intraday_pct"] < FTMO_DAILY else "DAILY-BREACH")
        comply.append("ddOK" if full_m["max_dd_pct"] < FTMO_MAXDD else "DD-BREACH")
        print(f"  {'FULL':10} | net {full_m['net_pct']:7.2f}% | mo {full_m['monthly_comp_pct']:5.2f}% | "
              f"DD {full_m['max_dd_pct']:4.1f}% | worstday {full_m['worst_day_intraday_pct']:4.1f}% | "
              f"FTMO: {' '.join(comply)}")
        summary.append((name, is_m, oos_m, full_m))

    print("\n" + "=" * 120)
    print("VERDICT GUIDE: an edge is credible only if OOS profit factor stays > ~1.2,")
    print("OOS monthly return is positive, and FTMO daily/DD limits hold on the FULL period.")
    print("=" * 120)


if __name__ == "__main__":
    main()
