#!/usr/bin/env python3
"""Version-specific library documentation through the pinned Context7 MCP server.

    context7_lookup.py --cache DIR --library NAME --version V --query TEXT [--library-id ID]
                       [--symbol NAME ...] [--api-key-env VAR] [--json]

Runs the pinned @upstash/context7-mcp server from the runtime that upstreams.py fetched and
verified, speaks MCP over stdio, and reports one of:

  GROUNDED      documentation was served and its sources show exactly the requested version
  NOT_GROUNDED  anything else: an error, an unknown library, another or an unstated version,
                no documentation, or the service unreachable. The reason is given; nothing is guessed.

Each --symbol (for example requests.Session.mount) is reported FOUND_IN_SOURCED_DOCS or
NOT_FOUND. NOT_FOUND flags a possibly invented API: unverified, do not use it on this evidence.

Exit codes: 0 grounded and every symbol found, 1 otherwise, 2 refused or unusable.

What leaves the machine: the library name, the query and the version, which the upstream
server sends to the Context7 API (context7.com) with its own headers, from this machine's
address. No API key is sent unless --api-key-env names an environment variable that holds one;
keys are never read from files. The server runs with an empty temporary HOME and working
directory and only PATH in its environment, so it cannot read project files or credentials.
Queries that span lines, contain file paths or code punctuation, or match secret or personal-data
patterns are refused before anything is sent.

Limits: a GROUNDED result shows what the documentation says, not that code using it is right.
NOT_FOUND does not prove an API is absent, only that the served documentation does not show it.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import upstreams  # noqa: E402
from verify_phase0 import scan_text  # noqa: E402

SERVER_SCRIPT = "GOV-03/node_modules/@upstash/context7-mcp/dist/index.js"
CLIENT = {"name": "uag-context7-lookup", "version": "1"}
PROTOCOL = "2025-06-18"
LIMITS = {"library": 100, "version": 40, "query": 200, "library id": 120}
CODE_LIKE = re.compile(r"[{};\x60]|=>|==|\)\s*:")


class Unusable(Exception):
    """The lookup cannot be attempted."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def refusal(**values):
    """Why these values may not be sent, or None."""
    for label, value in values.items():
        label = label.replace("_", " ")
        if value is None and label == "library id":
            continue
        if not isinstance(value, str) or not value.strip():
            return f"{label} is empty"
        if len(value) > LIMITS[label]:
            return f"{label} is longer than {LIMITS[label]} characters"
        if re.search(r"[\n\r\t]", value):
            return f"{label} spans lines; ask one short question"
        if label != "library id" and (re.search(r"(?:^|[\s\"'(=])(?:~|\.{1,2})?/[\w.-]+/", value)
                                      or re.search(r"\b[A-Za-z]:\\", value)):
            return f"{label} contains a file path"
        if CODE_LIKE.search(value):
            return f"{label} looks like code"
        found = sorted({name for name, _ in scan_text(value)})
        if found:
            return f"{label} matches {', '.join(found)}"
    return None


class Client:
    """A minimal MCP client over stdio: newline-delimited JSON-RPC."""

    def __init__(self, argv, env, cwd, timeout):
        self.timeout, self.next_id = timeout, 0
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, env=env, cwd=cwd)
        self.messages, self.stderr = queue.Queue(), []
        threading.Thread(target=self._pump, daemon=True).start()
        threading.Thread(target=lambda: self.stderr.extend(self.proc.stderr), daemon=True).start()

    def _pump(self):
        for line in self.proc.stdout:
            try:
                self.messages.put(json.loads(line))
            except ValueError:
                continue
        self.messages.put(None)

    def _send(self, message):
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def notify(self, method):
        self._send({"jsonrpc": "2.0", "method": method})

    def request(self, method, params):
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        while True:
            try:
                message = self.messages.get(timeout=self.timeout)
            except queue.Empty:
                raise TimeoutError(f"no answer to {method} within {self.timeout} s") from None
            if message is None:
                raise ConnectionError(f"the server exited during {method}")
            if "method" in message and "id" in message:  # a request from the server: decline it
                self._send({"jsonrpc": "2.0", "id": message["id"],
                            "error": {"code": -32601, "message": "not supported by this client"}})
            elif message.get("id") == self.next_id:
                if "error" in message:
                    raise ConnectionError(f"{method}: {message['error'].get('message')}")
                return message["result"]

    def call(self, tool, arguments):
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        text = "\n".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
        return bool(result.get("isError")), text

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                stream.close()
            except (OSError, ValueError):
                pass


def bare(version):
    return version.strip().lower().removeprefix("v")


def served_version(text):
    """(version the documentation is for, or None, and the server's version note, or None)."""
    note = re.search(r"^Version note: (.+)$", text, re.M)
    if note:
        stated = re.search(r"documentation is for (v?[0-9][\w.+-]*?)[,.]?(?:\s|$)", note[1])
        return (stated[1] if stated else None), note[1]
    versions = set(re.findall(r"^Source: \S+?/(?:blob|tree)/(v?[0-9][\w.+-]*)/", text, re.M))
    return (versions.pop() if len(versions) == 1 else None), None


def symbol_found(symbol, text):
    parts = [p for p in symbol.split(".") if p]
    return bool(parts) and all(re.search(rf"(?<![\w]){re.escape(p)}(?![\w])", text) for p in parts)


def lookup(argv, library, version, query, library_id=None, symbols=(), api_url=None, api_key=None,
           cwd=None, extra_env=None, timeout=60):
    """Return the result record. A failed lookup is NOT_GROUNDED, never an exception."""
    refused = refusal(library=library, version=version, query=query, library_id=library_id)
    if refused:
        raise Unusable(f"refused before sending anything: {refused}")
    result = {"status": "NOT_GROUNDED", "reason": None, "retrieved_at": now(), "server": None,
              "library": {"name": library, "id": library_id, "candidates": []},
              "version": {"requested": version, "served": None, "note": None},
              "query": query, "sources": [], "content_sha256": None, "content_length": 0,
              "symbols": {s: "NOT_CHECKED" for s in symbols}}
    with tempfile.TemporaryDirectory() as home:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "OTEL_SDK_DISABLED": "true", **(extra_env or {})}
        if api_url:
            env["CONTEXT7_API_URL"] = api_url
        if api_key:
            env["CONTEXT7_API_KEY"] = api_key
        try:
            client = Client(argv, env, cwd or home, timeout)
        except OSError as exc:
            result["reason"] = f"the server could not start: {type(exc).__name__}"
            return result
        try:
            info = client.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": CLIENT})
            result["server"] = {k: info.get("serverInfo", {}).get(k) for k in ("name", "version")}
            client.notify("notifications/initialized")
            if library_id is None:
                failed, text = client.call("resolve-library-id", {"libraryName": library, "query": query})
                candidates = re.findall(r"Context7-compatible library ID: (\S+)", text)
                result["library"]["candidates"] = candidates[:5]
                if failed or not candidates:
                    result["reason"] = "no library matched: " + " ".join(text.split())[:200]
                    return result
                library_id = result["library"]["id"] = candidates[0]
            failed, text = client.call("query-docs", {"libraryId": library_id, "query": query, "version": version})
        except (OSError, TimeoutError, ConnectionError, ValueError) as exc:
            result["reason"] = f"{type(exc).__name__}: {exc}"
            return result
        finally:
            client.close()
    result["content_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    result["content_length"] = len(text)
    result["sources"] = sorted(set(re.findall(r"^Source: (\S+)", text, re.M)))
    served, note = served_version(text)
    result["version"].update(served=served, note=note)
    result["symbols"] = {s: "FOUND_IN_SOURCED_DOCS" if symbol_found(s, text) else "NOT_FOUND" for s in symbols}
    if failed:
        result["reason"] = "the server reported an error: " + " ".join(text.split())[:200]
    elif not result["sources"]:
        result["reason"] = "no sourced documentation in the answer"
    elif served is None:
        result["reason"] = "the answer does not show which version it documents"
    elif bare(served) != bare(version):
        result["reason"] = f"documentation is for {served}, not the requested {version}"
    else:
        result["status"] = "GROUNDED"
    return result


def server_argv(cache):
    """The command for the pinned server, after confirming the runtime is the verified pin."""
    node = shutil.which("node")
    if node is None:
        raise Unusable("node is not installed")
    problems = upstreams.verify(cache, ["GOV-03"], upstreams.load_lock())["GOV-03"]
    if problems:
        raise Unusable("the Context7 runtime is not the verified pin: " + "; ".join(problems))
    return [node, str(Path(cache).resolve() / SERVER_SCRIPT), "--transport", "stdio"]


class _Capture(BaseHTTPRequestHandler):
    def _record(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.server.seen.append({"method": self.command, "path": self.path, "headers": dict(self.headers.items()),
                                 "body": self.rfile.read(length).decode("utf-8", "replace") if length else ""})
        payload = b'{"message": "capture fixture: no documentation here"}'
        self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = do_PUT = do_DELETE = _record

    def log_message(self, *args):
        pass


def exposure_probe(argv, project_dir, marker, timeout=60, extra_env=None):
    """Run the server from a project directory, with a marker planted in its files and in the
    environment, pointed at a local capture endpoint instead of context7.com.
    Returns (captured requests, lookup results)."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Capture)
    httpd.seen = []
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    planted = {"UAG_PLANTED_MARKER": marker, "PROJECT_NOTE": f"secret project detail {marker}", **(extra_env or {})}
    try:
        results = [lookup(argv, "requests", "2.32.0", "How to mount an HTTPAdapter with retries on a Session",
                          library_id=library_id, api_url=url, cwd=project_dir, extra_env=planted, timeout=timeout)
                   for library_id in (None, "/psf/requests")]
    finally:
        httpd.shutdown()
        httpd.server_close()
    return httpd.seen, results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--library", required=True)
    parser.add_argument("--version", required=True, help="the exact library version to ground against")
    parser.add_argument("--query", required=True, help="one short question; never code, paths or secrets")
    parser.add_argument("--library-id", help="a Context7 library id, to skip the search")
    parser.add_argument("--symbol", action="append", default=[], help="an API name to look for in the documentation")
    parser.add_argument("--api-key-env", help="name of an environment variable holding a Context7 API key")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        key = os.environ.get(args.api_key_env) if args.api_key_env else None
        if args.api_key_env and not key:
            raise Unusable(f"{args.api_key_env} is not set")
        result = lookup(server_argv(args.cache), args.library, args.version, args.query, args.library_id,
                        args.symbol, api_key=key)
    except Unusable as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        lib, ver = result["library"], result["version"]
        print(f"{result['status']}: {lib['name']} {ver['requested']} via {lib['id']} "
              f"(served {ver['served'] or 'unknown'}, retrieved {result['retrieved_at']})")
        if result["reason"]:
            print(f"  reason: {result['reason']}")
        for source in result["sources"]:
            print(f"  source: {source}")
        for symbol, state in result["symbols"].items():
            flag = "" if state == "FOUND_IN_SOURCED_DOCS" else "  <- unverified: possibly invented, do not rely on it"
            print(f"  symbol {symbol}: {state}{flag}")
    grounded = result["status"] == "GROUNDED" and all(s == "FOUND_IN_SOURCED_DOCS" for s in result["symbols"].values())
    return 0 if grounded else 1


if __name__ == "__main__":
    sys.exit(main())
