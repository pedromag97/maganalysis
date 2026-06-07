# Backtest Findings — FTMO-compliant index bot

Goal the user asked for: an automated index bot making **~1–2% per month** at
**FTMO-survivable risk** (5% max daily loss, 10% max drawdown, 10% profit target),
"survive first". Honest, anti-overfit methodology throughout (in-sample / out-of-sample
splits, realistic costs, multiple instruments).

## TL;DR verdict

**1–2%/month at FTMO-survivable risk is not achievable with a validated, non-overfit
edge.** The investigation did find **one genuinely robust edge** — RSI(2) mean-reversion
on equity indices — but at prop-safe drawdown it delivers only **~1%/year**, not
12–24%/year. Anything claiming the target consistently is either overfit to the past
or uses leverage that breaches the drawdown rule.

## What was tested (in order)

| Stage | Data | Result |
|---|---|---|
| TradingView Pine, NAS100 15m | ~5 months (plan-capped) | Too little data to validate; rejected |
| TradingView Pine, NQ/MNQ futures 15m | Same 5-month cap (plan-level, not symbol) | Same blocker |
| Python, QQQ 1h ORB / VWAP / prior-day breakout | 3 years (Yahoo) | Near-zero expectancy after costs. Best (ORB+trend) ~0.05%/mo. No edge. |
| Python, daily swing on ^NDX & ^GSPC | 40.7y / 56.4y (Yahoo) | **RSI(2) mean-reversion is a real, robust edge** (see below). Trend/Donchian weak or inconsistent. |

### Data ceiling discovered
- Yahoo 1h: ~3 years max. 15m: ~60 days. TradingView (this plan): 15m capped at ~5 months
  on every NASDAQ instrument. Dukascopy / Stooq: blocked in this environment.
- Daily data is uncapped → decades → used for the robust validation.

## The one robust edge: RSI(2) mean-reversion (Connors)

Logic: buy when `close > SMA200` and `RSI(2) < 10` (oversold dip in an uptrend);
optionally short when `close < SMA200` and `RSI(2) > 90`. Exit when price reverts past
the 5-day SMA. ATR(2.5×) catastrophic stop for sizing/gap protection. Holds ~3 days.

Why it's credible (not overfit):
- Profit factor ~1.5–1.7 and win rate ~70% **both in-sample AND out-of-sample**.
- Holds on **two different indices** (NASDAQ-100 and S&P 500).
- Holds across **40–56 years** and distinct market regimes.

### The catch — risk sweep (return vs FTMO limits)

| Index | Max FTMO-safe risk/trade | Return | Max DD |
|---|---|---|---|
| NASDAQ-100 (long-only) | 1.0% | **0.08%/mo (0.93%/yr)** | 6.9% |
| S&P 500 (long-only) | 1.0% | **0.08%/mo (0.96%/yr)** | 6.5% |

Pushing risk higher scales return **and** drawdown together: ~0.2%/mo costs 18–31% DD,
which breaches the 10% FTMO limit. **Drawdown binds long before the return reaches 1%/mo.**
Long&short is worse (DD scales faster, shorting fights the index drift). Worst single day
stays small (~1–4%) because holds are short and positions modest — gap risk is not the
binding constraint; cumulative drawdown is.

## Diversification test (the last legitimate lever)

Ran the same RSI(2) edge across a basket of 10 deliberately uncorrelated markets
(SPY, QQQ, IWM, EFA, EEM, EWJ, GLD, TLT, IYR, DBC), ~20 years, account-level risk.

| Config | Return/mo | Max DD | Calmar | FTMO |
|---|---|---|---|---|
| risk 0.5%, 1x gross | 0.16% | 10.2% | 0.19 | no |
| risk 1%, 2x gross | 0.31% | 19.6% | 0.19 | no |
| risk 2%, 3x gross | 0.51% | 34.8% | 0.18 | no |
| risk 3%, 4x gross | 0.68% | 43.6% | 0.20 | no |

Diversification roughly doubled the single-edge return (Calmar 0.13 -> 0.20). But
**Calmar is invariant under leverage** (~0.20 at every level) — leverage scales return
and drawdown together. To reach 1%/month at this Calmar you must accept ~60% drawdown.
OOS also weakened (Calmar 0.12, PF 1.16) vs IS (0.38, 1.49).

## The decisive arithmetic

- Buy & hold NASDAQ: 14.6%/yr return, **82.9% drawdown**. Return is easy; the index
  itself beats 12%/yr. The FTMO **10% drawdown cap** is the real wall.
- Sustained 1%/month at <10% DD requires **Calmar ~1.2** (12%/yr ÷ 10% DD).
- Best validated, non-overfit edge found, even diversified across 10 markets: **Calmar ~0.20**.
  That is 6x short. No sizing/leverage trick closes a Calmar gap.
- => At FTMO-safe drawdown, a validated edge ceiling is **~2%/year**, not ~12%/year.

The only routes to "1%/month on a prop account": (1) an overfit backtest that dies live,
(2) leverage that breaches the 10% DD rule, or (3) variance/luck to pass the *challenge*
once (gambling the fee, not a sustainable income bot).

## Realistic, honest expectations

- A single validated edge at FTMO-safe risk: **~1%/year**.
- The only legitimate lever to raise it is **diversification** — run the same RSI(2) edge
  across several *uncorrelated* markets simultaneously (international indices, bonds, gold,
  sectors — NOT NDX+SPX, which are ~95% correlated). Realistic ceiling that way: ~3–6%/year
  at similar drawdown. Still not 1–2%/month.
- 1–2%/month consistently at <10% DD is roughly top-quartile-hedge-fund territory; it is
  not reachable with simple, robustly-validated retail edges.

## Reusable framework (this folder)

- `fetch_data.py` / `fetch_daily.py` — Yahoo data fetchers (1h / daily) → CSV cache.
- `engine.py` + `strategies.py` + `run.py` — intraday backtest engine (FTMO controls).
- `daily_engine.py` + `daily_strategies.py` + `daily_run.py` — daily swing engine
  (overnight-gap-aware, FTMO controls) and strategies.
- `daily_sweep.py` — risk-vs-FTMO-limits sweep.
- Run with the `.venv-bt` virtualenv; set `PYTHONIOENCODING=utf-8` on Windows console.

## Possible next steps (if pursued)

1. **Multi-market diversified RSI(2)** — add uncorrelated CFDs the prop firm offers
   (DAX, FTSE, Nikkei, gold, treasuries) and size a portfolio. Best shot at lifting return.
2. **Accept the realistic target** (~1–5%/yr) and deploy the validated edge as-is.
3. **Get better data** (paid 15m/tick) only if an intraday angle is still wanted — but
   intraday already showed near-zero edge, so this is low priority.
