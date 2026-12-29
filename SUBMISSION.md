# Evidence and limits

This file lists what was checked on the GDS in this repository, where each result is, how to check it yourself, and what is still open. Terms are explained in the [glossary](docs/GLOSSARY.md).

The layout passes ChipFoundry's automatic acceptance checks. No chip has been made from it. These checks do not time the design. As drawn, it has a hold violation in the weight-load path, which the host has to work around, and the power wiring limits the clock to about 6.6 to 25 MHz. The limits start at [Known limits](#known-limits).

## The layout file

| | |
|---|---|
| File | `gds/double_wide_openframe_project_wrapper.gds.gz` |
| sha256 of the unzipped file | `99e3c3ede2c29db828ba5a38096c7cc8ac7452a1e14052b9fa307eb48ae5718f` |
| Size unzipped | 121,604,860 bytes |
| Top cell | `double_wide_openframe_project_wrapper`, the user wrapper of ChipFoundry's Double-Wide OpenFrame, 6,754.63 x 4,766.63 µm |
| Contents | one array macro, three side macros, 126 tie cells, 30 clock-tree cells and 156 tap cells |

Tools used for the foundry checks: [cf-precheck](https://github.com/chipfoundry/cf-precheck) at commit `053b6d2`, KLayout 0.30.14, Magic 8.3.465, rule-deck release 2026.11.05. The golden frame was [chipfoundry/double_wide_openframe](https://github.com/chipfoundry/double_wide_openframe) at commit `c7d2880`. The checks were run as `cf-precheck -i <project> -p <sky130A> -c <frame checkout> -o <out>`, with the LVS and OEB checks run separately.

## Results

| check | result | files |
|---|---|---|
| cf-precheck, 12 layout checks | No violations. The log lists 12 checks and has no error or warning line. All 7 reports contain no items. The XOR check reports 0 differences. The longest check, BEOL, took 1,622 s. | `signoff/precheck/` |
| LVS (layout against netlist) | Netgen reports "Circuits match uniquely". | `signoff/lvs/` |
| OEB (unused pads disabled) | 63 pad rows and no error line. 40 warnings, "missing analog connection", on the 40 unused pads. | `signoff/oeb/` |
| Power connectivity audit | 296 array straps, 312 power stacks (126 tie cells and 30 clock cells), 126 tie cells, 30 clock cells and 3 west supply feeds: 0 problems in each. The supply names `vccd1` and `vssd1` survive Magic's extraction. | `signoff/power/pdn_audit.txt` |
| Gate-level simulation of the assembled chip | The top netlist (3 macros, 30 clock-tree cells, 126 ties) around a behavioural array, driven through the pad pins at 0.3 ns per cell. The pad check passed: 13 input pads enabled, 10 output pads driving. Two random 47 x 76 tiles (two K-chunks each) matched a matrix product with 0 mismatches. The run is 541.75 µs of simulated time. | `signoff/gls/`, `sim/` |
| Command model against RTL | The Python model reproduces every output byte of the recorded RTL simulation. | `host/replay_vectors.py` |
| Bring-up vectors on the gates | The 8 tests of `bringup/bring-up-vectors.json` give the RTL's bytes on the shipped netlists, with a behavioural array and zero delays. Random command streams agreed with the Python model. Run on 2026-12-29 with Verilator; the harness is not in this repository. | |
| Flat timing analysis | **Fails hold.** See limit 1. | `signoff/timing/flat_hold.txt` |

Notes on these results:

- The precheck prints a summary table of 12 PASS lines on the console. That table was not saved. The log and the reports are what this repository has.
- The LVS treats the array macro as a black box. Its log says "sa_array contains no devices", so the 3,572 cells inside the array were not compared in this run. They were compared in a separate hierarchical LVS during the array build, which is not in this repository. The LVS run also logs the warning `ERC check failed (stat=4)`. The precheck does not count it as a failure.
- The power audit prints counts only. It checks that every array strap has a via to the supply ring at both ends, that every power stack of a tie cell or clock cell is electrically connected to the ring or a bar, that no tie-cell output is connected to a supply net, that each west supply feed lands on its ring leg, and, with Magic on a reduced copy of the GDS, that the extracted top-level ports keep `vccd1` and `vssd1`. The tool is not in this repository, so the audit cannot be re-run here.
- The gate-level run uses a unit delay of 0.3 ns for every cell and no extracted wire delays. The array is the behavioural RTL, which has none of the array's own clock tree. The run shows that the pad map, the three macros, the clock-tree cells, the reset path and the tie cells work together as a design. It says nothing about timing. A sweep that delayed the array's clock gave 0 mismatches at 0, 2 and 4 ns and all outputs x at 6 and 8 ns. That window is in unit-delay units and was run in the design's build directory. Its logs are not in this repository.
- Four broken copies of the top netlist were each caught by the same run at the first read: two swapped din bits on the west macro, two swapped dout bits on the south macro, two swapped cmd bits on the north macro, and one south clock pin tied low.
- The IR-drop figures in `signoff/power/pdn_asbuilt.txt` are computed from the extracted power network and an assumed uniform load. They are not measurements.

## Check it yourself

From the repository root, with Python 3.8 or later and numpy (`pip install numpy`; add `pip install klayout` for the last check):

```sh
python3 verify_package.py
(cd gds && gunzip -kf *.gz && sha256sum -c SHA256SUMS)    # on macOS: shasum -a 256 -c SHA256SUMS
```

To repeat the gate-level simulation (about 90 minutes on one core, needs iverilog and network access the first time to fetch the cell models):

```sh
sim/run_gls.sh && python3 sim/evidence.py
```

`verify_package.py` runs 9 checks, each printing PASS, FAIL or SKIP. A SKIP means the check could not run and proves nothing.

1. The unzipped GDS and the `.gz` match `gds/SHA256SUMS`.
2. The SHA-1 that cf-precheck logged for its input equals the SHA-1 of this GDS, so the checks ran on this exact file.
3. The precheck log lists 12 checks and has no error or warning, XOR differences are 0, and all 7 reports have no items.
4. The Netgen log says the circuits match uniquely.
5. The OEB report has 63 pad rows and no error line.
6. The top netlist has the `vccd1` and `vssd1` ports, 126 tie cells and 30 clock-tree cells.
7. The command model reproduces the recorded RTL output (needs numpy).
8. The GDS has one top cell, one array, three side macros, 126 ties, 30 clock-tree cells, 156 taps and a 6,754.63 x 4,766.63 µm user box (needs klayout).
9. `signoff/gls/gls.log` names the SHA-256 of the four netlists in `verilog/gl/` and shows the pad check and the two-tile gate-level test passing with no mismatch.

The script reads text and hashes. It does not re-run the foundry checks, which need cf-precheck, KLayout, Magic and the sky130 PDK. Its own tests corrupt a copy of the package in 14 ways and confirm each is caught, including one flipped bit in the GDS.

## Why there is a separate power check

The foundry checks can pass on a die with no working power. An earlier build did. Its 126 tie cells had no via cuts in their power stacks, so their supply floated. Of 148 VSS and 148 VDD array straps, 88 and 147 had no via to the ring or bars. A float comparison in the build script had silently skipped every via whose overlap was exactly 1.6 µm. Only the precheck's LVS caught it. A second build fixed that and then joined the VDD net to a tie-cell output through one routed metal strip, and left 98 n-wells and 96 substrate contacts unconnected. Both defects are fixed in this layout. The audit fails the earlier builds (252 of 252 stacks and 471 of 592 strap ends for the first, one fused net and 194 tap gaps for the second) and passes this one. Those builds are not in this repository.

A third defect showed no failure. When more pad names were tied to the supply ring, Magic named the ring net after one of them, CVC found no net called `vccd1`, and the OEB check printed its header with no rows and no error line. `verify_package.py` requires the 63 rows. In this layout only the three `vccd2` ports are tied, and a `vccd1` pin on the top metal layer keeps both names. A fourth build passed 11 of 12 precheck checks and failed BEOL rule `m3.2` by 0.08 µm at one tie-cell power pad next to a routed wire. The router now treats those pads as obstacles.

## Known limits

1. **Hold is violated on the weight lane pointer.** Each side macro has one clock pin per 8 lanes and was hardened as if all its pins got the clock at the same time. The chip's clock tree delivers them up to 3 ns apart. In the north macro the controller, on the first pin, drives copies of the lane pointer clocked by later pins, so a copy can capture the new value one cycle early. At the typical corner, without margins, 14 flip-flops fail, by up to 0.53 ns; those that matter select weight columns 64 to 75. With margins (0.25 ns uncertainty, 5 % derates) 728 flip-flops fail, by up to 1.02 ns: pointer copies down to column 16, a few paths between weight segments, and array outputs into the south macro. Hold does not depend on the clock period. The command order in [CHIP.md](CHIP.md#loading-this-die) keeps the failing pointer transition away from any weight write, and was checked in RTL with arbitrary pointer bits arriving early. It does not cover the paths that fail only with margins, and nothing covers the fast and slow corners, which were not analysed. The layout fix (harden the north macro with the real clock arrivals, or add a half-cycle register on the pointer, then run every check again) has not been done.
2. **Input pins need hold time.** The side macros are clocked about 7 to 11 ns after the clock pad. `cmd_valid`, `cmd`, `din` and reset must be stable from 3.5 ns before to 11.0 ns after a rising edge (typical corner, with margins). The earlier timing analysis gave these pins no input delay, so it never checked them. Setup between flip-flops passes at 25 ns with 6.9 ns to spare.
3. Power limits the clock to about 6.6 to 25 MHz. The array is fed through the east VDD and VSS pad pair and, for VDD only, through the three `vccd2` ports on the west edge. At 0.30 A the extracted network drops 167 mV on VDD and 167 mV on VSS. A 100 mV drop allows about 0.18 A on each net. At the current estimates of the design flow that is roughly 25 MHz with static data (7 mA per MHz from the clock alone) and 6.6 MHz at a switching activity of 0.1 (27 mA per MHz). The previous build, with the east pair only, allowed 0.07 A on VDD. VSS has no second path: the `vssd2` ports would carry about 10 mA of 300 mA, and tying `vccd` or `vssd` to the ring renamed the supply nets so that the OEB check could not run. The board must connect `vccd2` to the same 1.8 V as `vccd1`, or leave it open, because the ports are one net inside the user area. The frame's own use of `vccd2` was not checked. The pad cells and bond wires may limit current sooner, and their ratings are in no document read.
4. The gate-level simulation in `signoff/gls/` uses unit cell delays, not extracted delays, and a behavioural array. The array netlist is not shipped, so the array's own gates were not simulated inside the chip. Unit delays did not show the violation of limit 1.
5. Antenna and Magic DRC are open. Magic DRC is optional in cf-precheck. On an earlier build it reported 494 markers of one rule (`Via1 width < 0.26um`) at 74 via1 stacks in the tie bands. It was not run on this GDS. Whether those markers are violations or a Magic artefact is undecided. The metal-density rule `m*.pd.1` is a recommended rule that the foundry deck does not check.
6. The array has 3,572 cells. The original concept has 7,520.
7. The netlist `verilog/gl/double_wide_openframe_project_wrapper.v` lists its 126 tie-cell blocks in the order the layout extraction reports them. The contents are the generator's output, with the same 1,376 lines in a different order. Netgen pairs identical cells by position, and this order is what makes the LVS match. If the GDS changes, the order must be regenerated and the LVS run again.
8. The checks passed on deck release 2026.11.05. A newer release at submission time is not covered.
9. Nothing has been measured on silicon. [bringup/bring-up.md](bringup/bring-up.md) is a test plan, and its golden vectors come from RTL simulation.
10. The Double-Wide template's own checklist also asks for `cf verify --all` and `cf verify --all --sim gl` (chip-level simulation through the frame's pad models), and describes the wrapper as containing no standard cells. This wrapper holds 156 tap cells, 126 tie cells and 30 clock-tree cells, and the cf verify flow was not run. The precheck, which is the acceptance test, passes.

## The shuttle

ChipFoundry's [Double-Wide OpenFrame](https://platform.chipfoundry.io/marketplace/item/openframe-double-wide) page, read on 2026-12-19, is marked "Coming Soon" with certification "CF Certified". It describes the flow this package fits: build the user wrapper at the fixed footprint, run the precheck against the padframe, and ChipFoundry cell-swaps the hardened GDS into the frame. Its datasheet figures (user area, 63 GPIOs) match this layout. The page does not say whether Double-Wide submissions are open for a given shuttle.

On 2026-12-20 ChipFoundry's knowledge base had an article, "How to use Double-Wide OpenFrame" (the template is [chipfoundry/dw_openframe_user_project](https://github.com/chipfoundry/dw_openframe_user_project)), and the "Tapeout Submission Process" article lists `double_wide_openframe_project_wrapper.gds` or `.gds.gz` as an accepted file ("bare die only"). The submission commands are `cf precheck`, then `cf push --submit`. The shuttle status page lists open shuttles through December 2027 and does not say which harnesses each takes. No account was created and nothing was submitted. The hold violation in limit 1 should be fixed before a submission.

The price ($14,950 per chipIgnite tapeout, from earlier research), the account, the fee and the submission procedure are for the submitter to confirm with ChipFoundry. This repository has no submission procedure because none was verified.
