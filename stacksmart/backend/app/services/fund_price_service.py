"""Real fund prices to store with a new plan. Never returns demo values."""

import math
import time
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

import yfinance as yf

from app.services.market_data_cache_service import get_cached_or_fetch

PRICE_TTL_SECONDS = 6 * 60 * 60
REQUEST_TIMEOUT_SECONDS = 4
# Saving a plan must not wait long for prices; whatever is left stays null.
TOTAL_BUDGET_SECONDS = 6
# Covers long weekends. Anything older is not "the price that day".
MAX_PRICE_AGE = timedelta(days=5)


def _fetch_latest_close(ticker: str) -> Dict:
    history = yf.Ticker(ticker).history(period="5d", timeout=REQUEST_TIMEOUT_SECONDS)
    closes = history["Close"].dropna()
    if closes.empty:
        raise ValueError("no recent prices")  # raising keeps the failure out of the cache
    return {"price": round(float(closes.iloc[-1]), 4), "as_of": closes.index[-1].date().isoformat()}


def _latest_price(ticker: str) -> Optional[float]:
    quote = get_cached_or_fetch(
        "yfinance", f"fund_price_{ticker}", PRICE_TTL_SECONDS, lambda: _fetch_latest_close(ticker)
    )
    price = float(quote["price"])
    age = datetime.now(timezone.utc).date() - date.fromisoformat(quote["as_of"])
    return price if math.isfinite(price) and price > 0 and age <= MAX_PRICE_AGE else None


def get_prices(tickers: List[str]) -> Dict[str, Optional[float]]:
    """Latest market price per ticker; None where no real recent price is available."""
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    prices: Dict[str, Optional[float]] = {}
    for ticker in tickers:
        prices[ticker] = None
        if time.monotonic() >= deadline:
            continue
        try:
            prices[ticker] = _latest_price(ticker)
        except Exception as e:
            print(f"[WARN] No price recorded for {ticker}: {type(e).__name__}")
    return prices
