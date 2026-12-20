"""tinytf: a one-layer transformer (multi-head self-attention + MLP, residuals) in numpy: float training with hand-written backprop,
and an int8 forward pass whose every matrix multiply goes through a backend (the chip model or a numpy reference).

Architecture (no layer norm, no causal mask: an encoder block):
    X  = E[tokens] + P                               embedding + learned positions         (host)
    Q,K,V = X Wq, X Wk, X Wv                         projections                           (chip)
    S  = Q K^T / sqrt(dh)  per head                  attention scores                      (chip)
    A  = softmax(S)                                                                        (host, float)
    O  = A V  per head, concatenated                 attention output                      (chip)
    Y1 = X + O Wo                                    output projection + residual          (chip + host add)
    Y2 = Y1 + relu(Y1 W1 + b1) W2 + b2               MLP + residual                        (chip + host)
    logits = Y2 Wout + bout                          vocabulary head                       (chip)
Nine kinds of matrix product run on the chip: the 7 linear layers (Wq, Wk, Wv, Wo, W1, W2, Wout; one call each per batch), plus
Q K^T and A V (one call each per head and sequence). Softmax, ReLU, residual adds and the embedding lookup run on the host in float.
"""
from __future__ import annotations

import numpy as np

import common as cm

NAMES = ("E", "P", "Wq", "Wk", "Wv", "Wo", "W1", "b1", "W2", "b2", "Wout", "bout")


def init(V=10, T=8, d=32, ff=64, h=2, seed=0):
    """Random float parameters (vocabulary V, sequence length T, width d, MLP width ff, h heads)."""
    r = np.random.default_rng(seed)
    n = lambda *s, sc=1.0: r.normal(0, sc, s)                               # noqa: E731
    return {"E": n(V, d, sc=0.5), "P": n(T, d, sc=0.5),
            "Wq": n(d, d, sc=d ** -0.5), "Wk": n(d, d, sc=d ** -0.5), "Wv": n(d, d, sc=d ** -0.5), "Wo": n(d, d, sc=d ** -0.5),
            "W1": n(d, ff, sc=d ** -0.5), "b1": np.zeros(ff), "W2": n(ff, d, sc=ff ** -0.5), "b2": np.zeros(d),
            "Wout": n(d, V, sc=d ** -0.5), "bout": np.zeros(V), "h": h}


def _heads(x, h):
    B, T, d = x.shape
    return x.reshape(B, T, h, d // h).transpose(0, 2, 1, 3)


def _merge(x):
    B, h, T, dh = x.shape
    return x.transpose(0, 2, 1, 3).reshape(B, T, h * dh)


def forward(p, tok):
    """Float forward pass. Returns (logits, cache of intermediate tensors)."""
    h = p["h"]
    d = p["E"].shape[1]
    dh = d // h
    X = p["E"][tok] + p["P"][None]
    Q, K, V = X @ p["Wq"], X @ p["Wk"], X @ p["Wv"]
    Qh, Kh, Vh = _heads(Q, h), _heads(K, h), _heads(V, h)
    S = Qh @ Kh.transpose(0, 1, 3, 2) / np.sqrt(dh)
    A = np.exp(S - S.max(-1, keepdims=True))
    A /= A.sum(-1, keepdims=True)
    O = _merge(A @ Vh)
    Y1 = X + O @ p["Wo"]
    Z1 = Y1 @ p["W1"] + p["b1"]
    H = np.maximum(Z1, 0)
    Y2 = Y1 + H @ p["W2"] + p["b2"]
    L = Y2 @ p["Wout"] + p["bout"]
    return L, dict(tok=tok, X=X, Q=Q, K=K, V=V, Qh=Qh, Kh=Kh, Vh=Vh, A=A, O=O, Y1=Y1, Z1=Z1, H=H, Y2=Y2)


def loss_and_grads(p, tok, y):
    """Mean cross-entropy over all positions and its gradient with respect to every parameter (hand-written backprop)."""
    L, c = forward(p, tok)
    B, T, _ = L.shape
    d = p["E"].shape[1]
    h = p["h"]
    dh = d // h
    N = B * T
    pr = np.exp(L - L.max(-1, keepdims=True))
    pr /= pr.sum(-1, keepdims=True)
    loss = float(-np.log(pr[np.arange(B)[:, None], np.arange(T)[None], y] + 1e-300).mean())
    dL = pr.copy()
    dL[np.arange(B)[:, None], np.arange(T)[None], y] -= 1
    dL /= N
    f = lambda x: x.reshape(N, -1)                                           # noqa: E731
    g = {}
    g["Wout"] = f(c["Y2"]).T @ f(dL)
    g["bout"] = dL.sum((0, 1))
    dY2 = dL @ p["Wout"].T
    dY1 = dY2.copy()
    dH = dY2 @ p["W2"].T
    g["W2"] = f(c["H"]).T @ f(dY2)
    g["b2"] = dY2.sum((0, 1))
    dZ1 = dH * (c["Z1"] > 0)
    g["W1"] = f(c["Y1"]).T @ f(dZ1)
    g["b1"] = dZ1.sum((0, 1))
    dY1 += dZ1 @ p["W1"].T
    dX = dY1.copy()
    dO = dY1 @ p["Wo"].T
    g["Wo"] = f(c["O"]).T @ f(dY1)
    dOh = _heads(dO, h)
    A = c["A"]
    dA = dOh @ c["Vh"].transpose(0, 1, 3, 2)
    dVh = A.transpose(0, 1, 3, 2) @ dOh
    dS = A * (dA - (dA * A).sum(-1, keepdims=True)) / np.sqrt(dh)
    dQh = dS @ c["Kh"]
    dKh = dS.transpose(0, 1, 3, 2) @ c["Qh"]
    dQ, dK, dV = _merge(dQh), _merge(dKh), _merge(dVh)
    g["Wq"], g["Wk"], g["Wv"] = (f(c["X"]).T @ f(x) for x in (dQ, dK, dV))
    dX += dQ @ p["Wq"].T + dK @ p["Wk"].T + dV @ p["Wv"].T
    g["E"] = np.zeros_like(p["E"])
    np.add.at(g["E"], c["tok"], dX)
    g["P"] = dX.sum(0)
    return loss, g


def reverse_batch(rng, B, T=8, V=10):
    """B random digit sequences of length T and their reversals."""
    tok = rng.integers(0, V, (B, T))
    return tok, tok[:, ::-1].copy()


def train(steps=6000, B=128, lr=2e-3, seed=0, log=None, **kw):
    """Train on the digit-reversal task with Adam. `log`, if given, is called with a line of text every 500 steps."""
    p = init(seed=seed, **kw)
    rng = np.random.default_rng(seed + 1)
    m = {k: np.zeros_like(p[k]) for k in NAMES}
    v = {k: np.zeros_like(p[k]) for k in NAMES}
    for t in range(1, steps + 1):
        tok, y = reverse_batch(rng, B, p["P"].shape[0], p["E"].shape[0])
        loss, g = loss_and_grads(p, tok, y)
        # 200-step warmup, then cosine decay to 10 % of lr
        rate = lr * min(1.0, t / 200) * (0.5 * (1 + np.cos(np.pi * t / steps)) * 0.9 + 0.1)
        for k in NAMES:
            m[k] = 0.9 * m[k] + 0.1 * g[k]
            v[k] = 0.999 * v[k] + 0.001 * g[k] ** 2
            p[k] -= rate * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8)
        if log and t % 500 == 0:
            log(f"  step {t:5d}  loss {loss:.4f}")
    return p


def accuracy(logits, y):
    """(token accuracy, whole-sequence accuracy)"""
    ok = logits.argmax(-1) == y
    return float(ok.mean()), float(ok.all(1).mean())


# ---- int8 inference: every matmul through a backend ----------------------------------------------------------------------------
def quantise(p, tok_calib):
    """Per-tensor symmetric int8: weights from their own range, activations from a float calibration pass."""
    _, c = forward(p, tok_calib)
    s = {k: cm.scale_of(c[k], 99.9) for k in ("X", "Q", "K", "V", "O", "Y1", "H", "Y2")}
    s["A"] = 1 / 127.0                                                       # softmax probabilities are in [0, 1]
    ws = {k: cm.scale_of(p[k]) for k in ("Wq", "Wk", "Wv", "Wo", "W1", "W2", "Wout")}
    wq = {k: (cm.quant(p[k], sc), sc) for k, sc in ws.items()}
    return {"s": s, "w": wq, "p": p}


def qforward(qm, tok, be):
    """Int8 forward pass; returns (logits, [every int accumulator in order]) so two backends can be compared bit for bit."""
    p, s, w = qm["p"], qm["s"], qm["w"]
    h = p["h"]
    d = p["E"].shape[1]
    dh = d // h
    B, T = tok.shape
    accs = []

    def lin(x, name, sx):                                                     # x float (M, d_in) -> float x @ W
        a = be.mm(cm.quant(x, sx), w[name][0])
        accs.append(a)
        return a * (sx * w[name][1])

    X = p["E"][tok] + p["P"][None]
    x2 = X.reshape(B * T, d)
    Q = lin(x2, "Wq", s["X"]).reshape(B, T, d)
    K = lin(x2, "Wk", s["X"]).reshape(B, T, d)
    V = lin(x2, "Wv", s["X"]).reshape(B, T, d)
    Qq, Kq, Vq = cm.quant(Q, s["Q"]), cm.quant(K, s["K"]), cm.quant(V, s["V"])
    O = np.zeros((B, T, d))
    for b in range(B):
        for hh in range(h):
            sl = slice(hh * dh, (hh + 1) * dh)
            sc = be.mm(Qq[b][:, sl], Kq[b][:, sl].T)                          # (T, dh) @ (dh, T)
            accs.append(sc)
            S = sc * (s["Q"] * s["K"]) / np.sqrt(dh)
            A = np.exp(S - S.max(-1, keepdims=True))
            A /= A.sum(-1, keepdims=True)
            ao = be.mm(cm.quant(A, s["A"]), Vq[b][:, sl])                     # (T, T) @ (T, dh)
            accs.append(ao)
            O[b][:, sl] = ao * (s["A"] * s["V"])
    Y1 = X + lin(O.reshape(B * T, d), "Wo", s["O"]).reshape(B, T, d)
    Hh = np.maximum(lin(Y1.reshape(B * T, d), "W1", s["Y1"]).reshape(B, T, -1) + p["b1"], 0)
    Y2 = Y1 + lin(Hh.reshape(B * T, -1), "W2", s["H"]).reshape(B, T, d) + p["b2"]
    L = lin(Y2.reshape(B * T, d), "Wout", s["Y2"]).reshape(B, T, -1) + p["bout"]
    return L, accs
