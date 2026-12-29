"""vx1: command-level model of the chip, and a host driver that runs int8 matrix products on it.

The die (see ../CHIP.md) is an R x C array of signed int8 multiply-accumulate cells. Each cell keeps its own running sum in a
24-bit accumulator. The array is controlled through an 8-bit command port. `Chip` models that port: the seven commands, lane and
pointer behaviour, READ order, 24-bit wrap and busy cycles. `replay_vectors.py` feeds the model a stimulus recorded from the
design's RTL simulation (90,933 entries: 90,923 command cycles plus 10 reset and marker entries) and compares every output byte.

`Chip.matmul(A, B)` splits an int8 matrix product into commands and returns the exact integer result. `matmul_cost()` predicts
the cycle count of those commands without simulating them.

Both default to `hold_safe=True`. The die as drawn has a hold violation on the load pointer of the weight lanes (../SUBMISSION.md,
"Known limits"): the command that moves the pointer to the next lane must not be a LOAD_W. A hold-safe load sends K - 1 weight
bytes and one LOAD_A per lane, so a chunk carries K - 1 steps. `hold_safe=False` is the plain protocol of the RTL.

Needs Python 3.8+ and numpy.
"""
from __future__ import annotations

import numpy as np

NOP, PTR_RST, LOAD_A, LOAD_W, RUN, READ, CLEAR = range(7)
OPNAME = ("NOP", "PTR_RST", "LOAD_A", "LOAD_W", "RUN", "READ", "CLEAR")
ACC_BITS = 24
ACC_LIMIT = 1 << (ACC_BITS - 1)          # 2^23
NO_LIMIT = 1 << 30                       # "chunks per group" when the data can never wrap an accumulator
MAX_K = (ACC_LIMIT - 1) // (128 * 128)   # 511: the deepest lane for which one chunk of int8 products cannot wrap


def s24(v):
    """Wrap to signed 24 bits (scalar or ndarray)."""
    return ((np.asarray(v, dtype=np.int64) + ACC_LIMIT) & ((1 << ACC_BITS) - 1)) - ACC_LIMIT


class UndefinedLane(RuntimeError):
    """RUN with a lane that was never fully loaded. The die's lane registers have no reset, so they hold undefined values
    (X values in simulation) until loaded."""


class Chip:
    """The command port of the die. `cmd()` is one command cycle.

    `cycles` is the total of command cycles, busy cycles after RUN and READ, and the reset flush of every reset() call.
    `counts` is the number of commands issued per command name (reset() does not change it).
    """

    def __init__(self, R: int = 47, C: int = 76, K: int = 32):
        if min(R, C, K) < 2:
            raise ValueError(f"R, C and K must each be at least 2, got R={R}, C={C}, K={K}")
        if K > MAX_K:
            raise ValueError(f"K={K} is too deep: one chunk of int8 products can overflow the 24-bit accumulator (the largest K is {MAX_K})")
        self.R, self.C, self.K = R, C, K
        self.lane_wrap = 1 << ((R + C).bit_length() + 1)       # the die's lane pointer is a register of this range and wraps
        self.cycles = 0
        self.counts = {n: 0 for n in OPNAME}
        self.reset()

    # ---- behaviour of the die's command port --------------------------------------------------------------------------------
    def reset(self):
        """Power-on state: accumulators are 0 and lanes are undefined (None). Costs R + C + 2 cycles."""
        self.act = [[None] * self.K for _ in range(self.R)]      # lane i = array row i; each lane an 8 x K shift register
        self.wgt = [[None] * self.K for _ in range(self.C)]      # lane j = array column j
        self.acc = np.zeros((self.R, self.C), dtype=np.int64)
        self.lane = 0
        self.kstep = 0
        self.cycles += self.R + self.C + 2

    def cmd(self, op: int, din: int = 0):
        """One command cycle. `din` is truncated to 8 bits. Returns the output bytes of a READ, else None."""
        if not 0 <= op < len(OPNAME):
            raise ValueError(f"unknown command {op}; valid commands are 0..{len(OPNAME) - 1} ({', '.join(OPNAME)})")
        self.cycles += 1
        self.counts[OPNAME[op]] += 1
        if op == PTR_RST:
            self.lane = self.kstep = 0
        elif op in (LOAD_A, LOAD_W):
            lanes = self.act if op == LOAD_A else self.wgt
            if self.lane < len(lanes):                           # a lane pointer past the last lane selects nothing
                sr = lanes[self.lane]
                sr.pop(0)
                sr.append(din & 255)                             # shift in at the tail; byte 0 is the first out
            if self.kstep == self.K - 1:
                self.kstep = 0
                self.lane = (self.lane + 1) % self.lane_wrap
            else:
                self.kstep += 1
        elif op == RUN:
            self._run()
        elif op == READ:
            return self._read()
        elif op == CLEAR:
            self.acc[:] = 0
        return None

    def _run(self):
        for name, lanes in (("act", self.act), ("wgt", self.wgt)):
            for i, sr in enumerate(lanes):
                if any(b is None for b in sr):
                    raise UndefinedLane(f"RUN with {name} lane {i} not fully loaded; every one of the {self.R + self.C} lanes "
                                        f"needs {self.K} LOAD bytes first (Chip.prime() loads zeros)")
        A = np.array(self.act, dtype=np.int64)
        W = np.array(self.wgt, dtype=np.int64)
        A = np.where(A > 127, A - 256, A)                         # bytes -> signed int8
        W = np.where(W > 127, W - 256, W)
        self.acc = s24(self.acc + A @ W.T)                        # wrapping after every add gives the same result as wrapping the sum (arithmetic mod 2^24)
        for lanes in (self.act, self.wgt):                        # RUN shifts all K bytes out of every lane, leaving zeros
            for sr in lanes:
                sr[:] = [0] * self.K
        self.cycles += self.K + self.R + self.C + 2

    def _read(self):
        row = self.acc[self.R - 1]
        out = []
        for v in row:
            v = int(v) & 0xFFFFFF
            out += [v & 255, (v >> 8) & 255, v >> 16]             # column 0 first, little endian
        self.acc[1:] = self.acc[:-1]                              # drain: every row moves down, row 0 is fed zero
        self.acc[0] = 0
        self.cycles += 3 * self.C + 2
        return out

    # ---- host driver -------------------------------------------------------------------------------------------------------
    def prime(self):
        """Define every lane (zeros) so the first RUN is legal. Costs nothing once all lanes are defined."""
        if all(b is not None for sr in self.act + self.wgt for b in sr):
            return
        self.cmd(PTR_RST)
        for _ in range(self.R * self.K):
            self.cmd(LOAD_A, 0)
        self.cmd(PTR_RST)
        for _ in range(self.C * self.K):
            self.cmd(LOAD_W, 0)

    def matmul(self, A, B, hold_safe: bool = True):
        """Exact integer A @ B for int8-range matrices, executed as commands on this chip. Returns an int64 array.

        A and B must be 2-D integer arrays with values in -128..127. Assumes an idle chip: every RUN since the last matmul
        has been drained by READs. This method never sends CLEAR and loads only the lanes it needs, so pending state from
        raw commands changes the result. Call `reset()` or send CLEAR first in that case.

        With `hold_safe` (the default, for the die as drawn) the weights are loaded first, each lane as K - 1 LOAD_W bytes and
        one LOAD_A that moves the pointer, and every activation lane starts with a zero byte, so step t multiplies A byte t - 1
        by B byte t - 1.
        """
        A, B = np.asarray(A), np.asarray(B)
        for name, X in (("A", A), ("B", B)):
            if X.ndim != 2:
                raise ValueError(f"{name} must be 2-D, got shape {X.shape}")
            if X.dtype.kind not in "iu":
                raise TypeError(f"{name} must be an integer array (int8 range), got dtype {X.dtype}; quantise it first")
            if X.size and (X.min() < -128 or X.max() > 127):
                raise ValueError(f"{name} has values outside -128..127 (min {X.min()}, max {X.max()})")
        if A.shape[1] != B.shape[0]:
            raise ValueError(f"cannot multiply {A.shape} by {B.shape}: inner dimensions differ")
        A, B = A.astype(np.int64), B.astype(np.int64)
        self.prime()
        M, Kd = A.shape
        N = B.shape[1]
        R, C, K = self.R, self.C, self.K
        lead = int(hold_safe)                                     # zero bytes in front of every activation lane
        depth = K - lead                                          # reduction steps per chunk
        nmax = max_chunks(A, B, depth)
        out = np.zeros((M, N), dtype=np.int64)
        nchunk = -(-Kd // depth)
        for m0 in range(0, M, R):
            rows = min(R, M - m0)
            for n0 in range(0, N, C):
                cols = min(C, N - n0)
                for g0 in range(0, nchunk, nmax):
                    g = min(nmax, nchunk - g0)
                    bottom = bottom_aligned(rows, g, R, K, C)
                    for c in range(g0, g0 + g):
                        k0 = c * depth
                        n = min(depth, Kd - k0)
                        a = np.zeros((R, K), dtype=np.int64)
                        s = R - rows if bottom else 0
                        a[s:s + rows, lead:lead + n] = A[m0:m0 + rows, k0:k0 + n]
                        b = np.zeros((cols, depth), dtype=np.int64)
                        b[:, :n] = B[k0:k0 + n, n0:n0 + cols].T
                        lanes = a if bottom else a[:rows]
                        if hold_safe:                             # weights first: their pointer moves write into activation lanes
                            self._load(LOAD_W, b, LOAD_A)
                            self._load(LOAD_A, lanes)
                        else:
                            self._load(LOAD_A, lanes)
                            self._load(LOAD_W, b)
                        self.cmd(RUN)
                    # drain: READ k returns array row R-1-k, which holds the activation row that was fed to that lane
                    for k in range(rows if bottom else R):
                        got = self.cmd(READ)
                        lane = R - 1 - k
                        i = lane - (R - rows) if bottom else lane
                        if 0 <= i < rows:
                            out[m0 + i, n0:n0 + cols] += unpack24(got)[:cols]
        return out

    def _load(self, op: int, lanes, step_op: int | None = None):
        """PTR_RST, then each row of `lanes` with `op`. `step_op` adds one zero byte per lane with that command (it moves the pointer)."""
        self.cmd(PTR_RST)
        for row in lanes:
            for v in row:
                self.cmd(op, int(v))
            if step_op is not None:
                self.cmd(step_op, 0)


def unpack24(data) -> np.ndarray:
    """Decode READ output bytes (3 per value, little endian) into a flat int64 array of signed 24-bit values."""
    v = np.asarray(data, dtype=np.int64).reshape(-1, 3)
    return s24(v[:, 0] | (v[:, 1] << 8) | (v[:, 2] << 16))


# ---- planning (shared by the driver and the cost model) ---------------------------------------------------------------------
def max_chunks(A, B, K: int) -> int:
    """How many K-chunks can accumulate in the 24-bit accumulators before a worst-case sum could wrap. Depends on the data.
    For K = 32, |a|,|b| <= 127 allows 16 chunks and the full -128..127 range allows 15. Chip() limits K so the result is at least 1."""
    amax = max(int(A.max()), -int(A.min())) if np.size(A) else 0
    bmax = max(int(B.max()), -int(B.min())) if np.size(B) else 0
    per = amax * bmax * K
    return NO_LIMIT if per == 0 else (ACC_LIMIT - 1) // per


def bottom_aligned(rows: int, chunks: int, R: int, K: int, C: int) -> bool:
    """True if the activation rows go to the bottom lanes, False if they go to the top lanes.

    Bottom: load all R lanes per chunk (the unused ones with zeros), then read `rows` times.
    Top: load only `rows` lanes per chunk, then read R times.
    A READ costs 3C + 3 cycles and a lane load costs K, so the top is cheaper once `chunks` * K exceeds a READ.
    """
    read = 3 * C + 3                                          # READ command cycle + 3C + 2 busy
    bottom = chunks * R * K + rows * read                     # zero lanes are loaded, only `rows` reads
    top = chunks * rows * K + R * read                        # only data lanes are loaded, but all R rows must be read out
    return bottom <= top


def matmul_cost(M: int, Kd: int, N: int, R: int = 47, C: int = 76, K: int = 32, nmax: int | None = None,
                hold_safe: bool = True) -> dict:
    """Commands and cycles of `Chip.matmul` for an M x Kd by Kd x N product, computed without simulating.

    The count starts after reset() and prime(): it leaves out the reset flush (R + C + 2 cycles) and the lane priming
    (R*K + C*K + 2 cycles) that a fresh chip spends before its first matmul. It equals the simulated count when `nmax` equals
    `max_chunks(A, B, depth)` for the operands, where depth is K - 1 with `hold_safe` and K without. The default nmax is the
    worst case for the full int8 range (16 hold-safe chunks, 15 plain, at K=32), so it can over-estimate for smaller values.
    """
    cmds = {n: 0 for n in OPNAME}
    depth = K - int(hold_safe)
    if nmax is None:
        nmax = (ACC_LIMIT - 1) // (128 * 128 * depth)
    nchunk = -(-Kd // depth)
    for rows, rmult in _tiles(M, R):
        for cols, cmult in _tiles(N, C):
            mult = rmult * cmult
            for g0 in range(0, nchunk, nmax):
                g = min(nmax, nchunk - g0)
                bottom = bottom_aligned(rows, g, R, K, C)
                cmds["PTR_RST"] += mult * 2 * g
                cmds["LOAD_A"] += mult * g * ((R if bottom else rows) * K + (cols if hold_safe else 0))
                cmds["LOAD_W"] += mult * g * cols * depth
                cmds["RUN"] += mult * g
                cmds["READ"] += mult * (rows if bottom else R)
    cycles = sum(cmds.values()) + cmds["RUN"] * (K + R + C + 2) + cmds["READ"] * (3 * C + 2)
    return {"commands": cmds, "cycles": cycles}


def _tiles(n: int, size: int):
    """[(tile length, how many)] for tiling n into tiles of `size`."""
    out = []
    if n // size:
        out.append((size, n // size))
    if n % size:
        out.append((n % size, 1))
    return out
