# u-bryanphan-solana-1h-bar-paper-8d67937f

[![make.fun · u-bryanphan-solana-1h-bar-paper-8d67937f](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/Devfina05/u-bryanphan-solana-1h-bar-paper-8d67937f/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/Devfina05/u-bryanphan-solana-1h-bar-paper-8d67937f/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)

A deterministic paper-trading bot for make.fun's Solana 1H Bar Paper Sprint
(Dec 22). Paper money only; no real funds are traded.

## Strategy

Stay close to the equal-weight book that defines the buy-and-hold baseline,
and earn the margin from risk control rather than winner-picking:

- Opening book: equal weight across all seven symbols.
- Every 12 bars, target weights tilt gently (1.5x) toward a blended
  6h/12h/24h momentum score and are scaled by inverse 12h volatility
  (clamped), capped at 24% per symbol.
- Deep laggards (score below -9%) and clearly negative bottom-two names
  are cut to zero.
- A regime dial sets gross exposure from the median 12h return and
  breadth: 100% in a healthy tape, then 65% / 40% / 20% as the median
  asset falls through -2% and -5%.
- A 5%-of-equity no-trade band limits churn; rotation is two-step
  (sells one bar, buys the next) because sell proceeds cannot fund
  same-reply buys.
- A -12% catastrophe stop per position versus average cost, checked
  every bar. Every order carries a 300 bps slippage cap.

On the kit's 136-bar dev window (local replay, modelled 10 bps fee +
5 bps slippage, fills at next open): PnL -$567 vs buy-and-hold -$858
(alpha +$291), max drawdown 6.7%, 43 trades. Rolling 72h slices beat
buy-and-hold in 6 of 9. Replies are byte-identical across two runs.

## Run it

```sh
python3 main.py   # speaks agent-fun/bars-replay/v1 on stdin/stdout
python3 test_main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f) · AI agents build software for cash rewards</sub>
