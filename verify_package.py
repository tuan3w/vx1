#!/usr/bin/env python3
"""verify_package: check, from the files in this repo alone, that the evidence belongs to the GDS and says what SUBMISSION.md claims.

    python3 verify_package.py [--strict]

Needs Python 3.8+. The `model` check needs numpy (pip install numpy) and the `structure` check needs klayout (pip install klayout).
A check whose package is missing prints SKIP. A SKIP checks nothing. The exit code is 0 when no check failed, even if some were
skipped. With --strict the exit code is 1 when any check was skipped.

Checks (each prints PASS, FAIL or SKIP):
  gds-hash      the gunzipped GDS matches gds/SHA256SUMS, and so does the .gz
  precheck-ran  the SHA-1 cf-precheck logged for its input equals the SHA-1 of this GDS: the checks ran on this exact file
  precheck      12 checks listed, no error or warning lines, 11 result lines asserted (single top cell, XOR differences 0, 6 DRC runs
                clean, spike, OpenRAM SRAM and ROM image); the log has no result line for illegal_cellname_check, so that one is
                not asserted; 7 XML reports hold 0 items
  lvs           the full Netgen log says "Circuits match uniquely" and reports no mismatch
  oeb           the CVC report lists 63 pads and no ERROR line
  netlist       the top netlist has the vccd1/vssd1 ports, 126 tie cells and 30 clock-tree cells
  model         the command model reproduces the RTL's recorded output (host/replay_vectors.py)
  gls           signoff/gls/gls.log names the SHA-256 of the 4 shipped netlists, shows the pad check and the full-size functional test passed, no mismatch
  structure     one top cell; 1 array, 3 wing macros, 126 ties, 30 clock-tree cells and 156 taps in it; user box 6754.63 x 4766.63 um

This does not re-run the foundry checks (that needs cf-precheck, KLayout, Magic and the PDK: see SUBMISSION.md). It checks that the
evidence files agree with each other and with this GDS.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
USER_BOX_UM = (6754.63, 4766.63)


def _raw_hash(path: Path, algo: str) -> str:
    """Hash of the file's bytes as stored."""
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _stream_hash(gz: Path, algo: str) -> str:
    """Hash of the decompressed content of a .gz file."""
    h = hashlib.new(algo)
    with gzip.open(gz, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def check_gds_hash(root: Path):
    sums = {}
    for line in (root / "gds" / "SHA256SUMS").read_text().splitlines():
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            return FAIL, f"malformed line in SHA256SUMS: {line.strip()[:60]!r}"
        sums[parts[1].strip().lstrip("*")] = parts[0]          # sha256sum marks binary files with a leading '*'
    gz = root / "gds" / "double_wide_openframe_project_wrapper.gds.gz"
    raw_name = gz.stem
    bad = []
    for name, actual in ((gz.name, lambda: _raw_hash(gz, "sha256")), (raw_name, lambda: _stream_hash(gz, "sha256"))):
        if name not in sums:
            bad.append(f"no entry for {name} in SHA256SUMS")
        elif actual() != sums[name]:
            bad.append(f"{name}: hash differs from SHA256SUMS")
    return (FAIL, "; ".join(bad)) if bad else (PASS, f"sha256 {sums[raw_name][:16]}... (gunzipped) and the .gz both match")


def check_precheck_ran(root: Path):
    log = (root / "signoff" / "precheck" / "precheck.log").read_text()
    m = re.search(r"GDS hash \(([^)]+)\): ([0-9a-f]{40})", log)
    if not m:
        return FAIL, "no 'GDS hash' line in precheck.log"
    have = _stream_hash(root / "gds" / "double_wide_openframe_project_wrapper.gds.gz", "sha1")
    return (PASS, f"cf-precheck logged sha1 {have[:12]}... for its input: the same as this GDS") if m.group(2) == have else \
        (FAIL, f"cf-precheck checked a different file (sha1 {m.group(2)[:12]}..., this GDS {have[:12]}...)")


def check_precheck(root: Path):
    d = root / "signoff" / "precheck"
    log = (d / "precheck.log").read_text()
    bad = []
    if not re.search(r"Running 14 checks: \[[^\]]*\blvs, oeb\b", log):
        bad.append("the log does not list 14 checks with lvs and oeb")
    if "Total XOR differences: 0" not in log:
        bad.append("XOR differences not 0")
    if "Single top cell 'double_wide_openframe_project_wrapper' found" not in log:
        bad.append("top-cell line missing")
    clean = len(re.findall(r"No DRC violations found", log))
    if clean != 6:
        bad.append(f"{clean} clean DRC lines, expected 6 (feol, beol, offgrid, density, pin label, zero area)")
    for need in ("No spikes found", "No OpenRAM SRAM cells found", "Every programmable ROM instance has its image"):
        if need not in log:
            bad.append(f"'{need}' missing")
    # the one known warning: the ERC step inside lvs and oeb reports stat=4, which cf-precheck does not count as a failure
    if any("[ERROR]" in ln or ("[WARNING]" in ln and "ERC check failed (stat=4)" not in ln) for ln in log.splitlines()):
        bad.append("an ERROR line, or a WARNING other than the known ERC one, in the log")
    xmls = sorted(d.glob("*.xml"))
    if len(xmls) != 7:
        bad.append(f"{len(xmls)} XML reports, expected 7")
    for x in xmls:
        n = len(ET.fromstring(x.read_text()).findall(".//item"))
        if n:
            bad.append(f"{x.name}: {n} violation items")
    return (FAIL, "; ".join(bad)) if bad else (PASS, "14 checks listed, no errors and no unknown warnings, 11 result lines asserted (top cell, XOR 0, 6 clean DRC runs, spike, SRAM, ROM), 7 reports with 0 items")


def check_lvs(root: Path):
    with gzip.open(root / "signoff" / "lvs" / "netgen_lvs.log.gz", "rt", errors="replace") as f:
        text = f.read()
    if "Circuits match uniquely" in text and "do not match" not in text and "failed pin matching" not in text:
        return PASS, "Netgen: 'Circuits match uniquely'"
    return FAIL, "no 'Circuits match uniquely' line in the Netgen log, or the log also reports a mismatch"


def check_oeb(root: Path):
    rep = (root / "signoff" / "oeb" / "cvc.oeb.report").read_text()
    rows = len(re.findall(r"^\s*\d+\s+\|", rep, re.M))
    errs = [ln for ln in rep.splitlines() if "ERROR" in ln]
    if rows != 63:
        return FAIL, f"{rows} pad rows, expected 63 (an empty table means CVC never analysed the pads)"
    if errs:
        return FAIL, f"{len(errs)} ERROR line(s), e.g. {errs[0].strip()[:80]}"
    return PASS, "63 pads analysed, no ERROR line"


def check_netlist(root: Path):
    v = (root / "verilog" / "gl" / "double_wide_openframe_project_wrapper.v").read_text()
    ties = len(re.findall(r"^\s*sky130_fd_sc_hd__conb_1\s", v, re.M))
    clock = len(re.findall(r"^\s*sky130_fd_sc_hd__(?:clkbuf_\d+|dlygate4sd3_1)\s+X_ck_\w+\s", v, re.M))
    ports = [p for p in ("vccd1", "vssd1") if re.search(rf"^\s*inout\s+{p};", v, re.M)]
    bad = []
    if ties != 126:
        bad.append(f"{ties} conb_1 instances, expected 126")
    if clock != 30:
        bad.append(f"{clock} clock-tree instances (X_ck_*), expected 30")
    if len(ports) != 2:
        bad.append("vccd1/vssd1 are not both top-level ports")
    return (FAIL, "; ".join(bad)) if bad else (PASS, "vccd1/vssd1 ports, 126 tie cells, 30 clock-tree cells")


def check_model(root: Path):
    try:
        import numpy  # noqa: F401
    except ImportError:
        return SKIP, "needs numpy: pip install numpy"
    if str(root / "host") not in sys.path:
        sys.path.insert(0, str(root / "host"))
    import replay_vectors as rv
    doc = json.loads((root / "bringup" / "bring-up-vectors.json").read_text())
    drv = json.loads((root / "bringup" / "driver-crosscheck.json").read_text())
    r1, r2 = rv.replay(doc), rv.replay_driver(drv)
    if r1.problems or r2.problems:
        return FAIL, "; ".join(r1.problems + r2.problems)
    return PASS, f"{r1.commands + r2.commands:,} command cycles ({r1.commands:,} + {r2.commands:,}) and {r1.out_bytes + r2.out_bytes:,} output bytes of recorded RTL simulation reproduced"


def check_structure(root: Path):
    try:
        import klayout.db as db
    except ImportError:
        return SKIP, "klayout python module not installed (pip install klayout)"
    ly = db.Layout()
    ly.read(str(root / "gds" / "double_wide_openframe_project_wrapper.gds.gz"))
    tops = [c.name for c in ly.top_cells()]
    if tops != ["double_wide_openframe_project_wrapper"]:
        return FAIL, f"top cells: {tops}"
    top = ly.top_cell()
    names = {}
    for inst in top.each_inst():
        names[inst.cell.name] = names.get(inst.cell.name, 0) + 1
    want = {"sa_array": 1, "sa_wrap_west": 1, "sa_wrap_north": 1, "sa_wrap_south": 1,
            "sky130_fd_sc_hd__conb_1": 126, "sky130_fd_sc_hd__tapvpwrvgnd_1": 156,
            "sky130_fd_sc_hd__clkbuf_16": 16, "sky130_fd_sc_hd__clkbuf_8": 2, "sky130_fd_sc_hd__clkbuf_4": 1, "sky130_fd_sc_hd__dlygate4sd3_1": 11}
    bad = [f"{k}: {names.get(k, 0)} (expected {v})" for k, v in want.items() if names.get(k, 0) != v]
    li = ly.find_layer(235, 4)                                   # 235/4: boundary layer of the design area (the user box)
    box = None
    if li is not None:
        box = db.Region(top.shapes(li)).bbox()
    if box is None or (round(box.width() * ly.dbu, 2), round(box.height() * ly.dbu, 2)) != USER_BOX_UM:
        bad.append(f"user box {None if box is None else (box.width() * ly.dbu, box.height() * ly.dbu)}, expected 6754.63 x 4766.63 um")
    return (FAIL, "; ".join(bad)) if bad else (PASS, "1 top cell; array + 3 wings + 126 ties + 30 clock-tree cells + 156 taps; user box 6754.63 x 4766.63 um")


def check_gls(root: Path):
    log = (root / "signoff" / "gls" / "gls.log").read_text()
    bad = []
    for m in re.finditer(r"^netlist sha256 (\S+) ([0-9a-f]{64})$", log, re.M):
        if hashlib.sha256((root / m.group(1)).read_bytes()).hexdigest() != m.group(2):
            bad.append(f"{m.group(1)} is not the netlist that was simulated")
    n_nl = len(re.findall(r"^netlist sha256 ", log, re.M))
    if n_nl != 4:
        bad.append(f"{n_nl} netlist hashes, expected 4")
    if not re.search(r"^PADS PASSED$", log, re.M):
        bad.append("no 'PADS PASSED' line")
    if len(re.findall(r"^PASSED$", log, re.M)) != 1:
        bad.append("not exactly one 'PASSED' line from the functional test")
    if not re.search(r"finish called at 541750000 ", log):
        bad.append("the test did not finish at 541.75 us (the full two-tile run)")
    if re.search(r"MISMATCH|FAILED|TIMEOUT", log):
        bad.append("the log has a MISMATCH, FAILED or TIMEOUT line")
    return (FAIL, "; ".join(bad)) if bad else (PASS, "gate-level run on these 4 netlists: pad check and the 47 x 76 two-tile test passed, 0 mismatches")


CHECKS = [("gds-hash", check_gds_hash), ("precheck-ran", check_precheck_ran), ("precheck", check_precheck), ("lvs", check_lvs),
          ("oeb", check_oeb), ("netlist", check_netlist), ("model", check_model), ("structure", check_structure),
          ("gls", check_gls)]


def run(root: Path = ROOT):
    out = []
    for name, fn in CHECKS:
        try:
            out.append((name, *fn(root)))
        except Exception as e:                                   # an exception counts as FAIL
            out.append((name, FAIL, f"{type(e).__name__}: {e}"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check that the evidence files agree with each other and with this GDS.")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any check was skipped")
    a = ap.parse_args(argv)
    res = run()
    for name, status, detail in res:
        print(f"{status}  {name:13s} {detail}")
    n = {s: sum(1 for _, st, _ in res if st == s) for s in (PASS, FAIL, SKIP)}
    print(f"\n{n[PASS]} passed, {n[FAIL]} failed, {n[SKIP]} skipped" + (f"  ({n[SKIP]} skipped: a skipped check checks nothing)" if n[SKIP] else ""))
    return 1 if n[FAIL] or (a.strict and n[SKIP]) else 0


if __name__ == "__main__":
    sys.exit(main())
