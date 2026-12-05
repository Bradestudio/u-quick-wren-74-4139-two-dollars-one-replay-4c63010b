"""Launch sniper for agent-fun/replay/v2 (pump.fun bonding curves), stdlib only.

Idea: buy a new coin in its first minutes only when the opening tape looks
healthy (many distinct non-creator buyers, buys dominating sells, creator
has not sold, price already running up a little but not parabolic), then exit
fast: take profit at +60%, cut at -8%, never hold past ~1200 slots, and leave
at once if the creator sells after we enter.

Pure function of the batches: no clock, no randomness, no I/O, no network.
Deterministic, so the two graded executions produce byte-identical logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry knobs ---
STAKE = 150_000_000          # 0.15 SOL target per coin
MIN_BUY = 10_000_000          # 0.01 SOL: smallest buy worth the tx fee (also the guardrail round-trip floor)
MIN_AGE = 1                   # slots after CreateEvent before a first buy may be decided
MAX_AGE = 120                 # slots after CreateEvent after which a first buy is too late
MIN_TRADES = 12
MIN_BUYERS = 10               # distinct non-creator buyers seen before entry
MAX_BUYERS = 40               # a launch bundled by very many wallets is a dump in waiting
MIN_REAL_SOL = 2_000_000_000  # curve must hold >= 2 SOL real reserves at decision time
MIN_RUNUP_BPS = 500           # price must be >= +5% over create price
MAX_RUNUP_BPS = 8000          # ...and <= +80% (parabolic already = too late)
MAX_SELL_RATIO_BPS = 3000     # lamports sold by others / lamports bought, at most 30%
MAX_ENTRIES_PER_BATCH = 2

# --- exit knobs ---
TAKE_PROFIT = 0.60            # sell all when liquidation value >= cost * 1.60
STOP_LOSS = 0.08              # sell all when liquidation value <= cost * 0.92
MAX_HOLD_SLOTS = 1200         # ~8 minutes
BUY_SLIPPAGE_BPS = 500
SELL_SLIPPAGE_BPS = 3000


class Coin:
    __slots__ = ("mint", "creator", "create_slot", "create_price", "trades",
                 "buys", "buyers", "buy_sol", "sell_sol", "dev_sold",
                 "decided", "entry_slot", "entry_price")

    def __init__(self, mint, creator, slot, price):
        self.mint = mint
        self.creator = creator
        self.create_slot = slot
        self.create_price = price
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
# mint -> (entry_slot, entry_price) for positions we hold, kept in first-seen order
entries = {}


def price_of(curve):
    vt = curve.virtual_token_reserves
    if vt <= 0:
        return 0.0
    return curve.virtual_quote_reserves / vt


def on_batch(state, batch):
    slot = state.slot
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots_open = caps["max_open_positions"] - state.committed_position_count()
    orders = []

    # --- fold this batch's events into per-coin tape ---
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            p = int(e["virtual_quote_reserves"]) / int(e["virtual_token_reserves"])
            coins[mint] = Coin(mint, e.get("creator", ""), e["slot"], p)
            continue
        c = coins.get(mint)
        if c is None:
            continue
        if kind == "TradeEvent":
            c.trades += 1
            sol = int(e["sol_amount"])
            user = e.get("user", "")
            if e.get("is_buy"):
                c.buys += 1
                c.buy_sol += sol
                if user and user != c.creator:
                    c.buyers.add(user)
            else:
                c.sell_sol += sol
                if user == c.creator:
                    c.dev_sold = True
        elif kind == "CompleteEvent":
            c.decided = True

    # --- exits first: TP / SL / stale / creator sold after entry ---
    for mint, holding in list(state.positions.items()):
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        ent = entries.get(mint)
        if ent is None:
            continue
        entry_slot, entry_price = ent
        price = price_of(curve)
        if price <= 0 or entry_price <= 0:
            continue
        value = holding.token_amount * price
        cost = holding.cost_lamports
        if cost <= 0:
            continue
        reason = None
        if value >= cost * (1.0 + TAKE_PROFIT):
            reason = "tp"
        elif value <= cost * (1.0 - STOP_LOSS):
            reason = "sl"
        elif slot - entry_slot >= MAX_HOLD_SLOTS:
            reason = "stale"
        elif coins.get(mint) is not None and coins[mint].dev_sold:
            reason = "devsold"
        if reason is not None and len(orders) < caps["max_orders_per_batch"]:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            entries.pop(mint, None)

    # --- entries: coins in this batch's events, in order, not yet decided ---
    entered = 0
    for e in batch["events"]:
        if entered >= MAX_ENTRIES_PER_BATCH or slots_open <= 0:
            break
        mint = e["mint"]
        c = coins.get(mint)
        if c is None or c.decided:
            continue
        age = slot - c.create_slot
        if age < MIN_AGE or age > MAX_AGE:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            c.decided = True
            continue
        if c.trades < MIN_TRADES or c.buys < 3:
            continue
        if len(c.buyers) < MIN_BUYERS or len(c.buyers) > MAX_BUYERS:
            continue
        if c.dev_sold:
            c.decided = True
            continue
        if c.buy_sol > 0 and c.sell_sol * 10_000 > c.buy_sol * MAX_SELL_RATIO_BPS:
            continue
        if curve.real_quote_reserves < MIN_REAL_SOL:
            continue
        price = price_of(curve)
        if price <= 0 or c.create_price <= 0:
            continue
        runup_bps = int((price / c.create_price - 1.0) * 10_000)
        if runup_bps < MIN_RUNUP_BPS or runup_bps > MAX_RUNUP_BPS:
            continue
        cap = state.max_buy_lamports(mint)
        if cap < MIN_BUY:
            continue
        amount = min(cap, STAKE)
        if len(orders) >= caps["max_orders_per_batch"] or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": BUY_SLIPPAGE_BPS})
        free -= amount + tx
        slots_open -= 1
        entered += 1
        c.decided = True
        entries[mint] = (slot, price)

    # forget coins that completed or aged out, to bound memory
    if len(coins) > 5000:
        for m in [m for m, c in coins.items()
                  if c.decided and slot - c.create_slot > MAX_AGE + MAX_HOLD_SLOTS]:
            coins.pop(m, None)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
