"""Tests of the command model of the chip, driver, cost model and examples. Run from the repo root:  python3 -m unittest discover -s host/tests

The checks against the recorded RTL vectors have mutants (a deliberately wrong model) that must fail them: see AgainstTheRTL.
"""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

import numpy as np

HOST = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOST))
sys.path.insert(0, str(HOST / "examples"))
import common as cm  # noqa: E402
import cost_model  # noqa: E402
import mlp_glyphs  # noqa: E402
import replay_vectors as rv  # noqa: E402
import tinytf as tf  # noqa: E402
import transformer_reverse as tr  # noqa: E402
import vx1  # noqa: E402

BRINGUP = HOST.parent / "bringup"


def quiet(fn, *args):
    """Run fn(*args) with stdout captured. Returns (result, printed text)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = fn(*args)
    return out, buf.getvalue()


def rnd(rng, m, n, lo=-128, hi=127):
    return rng.integers(lo, hi + 1, (m, n))


class Protocol(unittest.TestCase):
    """Command semantics of the die's command port, on a 3 x 4 x 2 instance small enough to follow by hand."""

    def chip(self):
        c = vx1.Chip(3, 4, 2)
        c.prime()
        return c

    def load(self, c, a, b):
        c.cmd(vx1.PTR_RST)
        for row in a:
            for v in row:
                c.cmd(vx1.LOAD_A, v)
        c.cmd(vx1.PTR_RST)
        for col in b:
            for v in col:
                c.cmd(vx1.LOAD_W, v)

    def test_read_order_endianness_and_drain(self):
        c = self.chip()
        a = [[1, 0], [2, 0], [3, 0]]                         # lane i = array row i, k = 0 first
        b = [[10, 0], [20, 0], [30, 0], [40, 0]]             # lane j = array column j
        self.load(c, a, b)
        c.cmd(vx1.RUN)
        first = c.cmd(vx1.READ)                              # bottom row first: row 2 -> A row 2 = 3
        self.assertEqual(first[:3], [30, 0, 0])              # column 0 first, little endian: 3 * 10
        self.assertEqual(first[9:12], [120, 0, 0])           # column 3: 3 * 40
        self.assertEqual(c.cmd(vx1.READ)[:3], [20, 0, 0])    # then row 1: 2 * 10
        self.assertEqual(c.cmd(vx1.READ)[:3], [10, 0, 0])    # then row 0
        self.assertTrue(all(v == 0 for v in c.cmd(vx1.READ)))  # the tile is drained: row 0 was fed zero

    def test_negative_values_are_twos_complement_little_endian(self):
        c = self.chip()
        self.load(c, [[0, 0], [0, 0], [-1, 0]], [[1, 0], [0, 0], [0, 0], [0, 0]])
        c.cmd(vx1.RUN)
        self.assertEqual(c.cmd(vx1.READ)[:3], [255, 255, 255])   # -1 as 24 bits

    def test_run_consumes_the_lanes(self):
        c = self.chip()
        self.load(c, [[1, 1]] * 3, [[1, 1]] * 4)
        c.cmd(vx1.RUN)
        c.cmd(vx1.RUN)                                       # lanes are zero now: nothing more is added
        self.assertEqual(c.cmd(vx1.READ)[:3], [2, 0, 0])

    def test_clear_zeroes_accumulators_not_lanes(self):
        c = self.chip()
        self.load(c, [[1, 1]] * 3, [[1, 1]] * 4)
        c.cmd(vx1.RUN)
        c.cmd(vx1.CLEAR)
        self.assertTrue(all(v == 0 for v in c.cmd(vx1.READ)))

    def test_run_before_loading_is_refused(self):
        c = vx1.Chip(3, 4, 2)                                # the die's lane registers have no reset
        with self.assertRaises(vx1.UndefinedLane):
            c.cmd(vx1.RUN)

    def test_accumulator_wraps_at_24_bits(self):
        c = vx1.Chip(2, 2, 2)
        c.prime()
        for _ in range(257):                                 # each chunk adds 2 products of 16384 = 32768; 257 chunks = 2^23 + 2^15
            self.load(c, [[-128, -128]] * 2, [[-128, -128]] * 2)
            c.cmd(vx1.RUN)
        v = c.cmd(vx1.READ)[:3]
        got = v[0] | v[1] << 8 | v[2] << 16
        self.assertEqual(vx1.s24(got), 257 * 32768 - (1 << 24))   # -8,355,840: wrapped, not saturated

    def test_busy_cycles_match_the_rtl_measurements(self):
        m = json.loads((BRINGUP / "bring-up-vectors.json").read_text())["measured_cycles"]
        c = vx1.Chip(47, 76, 32)
        self.assertEqual(c.cycles, m["reset_flush_busy"])
        c.prime()
        before = c.cycles
        c.cmd(vx1.RUN)
        self.assertEqual(c.cycles - before, 1 + m["RUN_busy"][0])     # command cycle + RUN busy
        before = c.cycles
        c.cmd(vx1.READ)
        self.assertEqual(c.cycles - before, 1 + m["READ_busy"][0])    # command cycle + READ busy
        before = c.cycles
        c.cmd(vx1.CLEAR)
        self.assertEqual(c.cycles - before, 1 + m["CLEAR_busy"][0])

    def test_an_unknown_command_is_rejected_and_costs_nothing(self):
        c = self.chip()
        before = (c.cycles, dict(c.counts))
        for op in (7, -1):
            with self.assertRaisesRegex(ValueError, "unknown command"):
                c.cmd(op)
        self.assertEqual((c.cycles, c.counts), before)


    def test_the_lane_pointer_wraps_like_the_register_on_the_die(self):
        c = self.chip()                                      # R + C = 7 lanes: the die's pointer is 4 bits
        c.cmd(vx1.PTR_RST)
        for _ in range(16 * 2):                              # 16 lanes of zeros bring the pointer back to lane 0
            c.cmd(vx1.LOAD_A, 0)
        c.cmd(vx1.LOAD_A, 5)
        c.cmd(vx1.LOAD_A, 6)
        self.assertEqual(c.act[0], [5, 6])


class RacyChip(vx1.Chip):
    """The die's hold violation: a LOAD_W that moves the lane pointer may put its byte in another weight lane. Here it always
    goes to the lane before, which shifts a lane that is already loaded and leaves its own lane one byte short."""

    def cmd(self, op, din=0):
        if op == vx1.LOAD_W and self.kstep == self.K - 1 and 0 < self.lane < self.C:
            self.lane -= 1
            out = super().cmd(op, din)
            self.lane += 1
            return out
        return super().cmd(op, din)


class HoldSafe(unittest.TestCase):
    def operands(self):
        rng = np.random.default_rng(4)
        return rnd(rng, 7, 21), rnd(rng, 21, 13)

    def test_the_default_driver_is_exact_on_a_die_with_the_hold_violation(self):
        A, B = self.operands()
        np.testing.assert_array_equal(RacyChip(5, 6, 4).matmul(A, B), A @ B)

    def test_the_plain_protocol_is_wrong_on_that_die(self):
        A, B = self.operands()
        self.assertFalse(np.array_equal(RacyChip(5, 6, 4).matmul(A, B, hold_safe=False), A @ B))

    def test_the_plain_protocol_is_exact_on_the_rtl_model(self):
        A, B = self.operands()
        np.testing.assert_array_equal(vx1.Chip(5, 6, 4).matmul(A, B, hold_safe=False), A @ B)


class Driver(unittest.TestCase):
    def test_matmul_is_exact_on_many_shapes(self):
        rng = np.random.default_rng(1)
        c = vx1.Chip(5, 6, 4)
        for m, k, n in ((1, 1, 1), (5, 4, 6), (3, 9, 4), (7, 9, 13), (12, 20, 3), (2, 41, 2), (11, 6, 17)):
            A, B = rnd(rng, m, k), rnd(rng, k, n)
            np.testing.assert_array_equal(c.matmul(A, B), A @ B, err_msg=f"{m}x{k}x{n}")

    def test_deep_reduction_splits_before_the_accumulator_can_wrap(self):
        c = vx1.Chip(5, 6, 4)
        A = np.full((1, 520), -128)
        B = np.full((520, 1), -128)                          # 520 * 16384 = 8,519,680 > 2^23
        self.assertEqual(int(c.matmul(A, B)[0, 0]), 520 * 16384)
        self.assertLess(vx1.max_chunks(A, B, 4) * 4, 520)    # it had to split

    def test_full_size_chip(self):
        rng = np.random.default_rng(2)
        c = vx1.Chip()
        A, B = rnd(rng, 50, 70), rnd(rng, 70, 80)            # 2 row tiles, 2 column tiles, 3 chunks
        np.testing.assert_array_equal(c.matmul(A, B), A @ B)

    def test_bad_operands_are_rejected(self):
        c = vx1.Chip(3, 3, 2)
        with self.assertRaisesRegex(ValueError, "outside -128..127"):
            c.matmul(np.array([[200]]), np.array([[1]]))
        with self.assertRaisesRegex(TypeError, "integer"):
            c.matmul(np.array([[1.9, 2.0]]), np.array([[1], [1]]))      # a float would be truncated silently
        with self.assertRaisesRegex(ValueError, "inner dimensions"):
            c.matmul(np.ones((3, 4), dtype=int), np.ones((5, 2), dtype=int))
        with self.assertRaisesRegex(ValueError, "2-D"):
            c.matmul(np.ones(4, dtype=int), np.ones((4, 2), dtype=int))

    def test_empty_operands(self):
        c = vx1.Chip(3, 3, 2)
        self.assertEqual(c.matmul(np.ones((3, 4), dtype=int), np.ones((4, 0), dtype=int)).shape, (3, 0))

    def test_a_chunk_that_could_wrap_the_accumulator_is_refused_at_construction(self):
        self.assertEqual(vx1.MAX_K, 511)
        vx1.Chip(2, 2, 511)
        with self.assertRaisesRegex(ValueError, "largest K is 511"):
            vx1.Chip(2, 2, 512)

    def test_deepest_allowed_chunk_is_exact(self):
        c = vx1.Chip(2, 2, 511)
        A, B = np.full((1, 511), -128), np.full((511, 1), -128)
        self.assertEqual(int(c.matmul(A, B)[0, 0]), 511 * 16384)


class Cost(unittest.TestCase):
    def test_cost_model_equals_the_simulated_command_stream(self):
        rng = np.random.default_rng(3)
        seen = set()
        for (R, C, K), shapes in (((5, 6, 4), [(3, 8, 4), (3, 40, 4), (1, 12, 1), (7, 9, 13), (5, 4, 6), (2, 3, 2)]),
                                  ((47, 76, 32), [(1, 768, 100), (8, 16, 8), (47, 64, 76), (100, 64, 48), (3, 32, 10)])):
            for m, k, n in shapes:
                A, B = rnd(rng, m, k), rnd(rng, k, n)
                for safe in (True, False):
                    c = vx1.Chip(R, C, K)
                    c.prime()
                    base = dict(c.counts), c.cycles
                    c.matmul(A, B, hold_safe=safe)
                    depth = K - int(safe)
                    pred = vx1.matmul_cost(m, k, n, R, C, K, nmax=vx1.max_chunks(A, B, depth), hold_safe=safe)
                    case = (R, C, K, m, k, n, safe)
                    self.assertEqual(c.cycles - base[1], pred["cycles"], case)
                    self.assertEqual({o: c.counts[o] - base[0][o] for o in c.counts}, pred["commands"], case)
                    seen.add(vx1.bottom_aligned(min(m, R), -(-k // depth), R, K, C))
        self.assertEqual(seen, {True, False}, "both alignment branches must be exercised")


class AgainstTheRTL(unittest.TestCase):
    """The recorded RTL output must be reproduced, and a model that is wrong in a way the vectors can see must fail."""

    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((BRINGUP / "bring-up-vectors.json").read_text())
        cls.drv = json.loads((BRINGUP / "driver-crosscheck.json").read_text())

    def test_model_reproduces_90k_command_cycles_of_rtl_output(self):
        r = rv.replay(self.doc)
        self.assertEqual(r.problems, [])
        self.assertEqual((r.entries, r.commands, r.cases), (90933, 90923, 8))

    def test_driver_streams_reproduce_the_rtl_output(self):
        r = rv.replay_driver(self.drv)
        self.assertEqual(r.problems, [])
        self.assertEqual((r.commands, r.cases), (7101, 14))

    # ---- Mutants: each must make the replay fail ----------------------------------------------------------------------------
    def mutant(self, replay=None, **patch):
        """Problems found by `replay` (default: the 8-test replay) with the named Chip methods replaced."""
        replay = replay or (lambda: rv.replay(self.doc))
        orig = {k: getattr(vx1.Chip, k) for k in patch}
        try:
            for k, f in patch.items():
                setattr(vx1.Chip, k, f)
            return replay().problems
        finally:
            for k, f in orig.items():
                setattr(vx1.Chip, k, f)

    @staticmethod
    def make_run(accumulate, reverse_rows=False):
        """A replacement for Chip._run: `accumulate(acc, products)` gives the new accumulators."""
        def run(self):
            A = np.array(self.act, dtype=np.int64)
            W = np.array(self.wgt, dtype=np.int64)
            A = np.where(A > 127, A - 256, A)
            W = np.where(W > 127, W - 256, W)
            if reverse_rows:
                A = A[::-1]
            self.acc = accumulate(self.acc, A @ W.T)
            for lanes in (self.act, self.wgt):
                for sr in lanes:
                    sr[:] = [0] * self.K
            self.cycles += self.K + self.R + self.C + 2
        return run

    def test_mutant_saturating_accumulator_is_caught(self):
        run = self.make_run(lambda acc, p: np.clip(acc + p, -(1 << 23), (1 << 23) - 1))    # saturation applied to the unwrapped sum
        self.assertNotEqual(self.mutant(_run=run), [], "saturation instead of wrap must fail acc_wrap")

    def test_mutant_22_bit_accumulator_is_caught(self):
        run = self.make_run(lambda acc, p: ((acc + p + (1 << 21)) & ((1 << 22) - 1)) - (1 << 21))
        self.assertNotEqual(self.mutant(_run=run), [], "a 22-bit accumulator must fail acc_wrap")

    def test_mutant_reversed_rows_in_run_is_caught(self):
        run = self.make_run(lambda acc, p: vx1.s24(acc + p), reverse_rows=True)
        self.assertNotEqual(self.mutant(_run=run), [])

    def test_mutant_read_top_row_first_is_caught(self):
        def read(self):
            out = []
            for v in vx1.s24(self.acc[0]):
                v = int(v) & 0xFFFFFF
                out += [v & 255, (v >> 8) & 255, v >> 16]
            self.acc[:-1] = self.acc[1:].copy()
            self.acc[-1] = 0
            return out
        self.assertNotEqual(self.mutant(_read=read), [])

    def test_mutant_big_endian_is_caught(self):
        def read(self):
            out = []
            for v in vx1.s24(self.acc[self.R - 1]):
                v = int(v) & 0xFFFFFF
                out += [v >> 16, (v >> 8) & 255, v & 255]
            self.acc[1:] = self.acc[:-1].copy()
            self.acc[0] = 0
            return out
        self.assertNotEqual(self.mutant(_read=read), [])

    def test_mutant_lanes_surviving_run_is_caught_by_the_driver_streams(self):
        orig = vx1.Chip._run

        def run(self):
            saved = [list(s) for s in self.act], [list(s) for s in self.wgt]
            orig(self)
            self.act, self.wgt = saved
        problems = self.mutant(replay=lambda: rv.replay_driver(self.drv), _run=run)
        self.assertNotEqual(problems, [], "the zero-lane skipping relies on RUN consuming the lanes")


def rel_err(p, tok, y, g, k, i):
    """Relative difference between the finite-difference and the analytic gradient of parameter k, element i."""
    flat = p[k].reshape(-1)
    o = flat[i]
    flat[i] = o + 1e-6
    lp, _ = tf.loss_and_grads(p, tok, y)
    flat[i] = o - 1e-6
    lm, _ = tf.loss_and_grads(p, tok, y)
    flat[i] = o
    num, ana = (lp - lm) / 2e-6, g[k].reshape(-1)[i]
    return abs(num - ana) / max(1e-8, abs(num) + abs(ana))


class Examples(unittest.TestCase):
    def small_problem(self):
        p = tf.init(V=5, T=4, d=8, ff=12, h=2, seed=3)
        rng = np.random.default_rng(5)
        tok, y = tf.reverse_batch(rng, 6, 4, 5)
        return p, rng, tok, y

    def test_gradients_match_finite_differences(self):
        p, rng, tok, y = self.small_problem()
        _, g = tf.loss_and_grads(p, tok, y)
        for k in tf.NAMES:
            for i in rng.choice(p[k].size, size=min(4, p[k].size), replace=False):
                self.assertLess(rel_err(p, tok, y, g, k, i), 1e-4, f"{k}[{i}]")

    def test_a_wrong_backward_pass_is_caught(self):
        p, _, tok, y = self.small_problem()
        _, g = tf.loss_and_grads(p, tok, y)
        g["Wq"] = g["Wq"] * 1.01                              # a 1 % error in one gradient
        bad = sum(rel_err(p, tok, y, g, "Wq", i) > 1e-4 for i in range(p["Wq"].size))
        self.assertGreater(bad, 0)

    def mlp_setup(self):
        z = np.load(mlp_glyphs.WEIGHTS)
        p = (z["W1"], z["b1"], z["W2"], z["b2"])
        q = mlp_glyphs.quantise(p, mlp_glyphs.make_data(2000, 7)[0])
        xt, yt = mlp_glyphs.make_data(120, 99)
        return q, xt, yt

    def test_mlp_on_the_chip_is_accurate_and_exact(self):
        q, xt, yt = self.mlp_setup()
        lg, accs = mlp_glyphs.int8_logits(q, xt, cm.ChipBackend())
        _, ref = mlp_glyphs.int8_logits(q, xt, cm.RefBackend())
        self.assertTrue(all(np.array_equal(a, b) for a, b in zip(accs, ref)))
        self.assertGreater(float((lg.argmax(1) == yt).mean()), 0.9)

    def test_mlp_example_prints_its_report_and_exits_0(self):
        rc, text = quiet(mlp_glyphs.main, ["--n", "120"])
        self.assertEqual(rc, 0)
        self.assertIn("bit-identical to the reference: True", text)
        self.assertIn("start-up of 4,063 cycles excluded", text)

    def test_example_exit_code_fails_when_the_chip_result_is_wrong(self):
        orig = vx1.Chip.matmul
        vx1.Chip.matmul = lambda self, a, b: orig(self, a, b) + 1       # a chip that adds 1 to every element
        try:
            rc, text = quiet(mlp_glyphs.main, ["--n", "20"])
        finally:
            vx1.Chip.matmul = orig
        self.assertEqual(rc, 1)
        self.assertIn("bit-identical to the reference: False", text)

    def test_transformer_on_the_chip_is_exact_and_uses_attention(self):
        p = tr.load_or_train(False)
        qm = tf.quantise(p, tf.reverse_batch(np.random.default_rng(555), 200)[0])
        tok, y = tf.reverse_batch(np.random.default_rng(9), 8)
        _, ar = tf.qforward(qm, tok, cm.RefBackend())
        Lq, aq = tf.qforward(qm, tok, cm.ChipBackend())
        self.assertEqual(len(ar), len(aq))
        self.assertTrue(all(np.array_equal(a, b) for a, b in zip(ar, aq)))
        self.assertEqual(tf.accuracy(Lq, y)[0], 1.0)
        q = dict(p)
        q["Wo"] = np.zeros_like(p["Wo"])                      # control: with the attention path cut, accuracy collapses
        self.assertLess(tf.accuracy(tf.forward(q, tok)[0], y)[0], 0.5)

    def test_transformer_example_prints_its_report_and_exits_0(self):
        rc, text = quiet(tr.main, ["--n", "8"])
        self.assertEqual(rc, 0)
        self.assertIn("all identical to the numpy reference: True", text)
        self.assertIn("batch of 1 sequence:", text)

    def test_cost_model_example_runs_with_small_sizes_and_checks_heads(self):
        rc, text = quiet(cost_model.main, ["--d", "64", "--heads", "2", "--layers", "1", "--ff", "128", "--ctx", "8", "--vocab", "10"])
        self.assertEqual(rc, 0)
        self.assertIn("custom (defaults are GPT-2 small): d=64", text)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cost_model.main(["--d", "64", "--heads", "12"])

    def test_clock_table_lists_three_clocks(self):
        self.assertEqual(len(cm.clock_table(1000, "x").splitlines()), 3)


if __name__ == "__main__":
    unittest.main()
