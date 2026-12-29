#!/usr/bin/env python3
"""cost_model: what a transformer costs on this die, in cycles, split into weight loading and compute.

    python3 host/examples/cost_model.py [--d 768 --layers 12 --ff 3072 --heads 12 --ctx 128 --vocab 50257]

The die has no weight memory: every operand of every matmul crosses the 8-bit command port, one byte per cycle, and the array holds
only the current tile. Most cycles go to sending operand bytes (LOAD); the array could do 3,572 MACs per cycle but is mostly idle.
`vx1.matmul_cost` counts the commands the driver issues (hold-safe loading, the default) and applies the busy cycles of RUN and READ.
It assumes a chip that is already reset and primed (start-up of 4,063 cycles is not counted) and nmax = 16 chunks of 31 steps per
accumulation group, the worst case for full-range int8 data. For smaller values the driver can use more chunks, so these estimates
can be a little high. The 'one decoded token' rows are estimates from that count for models that are far too big to simulate here.

Columns: load % is the share of cycles spent shifting operand bytes in through the port. MAC/cyc is out of the 3,572 (47 x 76) cells.
Weights are re-sent for every token because there is no weight memory on the die. The first two rows are fixed. The third row uses the
command-line values, whose defaults are GPT-2 small, so with no options it repeats the second row.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import vx1  # noqa: E402

R, C, K = 47, 76, 32


def cost(M, Kd, N):
    """(cycles, LOAD commands) of one M x Kd by Kd x N matmul."""
    c = vx1.matmul_cost(M, Kd, N, R, C, K)
    return c["cycles"], c["commands"]["LOAD_A"] + c["commands"]["LOAD_W"]


def decode_token(d, layers, ff, heads, ctx, vocab):
    """One new token with a KV cache: M = 1 everywhere. Returns (cycles, load cycles, MACs)."""
    dh = d // heads
    mm = []
    for _ in range(layers):
        mm += [(1, d, 3 * d), (1, d, d), (1, d, ff), (1, ff, d)]               # fused QKV, output projection, MLP
        mm += [(1, dh, ctx)] * heads + [(1, ctx, dh)] * heads                  # scores against the cached K, weights over the cached V
    mm.append((1, d, vocab))                                                    # vocabulary head
    tot = loads = macs = 0
    for M, Kd, N in mm:
        cyc, ld = cost(M, Kd, N)
        tot += cyc
        loads += ld
        macs += M * Kd * N
    return tot, loads, macs


def row(name, cycles, loads, macs):
    t = [cycles / (mhz * 1e6) for mhz in (6.6, 25, 50)]
    print(f"{name:58s} {cycles:>14,} {100 * loads / cycles:6.1f} %  {macs / cycles:8.2f}  {t[0]:>10.2f} s {t[1]:>9.2f} s {t[2]:>8.2f} s")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for k, v in dict(d=768, layers=12, ff=3072, heads=12, ctx=128, vocab=50257).items():
        ap.add_argument(f"--{k}", type=int, default=v)
    a = ap.parse_args(argv)
    if a.d % a.heads:
        ap.error(f"--d {a.d} must be divisible by --heads {a.heads}")
    print(f"{'one decoded token (KV cache), int8':58s} {'cycles':>14} {'load %':>8}  {'MAC/cyc':>8}  {'@ 6.6 MHz':>12} {'@ 25 MHz':>11} {'@ 50 MHz':>10}")
    for name, args in (
        ("tiny: d=32, 1 layer, ff=64, 2 heads, ctx 8, V=10", (32, 1, 64, 2, 8, 10)),
        ("GPT-2 small: d=768, 12 layers, ctx 128", (768, 12, 3072, 12, 128, 50257)),
        (f"custom (defaults are GPT-2 small): d={a.d}, {a.layers} layers, ctx {a.ctx}", (a.d, a.layers, a.ff, a.heads, a.ctx, a.vocab)),
    ):
        cyc, loads, macs = decode_token(*args)
        row(name, cyc, loads, macs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
