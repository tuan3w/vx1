#!/usr/bin/env bash
# Gate-level simulation of the ASSEMBLED chip: the top netlist (macros, clock tree, tie cells, pad pins) around the behavioural array, driven through
# the pad pins by tb_sa_wrap.v (two K-chunks accumulated, drained, cleared, a second tile, 47 x 76 x K=32 against a behavioural matrix product).
#   gls_chip.sh FEED_DIR [ACLK_DLY_NS]     exits 0 iff the pad check and the functional test print PASSED
# Inputs (defaults for a build directory; the public package sets all three, see sim/run_gls.sh):
#   NL_DIR     the top and macro netlists (default FEED_DIR/gls, the chip_nets.py netlist output)
#   STUB_DIR   dw_vccd1_connection.v and dw_vssd1_connection.v (default FEED_DIR/proj/verilog/gl)
#   SCALE_DIR  sa_array.v and sa_pe.v, the RTL of the array (default tools/scale of this repo)
# Cells: sky130_fd_sc_hd functional models with power pins, unit delay 0.3 ns per cell. Work dir: GLS_OUT (default FEED_DIR/gls_sim).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
FEED="$(realpath "$1")"; DLY="${2:-0}"
NL_DIR="${NL_DIR:-$FEED/gls}"; STUB_DIR="${STUB_DIR:-$FEED/proj/verilog/gl}"; SCALE_DIR="${SCALE_DIR:-$ROOT/tools/scale}"
OUT="${GLS_OUT:-$FEED/gls_sim}"; mkdir -p "$OUT"
[ -z "${OSS_CAD_BIN:-}" ] || export PATH="$OSS_CAD_BIN:$PATH"   # directory with iverilog and vvp, if they are not on PATH already
# fill / tap / decap cells carry no logic and the layout netlist writes them with a trailing comma iverilog rejects: drop them
mkdir -p "$OUT/nl"; NL=()
for f in double_wide_openframe_project_wrapper sa_wrap_west sa_wrap_north sa_wrap_south; do
  grep -Ev '^ sky130_fd_sc_hd__(fill|tapvpwrvgnd|decap)[a-z0-9_]* ' "$NL_DIR/$f.v" > "$OUT/nl/$f.v"; NL+=("$OUT/nl/$f.v")
done
python3 "$HERE/gls_prep_top.py" "$OUT/nl/double_wide_openframe_project_wrapper.v" "$OUT/nl/top.v"; mv "$OUT/nl/top.v" "$OUT/nl/double_wide_openframe_project_wrapper.v"
[ -z "${MODELS_CACHE:-}" ] || { mkdir -p "$OUT/models"; cp -r --update=none "$MODELS_CACHE/raw" "$OUT/models/"; }   # skip the network fetch
python3 "$HERE/fetch_cell_models.py" "$OUT/models" "${NL[@]}" > /dev/null
sed 's/^module sa_array /module sa_array_core /' "$SCALE_DIR/sa_array.v" > "$OUT/sa_array_core.v"
cp "$HERE/sa_array_pg.v.in" "$OUT/sa_array_pg.v"
# MUTATE_SED: a sed program applied to the top netlist (the mutation proof of this gate: tests/ and docs/notes/2026-12-20-assembled-chip-gls.md)
[ -z "${MUTATE_SED:-}" ] || sed -i "$MUTATE_SED" "$OUT/nl/double_wide_openframe_project_wrapper.v"
INC=(); for d in "$OUT"/models/raw/cells/*/; do INC+=(-I "$d"); done
iverilog -g2005 "${INC[@]}" -DFUNCTIONAL -DUSE_POWER_PINS "-DACLK_DLY_NS=$DLY" '-DUNIT_DELAY=#0.3' -s tb_sa_wrap -P tb_sa_wrap.R=47 -P tb_sa_wrap.C=76 -P tb_sa_wrap.K=32 \
  -o "$OUT/gls.vvp" \
  "$HERE/tb_sa_wrap.v" "$HERE/sa_wrap_chip.v" "${NL[@]}" "$OUT/sa_array_pg.v" "$OUT/sa_array_core.v" "$SCALE_DIR/sa_pe.v" "$OUT/models/cells.v" \
  "$STUB_DIR/dw_vccd1_connection.v" "$STUB_DIR/dw_vssd1_connection.v"
iverilog -g2005 "${INC[@]}" -DFUNCTIONAL -DUSE_POWER_PINS "-DACLK_DLY_NS=$DLY" '-DUNIT_DELAY=#0.3' -s tb_chip_pads -o "$OUT/pads.vvp" "$HERE/tb_chip_pads.v" "${NL[@]}" "$OUT/sa_array_pg.v" "$OUT/sa_array_core.v" \
  "$SCALE_DIR/sa_pe.v" "$OUT/models/cells.v" "$STUB_DIR/dw_vccd1_connection.v" "$STUB_DIR/dw_vssd1_connection.v"
vvp "$OUT/pads.vvp" | tee "$OUT/pads.log" | grep -E "pad |PADS"; grep -q '^PADS PASSED' "$OUT/pads.log"
( cd "$OUT" && time vvp gls.vvp ${GLS_PLUSARGS:-} ) | tee "$OUT/gls.log" | tail -5
grep -q '^PASSED' "$OUT/gls.log"
