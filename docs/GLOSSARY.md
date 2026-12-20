# Glossary

Terms used in this repository, in alphabetical order. Each entry says what the word means here.

**Accumulator.** A register that holds a running sum. Each multiply unit in the array has one, 24 bits wide and signed. It wraps around on overflow.

**Antenna check.** A rule against long metal wires that can damage a transistor gate during manufacturing.

**ASIC.** A chip made for one purpose, as opposed to a general-purpose processor or an FPGA.

**Bring-up.** The first power-on and testing of a fabricated chip. See [bringup/bring-up.md](../bringup/bring-up.md).

**BEOL / FEOL.** Back end of line: the metal wiring layers. Front end of line: the transistor layers. The foundry runs separate rule checks on each.

**Clock skew.** The same clock edge arriving at different times at different flip-flops. Large skew breaks timing.

**Command port.** The chip's input: a clock, a "command valid" pin, 3 command bits and 8 data bits. One command or data byte is accepted per clock.

**CVC.** A voltage-level checker for circuits. The OEB check uses it to find out what level each pad's control signals sit at.

**DRC.** Design rule check. Tests the layout against the geometric rules the factory requires (minimum widths, spacings, and so on).

**Electromigration (EM).** Metal wires wearing out because too much current flows through them.

**GDS / GDSII.** The file format for chip layouts: polygons on numbered layers. It is the file a foundry prints from.

**GEMM.** General matrix multiply: C = A x B.

**Gate-level netlist.** A Verilog file listing the standard cells of the chip and the wires between them.

**GPIO.** A general-purpose input/output pad. The frame has 63. This design uses 23 of them for signals.

**Hold / setup.** Timing rules for a flip-flop. Setup: data must arrive before the next clock edge. Slowing the clock fixes a setup violation. Hold: data must stay stable for a short time after the edge. If the clock reaches a flip-flop late, new data can overrun the old value. That is a hold violation, and slowing the clock does not fix it.

**int8.** A signed 8-bit integer, -128 to 127.

**IR drop.** Voltage lost along a power wire (current times resistance). Cells at the far end of the wire see a lower supply voltage.

**Lane.** On this chip, a shift register that holds K = 32 bytes: one row of matrix A or one column of matrix B. There are 123 lanes (47 + 76).

**LVS.** Layout versus schematic. A tool extracts the circuit from the layout and compares it with the netlist. Netgen is the tool used here.

**MAC.** Multiply-accumulate: multiply two numbers and add the product to a running sum.

**Macro.** A pre-built block placed as one unit. This layout has the array and three "wing" macros along its edges.

**met1 to met5, via.** The five metal wiring layers of sky130, and the cuts (vias) that connect one layer to the next.

**OEB.** Output-enable-bar, the signal that switches a pad's output driver on or off. The OEB check confirms that every unused pad is configured to a safe state.

**OpenFrame / Double-Wide OpenFrame.** ChipFoundry's standard padframe: a ring of pads and power around an empty area for your design. Double-Wide has 63 pads and a 6,754.63 x 4,766.63 µm user area (about 32 mm2).

**Output-stationary.** A dataflow where each multiply unit keeps its own result and the inputs stream past it.

**PDK / sky130.** Process design kit. sky130 is SkyWater's open 130 nm process.

**PDN.** Power distribution network: the rings, straps and vias that carry power across the chip.

**PE.** Processing element: one multiply-accumulate unit of the array. There are 47 x 76 = 3,572.

**Precheck (cf-precheck).** ChipFoundry's automatic acceptance test for a submitted layout.

**Quantisation.** Converting floating-point numbers to int8 by choosing a scale factor.

**RTL.** Register-transfer level: the Verilog description of a circuit before it is turned into gates.

**Shuttle.** A wafer run shared by many projects, which splits the cost.

**Signoff.** The set of checks a design must pass before it is sent to be made.

**STA.** Static timing analysis: checks every signal path against the clock without simulating.

**Strap / ring.** Wide metal lines that carry power. A ring runs around the die. Straps run across the array.

**Systolic array.** A grid of identical units in which data moves from neighbour to neighbour on every clock.

**Tap cell.** A cell that connects the chip's well and substrate to the supply. Without it a cell can latch up or float.

**Tapeout.** Sending the final layout to the foundry.

**Tie cell.** A cell that outputs a constant 0 or 1. This design uses 126 of them to set each pad's configuration.

**User wrapper / user area.** The part of the frame where your own design goes. The wrapper module name is fixed by the frame.

**XOR check.** Compares the submitted layout with ChipFoundry's reference frame and reports any difference.
