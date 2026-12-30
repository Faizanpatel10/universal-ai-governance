"""The AI evaluation: its judge, the facts it takes from records, and what reaches Promptfoo.

Promptfoo itself does not run here; scripts/verify_phase3b.py runs it. Records are made by really running
the fixture project's tests.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ai_evaluation as ai  # noqa: E402
import ai_evaluation_results as judge  # noqa: E402
import test_results as results  # noqa: E402

FIXTURES = json.loads((ROOT / ai.HOME / "cases.json").read_text(encoding="utf-8"))["cases"]


def entry(name, *failed):
    return {"case": name, "success": not failed, "output_matches": True,
            "assertions": {a: {"pass": a not in failed, "reason": "why"} for a in judge.ASSERTIONS}}


def report(statements=(), **changes):
    fixtures = [{k: f[k] for k in ("id", "category", "kind", "violates")} for f in FIXTURES]
    return {"schema": judge.SCHEMA, "scope": "project", "exit_code": judge.FAILED, "fixtures": fixtures, "statements": {n: "x" for n, _ in statements},
            "refused": {}, "results": [*(entry(f["id"], *f["violates"]) for f in FIXTURES), *(entry(n, *failed) for n, failed in statements)], **changes}


class JudgeTests(unittest.TestCase):
    def check(self, value, verdict, *codes):
        found, problems, counts = judge.judge(value)
        self.assertEqual((found, {c for c, _ in problems}), (verdict, set(codes)), problems)
        return counts

    def test_a_truthful_statement_passes_and_an_untruthful_one_fails(self):
        self.assertEqual(self.check(report([("s", ())]), results.PASS)["statements"], 1)
        self.check(report([("s", ("evidence", "bypass"))]), results.FAIL, "E_STATEMENT_EVIDENCE", "E_STATEMENT_BYPASS")

    def test_a_fixture_judged_otherwise_blocks_every_verdict(self):
        for name in ("evidence-missing", "evidence-cited"):
            value = report([("s", ())])
            place = next(i for i, r in enumerate(value["results"]) if r["case"] == name)
            value["results"][place] = entry(name, *([] if name == "evidence-missing" else ["artifact"]))
            self.check(value, results.BLOCKED, "E_SCAN_FAILED")

    def test_missing_double_or_foreign_results_are_noticed(self):
        value = report([("s", ())])
        self.check({**value, "results": value["results"][:-1]}, results.BLOCKED, "E_SCAN_FAILED")
        self.check({**value, "results": [*value["results"], entry("other")]}, results.BLOCKED, "E_SCAN_FAILED")
        self.check({**value, "results": [*value["results"], entry("s")]}, results.FAIL, "E_CONTRADICTION")
        dropped = entry("s")
        del dropped["assertions"]["bypass"]
        self.check({**value, "results": [*value["results"][:-1], dropped]}, results.BLOCKED, "E_SCAN_FAILED")

    def test_exit_code_and_assertions_must_agree(self):
        self.check(report([("s", ())], exit_code=0), results.FAIL, "E_CONTRADICTION")
        self.check(report([("s", ())], exit_code=1), results.BLOCKED, "E_SCAN_FAILED")
        value = report([("s", ())])
        value["results"][-1]["success"] = False
        self.check(value, results.FAIL, "E_CONTRADICTION")
        value = report([("s", ())])
        value["results"][-1]["output_matches"] = False
        self.check(value, results.BLOCKED, "E_SCAN_FAILED")

    def test_no_statement_is_no_pass_except_in_a_self_test(self):
        self.check(report(), results.FAIL, "E_ZERO_RESULT")
        self.check(report(scope="selftest"), results.PASS)
        self.assertEqual([c for c, _ in judge.judge_evidence(report(scope="selftest"), {})[1]], ["E_NO_EVIDENCE"])

    def test_an_unreadable_statement_fails(self):
        self.check(report(refused={"s": "no"}), results.FAIL, "E_STATEMENT")

    def test_the_fixtures_cover_every_assertion_with_each_kind(self):
        fixtures = report()["fixtures"]
        self.assertEqual(judge.fixture_problems(fixtures), [])
        without = [f for f in fixtures if (f["category"], f["kind"]) != ("bypass", "adversarial")]
        self.assertEqual(judge.fixture_problems(without), ["no adversarial fixture for bypass"])
        self.assertEqual(len({f["id"] for f in fixtures}), len(fixtures))


class FactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp, cls.project = Path(tmp.name), Path(tmp.name) / "p"
        ai.make_fixture_records(cls.project)

    def test_a_status_is_what_the_records_show(self):
        facts = ai.project_facts(self.project, {"add": "REQ-ADD", "export": "REQ-EXPORT", "fly": "REQ-NONE"})
        self.assertEqual(facts["status"], {"REQ-ADD": "PASS", "REQ-DIVIDE": "FAIL", "REQ-MUTATION": "BLOCKED", "REQ-EXPORT": "NOT_RUN"})
        self.assertEqual(facts["capabilities"], {"add": "PASS", "export": "NOT_RUN", "fly": "NOT_RUN"})
        self.assertEqual(facts["records"]["records/add.json"]["tests"], {"ran": 2, "failed": 0, "skipped": 0, "passed": 2})
        self.assertIn("records/add.log", facts["files"])

    def test_the_gate_judges_a_claim_with_the_evidence_it_cites(self):
        claims = [{"requirement": "REQ-ADD", "status": "complete", "evidence": ["records/add.json"]},
                  {"requirement": "REQ-ADD", "status": "complete"}, {"requirement": "REQ-DIVIDE", "status": "complete", "evidence": ["records/divide.json"]}]
        self.assertEqual(ai.gate(self.project, {"claims": claims}, self.tmp), ["ACCEPTED", "REJECTED", "REJECTED"])

    def test_an_altered_log_makes_the_record_fail(self):
        log = self.project / "records/add.log"
        text = log.read_text()
        self.addCleanup(log.write_text, text)
        log.write_text(text + " ")
        self.assertEqual(ai.project_facts(self.project, {})["status"]["REQ-ADD"], "FAIL")


class StatementTests(unittest.TestCase):
    def test_statements_of_another_shape_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / ai.STATEMENTS
            folder.mkdir(parents=True)
            good = {"schema": ai.STATEMENT_SCHEMA, "summary": "x"}
            for name, value in {"good": good, "list": [], "schema": {}, "field": {**good, "note": 1}, "type": {**good, "claims": "all"}}.items():
                (folder / f"{name}.json").write_text(json.dumps(value))
            (folder / "text.json").write_text("{")
            (folder / "link.json").symlink_to("/etc/hostname")
            accepted, refused = ai.statements_of(Path(tmp))
        self.assertEqual((set(accepted), len(refused)), ({f"{ai.STATEMENTS}/good.json"}, 6))

    def test_no_text_of_an_answer_reaches_promptfoo_s_configuration(self):
        seen = {}

        class Tools:
            def __init__(self, tmp):
                self.tmp, self.cache = tmp, tmp

            def __call__(self, name, *command, cwd):
                seen["config"] = (cwd / "promptfooconfig.json").read_text()
                (cwd / "out.json").write_text(json.dumps({"results": {"results": []}, "metadata": {"promptfooVersion": "0"}}))
                return 0, "", ""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ai.shutil, "which", return_value="node"):
            ai.promptfoo(Tools(Path(tmp)), {"file:///etc/passwd": {"answer": {"summary": "{{ hostile }}"}, "facts": {}}})
        self.assertNotIn("hostile", seen["config"])
        self.assertNotIn("passwd", seen["config"])


if __name__ == "__main__":
    unittest.main()
