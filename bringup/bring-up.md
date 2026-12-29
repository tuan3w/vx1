# Bench plan for the 47 x 76 array chip

Connect 1.8 V power, a clock, reset, 13 input pins and 10 output pins. Send the command stream described below. Compare the bytes on `dout` with the expected values. The test ladder B0 to B9 runs from a short-circuit check to a full 47 x 76 matrix product.

**Read this first.** The layout has a hold violation in the weight-load path ([SUBMISSION.md](../SUBMISSION.md), limit 1). The command streams in `bring-up-vectors.json` use the plain protocol, so on silicon rungs B4 to B8 may fail, mostly in weight columns 64 to 75. After B3, run the same products in the hold-safe order (see [Hold-safe streams](#hold-safe-streams)). The plain streams remain useful to confirm the defect.

Nothing in this package has been measured on silicon. The cycle counts, the expected bytes and the fault signatures come from RTL simulation of the die, recorded in `bring-up-vectors.json`. The gate-level netlists give the same bytes for them in simulation without delays (see `../SUBMISSION.md`). Pad current, VDDIO level, leakage and the maximum GPIO toggle rate are unknown.

## What you need

| item | requirement |
|---|---|
| Carrier | The die is bare. This package has no board, bond plan or pad-to-pin map. |
| Power | 1.8 V on `vccd1` and `vssd1`, one pad each on the east edge. The three `vccd2` pads on the west edge are the same net as `vccd1` inside the user area: connect them to the same 1.8 V for the extra current, or leave them open, and never drive them to another voltage. The pads `vccd`, `vssd2` and `vssd` are not connected to the user area. Use a supply with a current limit and a current readout. |
| Clock | One 1.8 V CMOS clock on `gpio_in[48]`, adjustable from 1 kHz up. |
| Reset | The frame's `resetb_l` pad, active low. Hold it low for at least 3 clocks before release. Release it on a falling clock edge. |
| Host | 13 outputs and 10 inputs at 1.8 V. It must drive the command signals and read `dout`. No hardware adapter is provided. |
| Instruments | Logic analyser on `busy`, `dout_valid` and `dout` (the busy windows are the first sign of life). Oscilloscope for supply ripple and clock edges. |

The input pads use a CMOS trip point referenced to VDDIO. The VDDIO level on your carrier sets the logic threshold. The package does not state it (open question 2).

## Pad map

Signals are numbered by bit. The pad is the index into `gpio_in` or `gpio_out` in `verilog/gl/double_wide_openframe_project_wrapper.v`. The wrapper connects `.din({gpio_in[36], ..., gpio_in[43]})` and `.cmd({gpio_in[44], gpio_in[45], gpio_in[46]})`, which list the MSB first. So `din[k]` is `gpio_in[43-k]` and `cmd[k]` is `gpio_in[46-k]`. The output `.dout({gpio_out[56], ..., gpio_out[49]})` is also MSB first, so `dout[k]` is `gpio_out[49+k]`.

| signal bit | pad | | signal bit | pad |
|---|---|---|---|---|
| `din[7]` | `gpio_in[36]` | | `dout[0]` | `gpio_out[49]` |
| `din[6]` | `gpio_in[37]` | | `dout[1]` | `gpio_out[50]` |
| `din[5]` | `gpio_in[38]` | | `dout[2]` | `gpio_out[51]` |
| `din[4]` | `gpio_in[39]` | | `dout[3]` | `gpio_out[52]` |
| `din[3]` | `gpio_in[40]` | | `dout[4]` | `gpio_out[53]` |
| `din[2]` | `gpio_in[41]` | | `dout[5]` | `gpio_out[54]` |
| `din[1]` | `gpio_in[42]` | | `dout[6]` | `gpio_out[55]` |
| `din[0]` | `gpio_in[43]` | | `dout[7]` | `gpio_out[56]` |
| `cmd[2]` | `gpio_in[44]` | | `dout_valid` | `gpio_out[57]` |
| `cmd[1]` | `gpio_in[45]` | | `busy` | `gpio_out[58]` |
| `cmd[0]` | `gpio_in[46]` | | `rst_n` | `resetb_l` (frame pad) |
| `cmd_valid` | `gpio_in[47]` | | `clk` | `gpio_in[48]` |

Pad configuration, from `signoff/oeb/cvc.oeb.report` (63 pads analysed, 0 errors):

- The 13 input pads (36 to 48) are mode `USER_STD_INPUT_NOPULL`: input enabled, no pull, CMOS trip, fast slew.
- The 10 output pads (49 to 58) are mode `USER_STD_OUTPUT`: strong push-pull, output enabled.
- The other 40 GPIOs (0 to 35 and 59 to 62) have input and output disabled. Leave them unconnected. The report prints a warning on each of them about a missing analog connection. These are warnings, not errors.

## Command protocol

**Change `cmd_valid`, `cmd` and `din` on the falling clock edge, with a clock of 25 MHz or less.** They must be stable from 3.5 ns before to 11.0 ns after each rising edge ([CHIP.md](../CHIP.md#signal-timing)). Sample `dout`, `dout_valid` and `busy` on the rising edge.

On each rising `clk` edge where `cmd_valid` is 1, the chip samples `cmd[2:0]` and `din[7:0]` as one command. The chip ignores commands while `busy` is high. A command cycle takes 1 clock.

| `cmd` | name | effect |
|---|---|---|
| 0 | NOP | nothing |
| 1 | PTR_RST | set the lane pointer to lane 0, byte 0 |
| 2 | LOAD_A | store `din` in the next activation-lane byte |
| 3 | LOAD_W | store `din` in the next weight-lane byte |
| 4 | RUN | multiply-accumulate all lanes into the 47 x 76 accumulators |
| 5 | READ | send the bottom accumulator row on `dout`, then move the rows down |
| 6 | CLEAR | set all accumulators to 0 |

The array has 47 rows and 76 columns. Each of the 47 activation lanes (one per array row) and 76 weight lanes (one per array column) holds K = 32 bytes. For element (i, j) the chip computes the sum over k of A[i][k] x B[k][j], with signed int8 inputs and a signed 24-bit accumulator that wraps without saturating.

Rules to follow:

- **Load all 123 lanes before every RUN.** The lane registers are not reset, and a RUN consumes the lanes (they hold zeros afterwards). Pad unused lanes and unused k positions with zero bytes. One full load is 3,936 bytes.
- After reset release the chip is busy for 125 clocks while it clears the array. Hold reset low for at least 3 clocks first.
- LOAD_A bytes go to lane 0 first, k = 0 to 31, then lane 1, and so on. Send PTR_RST, then LOAD_W the same way, column 0 first.
- READ returns array row 46 (the bottom row) first. Each READ moves every row down by one and feeds row 0 with zeros, so 47 READs drain a full tile. One READ is 228 bytes: 76 elements of 3 bytes, column 0 first, signed 24-bit little endian.
- Busy windows (RTL simulation, full size): 125 clocks after reset, 157 after RUN, 230 after READ, 0 after CLEAR. The count starts at the clock after the command. `dout_valid` marks the valid `dout` bytes. The last byte of each READ appears on the first clock with `busy` low, so keep sampling until you have 228 bytes. The delay of the pad cells and the board is unknown (open question 4).

### Worked example

Compute C = A x B for A = [[1, 2], [3, -4]] and B = [[5, 6], [7, 8]]. The result is C = [[19, 22], [-13, -14]]. Place the product in the bottom-left corner: A in rows 45 and 46, B in columns 0 and 1, k = 0 and 1.

This example uses the hold-safe order. Activation bytes are one step late against weight bytes, behind a zero byte.

1. Reset, wait 125 clocks. Send CLEAR.
2. PTR_RST. For each of the 76 weight lanes send 31 LOAD_W bytes and then one LOAD_A with byte `00`. Lane 0 carries `05 07` then 29 zeros. Lane 1 carries `06 08` then 29 zeros. Lanes 2 to 75 carry zeros.
3. PTR_RST. Send 1,504 LOAD_A commands (47 lanes x 32 bytes). Lane 45 carries `00 01 02` then 29 zeros. Lane 46 carries `00 03 FC` then 29 zeros. Lanes 0 to 44 carry zeros.
4. RUN. Wait for `busy` to fall (157 clocks).
5. READ. The chip returns 228 bytes for row 46. The first six are `F3 FF FF F2 FF FF`: -13 and -14. The other 222 bytes are `00`.
6. Wait for `busy`, then READ again. The first six bytes are `13 00 00 16 00 00`: 19 and 22.

It is 3,939 commands from the first PTR_RST to RUN, plus CLEAR and 2 READs.

## Getting the full command stream

`bring-up-vectors.json` holds the inputs and expected outputs of 8 tests. The recorded stimulus has 90,933 entries: 90,923 command cycles plus 10 reset and marker entries. `stim_ops(doc)` in `host/replay_vectors.py` rebuilds it as `(op, cmd, din)` triples. `op` 0 is one command cycle and `op` 1 is a command followed by a wait for `busy` to fall. `op` 2 changes no pin: with `cmd` = t+1 it marks the start of test t. `op` 3 releases reset, and occurs once: keep reset low from power-on until then.

```python
import json, sys
sys.path.insert(0, "host")
import replay_vectors
doc = json.load(open("bringup/bring-up-vectors.json"))
ops = replay_vectors.stim_ops(doc)
```

### Hold-safe streams

For silicon, take the operands of a test and let the driver make the commands. Subclass `vx1.Chip` and record each `cmd(op, din)` call (`replay_vectors._Rec` does this), then call `matmul(A, B)`:

```python
chip = replay_vectors._Rec()          # 47 x 76 x 32
C = chip.matmul(A, B)                 # hold-safe by default; C equals A @ B
commands = chip.log                   # (cmd, din) pairs, for your host
expected_dout = bytes(chip.outs)      # what the die should send
```

Send CLEAR first. Wait for `busy` to fall after each RUN and READ. The first stream also loads zeros into every lane, which the model needs and the die does not mind. The driver splits long reductions before the accumulators wrap, so test 8 gives 8,388,608 per element this way, not the wrapped value.

You still need a host program that turns these triples into pin levels at your clock rate and captures `dout`.

## Test ladder

Run the rungs in order. Do not continue past a failing rung. Log the supply current at every rung. Test ids refer to `tests[].id` in the JSON.

| rung | step | expected result |
|---|---|---|
| B0 | Supplies off. Measure `vccd1` to `vssd1` and each used pad to `vssd1`. | No short. Each used pad shows a diode drop. |
| B1 | Clock stopped, reset low. Ramp `vccd1` from 0 to 1.8 V with a current limit of 100 mA. | No step or runaway. The clock-stopped current is unknown, so record it. Keep the clock off while the rail is down, because a clock on a pad can bias the ESD diodes and make a dead die look alive. |
| B2 | Clock at 1 MHz, reset low, then release reset. | `busy` goes high for 125 clocks, then low. This shows that the clock, reset and the `busy` pad work. |
| B3 | CLEAR, then 47 READs with no operand loaded (id 1 `clear_read`). | 10,716 bytes, all `00`. |
| B4 | Load all lanes, RUN, 47 READs. Id 2 `passthrough_act` has B[0][j] = 1, so C[i][j] = A[i][0]. Id 3 `passthrough_w` has A[i][0] = 1, so C[i][j] = B[0][j]. | All 3,572 elements equal the expected values. Every row and column value is distinct, so a swapped lane shows. |
| B5 | Id 4 `gemm_4x4x4` in rows 43 to 46 and columns 0 to 3, 4 READs. | 912 bytes match. Rows outside the 4 x 4 block read 0. |
| B6 | Id 5 `gemm_16x16x16`, 16 READs. | 3,648 bytes match. |
| B7 | Id 6 `gemm_47x76x32`, random int8 over the full range, 47 READs. | All 3,572 elements match. The sha256 of the 10,716 bytes equals `dout_sha256` of test 6. |
| B8 | Id 7 `gemm_47x76x64` (2 chunks, no CLEAR between) and id 8 `acc_wrap` (16 chunks of -128 x -128). | Id 7 matches. Every element of id 8 is -8,388,608, which is the 24-bit wrap. |
| B9 | Repeat B7 at 1, 2, 5, 10 and 25 MHz. Log the supply current and the supply droop at the pad at each step. | The first failing frequency. Go above 25 MHz only after the current and droop are measured and the limits below are understood. |

Compare as follows: decode each 3 bytes as little-endian signed 24-bit and compare with `expected_C[read][column]`. Report every mismatching (array row, column, got, want). The per-test `dout_sha256` gives a quick pass or fail. The element list localises a fault.

## Power and clock limits

Start at 1 MHz and do not go above 25 MHz until current and supply droop are measured. The supply limit is in `SUBMISSION.md`, "Known limits", item 3. The timing defect and the input timing are items 1 and 2. A lower clock does not remove the hold violation of item 1. All come from extraction and modelling, not from silicon. No frequency is known to work.

## Fault signatures

The JSON key `fault_signatures` holds three simulated faults. Each is one stuck bit inside the processing element at row 20, column 30 (PE(20,30)), simulated on the stimulus of test 6.

| fault | failing elements (array row, column) | how to read it |
|---|---|---|
| `psum[3]` stuck at 0 | 13 elements in column 30, within rows 1 to 20 | One column. The largest failing row is the PE row. Rows 21 to 46 are clean. |
| `act_out[2]` stuck at 1 | 45 elements in row 20, columns 31 to 75 | One row. The first failing column minus 1 is the PE column. |
| `w_out[5]` stuck at 0 | 26 elements in column 30, rows 21 to 46 | One column, below the PE row. |

A single failing element points to the accumulate path of that PE. A whole row or column of failing values points to an activation lane or a weight lane. Rows count from the top of the array; READ returns row 46 first, so array row = 46 minus the READ index. Faults that depend on the data can hide in tests that do not drive the stuck bit to the other level.

To tell a design bug from a fabrication defect, compare with simulation. A fault that is absent in the RTL results (the JSON) and repeats at one place on the die is a defect candidate. Check a second die before calling it systematic. A failure that changes with frequency, supply or temperature points to the board, the supply or timing.

The chip has no scan chain, BIST, JTAG or debug register. The only observable is the 3 bytes per element of each READ, plus the supply current.

## Open questions

1. Carrier: the board, the bond map of the 23 pads, the reset pad and the supply pads, and who builds it.
2. VDDIO level: 1.8 V or 3.3 V on the carrier. It sets the input threshold and output swing of every pad.
3. Reset: the netlist connects `resetb_l` directly to `rst_n` of the three macros. The frame's own reset conditioning and power-on sequencing relative to `clk` are not in this package.
4. Pad timing: the maximum GPIO toggle rate, and the delays of the pad cells and the board on top of the timing in [CHIP.md](../CHIP.md#signal-timing).
5. Current: the clock-stopped (leakage) current and the clock-running current at 1 MHz. No pad cell or bond-wire current rating is given.
6. Which paths fail on silicon: the violation of SUBMISSION.md limit 1 is a typical-corner analysis. The fast and slow corners were not analysed.
7. Power-up state: the lane registers hold unknown values after power-up. CLEAR plus a full lane load defines them in simulation. No silicon shows that the 125-clock flush after reset clears the array.
8. Yield: the package has no defect model, so how many failing PEs to expect is unknown.
