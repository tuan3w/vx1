#!/usr/bin/env python3
"""Make the layout top netlist readable by iverilog: declare every wire before its first use (the writer declares the clock-tree wires after the
instances that use them) and drop repeated declarations.   gls_prep_top.py IN.v OUT.v"""
import re
import sys

lines = open(sys.argv[1]).read().split("\n")
decl = re.compile(r"^ wire (\[[^\]]+\] )?[\w$\\.\[\]]+;$")
inst = re.compile(r"^ (?!wire\b|input\b|output\b|inout\b)\w+ \S+ \(")
first = next(i for i, l in enumerate(lines) if inst.match(l))
seen, wires, rest = set(), [], []
for i, l in enumerate(lines):
    if decl.match(l):
        if l not in seen:
            seen.add(l)
            wires.append(l)
    else:
        rest.append((i, l))
out = [l for i, l in rest if i < first] + wires + [l for i, l in rest if i >= first]
open(sys.argv[2], "w").write("\n".join(out))
