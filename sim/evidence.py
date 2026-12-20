#!/usr/bin/env python3
"""Write signoff/gls/gls.log from the output of sim/run_gls.sh: the SHA-256 of the four netlists that were simulated, then the pad check and the
functional test logs.   python3 sim/evidence.py [WORK_DIR]   (default sim/work)"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NETLISTS = ["double_wide_openframe_project_wrapper", "sa_wrap_west", "sa_wrap_north", "sa_wrap_south"]
work = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sim" / "work"
lines = [f"netlist sha256 verilog/gl/{n}.v {hashlib.sha256((ROOT / 'verilog' / 'gl' / (n + '.v')).read_bytes()).hexdigest()}" for n in NETLISTS]
lines += (work / "pads.log").read_text().splitlines()
lines += (work / "gls.log").read_text().splitlines()
out = "\n".join(re.sub(r"^\S*/(tb_\w+\.v:\d+:)", r"\1", l) for l in lines) + "\n"
(ROOT / "signoff" / "gls").mkdir(parents=True, exist_ok=True)
(ROOT / "signoff" / "gls" / "gls.log").write_text(out)
print(out)
