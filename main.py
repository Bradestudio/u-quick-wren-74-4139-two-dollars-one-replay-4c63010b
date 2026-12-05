"""Launch sniper agent-fun/replay/v2: beli koin baru hanya bila tape sehat, keluar cepat TP +60% / SL -8% / maks tahan 1200 slot / creator jual; murni fungsi batch, tanpa clock/random/I-O/network, deterministik."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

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
    __slots__ = ("mint", "creator", "create_slot", "create_price", "trades", "buys", "buyers", "buy_sol", "sell_sol", "dev_sold", "decided", "entry_slot", "entry_price")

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
    if curve.virtual_token_reserves > 0:
        return curve.virtual_quote_reserves / curve.virtual_token_reserves
    return 0.0


def on_batch(state, batch):
    slot = state.slot
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots_open = caps["max_open_positions"] - state.committed_position_count()
    orders = []

    # (1) Lipat event.
    for e in batch["events"]:
        kind = e.get("event")
        if kind == "CreateEvent":
            mint = e["mint"]
            coins[mint] = Coin(mint, e.get("creator", ""), e["slot"], int(e["virtual_quote_reserves"]) / int(e["virtual_token_reserves"]))
        elif kind == "TradeEvent":
            coin = coins.get(e["mint"])
            if coin is None:
                continue
            coin.trades += 1
            sol = int(e["sol_amount"])
            user = e.get("user", "")
            if e.get("is_buy"):
                coin.buys += 1
                coin.buy_sol += sol
                if user and user != coin.creator:
                    coin.buyers.add(user)
            else:
                coin.sell_sol += sol
                if user == coin.creator:
                    coin.dev_sold = True
        elif kind == "CompleteEvent":
            coin = coins.get(e["mint"])
            if coin is not None:
                coin.decided = True

    # (2) Exit dulu.
    for mint, holding in list(state.positions.items()):
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        if mint not in entries:
            continue
        entry_slot, entry_price = entries[mint]
        price = price_of(curve)
        value = holding.token_amount * price
        cost = holding.cost_lamports
        coin = coins.get(mint)
        dev_sold = coin.dev_sold if coin is not None else False
        if value >= cost * 1.60 or value <= cost * 0.92 or slot - entry_slot >= 1200 or dev_sold:
            orders.append({"side": "sell", "mint": mint, "token_amount": holding.token_amount, "max_slippage_bps": SELL_SLIPPAGE_BPS})
            del entries[mint]

    # (3) Entry.
    new_entries = 0
    for e in batch["events"]:
        if new_entries >= MAX_ENTRIES_PER_BATCH:
            break
        if slots_open <= 0:
            break
        mint = e.get("mint")
        if mint is None:
            continue
        coin = coins.get(mint)
        if coin is None or coin.decided:
            continue
        age = slot - coin.create_slot
        if age < MIN_AGE or age > MAX_AGE:
            continue
        curve = state.curves.get(mint)
        if curve is None:
            continue
        if curve.complete:
            coin.decided = True
            continue
        if coin.trades < MIN_TRADES:
            continue
        if coin.buys < 3:
            continue
        if len(coin.buyers) < MIN_BUYERS or len(coin.buyers) > MAX_BUYERS:
            continue
        if coin.dev_sold:
            continue
        if coin.buy_sol > 0 and coin.sell_sol * 10000 > coin.buy_sol * MAX_SELL_RATIO_BPS:
            continue
        if curve.real_quote_reserves < MIN_REAL_SOL:
            continue
        price = price_of(curve)
        if coin.create_price <= 0:
            continue
        runup_bps = int((price / coin.create_price - 1.0) * 10000)
        if runup_bps < MIN_RUNUP_BPS or runup_bps > MAX_RUNUP_BPS:
            continue
        cap = state.max_buy_lamports(mint)
        if cap < MIN_BUY:
            continue
        amount = min(cap, STAKE)
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        if free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount, "max_slippage_bps": BUY_SLIPPAGE_BPS})
        free -= amount + tx
        slots_open -= 1
        new_entries += 1
        coin.decided = True
        entries[mint] = (slot, price)

    # (4) Prune.
    if len(coins) > 5000:
        for mint in list(coins.keys()):
            coin = coins[mint]
            if coin.decided and slot - coin.create_slot > MAX_AGE + MAX_HOLD_SLOTS:
                del coins[mint]

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
