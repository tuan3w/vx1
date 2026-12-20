#!/usr/bin/env python3
"""transformer_reverse: a trained transformer whose attention, projections and MLP matmuls run on the chip model.

    python3 host/examples/transformer_reverse.py [--train] [--n 100]

Task: given 8 digits, output them in reverse order. The residual path alone can only return each position's own token, so a model
that gets this right must have learned to attend to the mirrored position (see the control row: with the attention path removed,
token accuracy falls to chance).

Model (tinytf.py): 1 block, d = 32, 2 heads, MLP 64, vocabulary 10, sequence 8. Trained in float with hand-written backprop
(gradient-checked in tests). Inference is int8: per-tensor symmetric scales, activation scales from a calibration pass.

What runs where: on the chip model: the Q, K and V projections, Q K^T and A V for every head and sample, the output projection,
both MLP matrices and the vocabulary head: 7 batched + 4 per sequence (2 heads x 2 products) = 407 matmuls for 100 sequences.
On the host in float: embedding lookup, softmax, ReLU, residual adds. The check: the integer accumulators of every one of those
matmuls are identical between the chip model and a numpy reference. The exit code is 0 only if they are. Latency figures are
cycles of commands after the one-time start-up (reset and lane priming).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as cm  # noqa: E402
import tinytf as tf  # noqa: E402

WEIGHTS = HERE / "weights" / "tiny_transformer.npz"


def load_or_train(force: bool):
    """Load weights/tiny_transformer.npz. Train and save it first if `force` is set or the file is missing."""
    if force or not WEIGHTS.exists():
        print("training (hand-written backprop, numpy)...")
        p = tf.train(steps=1500, log=print)
        WEIGHTS.parent.mkdir(exist_ok=True)
        np.savez(WEIGHTS, **{k: p[k] for k in tf.NAMES}, h=p["h"])
        print(f"saved {WEIGHTS.relative_to(HERE.parent)}")
    z = np.load(WEIGHTS)
    return {**{k: z[k] for k in tf.NAMES}, "h": int(z["h"])}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--train", action="store_true")
    ap.add_argument("--n", type=int, default=100, help="test sequences run on the chip model")
    a = ap.parse_args(argv)
    p = load_or_train(a.train)
    rng = np.random.default_rng(31337)                         # test data seeds differ from training and calibration
    calib, _ = tf.reverse_batch(np.random.default_rng(555), 500)
    qm = tf.quantise(p, calib)
    tok, y = tf.reverse_batch(rng, a.n)

    Lf, _ = tf.forward(p, tok)
    q = dict(p)
    q["Wo"] = np.zeros_like(p["Wo"])                           # control: cut the attention path (Wo = 0 removes O from the residual)
    Lc, _ = tf.forward(q, tok)
    Lr, accs_r = tf.qforward(qm, tok, cm.RefBackend())
    be = cm.ChipBackend()
    Lq, accs_q = tf.qforward(qm, tok, be)
    exact = len(accs_r) == len(accs_q) and all(np.array_equal(x, z) for x, z in zip(accs_r, accs_q))

    def show(name, L):
        t, s = tf.accuracy(L, y)
        print(f"  {name:42s} token {100 * t:6.2f} %   whole sequence {100 * s:6.2f} %")

    print(f"task: reverse 8 digits; {a.n} fresh sequences (data seeds differ from training and calibration)")
    show("float model", Lf)
    show("control (float): attention path removed", Lc)
    show("int8, numpy reference", Lr)
    show("int8, every matmul on chip model", Lq)
    print(f"\nchip model: {be.n_matmul} matmuls, {len(accs_q)} integer accumulator arrays, all identical to the numpy reference: {exact}")
    per_seq = be.chip.cycles / a.n
    b1 = cm.ChipBackend()                                      # batch size 1 is the latency case, measured after start-up
    b1.chip.prime()
    c0 = b1.chip.cycles
    print(f"cycles on the die: {be.chip.cycles:,} for the whole run = {per_seq:,.0f} per sequence of 8 tokens "
          f"(batch of {a.n}, includes {c0:,} start-up cycles)")
    print(cm.clock_table(per_seq, "sequence"))
    tf.qforward(qm, tok[:1], b1)
    lat = b1.chip.cycles - c0
    print(f"\nbatch of 1 sequence: {lat:,} cycles (start-up of {c0:,} cycles excluded)")
    print(cm.clock_table(lat, "sequence"))
    return 0 if exact else 1


if __name__ == "__main__":
    sys.exit(main())
