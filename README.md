# btc-race-24h-20261201-1800

A trading bot for the make.fun **btc-race-24h** competition: 24 hours of 1-minute
CBBTC/USDC bars replayed against a constant-product pool, starting flat with
1000 USDC, scored on net PnL after fees, slippage and impact.

[![grade: dev window](https://img.shields.io/badge/grade-dev%20window-brightgreen)](#result)
[![net pnl: +3.11%](https://img.shields.io/badge/net%20pnl-%2B3.11%25-brightgreen)](#result)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

## Strategy

A Donchian channel breakout on 1-minute bars, long only:

- **Entry:** when a bar closes above the high of the previous 120 closes
  (2 hours), buy with the full quote balance at the next bar's open.
- **Exit:** when a bar closes below the low of the previous 180 closes
  (3 hours), sell the entire position at the next bar's open.

The exit channel is deliberately slower than the entry channel. A round trip
costs roughly 40bps (4bps fees + 2bps slippage + ~15-20bps constant-product
impact on a $1000 order), so the strategy has to catch the window's few large
directional legs and let them run: on the dev window, a symmetric 2h exit cuts
the net PnL by about a third, and a 1h exit turns it negative.

Everything is decided on bar closes and fills at the next open, which sits
~0.03bps from the previous close on this data, so the signal is fresh without
any look-ahead. The bot is deterministic: no clock, no randomness, no files.

## Files

- `main.ts` — the bot (TypeScript, runs on Node 22.18+ with no build step).
- `vendor/makefun-bars.ts` — the competition's bars SDK, byte-copied from the
  kit so the repo is self-contained.
- `backtest.py`, `analyze.py` — the offline studies the parameters came from
  (a Python reimplementation of the fill model, used to sanity-check the
  channel lengths before confirming them against the official grader).
- `result.json` — the official `makefun grade-local` output for this repo.

## Result

Official grade on the competition's dev window (`makefun grade-local
--driver process`):

| metric | value |
|---|---|
| net PnL | **+31.15 USDC (+3.11%)** |
| trades | 4 |
| max drawdown | 1.33% (limit 25%) |
| Sharpe | 0.042 |
| constraints | all satisfied |

## Run

```sh
node main.ts          # needs the kit's dataset; see the competition harness
```

or grade the whole repo against a local copy of the kit:

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --driver process --json
```

## License

MIT — see [LICENSE](LICENSE). The vendored `vendor/makefun-bars.ts` is the
competition's SDK and remains under its own terms.
