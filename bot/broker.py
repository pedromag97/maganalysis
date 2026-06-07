"""Broker layer. Two interchangeable implementations behind one interface:

- PaperBroker: simulates fills/brackets against real bars (replays the cached QQQ CSV
  bar-by-bar, or fetches live from Yahoo). Lets you run the WHOLE bot end-to-end with
  zero risk and confirm live == backtest.
- MT5Broker: connects to a local MetaTrader 5 terminal (e.g. the FTMO MT5) via the
  `MetaTrader5` pip package. Real orders. Import is lazy so PaperBroker works without it.

Interface used by live_bot:
  recent_bars(n) -> DataFrame[time,open,high,low,close]
  account()      -> dict(balance, equity)
  position()     -> dict | None   (single position this bot manages)
  place_bracket(order) -> id
  sync_and_realize(bar) (paper only: check SL/TP against the bar)
  advance() -> bool   (paper: step to next bar; MT5: wait for next closed bar)
"""
from __future__ import annotations

import datetime as dt
import os
import time

import pandas as pd
import requests

from strategy import Order


# ----------------------------- PAPER -----------------------------
class PaperBroker:
    def __init__(self, csv_path: str | None = None, start_balance: float = 100_000.0,
                 warmup: int = 210, cost_bps: float = 3.0):
        self.balance = start_balance
        self.cost_bps = cost_bps
        self._pos = None
        self.closed_equity = [start_balance]   # realised equity after each closed trade
        self.trade_log = []
        if csv_path and os.path.exists(csv_path):
            df = pd.read_csv(csv_path)
            df = df.rename(columns={"et": "time"})
            self.bars = df[["time", "open", "high", "low", "close"]].reset_index(drop=True)
        else:
            self.bars = _yahoo_qqq_1h()
        self.i = max(warmup, 1)

    def recent_bars(self, n: int) -> pd.DataFrame:
        lo = max(0, self.i - n + 1)
        return self.bars.iloc[lo:self.i + 1].reset_index(drop=True)

    def account(self):
        eq = self.balance
        if self._pos:
            idx = min(self.i, len(self.bars) - 1)
            px = float(self.bars.iloc[idx]["close"])
            eq += self._pos["direction"] * (px - self._pos["entry"]) * self._pos["size"]
        return {"balance": self.balance, "equity": eq}

    def position(self):
        return self._pos

    def place_bracket(self, order: Order):
        cost = order.size * order.entry * (self.cost_bps / 2 / 1e4)
        self.balance -= cost
        self._pos = {"direction": order.direction, "entry": order.entry,
                     "stop": order.stop, "target": order.target, "size": order.size,
                     "opened_i": self.i}
        return id(self._pos)

    def sync_and_realize(self, bar):
        """Check if the open bracket hit SL/TP on this bar; realise PnL if so."""
        if not self._pos:
            return
        p = self._pos
        exit_price = None
        if p["direction"] == 1:
            if bar["low"] <= p["stop"]:
                exit_price = p["stop"]
            elif bar["high"] >= p["target"]:
                exit_price = p["target"]
        else:
            if bar["high"] >= p["stop"]:
                exit_price = p["stop"]
            elif bar["low"] <= p["target"]:
                exit_price = p["target"]
        if exit_price is not None:
            gross = p["direction"] * (exit_price - p["entry"]) * p["size"]
            cost = p["size"] * exit_price * (self.cost_bps / 2 / 1e4)
            self.balance += gross - cost
            self.closed_equity.append(self.balance)
            self.trade_log.append({"dir": p["direction"], "entry": p["entry"],
                                   "exit": exit_price, "pnl": gross - cost})
            self._pos = None

    def close_position(self, reason="manual"):
        if not self._pos:
            return
        p = self._pos
        px = float(self.bars.iloc[self.i]["close"])
        gross = p["direction"] * (px - p["entry"]) * p["size"]
        cost = p["size"] * px * (self.cost_bps / 2 / 1e4)
        self.balance += gross - cost
        self.closed_equity.append(self.balance)
        self.trade_log.append({"dir": p["direction"], "entry": p["entry"],
                               "exit": px, "pnl": gross - cost, "reason": reason})
        self._pos = None

    def advance(self) -> bool:
        self.i += 1
        if self.i >= len(self.bars):
            return False
        # paper: realise against the new bar before the bot acts
        self.sync_and_realize(self.bars.iloc[self.i])
        return True


def _yahoo_qqq_1h(symbol="QQQ") -> pd.DataFrame:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1h&range=60d"
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({"time": pd.to_datetime(res["timestamp"], unit="s", utc=True),
                       "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"]})
    return df.dropna().reset_index(drop=True)


# ----------------------------- MT5 -----------------------------
class MT5Broker:
    """Live FTMO execution via a local MetaTrader 5 terminal.
    Requires: pip install MetaTrader5  (Windows), and MT5 logged into the FTMO account.
    """
    TF = {"1h": None, "15m": None, "5m": None}  # filled lazily from mt5 constants

    def __init__(self, symbol: str, timeframe: str = "1h", magic: int = 770001,
                 deviation: int = 20):
        import MetaTrader5 as mt5  # lazy
        self.mt5 = mt5
        if not mt5.initialize():
            raise RuntimeError(f"MT5 initialize() failed: {mt5.last_error()}")
        self.symbol = symbol
        self.magic = magic
        self.deviation = deviation
        self.TF = {"1h": mt5.TIMEFRAME_H1, "15m": mt5.TIMEFRAME_M15, "5m": mt5.TIMEFRAME_M5}
        self.timeframe = timeframe
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"symbol_select({symbol}) failed")
        self._last_bar_time = None

    def recent_bars(self, n: int) -> pd.DataFrame:
        # request n+2 and drop the still-forming last bar -> n closed bars
        rates = self.mt5.copy_rates_from_pos(self.symbol, self.TF[self.timeframe], 0, n + 2)
        df = pd.DataFrame(rates).iloc[:-1]
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        return df[["time", "open", "high", "low", "close"]].reset_index(drop=True)

    def close_position(self, reason="manual"):
        mt5 = self.mt5
        p = self.position()
        if not p:
            return
        otype = mt5.ORDER_TYPE_SELL if p["direction"] == 1 else mt5.ORDER_TYPE_BUY
        tick = mt5.symbol_info_tick(self.symbol)
        price = tick.bid if p["direction"] == 1 else tick.ask
        req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": self.symbol, "volume": p["size"],
               "type": otype, "position": p["ticket"], "price": price,
               "deviation": self.deviation, "magic": self.magic,
               "comment": f"close:{reason}", "type_filling": mt5.ORDER_FILLING_IOC}
        mt5.order_send(req)

    def account(self):
        a = self.mt5.account_info()
        return {"balance": a.balance, "equity": a.equity}

    def position(self):
        ps = self.mt5.positions_get(symbol=self.symbol) or []
        for p in ps:
            if p.magic == self.magic:
                return {"direction": 1 if p.type == self.mt5.POSITION_TYPE_BUY else -1,
                        "entry": p.price_open, "size": p.volume, "ticket": p.ticket}
        return None

    def _lots(self, order: Order):
        """Convert risk_usd/stop_distance 'units' into broker lots using tick value."""
        info = self.mt5.symbol_info(self.symbol)
        stop_dist = abs(order.entry - order.stop)
        risk_money = order.size * stop_dist            # = risk_usd by construction
        loss_per_lot = (stop_dist / info.trade_tick_size) * info.trade_tick_value
        lots = risk_money / loss_per_lot if loss_per_lot > 0 else info.volume_min
        step = info.volume_step
        lots = max(info.volume_min, round(lots / step) * step)
        return min(lots, info.volume_max)

    def place_bracket(self, order: Order):
        mt5 = self.mt5
        lots = self._lots(order)
        otype = mt5.ORDER_TYPE_BUY if order.direction == 1 else mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(self.symbol).ask if order.direction == 1 else \
            mt5.symbol_info_tick(self.symbol).bid
        req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": self.symbol, "volume": lots,
               "type": otype, "price": price, "sl": order.stop, "tp": order.target,
               "deviation": self.deviation, "magic": self.magic,
               "comment": "qqq-bot", "type_filling": mt5.ORDER_FILLING_IOC}
        res = mt5.order_send(req)
        if res.retcode != mt5.TRADE_RETCODE_DONE:
            raise RuntimeError(f"order_send failed: {res.retcode} {res.comment}")
        return res.order

    def sync_and_realize(self, bar):
        return  # MT5 manages SL/TP server-side

    def advance(self) -> bool:
        """Block until a new bar closes."""
        while True:
            rates = self.mt5.copy_rates_from_pos(self.symbol, self.TF[self.timeframe], 0, 2)
            t = rates[-2]["time"]  # last CLOSED bar
            if self._last_bar_time is None or t > self._last_bar_time:
                self._last_bar_time = t
                return True
            time.sleep(5)
