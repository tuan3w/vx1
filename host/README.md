# host/: the chip model, a driver and example networks

Python tools that act like the chip's command port. They need Python 3.8 or later and numpy 1.17 or later. Run every command from the repository root.

- `vx1.py`: `Chip`, a model of the command port, and `Chip.matmul(A, B)`, which splits any int8 matrix product into commands. By default it loads in the hold-safe way that the layout needs ([CHIP.md](../CHIP.md#loading-this-die)): 31 steps per chunk. `hold_safe=False` is the plain protocol of the RTL.
- `replay_vectors.py`: replays commands recorded from RTL simulation through the model and compares the output bytes.
- `examples/`: a trained neural network, a trained transformer, and a cost model for larger transformers.
- `tests/`: 46 tests.

## Run it

| command | what it does | expected last lines |
|---|---|---|
| `python3 host/replay_vectors.py` | model against recorded RTL output | `PASS  8 tests: 90,933 recorded entries, 90,923 command cycles replayed, 68,856 output bytes compared with the RTL's` and `PASS  14 driver cases: 7,101 commands replayed, ...` |
| `python3 host/examples/mlp_glyphs.py` | trained MLP on the model | `97.90 %` for the float model, the integer reference and the chip model; `integer accumulators bit-identical to the reference: True` |
| `python3 host/examples/transformer_reverse.py` | trained transformer on the model | 100 % token accuracy; `all identical to the numpy reference: True` |
| `python3 host/examples/cost_model.py` | cycles for larger transformers | a table; GPT-2 small is 190,559,864 cycles per token |
| `python3 -m unittest discover -s host/tests` | the tests, about 5 s | `Ran 54 tests ... OK` |

The tests must be started from the repository root. The examples run from any directory.

Options: `mlp_glyphs.py` and `transformer_reverse.py` take `--n` (test samples) and `--train`. The weights in `examples/weights/` are shipped. `--train` retrains and overwrites them. Training takes about 1 s for the MLP and 10 s for the transformer, and gave byte-identical files on the machine that produced the shipped ones. `cost_model.py` takes `--d --layers --ff --heads --ctx --vocab`.

## How the model is checked

| claim | evidence | what would fail it |
|---|---|---|
| The model behaves like the RTL | `replay_vectors.py` rebuilds the recorded stimulus (its sha256 must equal the recorded one) and compares every `dout` byte with the RTL simulation, per test and in total | a saturating accumulator, a 22-bit accumulator, top-row-first reads, big-endian output, reversed rows in RUN: each one fails the replay (`tests/test_vx1.py`) |
| The driver's shortcuts are valid in the RTL | `bringup/driver-crosscheck.json`: the driver's own command streams, hold-safe and plain (skipping zero lanes, choosing top or bottom row alignment, partial tiles, accumulation groups) simulated in the RTL at 5 x 6 x 4 | a model whose lanes survive RUN fails it |
| The examples are exact | every matrix product's integer result is compared with numpy's, and the printout and exit code report any difference | any mismatch |
| The cycle counts | `matmul_cost` equals the commands the driver issues, on 11 shapes that include both alignment choices | a wrong count |

The recorded RTL simulation is the only reference. The RTL and the testbench that produced it are not in this repository, so you can compare the model with the recorded bytes but cannot regenerate them. The model does not simulate the placed netlist or timing.

## What the examples show

- MLP (`mlp_glyphs.py`). A 64-48-10 network, trained here on a synthetic set of noisy 5 x 7 digit glyphs. It is not MNIST. Accuracy on 1,000 test samples is 97.90 % in float, in int8 with numpy, and in int8 on the chip model. Biases, ReLU and rescaling run on the host in float; both matrix products run on the model. A batch of 1,000 takes 765 cycles per sample, including 4,063 start-up cycles. One sample alone takes 14,030 cycles.
- Transformer (`transformer_reverse.py`). One block with d = 32, 2 heads and a 64-wide MLP, trained by hand-written backprop (checked against finite differences in the tests) to reverse a sequence of 8 digits. Token accuracy on 100 fresh sequences is 100 % in float, int8 and on the model. With the attention path removed it falls to 10.62 %, which is chance, so the network does use attention. The model runs the Q, K, V and output projections, Q·K^T and A·V for every head, both MLP matrices and the vocabulary head: 7 batched products plus 4 per sequence, 407 for 100 sequences. Softmax, ReLU, residual adds and the embedding lookup run on the host in float. A batch of 100 takes 35,933 cycles per sequence, including 4,063 start-up cycles. One sequence alone takes 69,480 cycles.
- Cost model (`cost_model.py`). It counts the commands the driver would issue for one decoded token. GPT-2 small (d = 768, 12 layers, context 128) needs 190,559,864 cycles, 72 % of them loading operands. That is 7.6 s at 25 MHz and 28.9 s at 6.6 MHz. The count is an estimate for a model far too large to simulate. The counting itself is tested against the simulated command streams on small shapes.

The task is a toy at toy size. The point is that every matrix product of an attention block passes through the command port and comes back exact.

## Why the cycle counts are high

The chip stores no weights, and the foundry's precheck rejects on-die memory blocks. Every operand byte of every product enters through the 8-bit port, one byte per clock. A READ takes 231 clocks: 1 for the command and 230 busy. The array could do 3,572 multiply-accumulates per clock. These workloads reach between 0.2 (one decoded token) and 4.6 (the MLP in a batch of 1,000).

## Limits

- The model matches the recorded RTL simulation. It does not model the placed netlist or timing, so `hold_safe=False` gives right answers on the model and not necessarily on the die.
- No hardware adapter is provided. The command stream is what would go to the pins (see [CHIP.md](../CHIP.md)), but nothing here drives a board.
- Time per sample at 6.6 and 25 MHz uses the clock limits in [SUBMISSION.md](../SUBMISSION.md). 50 MHz is the clock the design was timed against.
- Cycle accounting: 1 clock per command, 157 per RUN, 230 per READ, 125 after reset. `matmul_cost` assumes at most 16 chunks of 31 steps accumulate before a read, which is the worst case for the full int8 range. The driver uses the largest number that is safe for the actual data, so the estimate can be high.
