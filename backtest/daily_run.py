"""Run daily swing strategies on NDX and GSPC through an IS/OOS split. Same params
both windows. Testing the SAME edge on two indices is itself a robustness check.
"""
import os
import sys

import pandas as pd

from daily_engine import DailyBacktest, Params, prepare_daily, split_is_oos
import daily_strategies as DS

HERE = os.path.dirname(os.path.abspath(__file__))
FTMO_DAILY, FTMO_MAXDD, FTMO_TARGET = 5.0, 10.0, 10.0


def pf_s(pf):
    return "inf" if pf == float("inf") else f"{pf:.2f}"


def line(tag, m):
    mtt = "never" if m["monthly_comp_pct"] <= 0 else f"{FTMO_TARGET/m['monthly_comp_pct']:.0f}"
    return (f"  {tag:10} | CAGR {m['cagr']:6.2f}% | mo {m['monthly_comp_pct']:5.2f}% | "
            f"PF {pf_s(m['profit_factor']):>4} | win {m['win_rate']:4.1f}% | n {m['n_trades']:4d} | "
            f"t/mo {m['trades_per_month']:4.1f} | hold {m['avg_hold']:4.1f}d | "
            f"DD {m['max_dd_pct']:5.1f}% | worstday {m['worst_day_pct']:4.1f}% | Sharpe {m['sharpe']:.2f} | ~{mtt}mo to +10%")


def run(df, factory, params):
    return DailyBacktest(df, factory(), params).run()


def test_symbol(symbol_file, label, candidates, params):
    df = pd.read_csv(os.path.join(HERE, symbol_file))
    df = prepare_daily(df)
    is_df, oos_df, cut = split_is_oos(df, 0.70)
    print("\n" + "#" * 125)
    print(f"# {label}  |  {df['date'].min()} .. {df['date'].max()}  |  IS/OOS split at {cut}  |  "
          f"risk {params.risk_pct*100:.2f}%/trade  |  cost {params.cost_rt_bps:.1f}bps")
    print("#" * 125)
    for name, factory in candidates:
        is_m, oos_m, full_m = run(is_df, factory, params), run(oos_df, factory, params), run(df, factory, params)
        comply = ("dailyOK" if full_m["worst_day_pct"] < FTMO_DAILY else "DAILY-BREACH") + " " + \
                 ("ddOK" if full_m["max_dd_pct"] < FTMO_MAXDD else "DD-BREACH")
        print(f"\n{name} — {factory().name}")
        print(line("IN-SAMPLE", is_m))
        print(line("OUT-SAMPLE", oos_m))
        print(line("FULL", full_m) + f"  |  FTMO[{comply}]")


def main():
    params = Params()
    candidates = [
        ("RSI2-MR", DS.RSI2Reversion),
        ("RSI2-long", lambda: DS.RSI2Reversion(allow_short=False)),
        ("MACross", DS.MACrossTrend),
        ("Donchian", DS.DonchianTrail),
    ]
    test_symbol("NDX_1d.csv", "NASDAQ-100 (^NDX) — US100 proxy", candidates, params)
    test_symbol("GSPC_1d.csv", "S&P 500 (^GSPC) — US500 proxy", candidates, params)
    print("\n" + "=" * 125)
    print("CREDIBLE EDGE = OOS PF>~1.2 AND OOS monthly>0 AND consistent across BOTH indices AND FTMO limits hold.")
    print("=" * 125)


if __name__ == "__main__":
    main()
