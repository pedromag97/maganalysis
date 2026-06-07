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
import time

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


@dc.dataclass
class State:
    day: object = None
    day_start_equity: float = 0.0
    halted_day: bool = False
    halted_all: bool = False
    ks_state: bool = True          # kill-switch alert state (True = healthy)
    last_bar_time: object = None
    last_signal: str = "none"


def _process_bar(state: State, broker, scfg, fcfg, shadow: ShadowTracker, row, eq, live: bool):
    """Handle one freshly-closed bar: kill-switch alert, FTMO guards, entries."""
    # shadow book drives the ALERT-ONLY kill-switch (with hysteresis)
    n_before = len(shadow.equity_history)
    shadow.update(row)
    if len(shadow.equity_history) != n_before:
        healthy = shadow.health(state.ks_state)
        if healthy != state.ks_state:
            state.ks_state = healthy
            if not healthy:
                odd = (eq - fcfg.initial_balance) / fcfg.initial_balance * 100
                notify.send(f"⚠️ *Kill-switch ALERT* — strategy equity below its "
                            f"{scfg.killswitch_ma}-trade average.\nEquity ${eq:,.0f} "
                            f"| overall {odd:+.1f}%\nBot is STILL trading — review and decide.")
            else:
                notify.send(f"✅ *Kill-switch recovered* — equity back above its average. "
                            f"Account ${eq:,.0f}.")
            log(f"kill-switch alert: {'DEGRADED' if not healthy else 'RECOVERED'}")

    # new trading day
    ts = pd.Timestamp(row["time"])
    if state.day != ts.date():
        state.day, state.day_start_equity, state.halted_day = ts.date(), eq, False

    # FTMO guards (account-protective; stay automatic)
    overall_dd = (eq - fcfg.initial_balance) / fcfg.initial_balance
    daily_dd = (eq - state.day_start_equity) / state.day_start_equity if state.day_start_equity else 0
    if overall_dd <= -fcfg.overall_loss_stop:
        if broker.position():
            broker.close_position("overall-guard")
        if not state.halted_all:
            log(f"OVERALL GUARD hit ({overall_dd*100:.1f}%). Bot halted.")
            notify.send(f"🛑 *FTMO OVERALL GUARD* hit ({overall_dd*100:.1f}%). "
                        f"Bot halted to protect the account. Equity ${eq:,.0f}.")
        state.halted_all = True
    elif daily_dd <= -fcfg.daily_loss_stop and not state.halted_day:
        if broker.position():
            broker.close_position("daily-guard")
        state.halted_day = True
        log(f"DAILY GUARD hit ({daily_dd*100:.1f}%). No new trades today.")
        notify.send(f"🟠 *FTMO DAILY GUARD* hit ({daily_dd*100:.1f}%). "
                    f"No new trades today. Equity ${eq:,.0f}.")

    # entries (kill-switch intentionally NOT here — it's alert-only)
    if not state.halted_all and not state.halted_day and broker.position() is None:
        order = build_order(row, scfg)
        if order:
            broker.place_bracket(order)
            d = "LONG" if order.direction == 1 else "SHORT"
            state.last_signal = f"{d} @ {order.entry:.2f} (SL {order.stop:.2f}/TP {order.target:.2f})"
            log(f"{d} @ {order.entry:.2f}  SL {order.stop:.2f}  TP {order.target:.2f}  "
                f"size {order.size:.4f}  eq {eq:,.0f}")
            notify.send(f"📈 *Trade opened* {state.last_signal}  | equity ${eq:,.0f}")


def status_text(state: State, broker, scfg, fcfg) -> str:
    acct = broker.account()
    eq = acct["equity"]
    overall = (eq - fcfg.initial_balance) / fcfg.initial_balance * 100
    daily = (eq - state.day_start_equity) / state.day_start_equity * 100 if state.day_start_equity else 0
    pos = broker.position()
    if pos:
        d = "LONG" if pos["direction"] == 1 else "SHORT"
        posdesc = f"{d} {pos.get('size', 0):.3f} @ {pos['entry']:.2f}"
    else:
        posdesc = "flat"
    ks = "✅ healthy" if state.ks_state else "⚠️ degraded"
    halt = "ALL-HALTED" if state.halted_all else ("day-halted" if state.halted_day else "active")
    return (f"⏱️ *Bot status* ({scfg.signal})\n"
            f"Equity: ${eq:,.0f}  | overall {overall:+.2f}%  | today {daily:+.2f}%\n"
            f"Position: {posdesc}\n"
            f"State: {halt}  | kill-switch {ks}\n"
            f"Last signal: {state.last_signal}\n"
            f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}")


def run_replay(broker, scfg, fcfg, live):
    """Fast historical replay (paper). No wall-clock heartbeat."""
    warmup = scfg.sma_slow + scfg.atr_len + 5
    state = State(day_start_equity=broker.account()["equity"])
    shadow = ShadowTracker(scfg, start_equity=fcfg.initial_balance)
    while True:
        bars = broker.recent_bars(warmup)
        if len(bars) >= warmup:
            bars = add_indicators(bars, scfg)
            row = bars.iloc[-1]
            if state.last_bar_time != row["time"]:
                state.last_bar_time = row["time"]
                _process_bar(state, broker, scfg, fcfg, shadow, row, broker.account()["equity"], live)
        if not broker.advance():
            break
    if hasattr(broker, "trade_log"):
        tl = broker.trade_log
        wins = sum(1 for t in tl if t["pnl"] > 0)
        net = broker.account()["equity"] - fcfg.initial_balance
        wr = wins / len(tl) * 100 if tl else 0
        log(f"DONE. trades {len(tl)} | win {wr:.1f}% | net ${net:,.0f} | "
            f"final equity ${broker.account()['equity']:,.0f}")


def run_realtime(broker, scfg, fcfg, live, heartbeat_secs=600, poll_secs=30, max_heartbeats=None):
    """Live loop: process new closed bars AND send a status heartbeat every
    `heartbeat_secs`, without blocking on bar closes."""
    warmup = scfg.sma_slow + scfg.atr_len + 5
    state = State(day_start_equity=broker.account()["equity"])
    shadow = ShadowTracker(scfg, start_equity=fcfg.initial_balance)
    notify.send(f"🤖 Bot started ({scfg.signal}, risk ${scfg.risk_usd:.0f}). "
                f"Status every {heartbeat_secs//60} min.")
    last_hb = time.monotonic() - heartbeat_secs   # fire one immediately
    hb_count = 0
    while True:
        try:
            bars = broker.recent_bars(warmup)
            if len(bars) >= warmup:
                bars = add_indicators(bars, scfg)
                row = bars.iloc[-1]
                if state.last_bar_time != row["time"]:
                    state.last_bar_time = row["time"]
                    _process_bar(state, broker, scfg, fcfg, shadow, row,
                                 broker.account()["equity"], live)
        except Exception as e:  # never let a transient data/broker error kill the bot
            log(f"loop error: {type(e).__name__}: {e}")

        now = time.monotonic()
        if now - last_hb >= heartbeat_secs:
            notify.send(status_text(state, broker, scfg, fcfg))
            log("heartbeat sent")
            last_hb = now
            hb_count += 1
            if max_heartbeats and hb_count >= max_heartbeats:
                break
        time.sleep(poll_secs)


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
    ap.add_argument("--heartbeat", type=int, default=600, help="status message interval in seconds (default 600 = 10min)")
    ap.add_argument("--poll", type=int, default=30, help="realtime poll interval in seconds")
    ap.add_argument("--demo-heartbeat", type=int, default=0,
                    help="paper realtime DEMO: send N heartbeats then exit (for testing)")
    args = ap.parse_args()

    scfg = StrategyConfig(signal=args.signal, rr=args.rr, risk_usd=args.risk)
    fcfg = FTMOConfig()

    if args.mode == "paper":
        broker = PaperBroker(csv_path=args.replay)
        if args.demo_heartbeat:
            log(f"PAPER REALTIME DEMO | heartbeat {args.heartbeat}s | {args.demo_heartbeat} beats then exit")
            run_realtime(broker, scfg, fcfg, live=False, heartbeat_secs=args.heartbeat,
                         poll_secs=args.poll, max_heartbeats=args.demo_heartbeat)
        else:
            log(f"PAPER mode | signal {scfg.signal} | RR 1:{scfg.rr:.0f} | risk ${scfg.risk_usd:.0f} | "
                f"{'replay '+args.replay if args.replay else 'Yahoo QQQ 1h live'}")
            run_replay(broker, scfg, fcfg, live=False)
    else:
        if not args.live:
            log("MT5 mode WITHOUT --live: refusing to trade. Add --live to send real orders.")
            return
        broker = MT5Broker(symbol=args.symbol, timeframe=args.timeframe)
        log(f"MT5 LIVE | {args.symbol} {args.timeframe} | signal {scfg.signal} | risk ${scfg.risk_usd:.0f} | "
            f"heartbeat {args.heartbeat//60}min")
        run_realtime(broker, scfg, fcfg, live=True, heartbeat_secs=args.heartbeat, poll_secs=args.poll)


if __name__ == "__main__":
    main()
