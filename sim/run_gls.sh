#!/usr/bin/env bash
# Gate-level simulation of the assembled chip from the files of this repo: verilog/gl/ (top, three macros) around the behavioural array in this directory.
#   sim/run_gls.sh [ACLK_DLY_NS]      about 90 minutes on one core; needs iverilog (OSS_CAD_BIN names its directory if not on PATH), Python 3 and network access the first time (cell models)
# Writes sim/work/ (git-ignored). Exit 0 iff the pad check and the functional test print PASSED.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export NL_DIR="$HERE/../verilog/gl" STUB_DIR="$HERE/../verilog/gl" SCALE_DIR="$HERE" GLS_OUT="${GLS_OUT:-$HERE/work}"
exec "$HERE/gls_chip.sh" "$HERE/.." "${1:-0}"
