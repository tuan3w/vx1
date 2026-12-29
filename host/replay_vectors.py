#!/usr/bin/env python3
"""replay_vectors: check the command model against the die's RTL.

    python3 host/replay_vectors.py [bringup/bring-up-vectors.json]

`bring-up-vectors.json` was produced by simulating the design's RTL (iverilog, full size 47 x 76 x 32). It stores the sha256 of
every byte the RTL put on `dout`, per test and for all eight tests, and the sha256 of the stimulus. The stimulus has 90,933
entries: 90,923 command cycles plus 10 reset and marker entries. This script rebuilds the stimulus from the test inputs, runs
the 90,923 command cycles through `vx1.Chip`, and checks:

  1. the rebuilt stimulus hashes to the recorded `all_commands` (so the replay is the same stimulus);
  2. the model's dout bytes hash to the RTL's `dout_sha256` for each test and to `all_dout_bytes` for the whole run;
  3. every element equals the vector file's `expected_C`.

Exit 0 only if all three hold for all eight tests. Prints the number of entries, commands and bytes compared.

It also replays `bringup/driver-crosscheck.json`: the command streams that the host driver (`Chip.matmul`) produces, which include
zero-lane skipping, top and bottom row alignment, partial tiles and accumulation groups, in both the hold-safe form the driver
uses by default and the plain form. They were simulated in the same RTL at a small size (5 x 6 x 4). For each case the driver is re-run here, its stimulus must hash to the recorded one, and the model's dout
bytes must hash to what the RTL emitted. The driver streams are counted apart from the 90,923.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import List, NamedTuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vx1  # noqa: E402

# First field of a stimulus entry. The second field is the command (or the test number for a marker), the third is din.
CMD, CMD_WAIT, MARK, RELEASE = 0, 1, 2, 3     # CMD_WAIT: a command, then wait for idle. MARK changes no pin. RELEASE: reset goes high


class Replay(NamedTuple):
    problems: List[str]
    entries: int          # stimulus entries, including reset and marker entries
    commands: int         # entries that are command cycles
    out_bytes: int        # dout bytes compared
    cases: int            # tests or driver cases


def stim_ops(doc):
    """The recorded stimulus as (kind, cmd, din) entries, as the testbench consumed them. kind is CMD, CMD_WAIT, MARK or
    RELEASE. The testbench holds reset low from time 0 until the one RELEASE entry. MARK with cmd = t + 1 (t >= 0) only marks
    the start of test t: reset is not asserted again."""
    R, C, K = (doc["device"][k] for k in "RCK")
    ops = [(MARK, 0, 0), (RELEASE, 0, 0)]
    for t, test in enumerate(doc["tests"]):
        ops += [(MARK, t + 1, 0), (CMD_WAIT, vx1.CLEAR, 0), (CMD, vx1.NOP, 0), (CMD, vx1.NOP, 0)]
        if test["name"] == "acc_wrap":
            chunks = [([[-128] * K] * R, [[-128] * C] * K)] * test["inputs"]["repeat_chunks"]
        else:
            chunks = [(c["A"], c["B"]) for c in test["inputs"]["chunks"]]
        for a, b in chunks:
            ops.append((CMD, vx1.PTR_RST, 0))
            ops += [(CMD, vx1.LOAD_A, a[i][k] & 255) for i in range(R) for k in range(K)]
            ops.append((CMD, vx1.PTR_RST, 0))
            ops += [(CMD, vx1.LOAD_W, b[k][j] & 255) for j in range(C) for k in range(K)]
            ops.append((CMD_WAIT, vx1.RUN, 0))
        ops += [(CMD_WAIT, vx1.READ, 0)] * test["reads"]
    return ops


def _stim_text(ops):
    """The testbench's stimulus file format: one line per entry, three lowercase hex fields. Its sha256 is the recorded hash."""
    return "".join(f"{o:x} {c:x} {d:x}\n" for o, c, d in ops)


def replay(doc):
    R, C, K = (doc["device"][k] for k in "RCK")
    ops = stim_ops(doc)
    problems = []
    if hashlib.sha256(_stim_text(ops).encode()).hexdigest() != doc["sha256"]["all_commands"]:
        problems.append("rebuilt stimulus does not hash to all_commands")
    if len(ops) != doc["command_count"]:
        problems.append(f"{len(ops)} ops, expected {doc['command_count']}")

    chip = vx1.Chip(R, C, K)
    per_test, cur = [], None
    for o, c, d in ops:
        if o == MARK and c > 0:
            cur = []
            per_test.append(cur)
        elif o in (CMD, CMD_WAIT):                             # RELEASE is not replayed: a new Chip is out of reset
            got = chip.cmd(c, d)
            if got is not None:
                cur.extend(got)
    stream = hashlib.sha256()
    n_cmd = sum(1 for o, _, _ in ops if o in (CMD, CMD_WAIT))
    n_bytes = 0
    if len(per_test) != len(doc["tests"]):
        problems.append(f"{len(per_test)} test markers in the stimulus, {len(doc['tests'])} tests in the file")
    for test, bytes_ in zip(doc["tests"], per_test):
        seg = bytes(bytes_)
        n_bytes += len(seg)
        stream.update(seg)
        if hashlib.sha256(seg).hexdigest() != test["dout_sha256"]:
            problems.append(f"test {test['id']} {test['name']}: dout bytes differ from the RTL's")
        got = vx1.unpack24(list(seg)).reshape(-1, C)
        if not np.array_equal(got, np.array(test["expected_C"], dtype=np.int64)):
            problems.append(f"test {test['id']} {test['name']}: elements differ from expected_C")
    if stream.hexdigest() != doc["sha256"]["all_dout_bytes"]:
        problems.append("all_dout_bytes hash differs")
    return Replay(problems, len(ops), n_cmd, n_bytes, len(doc["tests"]))


class _Rec(vx1.Chip):
    """Chip that logs every command and every byte read, so the driver's stream can be hashed."""

    def __init__(self, *args):
        self.log, self.outs = [], []
        super().__init__(*args)

    def cmd(self, op, din=0):
        self.log.append((op, din))
        out = super().cmd(op, din)
        if out:
            self.outs.extend(out)
        return out


def replay_driver(doc):
    """Re-run the driver on each recorded case; its stimulus and its output bytes must hash to the recorded RTL run's."""
    R, C, K = (doc["device"][k] for k in "RCK")
    problems, n_cmd, n_bytes, n_entries = [], 0, 0, 0
    for case in doc["cases"]:
        chip = _Rec(R, C, K)
        A, B = np.array(case["A"], dtype=np.int64), np.array(case["B"], dtype=np.int64)
        got = chip.matmul(A, B, hold_safe=case.get("hold_safe", False))
        ops = [(MARK, 0, 0), (RELEASE, 0, 0)] + [(CMD_WAIT if op in (vx1.RUN, vx1.READ, vx1.CLEAR) else CMD, op, din & 255)
                                                         for op, din in chip.log]
        stim = _stim_text(ops)
        n_cmd += len(chip.log)
        n_entries += len(ops)
        n_bytes += len(chip.outs)
        if hashlib.sha256(stim.encode()).hexdigest() != case["stimulus_sha256"]:
            problems.append(f"{case['name']}: the driver now emits a different command stream than the one simulated in RTL")
        if hashlib.sha256(bytes(chip.outs)).hexdigest() != case["rtl_dout_sha256"]:
            problems.append(f"{case['name']}: model dout bytes differ from the RTL's")
        if not np.array_equal(got, np.array(case["expected_C"], dtype=np.int64)):
            problems.append(f"{case['name']}: result differs from A @ B")
    return Replay(problems, n_entries, n_cmd, n_bytes, len(doc["cases"]))


def main(argv):
    here = Path(__file__).resolve().parent.parent / "bringup"
    path = Path(argv[1]) if len(argv) > 1 else here / "bring-up-vectors.json"
    if not path.exists():
        print(f"FAIL  {path} not found")
        return 1
    r = replay(json.loads(path.read_text()))
    for p in r.problems:
        print("FAIL ", p)
    print(f"{'FAIL' if r.problems else 'PASS'}  {r.cases} tests: {r.entries:,} recorded entries, {r.commands:,} command cycles replayed, "
          f"{r.out_bytes:,} output bytes compared with the RTL's")
    rc = 1 if r.problems else 0
    drv = here / "driver-crosscheck.json"
    if len(argv) > 1:
        print("SKIP  driver cases (a custom vectors file was given)")
    elif not drv.exists():
        print(f"FAIL  {drv} not found")
        rc = 1
    else:
        d = replay_driver(json.loads(drv.read_text()))
        for p in d.problems:
            print("FAIL ", p)
        print(f"{'FAIL' if d.problems else 'PASS'}  {d.cases} driver cases: {d.commands:,} commands replayed, {d.out_bytes:,} output bytes "
              f"compared with the RTL's (5 x 6 x 4 instance)")
        rc |= 1 if d.problems else 0
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
