"""verify_package.py must FAIL when the evidence is wrong. Each test corrupts a COPY of the package one way and demands the right check fails
(and, where it matters, that the others do not). python3 -m unittest discover -s host/tests"""
import gzip
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
import verify_package as vp  # noqa: E402

BIG = ("gds/double_wide_openframe_project_wrapper.gds.gz", "verilog/gl/sa_wrap_north.v", "verilog/gl/sa_wrap_west.v", "verilog/gl/sa_wrap_south.v")


def make_copy():
    """A copy of the package: small files copied, the big ones symlinked (a test that corrupts one replaces the link).
    The scripts under host/ are not copied: `check_model` imports them through a link to the real host directory."""
    tmp = Path(tempfile.mkdtemp(prefix="vxpkg_"))
    (tmp / "host").symlink_to(ROOT / "host")
    for sub in ("gds", "verilog", "signoff", "bringup"):
        for f in (ROOT / sub).rglob("*"):
            if f.is_dir() or "__pycache__" in f.parts or f.suffix == ".pyc":
                continue
            dst = tmp / f.relative_to(ROOT)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if str(f.relative_to(ROOT)) in BIG:
                dst.symlink_to(f)
            else:
                shutil.copy(f, dst)
    return tmp


def status(root, name):
    """(status, detail) of the one named check, run on `root`."""
    return dict(vp.CHECKS)[name](root)


class Verifier(unittest.TestCase):
    def setUp(self):
        self.t = make_copy()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)

    def edit(self, rel, fn):
        p = self.t / rel
        p.write_text(fn(p.read_text()))

    def test_unmodified_copy_passes_everything(self):
        for name, st, detail in vp.run(self.t):
            self.assertIn(st, (vp.PASS, vp.SKIP), f"{name}: {detail}")

    def test_a_violation_item_in_a_report_fails_precheck(self):
        self.edit("signoff/precheck/klayout_beol_check.xml", lambda s: s.replace("</items>", "<item><category>x</category></item></items>"))
        self.assertEqual(status(self.t, "precheck")[0], vp.FAIL)

    def test_an_error_or_unknown_warning_in_the_log_fails_precheck(self):
        for extra in ("x [ERROR] LVS failed", "x [WARNING] something new"):
            path = "signoff/precheck/precheck.log"
            original = (self.t / path).read_text()
            self.edit(path, lambda s: s + extra + "\n")
            self.assertEqual(status(self.t, "precheck")[0], vp.FAIL, extra)
            (self.t / path).write_text(original)

    def test_a_missing_clean_drc_line_fails_precheck(self):
        self.edit("signoff/precheck/precheck.log", lambda s: s.replace("No DRC violations found", "xx", 1))
        self.assertEqual(status(self.t, "precheck")[0], vp.FAIL)

    def test_xor_differences_fail_precheck(self):
        self.edit("signoff/precheck/precheck.log", lambda s: s.replace("Total XOR differences: 0", "Total XOR differences: 3"))
        self.assertEqual(status(self.t, "precheck")[0], vp.FAIL)

    def test_an_oeb_error_line_fails_oeb(self):
        self.edit("signoff/oeb/cvc.oeb.report", lambda s: s + "GPIO  3: ERROR: user mode requires output connection\n")
        self.assertEqual(status(self.t, "oeb")[0], vp.FAIL)

    def test_an_empty_oeb_table_fails_oeb(self):
        # the exact failure of one build: CVC found no net vccd1 and printed the header and 'No warnings or errors detected'
        (self.t / "signoff/oeb/cvc.oeb.report").write_text(" gpio |   in   |   out  | analog |\n\nNo warnings or errors detected\n")
        self.assertEqual(status(self.t, "oeb")[0], vp.FAIL)

    def test_a_netgen_mismatch_fails_lvs(self):
        p = self.t / "signoff/lvs/netgen_lvs.log.gz"
        for text in (b"Circuits match uniquely\nFinal result: Netlists do not match.\n",
                     b"Circuits match uniquely\nCircuit 1 failed pin matching\n",
                     b"Final result: \nNetlists do not match.\n"):
            p.write_bytes(gzip.compress(text))
            self.assertEqual(status(self.t, "lvs")[0], vp.FAIL, text)

    def test_a_changed_gds_checksum_fails_gds_hash(self):
        self.edit("gds/SHA256SUMS", lambda s: "0" + s[1:])
        self.assertEqual(status(self.t, "gds-hash")[0], vp.FAIL)

    def test_a_corrupted_gds_fails_the_hash_and_the_precheck_link(self):
        src = ROOT / "gds/double_wide_openframe_project_wrapper.gds.gz"
        dst = self.t / "gds/double_wide_openframe_project_wrapper.gds.gz"
        dst.unlink()
        data = bytearray(gzip.decompress(src.read_bytes()))
        data[5000] ^= 1                                                    # one flipped bit in the layout
        dst.write_bytes(gzip.compress(bytes(data), 1))
        self.assertEqual(status(self.t, "gds-hash")[0], vp.FAIL)
        self.assertEqual(status(self.t, "precheck-ran")[0], vp.FAIL, "the precheck must be shown not to have run on this file")

    def test_a_missing_tie_cell_fails_netlist(self):
        def drop_one(s):
            i = s.index("sky130_fd_sc_hd__conb_1 ")
            j = s.index(";", i)
            return s[:i] + s[j + 1:]
        self.edit("verilog/gl/double_wide_openframe_project_wrapper.v", drop_one)
        self.assertEqual(status(self.t, "netlist")[0], vp.FAIL)

    def test_a_missing_clock_tree_cell_fails_netlist(self):
        def drop_one(s):
            i = s.index("sky130_fd_sc_hd__dlygate4sd3_1 X_ck_d1 ")
            j = s.index(";", i)
            return s[:i] + s[j + 1:]
        self.edit("verilog/gl/double_wide_openframe_project_wrapper.v", drop_one)
        st, detail = status(self.t, "netlist")
        self.assertEqual(st, vp.FAIL)
        self.assertIn("clock-tree", detail)

    def test_a_changed_netlist_fails_gls(self):
        # the log names the netlists it simulated: a netlist edited afterwards (here a dropped clock-tree cell) is not the one the log vouches for
        def drop_one(s):
            i = s.index("sky130_fd_sc_hd__dlygate4sd3_1 X_ck_d1 ")
            j = s.index(";", i)
            return s[:i] + s[j + 1:]
        self.edit("verilog/gl/double_wide_openframe_project_wrapper.v", drop_one)
        st, detail = status(self.t, "gls")
        self.assertEqual(st, vp.FAIL)
        self.assertIn("not the netlist that was simulated", detail)

    def test_a_mismatch_in_the_gls_log_fails_gls(self):
        self.edit("signoff/gls/gls.log", lambda s: s.replace("\nPASSED\n", "\nMISMATCH row 0 col 0 got 1 want 2\nFAILED 1\n", 1))
        self.assertEqual(status(self.t, "gls")[0], vp.FAIL)

    def test_a_cut_short_gls_run_fails_gls(self):
        # a failfast run stops at the first mismatch; a run that did not reach 541.75 us is not the full test
        self.edit("signoff/gls/gls.log", lambda s: s.replace("541750000", "162056000"))
        self.assertEqual(status(self.t, "gls")[0], vp.FAIL)

    def test_a_tampered_rtl_hash_fails_the_model_check(self):
        p = self.t / "bringup/bring-up-vectors.json"
        d = json.loads(p.read_text())
        d["tests"][5]["dout_sha256"] = "0" * 64
        p.write_text(json.dumps(d))
        self.assertEqual(status(self.t, "model")[0], vp.FAIL)

    def test_missing_numpy_skips_the_model_check(self):
        import unittest.mock as mock
        with mock.patch.dict(sys.modules, {"numpy": None}):          # makes "import numpy" raise ImportError
            st, detail = status(self.t, "model")
        self.assertEqual(st, vp.SKIP)
        self.assertIn("pip install numpy", detail)

    def test_strict_turns_a_skip_into_exit_code_1(self):
        import contextlib
        import io
        import unittest.mock as mock
        results = [("a", vp.PASS, ""), ("b", vp.SKIP, "")]
        with mock.patch.object(vp, "run", return_value=results), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(vp.main([]), 0)
            self.assertEqual(vp.main(["--strict"]), 1)
        self.assertIn("1 skipped", out.getvalue())


if __name__ == "__main__":
    unittest.main()
