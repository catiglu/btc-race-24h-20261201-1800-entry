"""Dev-window analysis, take 2.

Key structural fact found in take 1: open_{k+1} ~= close_k (corr 0.93), so a
T+1 fill lands at ~the current close. The tradable quantity is therefore the
NEXT bar's close-to-close move, minus round-trip costs (~36bps at full size).
"""
import gzip
import json
import os
import statistics

KIT = os.path.join(os.path.dirname(__file__), "..", "btc-race-24h-20261201-1800-kit", "btc-race-24h-20261201-1800-kit")
BARS_PATH = os.path.join(KIT, "dataset", "bars", "CBBTC.ndjson.gz")

QSCALE, PSCALE, YSCALE = 6, 5, 8  # quote, price, qty scales


def load_bars():
    bars = []
    with gzip.open(BARS_PATH, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                bars.append(json.loads(line))
    return bars


def corr(a, b):
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    return cov / (va * vb) ** 0.5 if va > 0 and vb > 0 else 0.0


def main():
    bars = load_bars()
    opens = [int(b["o"]) for b in bars]
    closes = [int(b["c"]) for b in bars]
    cc = [(closes[i + 1] - closes[i]) / closes[i] for i in range(len(closes) - 1)]  # bar k+1's move

    print(f"cc: mean={statistics.mean(cc)*1e4:+.2f}bps sd={statistics.stdev(cc)*1e4:.2f}bps")
    print("cc autocorr by lag:")
    for lag in range(1, 11):
        print(f"  lag{lag}: {corr(cc[:-lag], cc[lag:]):+.4f}")

    # gap structure: open_{k+1} vs close_k
    gaps = [(opens[i + 1] - closes[i]) / closes[i] for i in range(len(closes) - 1)]
    print(f"\nopen_(k+1) - close_k gap: mean={statistics.mean(gaps)*1e4:+.2f}bps sd={statistics.stdev(gaps)*1e4:.2f}bps")

    # momentum: cumulative return over last m bars vs next bar cc
    print("\ncorr(next cc, past m-bar cum return):")
    for m in (1, 2, 3, 5, 10, 20, 30, 60, 120):
        past = [sum(cc[i - m + 1:i + 1]) for i in range(m - 1, len(cc) - 1)]
        nxt = cc[m - 1 + 1:]
        print(f"  m={m:3d}: {corr(past, nxt):+.4f}")

    # quintile test: signal = past 5-bar return, y = next 1-bar cc
    for m in (3, 10, 30, 60):
        sig = [sum(cc[i - m + 1:i + 1]) for i in range(m - 1, len(cc) - 1)]
        nxt = cc[m:]
        n = len(sig)
        order = sorted(range(n), key=lambda i: sig[i])
        q = n // 5
        print(f"\nm={m}: quintile of past {m}-bar ret -> mean next cc (bps):")
        for k in range(5):
            idx = order[k * q:(k + 1) * q]
            mm = sum(nxt[i] for i in idx) / len(idx)
            print(f"  q{k+1}: mean_next={mm*1e4:+7.2f} n={len(idx)}")

    # how big are multi-bar moves? distribution of m-bar forward returns
    print("\nforward m-bar close-close return stats (bps):")
    for m in (5, 15, 30, 60, 120, 240, 480):
        fwd = [sum(cc[i + 1:i + 1 + m]) for i in range(len(cc) - m)]
        sd = statistics.stdev(fwd)
        print(f"  m={m:3d}: sd={sd*1e4:7.2f}  P(|fwd|>36bps)={sum(1 for x in fwd if abs(x)>0.0036)/len(fwd)*100:5.1f}%")


if __name__ == "__main__":
    main()
