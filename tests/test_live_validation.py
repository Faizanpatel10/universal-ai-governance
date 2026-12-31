"""live_validation.py: tool selection by capability, exit codes, and what the adapters observe.

The tools are replaced by labelled stand-ins: recorded reports of the real tools, a fake "docker"
command and small synthetic event logs. scripts/serve_and_run.py is run for real with tiny servers.
The real tools are run by scripts/verify_phase2b.py.
"""
import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import live_validation as lv  # noqa: E402
import test_integrity as ti  # noqa: E402

SAMPLES = ROOT / "examples" / "integration-validation"
ACTIONS = {"browser": ("web", "SEATS-1"), "containers": ("service", "STOCK-1"), "api": ("api", "QUOTE-1")}


class LiveCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def sample(self, folder, **testing):
        project = Path(tempfile.mkdtemp(dir=self.tmp)) / folder
        shutil.copytree(SAMPLES / folder, project)
        profile = json.loads((project / "uag-profile.json").read_text())
        profile["testing"].update(testing)
        (project / "uag-profile.json").write_text(json.dumps(profile))
        return project

    def codes(self, project):
        return {code for code, _ in ti.check_profile(project)[1]}


class CapabilityTests(LiveCase):
    def test_each_sample_selects_only_the_tool_of_its_capability(self):
        for folder, tool in (("web", "playwright"), ("service", "testcontainers"), ("api", "schemathesis")):
            testing, problems = ti.check_profile(SAMPLES / folder)
            self.assertEqual((testing["tools"], problems), ([tool], []))

    def test_a_tool_without_its_capability_is_rejected(self):
        for folder, tool in (("web", "schemathesis"), ("api", "playwright"), ("api", "testcontainers")):
            self.assertEqual(self.codes(self.sample(folder, tools=[tool])), {"E_INCOMPATIBLE_TOOL"})
        project = self.sample("web", tools=["playwright"])
        profile = json.loads((project / "uag-profile.json").read_text())
        del profile["testing"]["capabilities"]
        (project / "uag-profile.json").write_text(json.dumps(profile))
        self.assertEqual(self.codes(project), {"E_INCOMPATIBLE_TOOL"})

    def test_a_capability_the_project_lacks_is_rejected(self):
        for folder, name in (("api", "web-ui"), ("web", "http-api"), ("web", "service-integration")):
            self.assertEqual(self.codes(self.sample(folder, capabilities=[name], tools=[])), {"E_CAPABILITY_ABSENT"}, name)
        self.assertEqual(self.codes(self.sample("api", capabilities=["telepathy"], tools=[])), {"E_UNKNOWN_CAPABILITY"})

    def test_an_image_without_a_digest_is_rejected(self):
        self.assertEqual(self.codes(self.sample("service", containers={"images": ["postgres:17"]})), {"E_CAPABILITY_ABSENT"})

    def test_an_api_description_without_operations_is_rejected(self):
        project = self.sample("api")
        for text in ('{"openapi": "3.0.3", "paths": {}}', "openapi: 3.0.3", '{"openapi": "3.0.3"}'):
            (project / "openapi.json").write_text(text)
            self.assertEqual(self.codes(project), {"E_CAPABILITY_ABSENT"}, text)

    def test_a_project_needs_none_of_the_tools(self):
        self.assertEqual(self.codes(self.sample("web", capabilities=[], tools=[])), set())

    def test_malformed_policies_are_rejected(self):
        for change in ({"capabilities": "web-ui"}, {"browser": {"retries": 3}}, {"browser": []}):
            self.assertEqual(self.codes(self.sample("web", **change)), {"E_PROFILE"}, change)


class ExitCodeTests(LiveCase):
    """main() with the upstream check, the Docker daemon and the adapter replaced by stand-ins."""

    def run_main(self, action, project, change=None, adapter=None):
        folder, claim = ACTIONS[action]
        record = json.loads((SAMPLES / folder / f"claims/{claim}.json").read_text(encoding="utf-8"))["evidence"][0]
        report = json.loads((SAMPLES / folder / record.replace(".json", ".report.json")).read_text(encoding="utf-8"))
        if change:
            change(report)
        stand_in = adapter or (lambda run, policy, pin, seed: (report["tool_exit_code"], report))
        with mock.patch.object(ti, "missing", return_value=[]), mock.patch.dict(lv.ADAPTERS, {action: stand_in}), \
                mock.patch.object(lv, "docker_ready", return_value=("unix:///stand-in", "0")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = lv.main([action, "--project", str(project), "--cache", str(self.tmp), "--report", "records/r.json"])
        path = project / "records/r.json"
        return code, out.getvalue(), json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def test_a_good_run_exits_0_and_keeps_its_report(self):
        for action, (folder, _) in ACTIONS.items():
            code, output, report = self.run_main(action, self.sample(folder))
            self.assertEqual((code, output.split()[0], report["tool"]), (0, "PASS", lv.CHECKS[action]["tool"]), output)

    def test_a_failure_exits_1(self):
        code, output, _ = self.run_main("containers", self.sample("service"), lambda r: r.update(containers=[]))
        self.assertEqual((code, "E_NO_CONTAINER" in output), (1, True), output)

    def test_an_infrastructure_failure_exits_2(self):
        def adapter(run, policy, pin, seed):
            raise lv.Blocked("the Docker daemon cannot be used")
        code, output, report = self.run_main("containers", self.sample("service"), adapter=adapter)
        self.assertEqual((code, output.split()[0], report["blocked"]), (2, "BLOCKED", "the Docker daemon cannot be used"))

    def test_a_missing_tool_exits_2(self):
        project = self.sample("api")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = lv.main(["api", "--project", str(project), "--cache", str(self.tmp / "empty"), "--report", "records/r.json"])
        self.assertEqual((code, "BLOCKED" in out.getvalue(), "TEST-13" in out.getvalue()), (2, True, True))

    def test_an_action_for_another_kind_of_project_exits_4_without_a_result(self):
        code, output, report = self.run_main("browser", self.sample("api"))
        self.assertEqual((code, output.split()[0]), (4, "NOT_APPLICABLE"))
        self.assertEqual(sorted(report), ["not_applicable", "schema"])

    def test_an_invalid_profile_exits_1_and_runs_nothing(self):
        code, output, report = self.run_main("browser", self.sample("web", tools=[]))
        self.assertEqual((code, output.split()[0], report), (1, "REJECTED", None))

    def test_an_earlier_report_does_not_outlive_a_crash(self):
        project = self.sample("api")
        (project / "records/r.json").write_text('{"schema": "uag-api-report/1", "earlier": true}')

        def adapter(run, policy, pin, seed):
            raise RuntimeError("stand-in crash")
        with self.assertRaises(RuntimeError):
            self.run_main("api", project, adapter=adapter)
        self.assertFalse((project / "records/r.json").exists())


FAKE_DOCKER = r'''#!/usr/bin/env python3
import json, pathlib, sys, time
here = pathlib.Path(__file__).parent
with open(here / "calls", "a") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\n")
command = sys.argv[1]
if command == "events":
    print((here / "events").read_text(), end="", flush=True)
    time.sleep(60)
elif command == "inspect":
    print((here / "config").read_text())
elif command == "ps":
    print((here / "left").read_text())
elif sys.argv[1:3] == ["volume", "ls"]:
    print((here / "earlier").read_text())
elif sys.argv[1:3] == ["volume", "inspect"]:
    sys.exit(0 if (here / "volume").exists() else 1)
'''


class ContainerWatchTests(LiveCase):
    """Watch with a fake "docker" command that answers in the format of the real one."""

    def watch(self, actions, left="", volume=False, earlier="", **config):
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        (folder / "docker").write_text(FAKE_DOCKER)
        (folder / "docker").chmod(0o755)
        labels = {"image": "db@sha256:0", "org.testcontainers.version": "4.17.0+abc", "uag.run": "x"}
        (folder / "events").write_text("".join(json.dumps({"Action": a, "Actor": {"ID": "c1", "Attributes": labels}}) + "\n" for a in actions))
        (folder / "config").write_text(json.dumps([{"HostConfig": {**config}, "Mounts": [{"Type": "volume", "Name": "v1"}]}]))
        (folder / "left").write_text(left)
        (folder / "earlier").write_text(earlier)
        if volume:
            (folder / "volume").touch()
        with mock.patch.dict(os.environ, PATH=f"{folder}:{os.environ['PATH']}"):
            watch = lv.Watch("uag.run=x")
            watch_deadline = lv.time.monotonic() + 10
            while (not watch.seen or len(watch.seen["c1"]["published_on"]) == 0) and lv.time.monotonic() < watch_deadline:
                lv.time.sleep(0.02)
            with mock.patch.object(lv.time, "sleep"), mock.patch.object(lv.time, "monotonic", side_effect=iter(range(0, 1000, 3)).__next__):
                found = watch.finish()
        return found, (folder / "calls").read_text().splitlines()

    PORTS = {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "0"}]}

    def test_a_removed_container_is_described_and_nothing_is_deleted(self):
        found, calls = self.watch(["create", "start", "exec_create: pg_isready", "die", "destroy"], PortBindings=self.PORTS)
        self.assertEqual(found, [{"image": "db@sha256:0", "library": "4.17.0+abc", "started": True, "readiness_checks": 1,
                                  "removed": True, "left_over": False, "published_on": ["127.0.0.1"], "unsafe": []}])
        self.assertFalse([c for c in calls if c.startswith("rm") or c.startswith("volume rm")])

    def test_what_the_tests_leave_behind_is_reported_and_removed(self):
        found, calls = self.watch(["create", "start"], left="c1", PortBindings=self.PORTS)
        self.assertEqual((found[0]["left_over"], "rm --force --volumes c1" in calls), (True, True))
        self.assertIn("ps --all --quiet --no-trunc --filter label=uag.run=x", calls)
        found, calls = self.watch(["create", "start", "destroy"], volume=True, PortBindings=self.PORTS)
        self.assertEqual((found[0]["left_over"], "volume rm v1" in calls), (True, True))

    def test_a_volume_that_was_there_before_is_reported_and_never_removed(self):
        for left in ("", "c1"):
            found, calls = self.watch(["create", "start", *([] if left else ["destroy"])], left=left, volume=True,
                                      earlier="other\nv1", PortBindings=self.PORTS)
            self.assertEqual((found[0]["unsafe"], found[0]["left_over"]), (["volume v1, which is not of this run"], bool(left)))
            self.assertFalse([c for c in calls if c.startswith("volume rm")])

    def test_no_container_is_watched_while_the_existing_volumes_are_unknown(self):
        with mock.patch.object(lv, "docker", return_value=(1, "no answer")), mock.patch.object(lv.subprocess, "Popen") as started, \
                self.assertRaises(lv.Blocked):
            lv.Watch("uag.run=x")
        started.assert_not_called()

    def test_power_over_the_host_is_named(self):
        self.assertEqual(lv.unsafe({"HostConfig": {"PortBindings": {}}, "Mounts": [{"Type": "volume", "Name": "v"}]}), [])
        config = {"HostConfig": {"Privileged": True, "NetworkMode": "host", "PidMode": "host", "CapAdd": ["SYS_ADMIN"],
                                 "Devices": [{"PathOnHost": "/dev/sda"}]},
                  "Mounts": [{"Type": "bind", "Source": "/var/run/docker.sock"}]}
        self.assertEqual(lv.unsafe(config), ["privileged", "host network", "host processes", "host devices",
                                             "added capability SYS_ADMIN", "host directory /var/run/docker.sock"])

    def test_a_remote_docker_daemon_is_refused(self):
        for host in ("tcp://192.0.2.1:2375", "ssh://builder"):
            with mock.patch.dict(os.environ, DOCKER_HOST=host), self.assertRaises(lv.Blocked):
                lv.docker_endpoint()
        with mock.patch.dict(os.environ, DOCKER_HOST="unix:///run/x.sock"):
            self.assertEqual(lv.docker_endpoint(), "unix:///run/x.sock")


def exchange(case, method, path, status, mode="positive", check="success", body=b""):
    """One synthetic Schemathesis exchange: a case, its request and response, and one check."""
    failure = {"failure_info": {"failure": {"operation": "GET /items/{id}", "type": "ServerError", "title": "Server error", "message": "m"}}}
    return {"cases": {case: {"value": {"method": method, "path": path, "meta": {"generation": {"mode": mode}}}}},
            "interactions": {case: {"request": {"method": method, "uri": f"http://127.0.0.1:1{path.replace('{id}', case)}",
                                                "headers": {"Host": ["x"], "X-Schemathesis-TestCaseId": ["1"], "A": ["it's"]},
                                                "body": {"$base64": base64.b64encode(body).decode()}},
                                    "response": {"status_code": status, "content": {"$base64": ""}}}},
            "checks": {case: [{"name": "not_a_server_error", "status": check, **(failure if check == "failure" else {})}]}}


class ApiEventTests(unittest.TestCase):
    DECLARED = ["GET /items/{id}"]

    def read(self, *exchanges, label="GET /items/{id}"):
        lines = [json.dumps({"ScenarioFinished": {"recorder": {"label": label, **e}}}) for e in exchanges]
        return lv.api_events([json.dumps({"EngineStarted": {}}), *lines], self.DECLARED)

    def test_answers_are_counted_per_operation_kind_and_status(self):
        found = self.read(exchange("a", "GET", "/items/{id}", 200), exchange("b", "GET", "/items/{id}", 404, "negative"),
                          exchange("c", "PATCH", "/items/{id}", 405, "negative"))
        self.assertEqual(json.loads(json.dumps(found["operations"])),
                         {"GET /items/{id}": {"positive": {"200": 1}, "negative": {"404": 1, "405": 1}}})
        self.assertEqual((found["checks"]["not_a_server_error"]["success"], found["failures"]), (3, []))

    def test_a_stateful_scenario_counts_for_the_operation_it_called(self):
        found = self.read(exchange("a", "GET", "/items/{id}", 200), label="Stateful tests")
        self.assertEqual(list(found["operations"]), self.DECLARED)

    def test_only_links_lost_to_an_approved_exclusion_allow_a_run_without_sequences(self):
        lost, excluded = {"title": "Missing Open API links"}, {"excluded": [{"operation": "GET /items", "reason": "later"}]}
        self.assertTrue(lv.only_links_excluded({"errors": [lost], "failures": []}, excluded))
        for raw, policy in (({"errors": [lost], "failures": []}, {}), ({"errors": [], "failures": []}, excluded), (None, excluded),
                            ({"errors": [lost], "failures": [{}]}, excluded), ({"errors": [lost, {"title": "Network"}], "failures": []}, excluded),
                            ({"errors": [lost], "failures": []}, {"excluded": [{"check": "x", "reason": "later"}]})):
            self.assertFalse(lv.only_links_excluded(raw, policy), (raw, policy))

    def test_a_request_without_an_answer_is_not_counted(self):
        silent = exchange("a", "GET", "/items/{id}", 200)
        silent["interactions"]["a"]["response"] = None
        self.assertEqual(self.read(silent)["operations"], {})

    def test_a_failure_keeps_the_shortest_request_as_a_safe_command(self):
        found = self.read(exchange("long-name", "GET", "/items/{id}", 500, check="failure"),
                          exchange("a", "GET", "/items/{id}", 500, check="failure"))["failures"]
        self.assertEqual([(f["type"], f["status"], f["reproduce"]) for f in found],
                         [("ServerError", 500, """curl -X GET -H 'A: it'"'"'s' "$URL"/items/a""")])

    def test_a_recorded_command_sends_the_same_bytes_and_runs_nothing_else(self):
        for body in (b'{"a": "$(touch x)`id`"}', b"\xff\x00'"):
            request = exchange("a", "POST", "/items/{id};id", 500, body=body)["interactions"]["a"]["request"]
            command = lv.reproduce(request).replace("curl", "show")
            script = 'show() { printf "%s\\n" "$@" >&2; case " $* " in *" @- "*) cat;; esac; }\n' + command
            done = subprocess.run(["bash", "-c", script], capture_output=True, env={"PATH": os.environ["PATH"], "URL": "u"})
            self.assertEqual(done.stderr.splitlines()[-1], b"u/items/a;id", command)
            self.assertIn(body, (done.stdout, done.stderr.split(b"\n")[-3]), command)


SERVER = ("import http.server,sys,threading\n"
          "class H(http.server.BaseHTTPRequestHandler):\n"
          "    def do_GET(self):\n"
          "        self.send_response(404); self.end_headers()\n"
          "        if self.path == '/stop': threading.Thread(target=s.shutdown).start()\n"
          "s = http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), H); print('serving', flush=True); s.serve_forever()\n")


class SupervisorTests(LiveCase):
    def supervise(self, app, tool="raise SystemExit(7)", seconds="10", port=None):
        port, status = str(port or lv.free_port()), self.tmp / "status.json"
        done = subprocess.run([sys.executable, str(ROOT / "scripts/serve_and_run.py"), str(status), f"http://127.0.0.1:{port}/", seconds,
                               json.dumps([a.replace("PORT", port) for a in app]),
                               json.dumps([sys.executable, "-c", tool.replace("PORT", port)])], capture_output=True, text=True, timeout=60)
        return done.returncode, json.loads(status.read_text()), done.stdout

    def test_the_tool_runs_once_the_application_answers_and_its_exit_code_is_kept(self):
        code, status, output = self.supervise([sys.executable, "-c", SERVER, "PORT"])
        self.assertEqual((code, status), (7, {"app": "ready", "app_exit_code": None, "app_running_after": True, "tool_exit_code": 7}))
        self.assertIn("serving", output)

    def test_the_application_is_stopped_afterwards(self):
        port = lv.free_port()
        self.supervise([sys.executable, "-c", SERVER, "PORT"], port=port)
        with self.assertRaises(ConnectionRefusedError), lv.socket.create_connection(("127.0.0.1", port), 2):
            pass

    def test_the_tool_does_not_run_against_an_application_that_is_not_ready(self):
        for app, seconds, state, exit_code in (([sys.executable, "-c", "raise SystemExit(3)"], "10", "did not answer", 3),
                                               ([sys.executable, "-c", "import time; time.sleep(60)"], "0.5", "did not answer", None),
                                               (["/nonexistent/app"], "1", "could not be started (FileNotFoundError)", None)):
            code, status, _ = self.supervise(app, seconds=seconds)
            self.assertEqual((code, status["app"], status["app_exit_code"], status["tool_exit_code"]), (125, state, exit_code, None))

    def test_another_process_at_the_address_is_not_mistaken_for_the_application(self):
        port = lv.free_port()
        other = subprocess.Popen([sys.executable, "-c", SERVER, str(port)], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)  # its request log would land in the middle of unittest's own lines
        self.addCleanup(lambda: (other.kill(), other.wait(), other.stdout.close()))
        other.stdout.readline()
        code, status, _ = self.supervise([sys.executable, "-c", SERVER, "PORT"], port=port)
        self.assertEqual((code, status["app"]), (125, "another process already answers at its address"))

    def test_an_application_that_ends_during_the_run_is_noticed(self):
        tool = ("import time, urllib.request, urllib.error\ntry:\n    urllib.request.urlopen('http://127.0.0.1:PORT/stop')\n"
                "except urllib.error.HTTPError:\n    pass\ntime.sleep(2)")
        code, status, _ = self.supervise([sys.executable, "-c", SERVER, "PORT"], tool)
        self.assertEqual((code, status["app"], status["app_running_after"], status["app_exit_code"]), (0, "ready", False, 0))


if __name__ == "__main__":
    unittest.main()
