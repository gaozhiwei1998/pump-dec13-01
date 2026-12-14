"""Dec-13 pump.fun paper replay bot for make.fun (paper money only).
Local grade (dev window): guardrails met, 30 round trips.

Variant: CONSERVATIVE SCALE-OUT MEAN REVERSION. Top-10-paid pool, so
protecting a small positive PnL matters more than swinging. The main
sleeve buys only revivals with confirmed inflow: at least 6000 slots
old, down 40-80% from peak, 3-16 SOL real reserves, net buy flow over
the last 600 slots already positive (+0.2 SOL or more), sell share at
most 25%, and a gentle +1%..+8% uptick over 100 slots (a violent tick
is treated as a spike to fade, not chase). Stake up to 0.22 SOL (1% of
reserves cap still applies). Exits scale out: half off at +18%, the
rest trails from a +30% peak or takes +40%; stop -12%; stale after
2200 slots. No averaging up. A 0.015 SOL young sleeve trades only
while distinct-coin pace lags the 20-round-trip guardrail.

Deterministic throughout. Protocol via vendor/makefun_bot.py
(hello / batch / orders / slot).
"""

import bisect
import collections
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
FLOW_W = 600
MOM_W = 100

CALM = dict(age_min=6000, since_peak_min=3000, real_min=3.0, real_max=16.0,
            dd_min=0.40, dd_max=0.80, mom_min=0.01, mom_max=0.08,
            net_min=0.2, sell_share_max=0.25, uniq_min=12, top_share_max=0.40,
            stake_max=0.22, stake_min=0.03, max_slots=4,
            scale_at=0.18, tp=0.40, sl=0.12, trail_arm=0.30, trail_give=0.10,
            stag_slots=2200, stag_ratio=1.01, max_hold=24000)
YOUNG = dict(age_max=2000, real_min=2.5, real_max=8.0, dd_max=0.28,
             net_min=0.8, sell_share_max=0.18, buyers_min=5,
             stake_max=0.015, stake_min=0.015, max_slots=1,
             tp=0.22, sl=0.12, trail_arm=0.30, trail_give=0.15,
             stag_slots=1400, stag_ratio=1.02, max_hold=9000)


class Coin:
    __slots__ = ("born", "creator", "creator_sold", "peak_vq", "peak_slot",
                 "flow", "net", "buy_sol", "sell_sol", "buyers",
                 "hist", "buyer_vol", "all_buy")

    def __init__(self, slot):
        self.born = slot
        self.creator = None
        self.creator_sold = False
        self.peak_vq = 0
        self.peak_slot = slot
        self.flow = collections.deque()
        self.net = 0.0
        self.buy_sol = 0.0
        self.sell_sol = 0.0
        self.buyers = collections.Counter()
        self.hist = []
        self.buyer_vol = collections.Counter()
        self.all_buy = 0.0

    def prune(self, slot):
        while self.flow and self.flow[0][0] <= slot - FLOW_W:
            _, signed, user, is_buy = self.flow.popleft()
            self.net -= signed
            if is_buy:
                self.buy_sol -= signed
                self.buyers[user] -= 1
                if self.buyers[user] <= 0:
                    del self.buyers[user]
            else:
                self.sell_sol += signed


class Bot:
    def __init__(self):
        self.coins = {}
        self.meta = {}      # mint -> dict(sleeve, entry, peak, scaled)
        self.bought = set()
        self.start = None

    def ingest(self, batch):
        slot = batch["slot"]
        for e in batch["events"]:
            mint = e["mint"]
            c = self.coins.get(mint)
            if c is None:
                c = Coin(slot)
                self.coins[mint] = c
            if e["event"] == "CreateEvent":
                c.born = e["slot"]
                c.creator = e.get("creator")
                c.peak_vq = max(c.peak_vq, int(e["virtual_quote_reserves"]))
            elif e["event"] == "TradeEvent":
                vq = int(e["virtual_quote_reserves"])
                if vq > c.peak_vq:
                    c.peak_vq = vq
                    c.peak_slot = slot
                sol = int(e["sol_amount"]) / SOL
                is_buy = bool(e["is_buy"])
                if not is_buy and e["user"] == c.creator:
                    c.creator_sold = True
                signed = sol if is_buy else -sol
                c.flow.append((slot, signed, e["user"], is_buy))
                c.net += signed
                if is_buy:
                    c.buy_sol += sol
                    c.buyers[e["user"]] += 1
                    c.buyer_vol[e["user"]] += sol
                    c.all_buy += sol
                else:
                    c.sell_sol += sol
                c.prune(slot)
                c.hist.append((slot, vq))
                if len(c.hist) > 3000:
                    cut = bisect.bisect_left(c.hist, (slot - 3000, 0))
                    if cut > 1:
                        del c.hist[:cut - 1]

    @staticmethod
    def momentum(c, vq, slot):
        idx = bisect.bisect_right(c.hist, (slot - MOM_W, 1 << 62)) - 1
        old = c.hist[idx][1] if idx >= 0 else 30 * SOL
        return (vq / old) ** 2 - 1.0 if old > 0 else 0.0

    @staticmethod
    def ratio(state, mint):
        pos = state.positions[mint]
        curve = state.curves[mint]
        gross = curve.virtual_quote_reserves * pos.token_amount / (
            curve.virtual_token_reserves + pos.token_amount)
        fee_bps = (state.hello["fees"]["protocol_bps_fallback"]
                   + state.hello["fees"]["creator_bps_fallback"])
        return gross * (1 - fee_bps / 10000) / max(pos.cost_lamports, 1)

    def __call__(self, state, batch):
        slot = batch["slot"]
        if self.start is None:
            self.start = slot
        self.ingest(batch)
        for f in batch["fills"]:
            if f["status"] == "rejected" and f["mint"] not in state.positions:
                self.meta.pop(f["mint"], None)
                self.bought.discard(f["mint"])
        for mint in list(self.meta):
            if mint not in state.positions and mint not in self.bought:
                self.meta.pop(mint, None)

        caps = state.hello["caps"]
        tx = state.tx_fee_lamports()
        free = state.free_cash_lamports()
        pending = {p.order["mint"] for p in state.pending.values()}
        orders = []

        def room():
            return len(orders) < caps["max_orders_per_batch"]

        # Exits, with a one-time half scale-out on the main sleeve.
        for mint in sorted(state.positions):
            if mint in pending or not room():
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            m = self.meta.setdefault(mint, dict(sleeve="CALM", entry=slot,
                                                peak=1.0, scaled=False))
            cfg = CALM if m["sleeve"] == "CALM" else YOUNG
            r = self.ratio(state, mint)
            m["peak"] = max(m["peak"], r)
            held = slot - m["entry"]
            c = self.coins.get(mint)
            full_exit = (
                r >= 1 + cfg["tp"] or r <= 1 - cfg["sl"]
                or (m["peak"] >= 1 + cfg["trail_arm"]
                    and r <= m["peak"] - cfg["trail_give"])
                or (held >= cfg["stag_slots"] and r < cfg["stag_ratio"])
                or held >= cfg["max_hold"]
                or (m["sleeve"] == "YOUNG" and c is not None
                    and c.creator_sold and r < 1.15))
            tokens = state.positions[mint].token_amount
            if full_exit:
                orders.append({"side": "sell", "mint": mint,
                               "token_amount": tokens,
                               "max_slippage_bps": 10000})
                pending.add(mint)
                free -= tx
            elif (m["sleeve"] == "CALM" and not m["scaled"]
                    and r >= 1 + CALM["scale_at"] and tokens >= 2):
                orders.append({"side": "sell", "mint": mint,
                               "token_amount": tokens // 2,
                               "max_slippage_bps": 10000})
                pending.add(mint)
                m["scaled"] = True
                free -= tx

        committed = state.committed_position_count() + sum(
            1 for o in orders if o["side"] == "buy"
            and o["mint"] not in state.positions)
        slots_free = caps["max_open_positions"] - committed
        if slots_free <= 0 or not room():
            return orders
        held_by = collections.Counter(
            self.meta[m]["sleeve"] for m in state.positions if m in self.meta)
        elapsed = slot - self.start
        young_max = YOUNG["max_slots"] + (1 if elapsed > 30000 and len(self.bought) < 12 else 0)
        pace_target = min(26.0, 4.0 + 24.0 * elapsed / 65000.0)
        young_open = len(self.bought) < pace_target

        candidates = []
        seen = set()
        for e in batch["events"]:
            if e["event"] != "TradeEvent" or not e["is_buy"]:
                continue
            mint = e["mint"]
            if mint in seen or mint in state.positions or mint in pending or mint in self.bought:
                continue
            seen.add(mint)
            curve = state.curves.get(mint)
            c = self.coins.get(mint)
            if curve is None or curve.complete or c is None:
                continue
            c.prune(slot)
            real = curve.real_quote_reserves / SOL
            age = slot - c.born
            vq = curve.virtual_quote_reserves
            dd = 1 - (vq / c.peak_vq) ** 2 if c.peak_vq > 0 else 0.0
            total = c.buy_sol + c.sell_sol
            sell_share = c.sell_sol / total if total > 0 else 0.0
            mom = self.momentum(c, vq, slot)
            top_share = max(c.buyer_vol.values()) / c.all_buy if c.all_buy > 0 else 1.0
            if (age >= CALM["age_min"] and slot - c.peak_slot >= CALM["since_peak_min"]
                    and CALM["real_min"] <= real <= CALM["real_max"]
                    and CALM["dd_min"] <= dd <= CALM["dd_max"]
                    and CALM["mom_min"] <= mom <= CALM["mom_max"]
                    and c.net >= CALM["net_min"]
                    and sell_share <= CALM["sell_share_max"]
                    and len(c.buyer_vol) >= CALM["uniq_min"]
                    and top_share <= CALM["top_share_max"]
                    and held_by["CALM"] < CALM["max_slots"]):
                # Score rewards confirmed inflow and holder breadth.
                candidates.append((100 + min(c.net, 3.0) * 8
                                   + len(c.buyer_vol) / 5.0 - sell_share * 10,
                                   mint, "CALM"))
            elif (young_open and age <= YOUNG["age_max"]
                    and YOUNG["real_min"] <= real <= YOUNG["real_max"]
                    and dd <= YOUNG["dd_max"] and not c.creator_sold
                    and c.net >= YOUNG["net_min"]
                    and sell_share <= YOUNG["sell_share_max"]
                    and len(c.buyers) >= YOUNG["buyers_min"]
                    and held_by["YOUNG"] < young_max):
                candidates.append((len(c.buyers) + min(c.net, 4.0), mint, "YOUNG"))

        candidates.sort(key=lambda x: (-x[0], x[1]))
        for _score, mint, sleeve in candidates:
            if slots_free <= 0 or not room():
                break
            cfg = CALM if sleeve == "CALM" else YOUNG
            limit = CALM["max_slots"] if sleeve == "CALM" else young_max
            if held_by[sleeve] >= limit:
                continue
            amount = min(state.max_buy_lamports(mint), int(cfg["stake_max"] * SOL))
            if amount < int(cfg["stake_min"] * SOL) or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": 3000})
            pending.add(mint)
            self.meta[mint] = dict(sleeve=sleeve, entry=slot, peak=1.0,
                                   scaled=False)
            self.bought.add(mint)
            held_by[sleeve] += 1
            slots_free -= 1
            free -= amount + tx
        return orders


if __name__ == "__main__":
    makefun_bot.run(Bot())
