/**
 * btc-race-24h entry: Donchian channel breakout on 1-minute CBBTC/USDC bars.
 *
 * The replay's market model charges ~4bps fees + 2bps slippage + constant-
 * product impact (~15-20bps on a $1000 order against the pool), so a round
 * trip costs ~40bps. Minute-scale momentum is far too weak to pay that, but a
 * 2-hour Donchian entry channel only trades a handful of times and catches
 * the window's few large directional legs; the 3-hour exit channel is slower
 * still, so winners run until the leg is really over (a faster exit cuts the
 * PnL roughly in half on the dev window).
 *
 * Decided on bar k, orders fill at bar k+1's open, which sits ~0.03bps from
 * bar k's close (measured on the dev window), so the signal is fresh.
 *
 * Deterministic: no clock, no randomness, no files - the same input always
 * produces the same output.
 */
import { runBars, type Order } from './vendor/makefun-bars.ts';

/** Lookback for the entry channel, in bars (2 hours on 1-minute bars). */
const ENTRY = 120;
/** Lookback for the exit channel, in bars (3 hours: slower than the entry,
 *  so positions ride the leg rather than banking on the first pullback). */
const EXIT = 180;
/** Cap on slippage+impact we accept, in bps. Covers 2bps slippage plus
 *  impact of a full-size order against a pool as shallow as ~$200k. */
const MAX_SLIPPAGE_BPS = 500;

/** Rolling closes per symbol, oldest first, capped at max(ENTRY, EXIT) + 1. */
const closes = new Map<string, bigint[]>();

function channel(c: bigint[], lookback: number): { hi: bigint; lo: bigint } | null {
  // Channel over the `lookback` closes before the latest one.
  if (c.length < lookback + 1) return null;
  let hi = -1n;
  let lo = -1n;
  for (let i = c.length - lookback - 1; i < c.length - 1; i++) {
    const p = c[i];
    if (hi < 0n || p > hi) hi = p;
    if (lo < 0n || p < lo) lo = p;
  }
  return hi < 0n ? null : { hi, lo };
}

await runBars({
  onBatch(state, batch) {
    const orders: Order[] = [];
    if (state.warmingUp) return orders;

    for (const bar of batch.bars) {
      const c = closes.get(bar.symbol) ?? [];
      c.push(bar.c);
      if (c.length > Math.max(ENTRY, EXIT) + 1) c.shift();
      closes.set(bar.symbol, c);

      const price = bar.c;

      const held = state.positions.get(bar.symbol);
      if (held === undefined) {
        // Flat: enter when this bar closes above the entry channel's high.
        const ch = channel(c, ENTRY);
        if (ch !== null && price > ch.hi) {
          const spend = state.cash < state.weightRoom(bar.symbol)
            ? state.cash
            : state.weightRoom(bar.symbol);
          if (spend >= BigInt(state.hello.fees.min_notional_quote_units)) {
            orders.push({
              side: 'buy',
              symbol: bar.symbol,
              notional_quote_units: spend,
              max_slippage_bps: MAX_SLIPPAGE_BPS,
            });
          }
        }
      } else {
        // Long: exit when this bar closes below the exit channel's low.
        const ch = channel(c, EXIT);
        if (ch !== null && price < ch.lo && held.qty > 0n) {
          orders.push({
            side: 'sell',
            symbol: bar.symbol,
            qty: held.qty,
            max_slippage_bps: MAX_SLIPPAGE_BPS,
          });
        }
      }
    }
    return orders;
  },
});
