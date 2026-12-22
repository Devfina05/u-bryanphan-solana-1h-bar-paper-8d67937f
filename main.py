"""Solana 1H paper bot: diversified momentum rotation with a regime dial.

Paper only. Deterministic, long-only, no lookahead: every decision uses
closes already seen, orders fill at the next bar's open under the harness
fee/slippage/impact model.

Idea in one line: stay close to the equal-weight book that defines the
baseline, but tilt toward recent strength, cut deep laggards, size by
inverse volatility, and pull gross exposure down when the median asset
is falling -- the alpha is mostly drawdown avoided, not winners picked.
Exposure clipped by the per-name cap is redistributed to uncapped names
pro rata rather than left in cash.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

REBALANCE_EVERY = 12        # bars between target-weight refreshes
BAND = 0.05                # no-trade band, fraction of equity
MAX_WEIGHT = 0.24          # under the 25% harness cap
STOP = -0.12               # catastrophe stop vs average cost
SLIPPAGE_CAP_BPS = 300
MIN_NOTIONAL = 2_000_000   # 2 USDC in quote units, above the 1 USDC floor

closes = {}                # symbol -> [close, ...] in arrival order
pending_buys = {}          # symbol -> target weight, executed next bar
started = False


def ret(hist, n):
    if len(hist) <= n or hist[-1 - n] <= 0:
        return None
    return hist[-1] / hist[-1 - n] - 1.0


def volatility(hist, n=12):
    seg = hist[-(n + 1):]
    if len(seg) < 4:
        return None
    rs = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg)) if seg[i - 1] > 0]
    if len(rs) < 3:
        return None
    mean = sum(rs) / len(rs)
    return math.sqrt(sum((r - mean) ** 2 for r in rs) / len(rs))


def median(values):
    s = sorted(values)
    m = len(s) // 2
    return s[m] if len(s) % 2 else 0.5 * (s[m - 1] + s[m])


def target_weights(symbols):
    """Weights summing to the regime gross exposure (<= 1)."""
    scored = []
    for sym in symbols:
        hist = closes.get(sym, [])
        if len(hist) < 7:
            continue
        r6 = ret(hist, 6) or 0.0
        r12 = ret(hist, 12)
        r24 = ret(hist, 24)
        score = 0.55 * r6 + 0.30 * (r12 if r12 is not None else r6)
        score += 0.15 * (r24 if r24 is not None else r6)
        scored.append((sym, score, r12 if r12 is not None else r6,
                       volatility(hist) or 0.01))
    if not scored:
        return {}

    med12 = median([s[2] for s in scored])
    breadth = sum(1 for s in scored if s[2] > 0) / len(scored)
    if med12 > 0.005 and breadth >= 0.5:
        gross = 1.0
    elif med12 > -0.02:
        gross = 0.65
    elif med12 > -0.05:
        gross = 0.40
    else:
        gross = 0.20

    scored.sort(key=lambda s: -s[1])
    med_vol = median([s[3] for s in scored]) or 0.01
    raw = {}
    for rank, (sym, score, _r12, vol) in enumerate(scored):
        if score < -0.09:            # deep laggard: out entirely
            continue
        if rank >= len(scored) - 2 and score < -0.015:
            continue                  # bottom two, clearly negative
        tilt = 1.0 + max(-0.45, min(0.65, 1.5 * score))
        vol_adj = max(0.65, min(1.20, med_vol / vol)) if vol > 0 else 1.0
        raw[sym] = tilt * vol_adj
    if not raw:                       # everything cut: keep the least bad
        raw[scored[0][0]] = 1.0
    total = sum(raw.values())
    weights = {sym: gross * w / total for sym, w in raw.items()}
    # Redistribute whatever the per-name cap clips, so a capped leader
    # does not leave the clipped exposure sitting in cash: hand the
    # excess to the uncapped names pro rata, repeating until no name
    # is over the cap or every name is capped.
    for _ in range(len(weights)):
        excess = sum(w - MAX_WEIGHT for w in weights.values() if w > MAX_WEIGHT)
        if excess <= 0:
            break
        weights = {sym: min(MAX_WEIGHT, w) for sym, w in weights.items()}
        uncapped = {sym: w for sym, w in weights.items() if w < MAX_WEIGHT}
        room = sum(uncapped.values())
        if not uncapped or room <= 0:
            break
        for sym in uncapped:
            weights[sym] += excess * uncapped[sym] / room
    return {sym: min(MAX_WEIGHT, w) for sym, w in weights.items()}


def on_batch(state, batch):
    global started, pending_buys
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    symbols = sorted(state.symbols)
    equity = state.equity
    if equity <= 0:
        return []
    held = {}
    for sym, pos in state.positions.items():
        if pos.qty > 0:
            held[sym] = state.value(sym, pos.qty)

    orders = []

    # Catastrophe stops first, any bar.
    stopped = set()
    for sym, value in held.items():
        cost = state.positions[sym].cost
        if cost > 0 and value / cost - 1.0 <= STOP:
            orders.append({"side": "sell", "symbol": sym,
                           "qty": state.positions[sym].qty,
                           "max_slippage_bps": SLIPPAGE_CAP_BPS})
            stopped.add(sym)
            pending_buys.pop(sym, None)

    # Buys queued by last bar's rebalance (sell proceeds cannot fund
    # same-reply buys, so rotation is deliberately two-step).
    if pending_buys and not orders:
        cash = state.cash
        for sym in sorted(pending_buys):
            if sym in stopped:
                continue
            want = int(pending_buys[sym] * equity) - held.get(sym, 0)
            room = state.weight_room(sym)
            spend = min(want, room, int(cash * 0.995))
            if spend >= MIN_NOTIONAL:
                orders.append({"side": "buy", "symbol": sym,
                               "notional_quote_units": spend,
                               "max_slippage_bps": SLIPPAGE_CAP_BPS})
                cash -= spend
        pending_buys = {}
        return orders[:16]

    seq = state.seq - state.warmup_bars
    if not started:
        # Opening book: equal weight across everything tradable.
        tradable = [s for s in symbols if state.close(s) is not None]
        if tradable:
            started = True
            cash = state.cash
            each = int(equity * 0.99 / len(tradable))
            for sym in tradable:
                spend = min(each, state.weight_room(sym), int(cash * 0.995))
                if spend >= MIN_NOTIONAL:
                    orders.append({"side": "buy", "symbol": sym,
                                   "notional_quote_units": spend,
                                   "max_slippage_bps": SLIPPAGE_CAP_BPS})
                    cash -= spend
        return orders[:16]

    if seq % REBALANCE_EVERY != 0 or seq == 0:
        return orders[:16]

    targets = target_weights(symbols)
    if not targets:
        return orders[:16]
    queued = {}
    for sym in symbols:
        if sym in stopped:
            continue
        target_value = targets.get(sym, 0.0) * equity
        current = held.get(sym, 0)
        drift = (target_value - current) / equity
        if drift < -BAND and current > 0:
            sell_value = min(current, int(-drift * equity))
            qty = state.positions[sym].qty
            if sell_value >= 0.97 * current:
                sell_qty = qty
            else:
                sell_qty = qty * sell_value // current
            if sell_qty > 0:
                orders.append({"side": "sell", "symbol": sym, "qty": sell_qty,
                               "max_slippage_bps": SLIPPAGE_CAP_BPS})
        elif drift > BAND:
            queued[sym] = targets[sym]
    pending_buys = queued
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
