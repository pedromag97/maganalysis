"""Test the user's exact structure: enter on a signal, stop at 1R, target at 2R or
3R, fixed $ risk per trade. The ONLY thing that decides profitability is the REALISED
win rate at that R:R — and that is an empirical property of the entry, not a dial.

This measures, for several entry signals, the actual win rate / expectancy / monthly
$ / drawdown, IN-SAMPLE and OUT-OF-SAMPLE, so we can see which (if any) clears the
~33% break-even at 1:2 with real margin.

Break-even win rate: at R:R 1:rr it's 1/(1+rr)  -> 33.3% at 1:2, 25% at 1:3.
"""
import os
import numpy as np
import pandas as pd

from daily_engine import prepare_daily

HERE = os.path.dirname(os.path.abspath(__file__))
RISK_USD = 500.0
ACCOUNT = 100_000.0
COST_BPS = 3.0
MAX_HOLD = 20  # bars; abandon if neither TP nor SL hit (counts by final PnL)


# ---------- entry signals (return +1 long / -1 short / 0 none) ----------
def sig_breakout(df, i, lookback=20):
    if i < lookback + 1:
        return 0
    r, hh, ll = df.iloc[i], df["high"].iloc[i-lookback:i].max(), df["low"].iloc[i-lookback:i].min()
    if r["close"] > hh:
        return 1
    if r["close"] < ll:
        return -1
    return 0


def sig_trend_pullback(df, i):
    r = df.iloc[i]
    if r[["sma200", "rsi2"]].isna().any():
        return 0
    if r["close"] > r["sma200"] and r["rsi2"] < 30:   # dip in uptrend
        return 1
    if r["close"] < r["sma200"] and r["rsi2"] > 70:   # rip in downtrend
        return -1
    return 0


def sig_momentum(df, i):
    r = df.iloc[i]
    if r[["sma50", "sma200"]].isna().any():
        return 0
    return 1 if r["sma50"] > r["sma200"] else -1   # always in, trend direction


def sig_always_long(df, i):
    return 1   # baseline / null hypothesis at this R:R


SIGNALS = {
    "breakout20": sig_breakout,
    "trend_pullback": sig_trend_pullback,
    "momentum": sig_momentum,
    "always_long": sig_always_long,
}


def backtest(df, signal, rr=2.0, stop_atr=1.0, allow_short=True, one_per_day=True):
    equity = ACCOUNT
    eq_curve = [equity]
    wins = losses = 0
    pnls = []
    i = 0
    n = len(df)
    fired_day = set()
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
        qty = RISK_USD / risk_dist          # so a 1R move = $500
        # walk forward until TP/SL/timeout
        outcome = None
        exit_price = entry
        for j in range(i + 1, min(i + 1 + MAX_HOLD, n)):
            b = df.iloc[j]
            if d == 1:
                if b["low"] <= stop:
                    exit_price, outcome = stop, "loss"; break
                if b["high"] >= target:
                    exit_price, outcome = target, "win"; break
            else:
                if b["high"] >= stop:
                    exit_price, outcome = stop, "loss"; break
                if b["low"] <= target:
                    exit_price, outcome = target, "win"; break
        else:
            j = min(i + MAX_HOLD, n - 1)
            exit_price = df.iloc[j]["close"]
            outcome = "win" if d * (exit_price - entry) > 0 else "loss"
        gross = d * (exit_price - entry) * qty
        cost = (qty * entry + qty * exit_price) * (COST_BPS / 2 / 1e4)
        pnl = gross - cost
        equity += pnl
        pnls.append(pnl)
        if pnl > 0:
            wins += 1
        else:
            losses += 1
        eq_curve.append(equity)
        i = j + 1   # next entry after this trade closes (1 position at a time)

    return summarize(eq_curve, pnls, wins, losses, df)


def summarize(eq_curve, pnls, wins, losses, df):
    eq = np.array(eq_curve)
    n = wins + losses
    win_rate = wins / n * 100 if n else 0
    pnls = np.array(pnls)
    gp = pnls[pnls > 0].sum() if (pnls > 0).any() else 0
    gl = -pnls[pnls < 0].sum() if (pnls < 0).any() else 0
    pf = gp / gl if gl > 0 else float("inf")
    yrs = (pd.Timestamp(df["date"].iloc[-1]) - pd.Timestamp(df["date"].iloc[0])).days / 365.25
    months = max(1.0, yrs * 12)
    monthly_usd = (eq[-1] - ACCOUNT) / months
    peak = np.maximum.accumulate(eq)
    dd = ((eq - peak) / peak).min() * -100 if len(eq) else 0
    return {"n": n, "win_rate": win_rate, "pf": pf, "monthly_usd": monthly_usd,
            "net_usd": eq[-1] - ACCOUNT, "maxdd": dd, "tpm": n / months}


def fmt(tag, m, breakeven):
    pf = "inf" if m["pf"] == float("inf") else f"{m['pf']:.2f}"
    edge = "EDGE" if m["win_rate"] > breakeven + 3 else ("~be" if m["win_rate"] > breakeven - 3 else "no")
    return (f"  {tag:16} | win {m['win_rate']:4.1f}% (be {breakeven:.0f}%) [{edge:4}] | "
            f"PF {pf:>4} | ${m['monthly_usd']:6.0f}/mo | DD {m['maxdd']:4.1f}% | "
            f"n {m['n']:4d} | t/mo {m['tpm']:4.1f}")


def main():
    for fn, label in (("NDX_1d.csv", "NASDAQ-100 daily, 40y"),
                      ("QQQ_1h.csv", "QQQ 1h, 3y")):
        df = prepare_daily(pd.read_csv(os.path.join(HERE, fn)))
        cut = int(len(df) * 0.70)
        is_df, oos_df = df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)
        print("\n" + "#" * 100)
        print(f"# {label}  (risk ${RISK_USD:.0f}/trade)")
        print("#" * 100)
        for rr in (2.0, 3.0):
            be = 1 / (1 + rr) * 100
            print(f"\n  --- Reward:Risk = 1:{rr:.0f}  (break-even win rate {be:.0f}%) ---")
            for name, sig in SIGNALS.items():
                m_is = backtest(is_df, sig, rr=rr)
                m_oos = backtest(oos_df, sig, rr=rr)
                print(f"  {name}")
                print("  " + fmt("  IN-SAMPLE", m_is, be))
                print("  " + fmt("  OUT-SAMPLE", m_oos, be))


if __name__ == "__main__":
    main()
