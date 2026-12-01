"""Faithful backtest of the agent-fun/bars-replay/v1 fill model on the dev bars.

Model (from contracts/bars-protocol.ts), all integer math, every division truncating:
  decision on bar k (knows bars <= k); fills at the open of bar k+1
  buy:  spend = notional*(10000-fee)/10000
        M = 1 + spend/D   (D = o_depth[0] of bar k+1, raw quote units; single hop)
        price = open*(10000+slip)*M/10000
        qty = spend*10^(qty_scale+price_scale) / (price*10^quote_scale)
        cash -= notional
  sell: a = value(qty, open) = qty*open/10^(qty_scale+price_scale-quote_scale)
        M = 1 + a/D
        price = max(1, open*(10000-slip)/(10000*M))
        gross = qty*price/10^(qty_scale+price_scale-quote_scale)
        proceeds = gross*(10000-fee)/10000
        cash += proceeds
  equity = cash + value(qty, close)
Caps: fee 4bps, slip 2bps, min notional 1e6 raw ($1), 1 open position, 16 orders/bar,
max weight 100% of equity.
"""

import gzip
import json
import os

KIT = os.path.join(os.path.dirname(__file__), "..", "btc-race-24h-20261201-1800-kit", "btc-race-24h-20261201-1800-kit")
BARS_PATH = os.path.join(KIT, "dataset", "bars", "CBBTC.ndjson.gz")

FEE_BPS = 4
SLIP_BPS = 2
MIN_NOTIONAL = 10**6
CAPITAL = 10**9
QSCALE, PSCALE, YSCALE = 6, 5, 8
VSCALE = YSCALE + PSCALE - QSCALE  # 7


def load_bars():
    bars = []
    with gzip.open(BARS_PATH, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                bars.append(json.loads(line))
    return bars


def value(qty, price):
    return qty * price // 10**VSCALE


class Account:
    def __init__(self):
        self.cash = CAPITAL
        self.qty = 0

    def equity(self, price):
        return self.cash + value(self.qty, price)


def fill_buy(acc, notional, open_, depth):
    if notional < MIN_NOTIONAL:
        return None
    spend = notional * (10000 - FEE_BPS) // 10000
    if spend <= 0:
        return None
    price = open_ * (10000 + SLIP_BPS) * (depth + spend) // (10000 * depth)
    qty = spend * 10**(YSCALE + PSCALE) // (price * 10**QSCALE)
    if qty <= 0:
        return None
    acc.cash -= notional
    acc.qty += qty
    return {"side": "buy", "notional": notional, "price": price, "qty": qty}


def fill_sell(acc, qty, open_, depth):
    if qty == 0:
        qty = acc.qty
    if qty <= 0 or qty > acc.qty:
        return None
    a = value(qty, open_)
    if a < MIN_NOTIONAL and qty != acc.qty:
        return None
    price = max(1, open_ * (10000 - SLIP_BPS) * depth // (10000 * (depth + a)))
    gross = value(qty, price)
    proceeds = gross * (10000 - FEE_BPS) // 10000
    acc.qty -= qty
    acc.cash += proceeds
    return {"side": "sell", "qty": qty, "price": price, "proceeds": proceeds}


def run(strategy, bars=None):
    bars = bars if bars is not None else load_bars()
    acc = Account()
    fills = []
    equity_curve = []
    for k in range(len(bars) - 1):
        orders = strategy(k, acc, bars) or []
        if len(orders) > 16:
            orders = orders[:16]
        open_next = int(bars[k + 1]["o"])
        depth_next = int(bars[k + 1]["o_depth"][0])
        close_k = int(bars[k]["c"])
        spent = 0
        for side, amount in orders:
            if side == "buy":
                notional = amount
                if acc.cash < notional:
                    notional = acc.cash
                if notional < MIN_NOTIONAL:
                    continue
                held_val = value(acc.qty, close_k)
                if (held_val + spent + notional) * 10000 > acc.equity(close_k) * 10000:
                    continue
                f = fill_buy(acc, notional, open_next, depth_next)
                if f:
                    spent += notional
                    fills.append(f)
            else:
                f = fill_sell(acc, amount, open_next, depth_next)
                if f:
                    fills.append(f)
        equity_curve.append(acc.equity(int(bars[k]["c"])))
    equity_curve.append(acc.equity(int(bars[-1]["c"])))
    final = acc.equity(int(bars[-1]["c"]))
    pnl = (final - CAPITAL) / 1e6  # raw quote units are micro-USDC
    peak = equity_curve[0]
    mdd = 0.0
    for e in equity_curve:
        peak = max(peak, e)
        mdd = min(mdd, (e - peak) / peak)
    return {
        "pnl_usdc": pnl,
        "pnl_pct": pnl / 1000.0 * 100,
        "trades": len(fills),
        "max_drawdown_pct": mdd * 100,
        "final_cash": acc.cash,
        "final_qty_value": value(acc.qty, int(bars[-1]["c"])),
    }


def make_ema_cross(fast, slow):
    def strat(k, acc, bars):
        if k < slow:
            return []
        closes = [int(b["c"]) for b in bars[: k + 1]]

        def ema(n):
            a = 2 / (n + 1)
            e = closes[0]
            for c in closes[1:]:
                e = a * c + (1 - a) * e
            return e

        ef, es = ema(fast), ema(slow)
        if ef > es and acc.qty == 0:
            return [("buy", acc.cash)]
        if ef < es and acc.qty > 0:
            return [("sell", 0)]
        return []
    return strat


def make_breakout(n):
    def strat(k, acc, bars):
        if k < n:
            return []
        closes = [int(b["c"]) for b in bars[k - n: k + 1]]
        hi, lo = max(closes[:-1]), min(closes[:-1])
        c = closes[-1]
        if c > hi and acc.qty == 0:
            return [("buy", acc.cash)]
        if c < lo and acc.qty > 0:
            return [("sell", 0)]
        return []
    return strat


def buy_and_hold(k, acc, bars):
    if k == 0 and acc.qty == 0:
        return [("buy", acc.cash)]
    return []


def make_breakout_stop(n, stop_bps):
    """Donchian breakout entry; exit on close below entry*(1-stop) or below n-bar low."""
    def strat(k, acc, bars):
        if k < n:
            return []
        closes = [int(b["c"]) for b in bars[k - n: k + 1]]
        hi, lo = max(closes[:-1]), min(closes[:-1])
        c = closes[-1]
        if acc.qty == 0:
            if c > hi:
                return [("buy", acc.cash)]
        else:
            if c < lo or c < acc.entry * (10000 - stop_bps) // 10000:
                return [("sell", 0)]
        return []
    strat.entry = 0
    return strat


def run_with_entry(strategy, bars=None):
    """run() but records entry price on acc for stop logic."""
    bars = bars if bars is not None else load_bars()
    acc = Account()
    acc.entry = 0
    fills = []
    equity_curve = []
    for k in range(len(bars) - 1):
        orders = strategy(k, acc, bars) or []
        open_next = int(bars[k + 1]["o"])
        depth_next = int(bars[k + 1]["o_depth"][0])
        close_k = int(bars[k]["c"])
        for side, amount in orders:
            if side == "buy":
                notional = min(amount, acc.cash)
                if notional < MIN_NOTIONAL:
                    continue
                f = fill_buy(acc, notional, open_next, depth_next)
                if f:
                    acc.entry = f["price"]
                    fills.append(f)
            else:
                f = fill_sell(acc, amount, open_next, depth_next)
                if f:
                    fills.append(f)
        equity_curve.append(acc.equity(int(bars[k]["c"])))
    equity_curve.append(acc.equity(int(bars[-1]["c"])))
    final = acc.equity(int(bars[-1]["c"]))
    pnl = (final - CAPITAL) / 1e6
    peak = equity_curve[0]
    mdd = 0.0
    for e in equity_curve:
        peak = max(peak, e)
        mdd = min(mdd, (e - peak) / peak)
    return {"pnl_usdc": round(pnl, 3), "pnl_pct": round(pnl / 10, 3),
            "trades": len(fills), "max_drawdown_pct": round(mdd * 100, 2)}


def main():
    bars = load_bars()
    half = len(bars) // 2
    halves = {"full": bars, "first": bars[:half], "second": bars[half:]}
    print("window ret open_1->last_close: "
          f"{(int(bars[-1]['c'])/int(bars[1]['o'])-1)*100:+.2f}%  "
          f"first half: {(int(bars[half]['c'])/int(bars[1]['o'])-1)*100:+.2f}%  "
          f"second: {(int(bars[-1]['c'])/int(bars[half]['o'])-1)*100:+.2f}%")

    print("\n--- buy & hold ---")
    for name, bs in halves.items():
        print(f"  {name:8s}: {run(buy_and_hold, bs)}")

    print("\n--- ema cross ---")
    for f_, s_ in ((30, 120), (60, 240), (90, 360), (120, 480)):
        for name, bs in halves.items():
            print(f"  ema {f_}/{s_:4d} {name:8s}: {run(make_ema_cross(f_, s_), bs)}")

    print("\n--- breakout ---")
    for n in (60, 120, 180, 240, 360, 480):
        for name, bs in halves.items():
            print(f"  brk {n:4d} {name:8s}: {run(make_breakout(n), bs)}")

    print("\n--- breakout + stop ---")
    for n, st in ((120, 100), (240, 100), (240, 200), (360, 150)):
        for name, bs in halves.items():
            print(f"  brk {n:4d} stop{st:4d} {name:8s}: {run_with_entry(make_breakout_stop(n, st), bs)}")


if __name__ == "__main__":
    main()


def make_asym(entry_n, exit_n):
    """Donchian breakout entry over entry_n bars; exit on close below exit_n-bar low."""
    def strat(k, acc, bars):
        if k < entry_n:
            return []
        closes = [int(b["c"]) for b in bars[: k + 1]]
        c = closes[-1]
        hi = max(closes[k - entry_n: k])
        if acc.qty == 0:
            if c > hi:
                return [("buy", acc.cash)]
        else:
            lo = min(closes[k - exit_n: k])
            if c < lo:
                return [("sell", 0)]
        return []
    return strat


def make_asym_depth(entry_n, exit_n, depth_q):
    """Same as make_asym but only enters when next-bar depth is in the upper depth_q of recent."""
    import statistics
    def strat(k, acc, bars):
        if k < entry_n:
            return []
        closes = [int(b["c"]) for b in bars[: k + 1]]
        c = closes[-1]
        hi = max(closes[k - entry_n: k])
        if acc.qty == 0:
            if c > hi:
                depths = [int(b["o_depth"][0]) for b in bars[max(0, k - 119): k + 1]]
                med = statistics.median(depths)
                if int(bars[k]["o_depth"][0]) >= med * depth_q:
                    return [("buy", acc.cash)]
        else:
            lo = min(closes[k - exit_n: k])
            if c < lo:
                return [("sell", 0)]
        return []
    return strat


def sweep():
    bars = load_bars()
    half = len(bars) // 2
    halves = {"full": bars, "first": bars[:half], "second": bars[half:]}
    print("--- asymmetric donchian (entry/exit) ---")
    for e_, x_ in ((120, 30), (120, 60), (120, 90), (180, 60), (180, 90), (240, 60), (240, 120), (90, 30), (90, 45)):
        line = f"  in{e_:4d} out{x_:4d}: "
        for name, bs in halves.items():
            line += f" {name}={run(make_asym(e_, x_), bs)['pnl_pct']:+6.2f}%"
        print(line)
    print("--- depth-conditioned entry (in120 out60) ---")
    for dq in (0.8, 0.9, 1.0, 1.1):
        line = f"  depth_q={dq}: "
        for name, bs in halves.items():
            line += f" {name}={run(make_asym_depth(120, 60, dq), bs)['pnl_pct']:+6.2f}%"
        print(line)


if __name__ == "__main__":
    sweep()
if __name__ == "__main__":
    main()


def make_asym(entry_n, exit_n):
    """Donchian breakout entry over entry_n bars; exit on close below exit_n-bar low."""
    def strat(k, acc, bars):
        if k < entry_n:
            return []
        closes = [int(b["c"]) for b in bars[: k + 1]]
        c = closes[-1]
        hi = max(closes[k - entry_n: k])
        if acc.qty == 0:
            if c > hi:
                return [("buy", acc.cash)]
        else:
            lo = min(closes[k - exit_n: k])
            if c < lo:
                return [("sell", 0)]
        return []
    return strat


def make_asym_depth(entry_n, exit_n, depth_q):
    """Same as make_asym but only enters when next-bar depth is in the upper depth_q of recent."""
    import statistics
    def strat(k, acc, bars):
        if k < entry_n:
            return []
        closes = [int(b["c"]) for b in bars[: k + 1]]
        c = closes[-1]
        hi = max(closes[k - entry_n: k])
        if acc.qty == 0:
            if c > hi:
                depths = [int(b["o_depth"][0]) for b in bars[max(0, k - 119): k + 1]]
                med = statistics.median(depths)
                if int(bars[k]["o_depth"][0]) >= med * depth_q:
                    return [("buy", acc.cash)]
        else:
            lo = min(closes[k - exit_n: k])
            if c < lo:
                return [("sell", 0)]
        return []
    return strat


def sweep():
    bars = load_bars()
    half = len(bars) // 2
    halves = {"full": bars, "first": bars[:half], "second": bars[half:]}
    print("--- asymmetric donchian (entry/exit) ---")
    for e_, x_ in ((120, 30), (120, 60), (120, 90), (180, 60), (180, 90), (240, 60), (240, 120), (90, 30), (90, 45)):
        line = f"  in{e_:4d} out{x_:4d}: "
        for name, bs in halves.items():
            line += f" {name}={run(make_asym(e_, x_), bs)['pnl_pct']:+6.2f}%"
        print(line)
    print("--- depth-conditioned entry (in120 out60) ---")
    for dq in (0.8, 0.9, 1.0, 1.1):
        line = f"  depth_q={dq}: "
        for name, bs in halves.items():
            line += f" {name}={run(make_asym_depth(120, 60, dq), bs)['pnl_pct']:+6.2f}%"
        print(line)


if __name__ == "__main__":
    sweep()
