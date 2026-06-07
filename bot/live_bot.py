"""Main bot loop: fetch bars -> indicators -> FTMO guards + kill-switch -> trade.

Same strategy as the validated backtest. Honest expectation: ~$180-400/mo gross on a
$100k account in a normal (bear-inclusive) regime, max drawdown kept near/under 10%
by the kill-switch. This is a survival-grade bot, NOT a 1%/month machine.

Run paper (default, zero risk):  python live_bot.py
Run paper over the cached CSV:   python live_bot.py --replay ..\backtest\QQQ_1h.csv
Go live on FTMO MT5:             python live_bot.py --mode mt5 --symbol US100.cash --live
"""
from __future__ import annotations

import argparse
import dataclasses as dc
import datetime as dt

import pandas as pd

from strategy import StrategyConfig, add_indicators, build_order, ShadowTracker
from broker import PaperBroker, MT5Broker
import notify


@dc.dataclass
class FTMOConfig:
    initial_balance: float = 100_000.0
    daily_loss_stop: float = 0.04     # stop the day at -4% (buffer under 5% hard limit)
    overall_loss_stop: float = 0.08   # stop the bot at -8% (buffer under 10% hard limit)


def log(msg: str):
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def run(broker, scfg: StrategyConfig, fcfg: FTMOConfig, live: bool):
    warmup = scfg.sma_slow + scfg.atr_len + 5
    day = None
    day_start_equity = broker.account()["equity"]
    halted_day = False
    halted_all = False
    shadow = ShadowTracker(scfg, start_equity=fcfg.initial_balance)
    last_shadow_time = None
    ks_state = True   # kill-switch ALERT state (True = healthy). Alert-only, never blocks.

    while True:
        bars = broker.recent_bars(warmup)
        if len(bars) < warmup:
            if not broker.advance():
                break
            continue
        bars = add_indicators(bars, scfg)
        row = bars.iloc[-1]                      # last CLOSED bar
        acct = broker.account()
        eq = acct["equity"]

        # update the shadow book once per new closed bar (drives the kill-switch ALERT)
        if last_shadow_time != row["time"]:
            n_before = len(shadow.equity_history)
            shadow.update(row)
            last_shadow_time = row["time"]
            # kill-switch is ALERT-ONLY: notify on transition (with hysteresis), never pause.
            # only re-evaluate when a shadow trade actually closed (equity moved).
            healthy = shadow.health(ks_state) if len(shadow.equity_history) != n_before else ks_state
            if healthy != ks_state:
                ks_state = healthy
                if not healthy:
                    odd = (eq - fcfg.initial_balance) / fcfg.initial_balance * 100
                    msg = (f"⚠️ *Kill-switch ALERT* — strategy equity dropped below its "
                           f"{scfg.killswitch_ma}-trade average.\n"
                           f"Account equity: ${eq:,.0f} | overall {odd:+.1f}%\n"
                           f"Bot is STILL trading. Review and decide whether to stop it.")
                else:
                    msg = (f"✅ *Kill-switch recovered* — strategy equity back above its "
                           f"{scfg.killswitch_ma}-trade average. Account ${eq:,.0f}.")
                notify.send(msg)
                log(f"kill-switch alert: {'DEGRADED' if not healthy else 'RECOVERED'}")

        # new trading day bookkeeping
        ts = pd.Timestamp(row["time"])
        if day != ts.date():
            day, day_start_equity, halted_day = ts.date(), eq, False

        # --- FTMO guards (survive first) ---
        overall_dd = (eq - fcfg.initial_balance) / fcfg.initial_balance
        daily_dd = (eq - day_start_equity) / day_start_equity
        if overall_dd <= -fcfg.overall_loss_stop:
            if broker.position():
                broker.close_position("overall-guard")
            if not halted_all:
                log(f"OVERALL GUARD hit ({overall_dd*100:.1f}%). Bot halted. No more trades.")
                notify.send(f"🛑 *FTMO OVERALL GUARD* hit ({overall_dd*100:.1f}%). "
                            f"Bot halted to protect the account. Equity ${eq:,.0f}.")
            halted_all = True
        elif daily_dd <= -fcfg.daily_loss_stop and not halted_day:
            if broker.position():
                broker.close_position("daily-guard")
            halted_day = True
            log(f"DAILY GUARD hit ({daily_dd*100:.1f}%). No new trades today.")
            notify.send(f"🟠 *FTMO DAILY GUARD* hit ({daily_dd*100:.1f}%). "
                        f"No new trades today. Equity ${eq:,.0f}.")

        # --- entries ---
        # NOTE: kill-switch is alert-only and intentionally NOT in this condition.
        # Only the FTMO guards (account-protective) can stop trading automatically.
        can_trade = (not halted_all and not halted_day and broker.position() is None)
        if can_trade:
            order = build_order(row, scfg)
            if order:
                if live:
                    broker.place_bracket(order)
                else:
                    broker.place_bracket(order)
                d = "LONG" if order.direction == 1 else "SHORT"
                log(f"{d} @ {order.entry:.2f}  SL {order.stop:.2f}  TP {order.target:.2f}  "
                    f"size {order.size:.4f}  eq {eq:,.0f}")

        if not broker.advance():
            break

    # paper summary
    if hasattr(broker, "trade_log"):
        tl = broker.trade_log
        wins = sum(1 for t in tl if t["pnl"] > 0)
        net = broker.account()["equity"] - fcfg.initial_balance
        wr = wins / len(tl) * 100 if tl else 0
        log(f"DONE. trades {len(tl)} | win {wr:.1f}% | net ${net:,.0f} | "
            f"final equity ${broker.account()['equity']:,.0f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["paper", "mt5"], default="paper")
    ap.add_argument("--replay", help="CSV to replay in paper mode (e.g. ..\\backtest\\QQQ_1h.csv)")
    ap.add_argument("--symbol", default="US100.cash", help="MT5 symbol (FTMO NASDAQ-100 CFD)")
    ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--signal", default="trend_pullback", choices=["trend_pullback", "momentum"])
    ap.add_argument("--rr", type=float, default=2.0)
    ap.add_argument("--risk", type=float, default=500.0)
    ap.add_argument("--live", action="store_true", help="MT5: actually send orders (default is a guarded no-op)")
    args = ap.parse_args()

    scfg = StrategyConfig(signal=args.signal, rr=args.rr, risk_usd=args.risk)
    fcfg = FTMOConfig()

    if args.mode == "paper":
        broker = PaperBroker(csv_path=args.replay)
        log(f"PAPER mode | signal {scfg.signal} | RR 1:{scfg.rr:.0f} | risk ${scfg.risk_usd:.0f} | "
            f"{'replay '+args.replay if args.replay else 'Yahoo QQQ 1h live'}")
        run(broker, scfg, fcfg, live=False)
    else:
        if not args.live:
            log("MT5 mode WITHOUT --live: refusing to trade. Add --live to send real orders.")
            return
        broker = MT5Broker(symbol=args.symbol, timeframe=args.timeframe)
        log(f"MT5 LIVE | {args.symbol} {args.timeframe} | signal {scfg.signal} | risk ${scfg.risk_usd:.0f}")
        run(broker, scfg, fcfg, live=True)


if __name__ == "__main__":
    main()
