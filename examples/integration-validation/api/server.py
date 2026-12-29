"""QUOTE-1: price a delivery by weight, as described in openapi.json. Standard library only.

    python3 server.py PORT        serves on 127.0.0.1 until it is stopped
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count

LIGHTEST, HEAVIEST = 1, 30000
BANDS = ((1000, 450), (5000, 700), (10000, 950), (HEAVIEST, 1600))  # up to so many grams, price in cents
EXPRESS = 500
QUOTES, NUMBERS = {}, count(1)


class Refused(Exception):
    def __init__(self, status, reason, **headers):
        super().__init__(reason)
        self.status, self.headers = status, headers


def price(weight_grams, express):
    band = next(cents for limit, cents in BANDS if weight_grams <= limit)
    return band + (EXPRESS if express else 0)


def create(body):
    try:
        request = json.loads(body)
    except ValueError as exc:
        raise Refused(400, "the body is not JSON") from exc
    if not isinstance(request, dict) or not {"weight_grams"} <= set(request) <= {"weight_grams", "express"}:
        raise Refused(400, "give weight_grams and, if wanted, express")
    weight, express = request["weight_grams"], request.get("express", False)
    if type(weight) is float and weight.is_integer():
        weight = int(weight)  # JSON does not tell 5 from 5.0
    if type(weight) is not int or not LIGHTEST <= weight <= HEAVIEST:
        raise Refused(400, f"weight_grams must be a whole number from {LIGHTEST} to {HEAVIEST}")
    if type(express) is not bool:
        raise Refused(400, "express must be true or false")
    quote = {"id": f"q{next(NUMBERS)}", "weight_grams": weight, "express": express, "price_cents": price(weight, express)}
    QUOTES[quote["id"]] = quote
    return 201, quote


def read(quote_id):
    if quote_id not in QUOTES:
        raise Refused(404, "no such quote")
    return 200, QUOTES[quote_id]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    wbufsize = -1  # one packet per answer

    def route(self, body):
        path = self.path.split("?", 1)[0]
        if path == "/quotes":
            if self.command != "POST":
                raise Refused(405, "only POST", Allow="POST")
            if self.headers.get_content_type() != "application/json":
                raise Refused(415, "send application/json")
            return create(body)
        found = re.fullmatch(r"/quotes/([^/]+)", path)
        if not found:
            raise Refused(404, "no such page")
        if self.command != "GET":
            raise Refused(405, "only GET", Allow="GET")
        return read(found[1])

    def answer(self):
        body, headers = self.rfile.read(int(self.headers.get("Content-Length") or 0)), {}
        try:
            status, content = self.route(body)
        except Refused as exc:
            status, content, headers = exc.status, {"error": str(exc)}, exc.headers
        except Exception as exc:  # a defect, not a refusal
            status, content = 500, {"error": type(exc).__name__}
        data = json.dumps(content).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": len(data), **headers}.items():
            self.send_header(name, str(value))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = do_TRACE = do_QUERY = answer

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
