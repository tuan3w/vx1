# The chip: specifications and use

The chip multiplies int8 matrices. It has 3,572 multiply-accumulate units in a 47 x 76 grid and is controlled through 23 signal pins. A host sends matrix bytes one per clock, starts the computation, and reads back 24-bit results.

Terms such as PE, lane and LVS are explained in the [glossary](docs/GLOSSARY.md). Test results are in [SUBMISSION.md](SUBMISSION.md).

## What it computes

Given an int8 matrix A (up to 47 rows) and an int8 matrix B (up to 76 columns), the chip computes C = A x B. Each element of C is a sum of products and is held as a signed 24-bit number.

The grid is a systolic array. Row i of the grid receives row i of A, column j receives column j of B, and the unit at position (i, j) accumulates the products that make up C[i][j]. Each unit keeps its own result (output-stationary), so reading the answer means shifting the 47 rows out one at a time.

Operands do not sit on the chip. There are 123 lanes (47 for A, 76 for B), each a shift register that holds K = 32 bytes. A longer reduction is split into chunks of 32. The chunks are loaded and run in turn, and the results add up in the accumulators.

```
host --8-bit command + data, 1 byte per clock--> 23 pins --> 123 lanes --> 47 x 76 grid of MAC units
  ^                                                                              |
  +--------------- 3 bytes per result (24-bit) on dout pins <---- READ <---------+
```

## Specifications

| | |
|---|---|
| Process | SkyWater sky130A |
| Frame | ChipFoundry [Double-Wide OpenFrame](https://platform.chipfoundry.io/marketplace/item/openframe-double-wide), wrapper `double_wide_openframe_project_wrapper` |
| User area | 6,754.63 x 4,766.63 µm (32.20 mm2) |
| Array | 6,248.18 x 4,245.92 µm (26.53 mm2, 82.4 % of the user area) |
| Macros | the array `sa_array`, plus three macros along its west, north and south edges that hold the lanes and the output serialiser |
| Wrapper logic | 33,320 enable flip-flops in the three side macros; no SRAM; no clock gating |
| Cell | signed int8 x signed int8, 16-bit product, 24-bit signed accumulator, one MAC per clock |
| Peak | 3,572 MAC per clock (7,144 operations) |
| Signal pins | 23 of the frame's 63 GPIOs, plus the reset pad |
| Supply | 1.8 V through one `vccd1` pad and one `vssd1` pad on the east edge. The other 1.8 V pads are left unconnected. |
| Tie cells | 126 constant-output cells set the configuration of the 63 pads (40 unused pads are disabled) |

## Pins

Bit order matters when wiring a bench. A bus bit `x[k]` is bit k, with k = 0 the least significant.

| signal | pad |
|---|---|
| `clk` | `gpio_in[48]` |
| `cmd_valid` | `gpio_in[47]` |
| `cmd[k]`, k = 0..2 | `gpio_in[46 - k]` (`cmd[2]` is pad 44, `cmd[0]` is pad 46) |
| `din[k]`, k = 0..7 | `gpio_in[43 - k]` (`din[7]` is pad 36, `din[0]` is pad 43) |
| `dout[k]`, k = 0..7 | `gpio_out[49 + k]` (`dout[0]` is pad 49, `dout[7]` is pad 56) |
| `dout_valid` | `gpio_out[57]` |
| `busy` | `gpio_out[58]` |
| reset | the frame's `resetb` pad (active low) |

These follow from the port connections in `verilog/gl/double_wide_openframe_project_wrapper.v`, where a concatenation lists the most significant bit first.

## Commands

On each clock with `cmd_valid` high and `busy` low, the chip accepts one command (`cmd`) and one data byte (`din`).

| command | code | effect |
|---|---|---|
| NOP | 0 | nothing |
| PTR_RST | 1 | set the load pointer to lane 0, byte 0 |
| LOAD_A | 2 | `din` is the next byte of A. Lane 0 takes bytes 0 to 31, then lane 1, and so on. |
| LOAD_W | 3 | `din` is the next byte of B, in the same order. Lane j holds column j of B. |
| RUN | 4 | multiply and accumulate the loaded chunk. Busy for 157 clocks. RUN empties every lane. |
| READ | 5 | output the bottom row of the grid: 76 values of 3 bytes each, little endian, column 0 first (228 bytes). Then every row moves down one place and the top row is filled with zero. Busy for 230 clocks. |
| CLEAR | 6 | set every accumulator to zero |

After reset the chip is busy for 125 clocks. Every RUN needs all 123 lanes loaded since the previous RUN, because the lane registers are not reset and RUN empties them. 47 READs empty a 47-row tile. A worked example is in [bringup/bring-up.md](bringup/bring-up.md).

## Speed

The array could do 3,572 MAC per clock, but data enters at one byte per clock. Producing one 47 x 76 tile of C with inner dimension 1,024 takes 141,850 clocks: 126,016 to load operands, 5,024 to run and 10,810 to read. That is 25.8 MAC per clock, 0.72 % of the peak.

| clock | peak | sustained at inner dimension 1,024 |
|---|---|---|
| 50 MHz | 178.6 GMAC/s | 1.29 GMAC/s |
| 25 MHz | 89.3 GMAC/s | 0.64 GMAC/s |
| 6.6 MHz | 23.6 GMAC/s | 0.17 GMAC/s |

These are arithmetic from the cycle counts, not measurements. 50 MHz is the clock the design was timed against. The power wiring limits the real clock to about 6.6 to 25 MHz (see [SUBMISSION.md](SUBMISSION.md), limit 1), so 0.17 GMAC/s is the realistic figure for typical data.

## Possible uses

- A test layout for open-source chip tools. It has 3,572 identical cells, three macros, 126 tie cells, 30 clock-tree cells and 2,812 connections between the array and its side macros, and it passes the foundry's automatic checks. A router, timing tool, power-grid tool or LVS script can be run against it.
- A record of a bug class the foundry checks missed. An earlier build passed all 12 checks and the output-enable check while its tie cells had no power. [SUBMISSION.md](SUBMISSION.md) describes it, and `signoff/power/pdn_audit.txt` is the audit that now catches it.
- A small design to study. The cell is one multiplier and one adder, the wrapper has six commands, and the [host tools](host/README.md) model the chip exactly and run a neural network and a transformer on it.
- A first measurement target. If the chip is fabricated, its pad current rating, GPIO toggle rate, leakage and current per MAC would be measured for the first time. None is known now.

## Limits

- Speed. At 6.6 to 25 MHz the sustained rate is 0.17 to 0.64 GMAC/s, far below any current GPU.
- Size. The original project concept was a 7,520-cell array on a 55 mm2 die with a RISC-V core. No shuttle slot holds it, so this is the 3,572-cell array that fits the Double-Wide slot. The repository name `vx1` is that project's codename.
- Status. No chip has been made. ChipFoundry documents a Double-Wide submission flow (see SUBMISSION.md, The shuttle). No submission has been made.
