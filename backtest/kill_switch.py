"""Test the user's instinct as a RULE: "stop the bot when it's not working, restart
when it recovers." Implemented as an equity-curve kill-switch and compared, honestly,
against just-always-trading — on the 40-year NASDAQ (which INCLUDES bear markets) and
on the 3-year QQQ bull sample.

Kill-switch (shadow-tracked so it can't get stuck OFF):
  - Build the strategy's hypothetical ('shadow') equity curve as if always trading.
  - Switch is ON when shadow equity > its N-trade moving average, else OFF.
  - REAL P&L counts only trades entered while the switch was ON.
This is the systematic version of "pause when underperforming, resume when it turns up".
"""
import os
import numpy as np
import pandas as pd

from daily_engine import prepare_daily
from bracket_bot import SIGNALS, RISK_USD, ACCOUNT, COST_BPS, MAX_HOLD


def gen_trades(df, signal, rr=2.0, stop_atr=1.0, allow_short=True):
    """Return list of (exit_bar_index, pnl) for every hypothetical trade."""
    trades = []
    i, n = 0, len(df)
    while i < n:
        r = df.iloc[i]
        d = signal(df, i)
        if d == 0 or (d == -1 and not allow_short) or pd.isna(r["atr"]):
            i += 1
            continue
        entry = r["close"]
        risk_dist = stop_atr * r["atr"]
        if risk_dist <= 0:
            i += 1
            continue
        stop = entry - d * risk_dist
        target = entry + d * rr * risk_dist
        qty = RISK_USD / risk_dist
        exit_price, j = entry, min(i + MAX_HOLD, n - 1)
        for k in range(i + 1, min(i + 1 + MAX_HOLD, n)):
            b = df.iloc[k]
            if d == 1:
                if b["low"] <= stop:
                    exit_price, j = stop, k; break
                if b["high"] >= target:
                    exit_price, j = target, k; break
            else:
                if b["high"] >= stop:
                    exit_price, j = stop, k; break
                if b["low"] <= target:
                    exit_price, j = target, k; break
        else:
            exit_price = df.iloc[j]["close"]
        gross = d * (exit_price - entry) * qty
        cost = (qty * entry + qty * exit_price) * (COST_BPS / 2 / 1e4)
        trades.append((j, gross - cost))
        i = j + 1
    return trades


def metrics_from_pnls(pnls, months):
    eq = ACCOUNT + np.cumsum(np.concatenate([[0.0], pnls])) if len(pnls) else np.array([ACCOUNT])
    net = eq[-1] - ACCOUNT
    peak = np.maximum.accumulate(eq)
    dd = ((eq - peak) / peak).min() * -100 if len(eq) > 1 else 0.0
    monthly = net / months
    cagr = ((eq[-1] / ACCOUNT) ** (12 / months) - 1) * 100 if months > 0 else 0
    calmar = (cagr / dd) if dd > 0 else float("inf")
    wins = (np.array(pnls) > 0).sum() if len(pnls) else 0
    wr = wins / len(pnls) * 100 if len(pnls) else 0
    return {"net": net, "monthly": monthly, "dd": dd, "cagr": cagr,
            "calmar": calmar, "n": len(pnls), "wr": wr}


def apply_killswitch(trades, ma_n=20):
    """Return (pnls_taken, pct_time_on). Switch ON when shadow eq > MA(ma_n)."""
    all_pnls = np.array([t[1] for t in trades])
    shadow = ACCOUNT + np.cumsum(np.concatenate([[0.0], all_pnls]))
    taken, on_count = [], 0
    s = pd.Series(shadow)
    ma = s.rolling(ma_n, min_periods=1).mean().values
    for idx in range(len(trades)):
        # decide using shadow equity & MA up to BEFORE this trade (idx position in shadow)
        on = shadow[idx] >= ma[idx]
        if on:
            taken.append(trades[idx][1])
            on_count += 1
    return np.array(taken), on_count / len(trades) * 100 if trades else 0


def months_of(df):
    return max(1.0, (pd.Timestamp(df["date"].iloc[-1]) - pd.Timestamp(df["date"].iloc[0])).days / 30.44)


def line(tag, m, extra=""):
    cal = "inf" if m["calmar"] == float("inf") else f"{m['calmar']:.2f}"
    return (f"  {tag:18} | ${m['monthly']:6.0f}/mo | CAGR {m['cagr']:5.1f}% | DD {m['dd']:5.1f}% | "
            f"Calmar {cal:>4} | win {m['wr']:4.1f}% | n {m['n']:4d} {extra}")


def main():
    for fn, label, has_bears in (("NDX_1d.csv", "NASDAQ-100 daily 40y (INCLUDES bears)", True),
                                 ("QQQ_1h.csv", "QQQ 1h 3y (bull only)", False)):
        df = prepare_daily(pd.read_csv(os.path.join(HERE := os.path.dirname(os.path.abspath(__file__)), fn)))
        mo = months_of(df)
        print("\n" + "#" * 104)
        print(f"# {label}")
        print("#" * 104)
        for sname in ("momentum", "trend_pullback"):
            trades = gen_trades(df, SIGNALS[sname], rr=2.0)
            base = metrics_from_pnls(np.array([t[1] for t in trades]), mo)
            ks_pnls, pct_on = apply_killswitch(trades, ma_n=20)
            ks = metrics_from_pnls(ks_pnls, mo)
            print(f"\n  {sname}  (R:R 1:2)")
            print(line("always-on", base))
            print(line("kill-switch", ks, f"| active {pct_on:.0f}% of the time"))
            verdict = "HELPS" if (ks["calmar"] > base["calmar"] and ks["dd"] < base["dd"]) else \
                      ("hurts return" if ks["net"] < base["net"] else "mixed")
            print(f"    -> kill-switch verdict: {verdict} "
                  f"(DD {base['dd']:.1f}%->{ks['dd']:.1f}%, $/mo {base['monthly']:.0f}->{ks['monthly']:.0f})")


if __name__ == "__main__":
    main()
