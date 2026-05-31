"""Earnings date fetching via yfinance for MAGANALYSIS.

Auto-fetch is best-effort: Yahoo dates are often analyst estimates, not the
company's confirmed date. Fetched dates are flagged estimated until close.
"""
from datetime import date, datetime
import logging

log = logging.getLogger("maganalysis.earnings")


def fetch_next_earnings(ticker: str):
    """Return (date, is_estimated) for the next upcoming earnings, or (None, None).

    Tries Ticker.calendar first (lightweight dict), then falls back to
    Ticker.earnings_dates (DataFrame) if needed.
    """
    import yfinance as yf

    t = yf.Ticker(ticker.upper())
    today = date.today()

    # Method 1: calendar dict -> {'Earnings Date': [date, ...], ...}
    try:
        cal = t.calendar
        if isinstance(cal, dict):
            dates = cal.get("Earnings Date") or []
            upcoming = sorted(d for d in (_coerce_date(x) for x in dates) if d and d >= today)
            if upcoming:
                return upcoming[0], True
    except Exception as e:
        log.warning("calendar fetch failed for %s: %s", ticker, e)

    # Method 2: earnings_dates DataFrame, indexed by timestamp
    try:
        df = t.earnings_dates
        if df is not None and not df.empty:
            upcoming = sorted(
                d for d in (_coerce_date(idx) for idx in df.index) if d and d >= today
            )
            if upcoming:
                return upcoming[0], True
    except Exception as e:
        log.warning("earnings_dates fetch failed for %s: %s", ticker, e)

    return None, None


def _coerce_date(x):
    """Normalize date / datetime / pandas Timestamp to a date."""
    if x is None:
        return None
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    # pandas Timestamp has .to_pydatetime(); duck-type it
    to_dt = getattr(x, "to_pydatetime", None)
    if callable(to_dt):
        try:
            return to_dt().date()
        except Exception:
            return None
    return None
