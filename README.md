# Open-source 47 x 76 int8 systolic array (TPU-style matrix multiplier) for SkyWater sky130

> 3,572 int8 multiply-accumulate units in a 47 x 76 array, as a GDSII layout for SkyWater sky130. It passes ChipFoundry's 12 precheck checks, LVS and OEB, and the assembled netlist passes a gate-level simulation without real delays. **It has a known timing defect**: a hold violation on the path that loads weight columns, which the Python driver avoids by sending 31 bytes per lane instead of 32 ([SUBMISSION.md](SUBMISSION.md), limit 1). It is about 56 times the size of the largest open sky130 systolic array found taped out (8 x 8). No chip has been made, and in the model power limits the clock to about 6.6 to 25 MHz.

## Contents

- [Who this is for](#who-this-is-for)
- [Status](#status)
- [How it compares](#how-it-compares)
- [Model size](#model-size)
- [How it works](#how-it-works)
- [Try it in 5 minutes](#try-it-in-5-minutes)
- [What is in this repository](#what-is-in-this-repository)
- [What is not included](#what-is-not-included)
- [License](#license)

Other pages:

- [CHIP.md](CHIP.md): specifications and pin map
- [SUBMISSION.md](SUBMISSION.md): evidence and limits
- [host/](host/README.md): Python tools
- [bringup/](bringup/bring-up.md): bench test plan

An open-source chip layout, as GDSII, for a matrix-multiply AI accelerator: 3,572 multiply-accumulate units in a 47 x 76 grid, controlled through 8-bit commands on 23 pins. It is drawn on SkyWater's open sky130 process and sized for ChipFoundry's [Double-Wide OpenFrame](https://platform.chipfoundry.io/marketplace/item/openframe-double-wide), a shared-wafer slot with a 6,754.63 x 4,766.63 µm user area. This repository has the layout file, gate-level netlists, the foundry's check reports, and Python tools that model the chip and run a neural network and a transformer on it.

In other words: an RTL-to-GDSII design on SKY130 with an int8 MAC array, an NPU-style engine for matrix multiplication and edge AI inference, for ChipFoundry's chipIgnite shuttles.

At 3,572 units this is about 56 times the size of the largest open sky130 systolic array found that has been taped out (8 x 8, 64 units). [How it compares](#how-it-compares) lists what was found and what the others have that this does not.

![Floorplan to scale: the 47 x 76 array in the middle, the west macro on its left, the north macro above it and the south macro below it](docs/floorplan.svg)

Click an image below to open it at full size and zoom. The images are drawn from `gds/` with KLayout. Layer colours: diffusion green, poly red, li1 purple, met1 blue, met2 orange, met3 cyan, met4 pink, met5 brown.

[![The whole user area, 6,754.63 x 4,766.63 µm, with the four macros outlined](docs/layout-full.png)](docs/layout-full.png)

The whole user area (6400 x 4000 pixels). The black boxes are the west, north and south macros and the array, as in the floorplan. The pink and brown bands at the left, right, top and bottom are the power ring.

[![200 x 125 µm in the middle of the array: the cells of about two processing elements, their power rails and wires](docs/layout-pe.png)](docs/layout-pe.png)

200 x 125 µm from the middle of the array: the cells of two to three processing elements, the horizontal power rails (blue) and the vertical wires between rows (orange).

[![520 x 250 µm at the west edge: the west side macro, the power ring and the start of the array](docs/layout-west-edge.png)](docs/layout-west-edge.png)

520 x 250 µm at the west edge: the power ring (pink and brown, far left), the west side macro (the cell clusters left of centre) and the start of the array on the right.

`python3 docs/render_views.py` redraws the images and the floorplan from the GDS (needs `pip install klayout`).

The repository name `vx1` is the project's codename.

## Who this is for

- Software engineers: run the Python model of the chip and the two example networks. No chip tools needed.
- Chip engineers: check the evidence that the layout passes the foundry's checks, and read the limits.
- Anyone considering a shuttle submission: see what is verified and what is unconfirmed.

## Status

No chip has been made from this layout.

ChipFoundry's automatic acceptance test passes: 12 layout checks, a check that the layout matches the circuit (LVS), and a check that unused pads are disabled (OEB). None of these checks timing. Known limits:

- Hold violation. Timing analysis with the gates of the side macros included (2026-12-29) finds the weight lane pointer arriving too early at some weight lanes: at the typical corner, columns 64 to 75. A slower clock does not help. The driver in `host/` never moves that pointer with a weight byte, which avoids the failing path. Other paths pass at nominal delays but not with the analysis margins, and the fast and slow corners were not analysed. Fixing the layout needs the north macro to be hardened again and every check run again. That has not been done.
- Inputs. The command and data pins must be stable from 3.5 ns before to 11 ns after each rising clock edge. Drive them on the falling edge, at 25 MHz or less.
- Power. The array is fed through the east supply pad pair and, for VDD, three west pads. Extracted IR drop limits the clock to about 6.6 to 25 MHz.
- Clock. A 30-cell clock tree delays the side macros against the array. Setup passes at 25 ns with 6.9 ns to spare (typical corner). Earlier versions of this page said every path had at least 0.4 ns of hold margin: that analysis did not time paths inside the side macros or from the input pads. No silicon has been timed.

[SUBMISSION.md](SUBMISSION.md) has the numbers and lists what was not checked. ChipFoundry's knowledge base describes a Double-Wide submission flow (`cf push` of the wrapper GDS). No submission has been made, and its pages do not say which shuttle takes Double-Wide designs.

## How it compares

A search of GitHub, Tiny Tapeout, the Efabless project list and papers on 2026-12-20 found these open systolic arrays. The search can miss closed or unindexed designs.

| design | array | status |
|---|---|---|
| this layout | 47 x 76 = 3,572 int8 units | layout passes the foundry precheck, no silicon |
| [nanoNPU](https://github.com/Ammar-Wahidi/NPU) (sky130, with SRAM, UART bridge and instruction set) | 8 x 8 = 64 | taped out, silicon expected November 2026 per its README |
| [Tiny Tapeout TPU](https://tinytapeout.com/chips/ttsky25a/tt_um_tpu) (sky130) | 2 x 2 | on a Tiny Tapeout shuttle, 50 MHz target |
| [Essenceia MAC with DFT](https://github.com/Essenceia/Systolic_MAC_with_DFT) (GF180) | 2 x 2 | silicon works, per its README |
| [Gemmini in sky130](https://cfp.riscv-europe.org/media/eu-summit-2026/submissions/ZFMXUE/resources/1w_envelope_riscv_1R3eWmj.pdf) | 8 x 8 to 32 x 32 | synthesis estimates only: 39 mm2 at 8 x 8, over 428 mm2 at 16 x 16 and 32 x 32 |
| Efabless MPW entries ([project list](https://github.com/The-OpenROAD-Project/OpenLane-MPW-CI/blob/main/designs/README.md)) | 2 x 2 and 3 x 3 | submitted to MPW shuttles |

What the others have that this does not: silicon or a nearer tapeout, on-chip memory, and a host interface with an instruction set. This layout has no on-chip memory, so the host resends operands for every product, and the power wiring limits the clock to a few tens of MHz at most.

## Model size

The chip stores no weights. The host sends every operand through the 8-bit port and sends it again for each product, so model size is limited by time per token and not by parameter count. From `host/examples/cost_model.py`, one decoded int8 token with a KV cache:

| model | cycles per token | @ 6.6 MHz | @ 25 MHz |
|---|---|---|---|
| tiny transformer (d=32, 1 layer) | 48,134 | under 0.01 s | under 0.01 s |
| GPT-2 small (d=768, 12 layers, context 128) | 190,559,864 | 28.9 s | 7.62 s |

GPT-2 small takes about 2.2 cycles per non-embedding parameter. At 25 MHz a 10-million-parameter model gives about one token per second. 6.6 MHz and 25 MHz are the model's power-limited clock for random and static data. Nothing has run on silicon.

## How it works

```
host --8-bit command + data, 1 byte per clock--> 23 pins --> 123 lanes --> 47 x 76 grid of MAC units
  ^                                                                              |
  +--------------- 3 bytes per result (24-bit) on dout pins <---- READ <---------+
```

The host loads matrix bytes into 123 on-chip lanes, sends RUN, and reads the results back with READ. Operands are re-sent for every product because the chip stores no weights. [CHIP.md](CHIP.md) has the specifications, pin map and command set.

## Try it in 5 minutes

Needs Python 3.8 or later and numpy (`pip install numpy`). Run from the repository root.

```sh
python3 verify_package.py                      # checks the evidence belongs to the GDS (about 3 s)
python3 host/replay_vectors.py                 # the Python model against recorded RTL simulation
python3 host/examples/mlp_glyphs.py            # a trained neural network on the model
python3 host/examples/transformer_reverse.py   # a trained transformer on the model
```

`verify_package.py` has one check that needs klayout (`pip install klayout`). Without it that check is skipped, which proves nothing. [host/README.md](host/README.md) explains each command and its output.

To check the layout file itself (121 MB unzipped):

```sh
(cd gds && gunzip -kf *.gz && sha256sum -c SHA256SUMS)    # on macOS: shasum -a 256 -c SHA256SUMS
```

## What is in this repository

| path | contents |
|---|---|
| [CHIP.md](CHIP.md) | specifications, pin map, commands, speed, limits |
| [SUBMISSION.md](SUBMISSION.md) | check results, how to verify them, known limits, shuttle status |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | plain definitions of the chip and tool terms used here |
| `gds/` | the layout (gzip) and its checksums |
| `verilog/gl/` | gate-level netlists of the wrapper and macros |
| `lvs/` | the configuration the LVS check used |
| `signoff/` | reports from the foundry checks, the power audit and the gate-level run |
| `sim/` | gate-level simulation of the assembled chip (testbench, array RTL, run script) |
| `bringup/` | a bench test plan and golden test vectors from RTL simulation |
| [host/](host/README.md) | the chip model, a matrix-multiply driver, example networks, a cost model, tests |
| `verify_package.py` | the evidence checker |

## What is not included

The design source (RTL, the build flow, the timing and power-audit tools) is not in this repository. No hardware adapter for driving a board is provided.

## License

Apache-2.0. See [LICENSE](LICENSE).
