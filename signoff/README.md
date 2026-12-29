# signoff/

Reports from the checks run on the GDS in `../gds/`. See [SUBMISSION.md](../SUBMISSION.md) for what each check means and what it does not show.

| path | what it is |
|---|---|
| `precheck/precheck.log` | log of cf-precheck (ChipFoundry's acceptance test) with its 12 layout checks |
| `precheck/*.xml` | the KLayout and spike reports. An empty report has no `<item>` elements. All seven are empty. |
| `precheck/xor_check.log` | log of the XOR check. The first lines are start-up messages from KLayout's embedded Ruby (`LoadError ... pathname`). They come from the tool, not from the layout. The result line near the end reads `Total XOR differences: 0`. |
| `lvs/precheck_lvs.log` | log of the LVS run |
| `lvs/netgen_lvs.log.gz` | the full Netgen output. It ends with `Circuits match uniquely.` |
| `oeb/cvc.oeb.report` | the OEB check: one row per pad (63 rows) |
| `timing/flat_hold.txt` | timing analysis with the side macros' gates included: the hold violations and the input timing |
| `power/pdn_audit.txt` | counts from the power-connectivity audit (the tool is not in this repository) |
| `power/pdn_asbuilt.txt` | computed IR drop and current limits of the power network |

`timing/flat_hold.txt` is not a pass: it records the defect in limit 1 of SUBMISSION.md.

The logs were produced on the author's machine. Their directory paths were replaced with `WORK_DIR`, `CF_PRECHECK_DIR` and `PDK_ROOT_DIR`. Nothing else in them was changed.
