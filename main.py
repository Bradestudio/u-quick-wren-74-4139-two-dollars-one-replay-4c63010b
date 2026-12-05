"""Launch sniper for agent-fun/replay/v2 (pump.fun bonding curves).

Buys a newly launched coin only when its opening tape looks healthy:
enough trades and distinct buyers, real SOL in, a bounded early run-up,
no heavy selling and no creator dump. Exits fast: take profit +60%,
stop loss -8%, max hold about 1200 slots, and exit at once if the
creator sells. Pure function of the batch: no clock, no randomness,
no I/O, no network. Deterministic.
"""

import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
)

import makefun_bot

STAKE = 150_000_000
MIN_BUY = 10_000_000
MIN_AGE = 1
MAX_AGE = 120
MIN_TRADES = 12
MIN_BUYERS = 10
MAX_BUYERS = 40
MIN_REAL_SOL = 2_000_000_000
MIN_RUNUP_BPS = 500
MAX_RUNUP_BPS = 8000
MAX_SELL_RATIO_BPS = 3000
MAX_ENTRIES_PER_BATCH = 2
TAKE_PROFIT = 0.60
STOP_LOSS = 0.08
MAX_HOLD_SLOTS = 1200
BUY_SLIPPAGE_BPS = 500
SELL_SLIPPAGE_BPS = 3000


class Coin:
    __slots__ = (
        "mint",
        "creator",
        "create_slot",
        "create_price",
        "trades",
        "buys",
        "buyers",
        "buy_sol",
        "sell_sol",
        "dev_sold",
        "decided",
        "entry_slot",
        "entry_price",
    )

    def __init__(self, mint, creator, create_slot, create_price):
        self.mint = mint
        self.creator = creator
        self.create_slot = create_slot
        self.create_price = create_price
        self.trades = 0
        self.buys = 0
        self.buyers = set()
        self.buy_sol = 0
        self.sell_sol = 0
        self.dev_sold = False
        self.decided = False
        self.entry_slot = -1
        self.entry_price = 0.0


coins = {}
entries = {}


def price_of(curve):
    tokens = curve.get("virtual_token_reserves", 0)
    if tokens <= 0:
        return 0.0
    return curve.get("virtual_quote_reserves", 0) / tokens


def on_batch(state, batch):
    orders = []
    slot = batch.get("slot", 0)

    # (1) Fold this batch's events into each coin's tape.
    for event in batch.get("events", []):
        kind = event.get("type", "")
        mint = event.get("mint", "")
        if kind == "CreateEvent":
            curve = event.get("curve", {}) or {}
            tokens = curve.get("virtual_token_reserves", 0)
            quote = curve.get("virtual_quote_reserves", 0)
            create_price = quote / tokens if tokens > 0 else 0.0
            coins[mint] = Coin(
                mint, event.get("creator", ""), slot, create_price
            )
        elif kind == "TradeEvent":
            coin = coins.get(mint)
            if coin is None:
                continue
            coin.trades += 1
            sol = int(event.get("sol_amount", 0))
            user = event.get("user", "")
            if event.get("is_buy"):
                coin.buys += 1
                coin.buy_sol += sol
                if user and user != coin.creator:
                    coin.buyers.add(user)
            else:
                coin.sell_sol += sol
                if user and user == coin.creator:
                    coin.dev_sold = True
        elif kind == "CompleteEvent":
            coin = coins.get(mint)
            if coin is not None:
                coin.decided = True

    # (2) Exits first.
    for position in list(state.positions):
        mint = position.get("mint", "")
        if mint not in entries:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.get("complete"):
            continue
        coin = coins.get(mint)
        price = price_of(curve)
        value = position.get("token_amount", 0) * price
        cost = position.get("cost_lamports", 0)
        entry_slot, _entry_price = entries[mint]
        stale = slot - entry_slot >= MAX_HOLD_SLOTS
        if (
            value >= cost * (1.0 + TAKE_PROFIT)
            or value <= cost * (1.0 - STOP_LOSS)
            or stale
            or (coin is not None and coin.dev_sold)
        ):
            orders.append(
                {
                    "type": "sell",
                    "mint": mint,
                    "amount": position.get("token_amount", 0),
                    "slippage_bps": SELL_SLIPPAGE_BPS,
                }
            )
            del entries[mint]

    # (3) Entries.
    free_cash = state.free_cash_lamports()
    slots_open = state.max_open_positions - state.committed_position_count
    new_entries = 0
    for event in batch.get("events", []):
        if new_entries >= MAX_ENTRIES_PER_BATCH or slots_open <= 0:
            break
        mint = event.get("mint", "")
        coin = coins.get(mint)
        if coin is None or coin.decided:
            continue
        age = slot - coin.create_slot
        if age < MIN_AGE or age > MAX_AGE:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.get("complete"):
            continue
        if coin.trades < MIN_TRADES or coin.buys < 3:
            continue
        buyer_count = len(coin.buyers)
        if buyer_count < MIN_BUYERS or buyer_count > MAX_BUYERS:
            continue
        if coin.dev_sold:
            continue
        if coin.buy_sol > 0 and coin.sell_sol * 10000 > coin.buy_sol * MAX_SELL_RATIO_BPS:
            continue
        if curve.get("real_quote_reserves", 0) < MIN_REAL_SOL:
            continue
        price = price_of(curve)
        if coin.create_price <= 0 or price <= 0:
            continue
        runup_bps = int((price / coin.create_price - 1.0) * 10000)
        if runup_bps < MIN_RUNUP_BPS or runup_bps > MAX_RUNUP_BPS:
            continue
        cap = state.max_buy_lamports(mint)
        if cap < MIN_BUY:
            continue
        amount = min(cap, STAKE)
        if len(orders) >= state.max_orders_per_batch:
            break
        if free_cash < amount + state.tx_fee:
            continue
        orders.append(
            {
                "type": "buy",
                "mint": mint,
                "amount": amount,
                "slippage_bps": BUY_SLIPPAGE_BPS,
            }
        )
        free_cash -= amount + state.tx_fee
        slots_open -= 1
        new_entries += 1
        coin.decided = True
        coin.entry_slot = slot
        coin.entry_price = price
        entries[mint] = (slot, price)

    # (4) Trim the tape cache when it grows too large.
    if len(coins) > 5000:
        for mint in list(coins):
            coin = coins[mint]
            if coin.decided and slot - coin.create_slot > MAX_AGE + MAX_HOLD_SLOTS:
                del coins[mint]

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
