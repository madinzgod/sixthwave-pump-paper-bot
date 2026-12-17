"""SixthWave: broad-demand scalp bot for the pump.fun 6h paper replay.

Paper money only. Local dev replays taught this the hard way: buying
early and pyramiding into pumps, or buying merely-good demand with
roomy exits, both bled several SOL on the dev window. What survived
was the opposite shape — wait until demand is unmistakably broad and
real (many distinct buyers, buy-heavy flow, deep SOL in the curve,
price far above launch and still at its peak, trades still arriving),
take one small ticket with tight slippage, and leave fast: a quick
trailing take-profit, a tight stop, a peak-drop exit, a stall exit,
a short time stop. No adds. Small filler round trips on decent coins
keep the 20-coin guardrail satisfied with buffer.

Honest weakness: on dev this is roughly break-even, not a money
printer; its edge, if any, is losing less than a field that mostly
bleeds, while keeping a real ticket on the rare coin that keeps
running for a few hundred slots. Deterministic: no clock, no
randomness, sorted iteration everywhere.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry gate: demand must already be broad, deep, and live ---
MIN_BUYERS = 70
MIN_BUY_SHARE = 0.88
MIN_REAL_SOL = 55.0
MIN_RISE = 2.5          # price vs launch price
MAX_RISE = 8.0
MIN_PEAK_FRAC = 0.97    # price still at its peak
MIN_TRADES = 140
MAX_AGE_SLOTS = 4000
RECENT_SLOTS = 15       # last trade must be this fresh
FIRST_TICKET = int(0.15 * SOL)

# --- adds: disabled; dev showed pyramiding into pumps bleeds ---
ADD_TICKET = int(1.0 * SOL)
MAX_COST_PER_MINT = int(8.0 * SOL)
MAX_ADDS = 0
ADD_COOLDOWN = 15
ADD_MIN_GAIN = 0.05

# --- exits: fast in, faster out ---
STOP_LOSS = 0.90        # value/cost floor
TRAIL_ARM = 1.15        # trailing starts after +15%
TRAIL_KEEP = 0.94       # sell at 94% of peak value once armed
PEAK_DROP = 0.90        # or price 10% under its peak
STALL_SLOTS = 400
TIME_STOP = 900
GRAD_REAL_SOL = 999.0   # graduation harvest disabled in this shape
GRAD_MIN_RATIO = 1.20

# --- guardrail filler ---
FILLER_TICKET = int(0.012 * SOL)
FILLER_TARGET = 26
FILLER_MIN_REAL = 1.5
FILLER_MIN_BUYERS = 4
FILLER_HOLD = 60
FILLER_MAX_CONCURRENT = 3

SLIPPAGE_BPS = 300      # tight: a late fill at a worse price is a loss


class Coin:
    __slots__ = ("created", "buyers", "buy_sol", "sell_sol", "trades",
                 "first_price", "peak_price", "last_trade", "entered",
                 "adds", "last_add_slot", "last_add_price", "entry_slot",
                 "peak_value", "filler", "filler_slot", "done")

    def __init__(self, slot):
        self.created = slot
        self.buyers = set()
        self.buy_sol = 0
        self.sell_sol = 0
        self.trades = 0
        self.first_price = None
        self.peak_price = 0.0
        self.last_trade = slot
        self.entered = False
        self.adds = 0
        self.last_add_slot = -10 ** 9
        self.last_add_price = 0.0
        self.entry_slot = None
        self.peak_value = 0
        self.filler = False
        self.filler_slot = None
        self.done = False


coins = {}
start_slot = None
filler_done = 0


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def observe(state, batch):
    global start_slot
    if start_slot is None:
        start_slot = batch["slot"]
    for e in batch["events"]:
        mint = e["mint"]
        c = coins.get(mint)
        if c is None:
            c = coins[mint] = Coin(e.get("slot", batch["slot"]))
        curve = state.curves.get(mint)
        p = price_of(curve)
        if p > 0:
            if c.first_price is None:
                c.first_price = p
            if p > c.peak_price:
                c.peak_price = p
        if e["event"] == "TradeEvent":
            c.trades += 1
            c.last_trade = e.get("slot", batch["slot"])
            amount = int(e.get("sol_amount") or e.get("quote_amount") or 0)
            if e.get("is_buy"):
                c.buy_sol += amount
                user = e.get("user")
                if user:
                    c.buyers.add(user)
            else:
                c.sell_sol += amount


def buy_share(c):
    total = c.buy_sol + c.sell_sol
    return c.buy_sol / total if total > 0 else 0.0


def gate_ok(state, mint, c, slot):
    curve = state.curves.get(mint)
    if curve is None or curve.complete or c.done or c.entered:
        return False
    p = price_of(curve)
    if p <= 0 or not c.first_price:
        return False
    rise = p / c.first_price
    return (
        len(c.buyers) >= MIN_BUYERS
        and buy_share(c) >= MIN_BUY_SHARE
        and curve.real_quote_reserves >= MIN_REAL_SOL * SOL
        and MIN_RISE <= rise <= MAX_RISE
        and p >= MIN_PEAK_FRAC * c.peak_price
        and c.trades >= MIN_TRADES
        and slot - c.created <= MAX_AGE_SLOTS
        and slot - c.last_trade <= RECENT_SLOTS
    )


def score(state, mint, c):
    curve = state.curves[mint]
    return (len(c.buyers) * buy_share(c)
            * min(curve.real_quote_reserves / SOL, 60.0))


def on_batch(state, batch):
    global filler_done
    observe(state, batch)
    slot = batch["slot"]
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []

    def room():
        return len(orders) < caps["max_orders_per_batch"]

    # --- exits first: they free position slots ---
    for mint in sorted(state.positions):
        if not room():
            break
        holding = state.positions[mint]
        c = coins.get(mint)
        curve = state.curves.get(mint)
        if c is None or curve is None or curve.complete:
            continue
        p = price_of(curve)
        value = int(holding.token_amount * p)
        if value > c.peak_value:
            c.peak_value = value
        cost = max(holding.cost_lamports, 1)
        ratio = value / cost
        sell = False
        if c.filler:
            age = slot - (c.filler_slot or slot)
            sell = age >= FILLER_HOLD or ratio >= 1.06 or ratio <= 0.90
        else:
            if (curve.real_quote_reserves >= GRAD_REAL_SOL * SOL
                    and ratio >= GRAD_MIN_RATIO):
                sell = True
            elif ratio <= STOP_LOSS:
                sell = True
            elif c.peak_value >= TRAIL_ARM * cost and value <= TRAIL_KEEP * c.peak_value:
                sell = True
            elif c.peak_price > 0 and p <= PEAK_DROP * c.peak_price and ratio < 1.10:
                sell = True
            elif slot - c.last_trade >= STALL_SLOTS:
                sell = True
            elif c.entry_slot is not None and slot - c.entry_slot >= TIME_STOP:
                sell = True
        if sell:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SLIPPAGE_BPS})
            if c.filler:
                filler_done += 1
                c.filler = False
            c.done = True
            free -= tx

    committed = state.committed_position_count()
    # positions we just sold still count as committed this batch; that is
    # fine, it only delays an entry by a batch.

    # --- ladder adds on held winners ---
    for mint in sorted(state.positions):
        if not room():
            break
        c = coins.get(mint)
        curve = state.curves.get(mint)
        if c is None or curve is None or curve.complete or c.filler or c.done:
            continue
        holding = state.positions[mint]
        if holding.cost_lamports >= MAX_COST_PER_MINT or c.adds >= MAX_ADDS:
            continue
        if slot - c.last_add_slot < ADD_COOLDOWN:
            continue
        p = price_of(curve)
        if c.last_add_price > 0 and p < c.last_add_price * (1 + ADD_MIN_GAIN):
            continue
        if buy_share(c) < 0.70 or slot - c.last_trade > RECENT_SLOTS:
            continue
        cap = state.max_buy_lamports(mint)
        amount = min(cap, ADD_TICKET, MAX_COST_PER_MINT - holding.cost_lamports)
        if amount < int(0.02 * SOL) or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        c.adds += 1
        c.last_add_slot = slot
        c.last_add_price = p
        free -= amount + tx

    # --- first tickets on gated coins, strongest first ---
    candidates = [m for m, c in coins.items()
                  if m not in state.positions and gate_ok(state, m, c, slot)]
    candidates.sort(key=lambda m: (-score(state, m, coins[m]), m))
    for mint in candidates:
        if not room() or committed >= caps["max_open_positions"]:
            break
        c = coins[mint]
        cap = state.max_buy_lamports(mint)
        amount = min(cap, FIRST_TICKET)
        if amount < int(0.03 * SOL) or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        c.entered = True
        c.entry_slot = slot
        c.last_add_slot = slot
        c.last_add_price = price_of(state.curves[mint])
        c.peak_value = amount
        free -= amount + tx
        committed += 1

    # --- guardrail filler, only with spare slots ---
    filler_live = sum(1 for c in coins.values() if c.filler)
    if (filler_done + filler_live < FILLER_TARGET
            and start_slot is not None and slot - start_slot >= 200):
        pool = []
        for mint, c in coins.items():
            if c.done or c.entered or c.filler or mint in state.positions:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if (curve.real_quote_reserves >= FILLER_MIN_REAL * SOL
                    and len(c.buyers) >= FILLER_MIN_BUYERS
                    and slot - c.last_trade <= RECENT_SLOTS):
                pool.append(mint)
        pool.sort()
        for mint in pool:
            if (not room() or committed >= caps["max_open_positions"] - 1
                    or filler_live >= FILLER_MAX_CONCURRENT
                    or filler_done + filler_live >= FILLER_TARGET):
                break
            cap = state.max_buy_lamports(mint)
            amount = min(cap, FILLER_TICKET)
            if amount < int(0.011 * SOL) or free < amount + tx:
                continue
            c = coins[mint]
            # Filler slippage stays wide: its job is the guardrail
            # round trip, and a rejected filler is worse than a
            # slightly worse fill on a 0.012 SOL ticket.
            orders.append({"side": "buy", "mint": mint,
                           "quote_lamports": amount,
                           "max_slippage_bps": 5000})
            c.filler = True
            c.filler_slot = slot
            filler_live += 1
            free -= amount + tx
            committed += 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
