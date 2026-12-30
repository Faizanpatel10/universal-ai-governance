"""The fault injector must not mistake a crash, or a run that never happened, for detection."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import fault_inject  # noqa: E402
import fixtures  # noqa: E402
import gate_rehearsal  # noqa: E402
import verify_phase0 as vp  # noqa: E402


class FaultDetectionRuleTests(unittest.TestCase):
    def test_only_a_failed_assertion_counts_as_detected(self):
        cases = {
            (1, "Ran 3 tests in 1s\n\nFAILED (failures=1)\n"): True,
            (0, "Ran 3 tests in 1s\n\nOK\n"): False,
            (1, "ImportError: broken\n"): "tests did not run",
            (1, "Ran 0 tests in 1s\n\nFAILED (errors=1)\n"): "tests did not run",
            (1, "Ran 3 tests in 1s\n\nFAILED (errors=1)\n"): "crashes the code instead of disabling a check",
            (1, "Ran 3 tests in 1s\n\nFAILED (failures=1, errors=2)\n"):
                "crashes the code instead of disabling a check",
        }
        for (code, stderr), expected in cases.items():
            with self.subTest(code=code, stderr=stderr):
                done = subprocess.CompletedProcess([], code, "", stderr)
                self.assertEqual(fault_inject.judge(done), expected)

    def test_a_crashing_fault_is_inconclusive_and_a_real_one_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            def outcome(number, replacement):
                fault = ("sample", fault_inject.V, 'add("E_MISSING",', replacement)
                return fault_inject.inject(number, fault, tmp)[0]

            self.assertEqual(outcome(1, 'str("E_MISSING",'), "crashes the code instead of disabling a check")
            self.assertIs(outcome(2, "str("), True)


class FaultInjectionResultTests(unittest.TestCase):
    def test_only_a_complete_detection_passes(self):
        good = fixtures.fault_log()
        labels = [fault[0] for fault in fault_inject.FAULTS]
        self.assertEqual(vp.judge_fault_injection(good, 0)[1], [])
        summary = good.splitlines()[-1]
        for case, log, code in (
            ("bad exit code", good, 1),
            ("no output", "", 0),
            ("summary without results", summary + "\n", 0),
            ("a fault left out", fixtures.fault_log(labels[1:]), 0),
            ("results without the summary", good.replace(summary, ""), 0),
            ("a missed fault", good.replace(summary, summary.replace("DETECTED ", "DETECTED 1")), 0),
        ):
            with self.subTest(case=case):
                self.assertTrue(vp.judge_fault_injection(log, code)[1])


class WorkflowFaultTests(unittest.TestCase):
    def test_a_fault_in_the_workflow_leaves_a_script_that_the_shell_can_read(self):
        """Otherwise a syntax error would count as detection."""
        faults = [f for f in fault_inject.FAULTS if f[1] == fault_inject.GW]
        self.assertTrue(faults)
        for label, (target, _), old, new in faults:
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / target
                path.parent.mkdir(parents=True)
                path.write_text((fault_inject.ROOT / target).read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
                for name in ("Read the required checks from the trusted policy", "Fetch the reviews", "Decide"):
                    done = subprocess.run(["bash", "-n"], input=gate_rehearsal.step(tmp, name)["script"], capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
