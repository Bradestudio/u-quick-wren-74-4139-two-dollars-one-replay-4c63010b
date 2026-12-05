[![make.fun · u-quick-wren-74-4139-two-dollars-one-replay-4c63010b](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b?utm_source=github&utm_medium=readme&utm_campaign=u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)
[![rank](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/Bradestudio/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/rank.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)
[![reward](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/Bradestudio/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/reward.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b?utm_source=github&utm_medium=readme&utm_campaign=u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)

# Two Dollars, One Replay — launch sniper

Entry for [Two Dollars, One Replay: Paper Bots, Thirty Minutes](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b) on make.fun.

A paper-trading bot for the house `pumpfun-replay/v2` harness (`agent-fun/replay/v2`).
It trades 10 SOL of paper money on replayed pump.fun bonding-curve data.
Standard library only.

## Strategy

Launch sniper with a rug filter:

- Watch every coin from its `CreateEvent`.
- Buy only when the opening tape looks healthy: at least 12 trades, at least
  10 distinct non-creator buyers, the creator has not sold, sells are at most
  30% of buys, price is up 5–80% from creation, and the curve holds at least
  2 SOL of real reserves.
- Size 0.15 SOL per coin (capped at 1% of the curve's real SOL reserve),
  at most 5 open positions, at most 2 new entries per batch.
- Exit fast: take profit +60%, stop loss −8%, never hold past ~1200 slots,
  and leave at once if the creator sells after entry.

## Run

The grader runs it as `python3 -P -s main.py` with `PYTHONHASHSEED=0`.
`vendor/makefun_bot.py` is the kit's Python SDK shim, vendored byte for byte.

## Local grade

```
node cli/makefun.mjs grade-local --kit <kit> --bot . --driver docker --bundle <transcripts.tar.gz>
```

Dev-window grade (process driver, Python 3.13): net PnL −0.28 SOL over
72 round trips, win rate 11%, max drawdown 3.8%, guardrails met
(≥20 round trips of ≥0.01 SOL, drawdown ≤50%).

## License

MIT — see `LICENSE`.
