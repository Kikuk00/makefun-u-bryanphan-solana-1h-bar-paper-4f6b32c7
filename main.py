"""Dip-rotation paper bot for agent-fun/bars-replay/v1 (solana-bars-1h).

Strategy (deterministic, stdlib only, long only, no network):
  * Core: on the first tradable bar buy an equal basket with 25% of cash, so a
    straight rally is never watched entirely from cash.
  * Dip rotation: every 8 bars (first check 8 bars in) rank the universe by
    trailing return over up to 24 bars. The wanted set is the up-to-4 worst
    performers that are down at least 3.5% over that lookback -- hourly crypto
    bars mean-revert far more reliably than they trend, so weakness is bought
    and strength is sold, never chased. Held symbols outside the wanted set
    are sold; on the next bar (once sale proceeds are cash) wanted symbols
    are topped up to 25% of equity each, respecting the weight cap.
  * Take profit: any position worth at least 3% over its cost at a close is
    sold whole, harvesting the rebound instead of riding it back down.
  * Guardrail fallback: if fewer than 8 orders have been sent by bar 40
    (a flat window where no dip ever triggered), buy an equal basket with
    70% of remaining cash so the minimum-trades bar is met.
Cash is a position: when nothing is down enough, the bot mostly sits out,
which keeps drawdown small in a falling window while the core basket plus
dip entries keep it participating in a rising one.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

CORE_BPS = 2500          # 25% of cash into the opening equal basket
DIP_THRESHOLD = 0.035    # trailing return at or below -3.5% counts as a dip
LOOKBACK_BARS = 24       # trailing window for the dip ranking
FIRST_CHECK = 8          # first rotation check, bars after the window opens
CHECK_EVERY = 8          # bars between rotation checks
MAX_WANTED = 4           # most symbols held by the dip sleeve
TARGET_BPS = 2500        # top each wanted symbol up to 25% of equity
TAKE_PROFIT = 1.03       # sell a position worth >= 103% of its cost
FALLBACK_BAR = 40        # guardrail basket if too few orders by here
FALLBACK_BPS = 7000      # 70% of remaining cash into that basket
MIN_TRADE = 50_000_000   # skip top-ups under $50 (fees/impact eat them)
MAX_SLIPPAGE_BPS = 500   # fills land at the next open; allow a 5% move

history = {}             # symbol -> list of closes (floats), oldest first
next_check = FIRST_CHECK
topup_wanted = None      # wanted set to fund on the next bar, or None
orders_sent = 0
core_done = False
fallback_done = False


def trailing_return(symbol):
    """Return over the last up-to-24 bars of this symbol, or None if short."""
    closes = history.get(symbol) or []
    if len(closes) < 7:
        return None
    lookback = min(LOOKBACK_BARS, len(closes) - 1)
    then = closes[-1 - lookback]
    if then <= 0:
        return None
    return closes[-1] / then - 1.0


def buy(symbol, amount):
    return {
        "side": "buy",
        "symbol": symbol,
        "notional_quote_units": amount,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def sell(symbol, qty):
    return {
        "side": "sell",
        "symbol": symbol,
        "qty": qty,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def basket_orders(state, fraction_bps):
    """Equal buys of every priced symbol not already held."""
    symbols = [
        s["symbol"]
        for s in state.hello["symbols"]
        if state.close(s["symbol"]) is not None and s["symbol"] not in state.positions
    ]
    if not symbols:
        return []
    amount = state.cash * fraction_bps // 10_000 // len(symbols)
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    if amount < min_notional:
        return []
    return [buy(symbol, amount) for symbol in symbols]


def topup_orders(state, wanted):
    """Buy each wanted symbol up to the target weight, cash permitting."""
    orders = []
    cash = state.cash
    target = state.equity * TARGET_BPS // 10_000
    for symbol in wanted:
        held = state.positions.get(symbol)
        current = state.value(symbol, held.qty) if held else 0
        amount = min(target - current, cash, state.weight_room(symbol))
        if amount >= MIN_TRADE:
            orders.append(buy(symbol, amount))
            cash -= amount
    return orders


def on_batch(state, batch):
    global next_check, topup_wanted, orders_sent, core_done, fallback_done
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(float(bar["c"]))
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    cap = state.hello["caps"]["max_orders_per_bar"]

    def send(orders):
        global orders_sent
        orders = orders[:cap]
        orders_sent += len(orders)
        return orders

    if not core_done:
        core_done = True
        return send(basket_orders(state, CORE_BPS))

    # Take profit first: harvest any position up 3% or more over cost.
    exits = [
        sell(symbol, held.qty)
        for symbol, held in sorted(state.positions.items())
        if held.cost > 0 and state.value(symbol, held.qty) * 100 >= held.cost * 103
    ]
    if exits:
        return send(exits)

    # Fund the wanted set chosen on the previous bar; sale proceeds from
    # that bar's sells are cash by now.
    if topup_wanted is not None:
        wanted, topup_wanted = topup_wanted, None
        return send(topup_orders(state, wanted))

    if not fallback_done and seq >= FALLBACK_BAR and orders_sent < 8:
        fallback_done = True
        return send(basket_orders(state, FALLBACK_BPS))

    if seq < next_check:
        return []
    next_check = seq + CHECK_EVERY
    ranked = sorted(
        (
            (ret, symbol)
            for symbol in (s["symbol"] for s in state.hello["symbols"])
            for ret in [trailing_return(symbol)]
            if ret is not None
        ),
    )
    wanted = [symbol for ret, symbol in ranked if ret <= -DIP_THRESHOLD][:MAX_WANTED]
    topup_wanted = wanted
    return send(
        [
            sell(symbol, held.qty)
            for symbol, held in sorted(state.positions.items())
            if symbol not in wanted
        ]
    )


if __name__ == "__main__":
    makefun_bars.run(on_batch)
