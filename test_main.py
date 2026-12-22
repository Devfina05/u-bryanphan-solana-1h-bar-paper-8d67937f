"""Synthetic protocol test: feed bars, assert sane deterministic orders."""
import importlib.util
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

spec = importlib.util.spec_from_file_location(
    "bot", os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"))
bot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bot)

SYMS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
hello = {
    "type": "hello", "protocol": "agent-fun/bars-replay/v1", "seed": "1",
    "symbols": [{"symbol": s, "mint": "So11111111111111111111111111111111111111112",
                 "price_scale": 9, "qty_scale": 6} for s in SYMS],
    "capital": {"quote": "USDC", "quote_scale": 6, "quote_units": "10000000000"},
    "bar_interval": "1h", "first_close_ms": 0,
    "caps": {"max_open_positions": 10, "max_orders_per_bar": 16,
             "max_weight_bps": 2500, "shorts": False, "leverage": False},
    "fees": {"fee_bps": 10, "slippage_bps": 5,
             "min_notional_quote_units": "1000000"},
    "latency_bars": 1,
}

state = makefun_bars.BarsState(hello)
price = {s: 1_000_000_000 for s in SYMS}
cash = 10_000_000_000
positions = {}
total_orders = 0
for seq in range(40):
    for i, s in enumerate(SYMS):
        price[s] = int(price[s] * (1 + 0.004 * ((seq + i) % 5 - 2)))
    equity = cash + sum(q * price[s] // 10 ** 9 for s, q in positions.items())
    batch = {"type": "batch", "seq": seq, "t": seq * 3600000,
             "bars": [{"symbol": s, "t": seq * 3600000, "o": str(price[s]),
                       "h": str(price[s]), "l": str(price[s]),
                       "c": str(price[s]),
                       "o_depth": ["1000000000000"],
                       "c_depth": ["1000000000000"]} for s in SYMS],
             "fills": [],
             "account": {"cash_quote_units": str(cash),
                         "equity_quote_units": str(equity),
                         "positions": [{"symbol": s, "qty": str(q),
                                        "cost_quote_units": str(q)}
                                       for s, q in positions.items() if q > 0]}}
    state.apply_batch(batch)
    orders = state.to_orders(bot.on_batch(state, batch))
    assert len(orders) <= 16
    total_orders += len(orders)
    for o in orders:
        assert o["symbol"] in SYMS
        assert o["max_slippage_bps"] == 300
        if o["side"] == "buy":
            spend = int(o["notional_quote_units"])
            assert 0 < spend <= cash
            cash -= spend
            positions[o["symbol"]] = positions.get(o["symbol"], 0) + \
                spend * 10 ** 9 // price[o["symbol"]]
        else:
            qty = min(int(o["qty"]), positions.get(o["symbol"], 0))
            positions[o["symbol"]] -= qty
            cash += qty * price[o["symbol"]] // 10 ** 9

assert total_orders >= 8, total_orders
print("test_main ok, orders:", total_orders)
