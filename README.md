# btc-race-24h-20261201-1800-entry

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/catiglu/btc-race-24h-20261201-1800-entry/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/catiglu/btc-race-24h-20261201-1800-entry/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Donchian channel breakout bot for the make.fun `btc-race-24h-20261201-1800`
bounty: 24 hours of 1-minute CBBTC/USDC bars replayed against a constant-product
pool, starting flat with 1000 USDC, scored on net PnL after fees, slippage and
impact.

The replay's market model charges ~4bps fees + 2bps slippage + constant-product
impact (~15-20bps on a $1000 order), so a round trip costs ~40bps. Minute-scale
momentum cannot pay that, but a 2-hour Donchian entry channel trades only a
handful of times and catches the window's few large directional legs, while the
slower 3-hour exit channel lets winners ride instead of banking on the first
pullback. Everything is decided one bar late (signal on bar k, fill at bar k+1's
open) and sized to keep total slippage+impact under a 500bps cap.

## Run it

```sh
node main.ts          # needs the kit's dataset; see the competition harness
```

Grade the whole repo against a local copy of the kit:

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --driver process --json
```

## Result (dev window, local grade)

| metric | value |
| --- | --- |
| net PnL | +3.11% (+31.15 USDC on 1000) |
| trades | 4 |
| max drawdown | 1.33% |
| Sharpe | 0.042 |
| constraints | all satisfied |

`result.json` holds the full grading output. `backtest.py` / `analyze.py` are
the offline studies the parameters came from (30 variant grades across four
sweeps; the 2h-entry / 3h-exit region is a broad plateau, +3.1% to +3.8%).

## License

MIT — see [LICENSE](LICENSE). The vendored `vendor/makefun-bars.ts` is the
competition's SDK and remains under its own terms.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>
