"""Shared helpers for the examples: int8 quantisation and matmul backends (the chip model, a numpy reference, or both)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vx1  # noqa: E402


def scale_of(x, pct: float = 100.0) -> float:
    """Symmetric per-tensor int8 scale: the `pct` percentile of |x| maps to 127."""
    m = np.percentile(np.abs(x), pct) if pct < 100 else np.abs(x).max()
    return float(max(m, 1e-9) / 127.0)


def quant(x, s: float):
    """Float to int8 range (symmetric, -127..127, round to nearest)."""
    return np.clip(np.rint(np.asarray(x) / s), -127, 127).astype(np.int64)


class RefBackend:
    """Exact integer matmul in numpy: the result the chip must reproduce exactly (numpy int64 has no 24-bit wrap)."""
    cycles = 0

    def mm(self, a, b):
        return np.asarray(a, dtype=np.int64) @ np.asarray(b, dtype=np.int64)


class ChipBackend:
    """Every matmul is executed as commands on the die model. The driver splits long reductions so the 24-bit accumulator cannot wrap.
    Callers compare the returned accumulators with `RefBackend` themselves."""

    def __init__(self, chip: vx1.Chip | None = None):
        self.chip = chip or vx1.Chip()
        self.n_matmul = 0

    def mm(self, a, b):
        self.n_matmul += 1
        return self.chip.matmul(a, b)

    @property
    def cycles(self):
        return self.chip.cycles


def seconds(cycles: float, mhz: float) -> float:
    """Seconds taken by `cycles` clock cycles at `mhz` MHz."""
    return cycles / (mhz * 1e6)


def clock_table(cycles_per_item: float, item: str) -> str:
    """Time per item at 6.6 and 25 MHz (the clock limits in SUBMISSION.md) and 50 MHz (the clock the timing analysis targets)."""
    rows = [f"  {mhz:>5g} MHz: {seconds(cycles_per_item, mhz) * 1e3:10.2f} ms per {item}   ({1 / seconds(cycles_per_item, mhz):9.1f} {item}/s)"
            for mhz in (6.6, 25, 50)]
    return "\n".join(rows)
