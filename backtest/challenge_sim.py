"""Monte-Carlo of the FTMO challenge using the validated edge's REAL daily-return
distribution. Block-bootstrap preserves drawdown clustering (losing streaks come in
runs, which is what actually breaches the daily/overall limits).

FTMO challenge rules modelled (single phase):
  PASS  : equity reaches +10% of initial
  FAIL  : equity falls to -10% of initial (max overall loss), OR any single day -5%
  horizon: up to 252 trading days (no hard FTMO time limit now; capped for realism)

Caveat: daily returns are close-to-close, so intraday dips are under-counted — real
daily-limit breaches are somewhat MORE likely than shown. Pass rates are optimistic.
"""
import numpy as np

from portfolio import load_basket, run_portfolio

RNG = np.random.default_rng(42)
N_SIMS = 20_000
HORIZON = 252
BLOCK = 10
TARGET, MAXLOSS, DAYLOSS = 0.10, -0.10, -0.05


def daily_returns(eq):
    eq = np.asarray(eq, dtype=float)
    return eq[1:] / eq[:-1] - 1.0


def block_bootstrap_path(rets, n_days):
    out = []
    while len(out) < n_days:
        start = RNG.integers(0, len(rets) - BLOCK)
        out.extend(rets[start:start + BLOCK])
    return np.array(out[:n_days])


def simulate(rets):
    passes = fails_overall = fails_daily = timeouts = 0
    days_to_pass = []
    for _ in range(N_SIMS):
        path = block_bootstrap_path(rets, HORIZON)
        eq = 1.0
        outcome = None
        for k, r in enumerate(path):
            if r <= DAYLOSS:
                fails_daily += 1
                outcome = "fd"
                break
            eq *= (1 + r)
            if eq <= 1 + MAXLOSS:
                fails_overall += 1
                outcome = "fo"
                break
            if eq >= 1 + TARGET:
                passes += 1
                days_to_pass.append(k + 1)
                outcome = "p"
                break
        if outcome is None:
            timeouts += 1
    n = N_SIMS
    med = int(np.median(days_to_pass)) if days_to_pass else None
    return {
        "pass": passes / n, "fail_overall": fails_overall / n,
        "fail_daily": fails_daily / n, "timeout": timeouts / n,
        "median_days_to_pass": med,
    }


def main():
    data = load_basket()
    print(f"FTMO challenge Monte-Carlo  |  {N_SIMS:,} sims  |  horizon {HORIZON}d  |  "
          f"block bootstrap (len {BLOCK})")
    print("Rules: PASS +10% | FAIL -10% total or -5% any day\n")
    print(f"{'config':22} | {'PASS%':>6} | {'fail -10%':>9} | {'fail -5%day':>11} | "
          f"{'timeout%':>8} | {'med days→pass':>13}")
    print("-" * 95)
    configs = [(0.005, 1.0), (0.01, 1.0), (0.01, 2.0), (0.02, 2.0), (0.02, 3.0),
               (0.03, 3.0), (0.04, 4.0)]
    for risk, gross in configs:
        m = run_portfolio(data, risk_pct=risk, max_gross=gross, allow_short=False)
        rets = daily_returns(m["eq"])
        s = simulate(rets)
        md = s["median_days_to_pass"]
        md_s = f"{md}d (~{md/21:.1f}mo)" if md else "n/a"
        print(f"risk {risk*100:.1f}% gross {gross:.0f}x   | {s['pass']*100:5.1f}% | "
              f"{s['fail_overall']*100:8.1f}% | {s['fail_daily']*100:10.1f}% | "
              f"{s['timeout']*100:7.1f}% | {md_s:>13}")
    print("\nNote: a pass here is ONE challenge. FTMO also has a Phase-2 verification (+5%),")
    print("so the probability of getting funded ~= (Phase1 pass) x (Phase2 pass), i.e. LOWER.")


if __name__ == "__main__":
    main()
