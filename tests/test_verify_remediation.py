import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import verify_remediation as vr  # noqa: E402


class Remediation(unittest.TestCase):
    def test_every_finding_line_is_read(self):
        output = ("FAIL supply-chain: critical=1, high=1\n"
                  "  E_VULNERABILITY: db@sha256:ab: CVE-1 CRITICAL stdlib, fixed in 1.2\n"
                  "  E_VULNERABILITY: a/package-lock.json: GHSA-2 HIGH @x/y\n")
        self.assertEqual(vr.findings(output), [("db@sha256:ab", "CVE-1", "CRITICAL", "stdlib"), ("a/package-lock.json", "GHSA-2", "HIGH", "@x/y")])

    def test_a_step_passes_only_if_every_check_behind_it_passed(self):
        results = [{"check": n, "status": "PASS"} for names in vr.STAGES["GOV-06"].values() for n in names if n != "1B offline_exposure"]
        for extra, expected in (([], "NOT_RUN"), ([{"check": "1B offline_exposure", "status": "BLOCKED"}], "BLOCKED")):
            records = dict(vr.stage_records("GOV-06", results + extra, {}, []))
            self.assertEqual((records["INTEGRATED"]["status"], records["INTEGRATED"]["exit_code"]), ("FAIL", 1))
            self.assertEqual(records["INTEGRATED"]["checks"]["1B offline_exposure"], expected)
            self.assertEqual(records["CONFIGURED"]["status"], "PASS")

    def test_every_repeated_check_exists_in_its_verifier(self):
        for phase, names in vr.REPEATED.items():
            self.assertLessEqual(set(names), set(vr.PHASES[phase].CHECKS))
        known = {f"{p} {n}" for p, names in vr.REPEATED.items() for n in names}
        self.assertLessEqual({n for stages in vr.STAGES.values() for names in stages.values() for n in names}, known)


if __name__ == "__main__":
    unittest.main()
