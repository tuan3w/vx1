#!/usr/bin/env python3
"""mlp_glyphs: a trained neural network whose every matrix multiply runs on the chip model.

    python3 host/examples/mlp_glyphs.py [--train] [--n 1000]

Task: recognise the digits 0-9 drawn as 5 x 7 glyphs, placed at a random offset on an 8 x 8 canvas, with 6 % of the pixels flipped
and the ink intensity jittered. This is a synthetic dataset generated here with numpy, not MNIST. Model: 64 -> 48 -> 10 MLP
(ReLU), trained in float with Adam, then quantised to int8 (per-tensor symmetric scales). The two matrix multiplies run on the
chip model. The biases, ReLU, scaling and dequantisation run on the host in float.

Three evaluations of the same test set:
  float      the trained float model;
  int8 ref   the quantised model with numpy integer matmuls;
  chip       the quantised model with every matmul executed as commands on `vx1.Chip`.
The last two are compared by their integer accumulators. The exit code is 0 only if every accumulator is identical.
Latency figures are cycles of commands after the one-time start-up (reset and lane priming), which is reported separately.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as cm  # noqa: E402

FONT = {
    0: ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    1: ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    2: ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    3: ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    4: ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    5: ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    6: ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    7: ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    8: ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    9: ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
}
WEIGHTS = HERE / "weights" / "mlp_glyphs.npz"


def make_data(n: int, seed: int):
    """n synthetic glyph images (flattened 8 x 8, values in 0..1) and their digit labels."""
    rng = np.random.default_rng(seed)
    x = np.zeros((n, 8, 8))
    y = rng.integers(0, 10, n)
    for i in range(n):
        g = np.array([[int(c) for c in row] for row in FONT[int(y[i])]], dtype=float)
        dy, dx = rng.integers(0, 2), rng.integers(0, 4)
        x[i, dy:dy + 7, dx:dx + 5] = g * rng.uniform(0.7, 1.0)
    flip = rng.random(x.shape) < 0.06
    x = np.where(flip, 1.0 - x, x)
    return x.reshape(n, 64).clip(0, 1), y


def train(seed: int = 1, hidden: int = 48, epochs: int = 40):
    """Train the float MLP with Adam and hand-written gradients. Returns (W1, b1, W2, b2)."""
    x, y = make_data(8000, seed)
    rng = np.random.default_rng(seed + 100)
    W1 = rng.normal(0, np.sqrt(2 / 64), (64, hidden))
    b1 = np.zeros(hidden)
    W2 = rng.normal(0, np.sqrt(2 / hidden), (hidden, 10))
    b2 = np.zeros(10)
    params = [W1, b1, W2, b2]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    t = 0
    for _ in range(epochs):
        for idx in np.array_split(rng.permutation(len(x)), len(x) // 64):
            xb, yb = x[idx], y[idx]
            z1 = xb @ W1 + b1
            h = np.maximum(z1, 0)
            lg = h @ W2 + b2
            p = np.exp(lg - lg.max(1, keepdims=True))
            p /= p.sum(1, keepdims=True)
            d = p                                     # gradient with respect to the logits, reuses p's buffer
            d[np.arange(len(yb)), yb] -= 1
            d /= len(yb)
            dh = d @ W2.T * (z1 > 0)
            grads = [xb.T @ dh, dh.sum(0), h.T @ d, d.sum(0)]
            t += 1
            for k, (pa, g) in enumerate(zip(params, grads)):
                m[k] = 0.9 * m[k] + 0.1 * g
                v[k] = 0.999 * v[k] + 0.001 * g * g
                pa -= 3e-3 * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8)
    return W1, b1, W2, b2


def float_logits(p, x):
    """Logits of the float model."""
    W1, b1, W2, b2 = p
    return np.maximum(x @ W1 + b1, 0) @ W2 + b2


def quantise(p, x_calib):
    """Weights per-tensor; activation scales from a calibration set. Returns the int8 model."""
    W1, b1, W2, b2 = p
    sx = 1 / 127.0                                   # pixels are in [0, 1]
    sw1, sw2 = cm.scale_of(W1), cm.scale_of(W2)
    h = np.maximum(x_calib @ W1 + b1, 0)
    sh = cm.scale_of(h, 99.9)
    return {"W1q": cm.quant(W1, sw1), "W2q": cm.quant(W2, sw2), "b1": b1, "b2": b2, "sx": sx, "sw1": sw1, "sw2": sw2, "sh": sh}


def int8_logits(q, x, backend):
    """Logits of the int8 model with both matmuls on `backend`. Returns (logits, (acc1, acc2)), the integer accumulators."""
    xq = cm.quant(x, q["sx"])
    acc1 = backend.mm(xq, q["W1q"])
    h = np.maximum(acc1 * (q["sx"] * q["sw1"]) + q["b1"], 0)
    hq = cm.quant(h, q["sh"])
    acc2 = backend.mm(hq, q["W2q"])
    return acc2 * (q["sh"] * q["sw2"]) + q["b2"], (acc1, acc2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--train", action="store_true", help="retrain instead of loading weights/mlp_glyphs.npz")
    ap.add_argument("--n", type=int, default=1000, help="test samples")
    a = ap.parse_args(argv)
    if a.train or not WEIGHTS.exists():
        p = train()
        WEIGHTS.parent.mkdir(exist_ok=True)
        np.savez(WEIGHTS, W1=p[0], b1=p[1], W2=p[2], b2=p[3])
        print(f"trained, saved {WEIGHTS.relative_to(HERE.parent)}")
    z = np.load(WEIGHTS)
    p = (z["W1"], z["b1"], z["W2"], z["b2"])
    xc, _ = make_data(2000, 7)                       # calibration set (disjoint seed)
    xt, yt = make_data(a.n, 99)                      # test set (disjoint seed)
    q = quantise(p, xc)

    acc_f = float((float_logits(p, xt).argmax(1) == yt).mean())
    lg_ref, (r1, r2) = int8_logits(q, xt, cm.RefBackend())
    be = cm.ChipBackend()
    lg_chip, (c1, c2) = int8_logits(q, xt, be)
    same_acc = np.array_equal(r1, c1) and np.array_equal(r2, c2)
    print(f"test set: {a.n} synthetic noisy glyphs (data seeds differ from training and calibration)")
    print(f"  float model          : {100 * acc_f:6.2f} % correct")
    print(f"  int8, numpy reference: {100 * float((lg_ref.argmax(1) == yt).mean()):6.2f} % correct")
    print(f"  int8, on chip model   : {100 * float((lg_chip.argmax(1) == yt).mean()):6.2f} % correct   "
          f"integer accumulators bit-identical to the reference: {same_acc}; {be.n_matmul} matmuls, {be.chip.cycles:,} cycles for {a.n} samples")
    per = be.chip.cycles / a.n
    b1 = cm.ChipBackend()                          # batch size 1 is the latency case, measured after start-up
    b1.chip.prime()
    c0 = b1.chip.cycles
    print(f"\nbatch of {a.n}: {per:,.0f} cycles per sample (includes {c0:,} start-up cycles: reset and lane priming)")
    print(cm.clock_table(per, "sample"))
    int8_logits(q, xt[:1], b1)
    lat = b1.chip.cycles - c0
    print(f"\nbatch of 1 (latency): {lat:,} cycles (start-up of {c0:,} cycles excluded)")
    print(cm.clock_table(lat, "sample"))
    return 0 if same_acc else 1


if __name__ == "__main__":
    sys.exit(main())
