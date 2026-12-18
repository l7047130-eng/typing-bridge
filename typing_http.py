"""Serve the pairing page and authenticated, encrypted text messages."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import socket
import threading
from pathlib import Path

from nacl.bindings import (
    crypto_aead_xchacha20poly1305_ietf_decrypt as decrypt,
    crypto_aead_xchacha20poly1305_ietf_encrypt as encrypt,
)
from nacl.exceptions import CryptoError
from nacl.utils import random

from typing_hub import HubError


ASSETS = Path(__file__).with_name("web")
ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/touchpad.js": ("touchpad.js", "text/javascript; charset=utf-8"),
    "/sodium.js": ("sodium.js", "text/javascript; charset=utf-8"),
    "/icon.png": ("icon.png", "image/png"),
}
MAX_REQUEST = 54000  # Edit plus the UTF-8 field state it was based on.
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{12,64}\Z")


def b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def from_b64(value):
    if not isinstance(value, str):
        raise ValueError("expected base64 text")
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def pack(key, context, payload):
    nonce = random(24)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return b64(nonce + encrypt(data, context.encode("ascii"), nonce, key))


def unpack(key, context, payload):
    raw = from_b64(payload)
    if len(raw) < 40:
        raise ValueError("short encrypted payload")
    data = json.loads(decrypt(raw[24:], context.encode("ascii"), raw[:24], key))
    if not isinstance(data, dict):
        raise ValueError("expected object")
    return data


class TypingServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, address, hub):
        self.hub = hub
        self.slots = threading.BoundedSemaphore(32)
        self.external_origin = None
        self.instance_id = b64(random(16))
        super().__init__(address, Handler)

    def set_external_origin(self, origin):
        self.external_origin = origin

    def accepts_origin(self, origin, host):
        return not origin or origin in (f"http://{host}", self.external_origin)

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(5)
        return client, address

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "TypingBridge/1"
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *_):
        pass

    def respond(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def json(self, status, payload):
        self.respond(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length") not in (None, "0"):
            self.close_connection = True
            self.json(400, {"error": "invalid"})
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/status":
            self.json(200, {"receiver": self.server.instance_id})
            return
        asset = ROUTES.get(path)
        if asset is None:
            self.json(404, {"error": "not_found"})
            return
        name, content_type = asset
        self.respond(200, (ASSETS / name).read_bytes(), content_type)

    def do_POST(self):
        path = self.path
        if path not in {"/api/join", "/api/session"}:
            self.close_connection = True
            self.json(404, {"error": "not_found"})
            return
        origin = self.headers.get("Origin")
        if not self.server.accepts_origin(origin, self.headers.get("Host", "")):
            self.close_connection = True
            self.json(403, {"error": "invalid_origin"})
            return
        if self.headers.get_content_type() != "application/json":
            self.close_connection = True
            self.json(415, {"error": "invalid"})
            return
        hub = self.server.hub
        joining = path == "/api/join"
        try:
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                raise ValueError("invalid request framing")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST:
                self.close_connection = True
                self.json(413, {"error": "invalid"})
                return
            outer = json.loads(self.rfile.read(length))
            identifier = outer["id"]
            if not isinstance(identifier, str) or not ID_PATTERN.fullmatch(identifier):
                raise ValueError("invalid id")
            key = hub.join_key(identifier) if joining else hub.session_key(identifier)
            if key is None:
                self.json(401, {"error": "unauthorized"})
                return
            context = f"typing-bridge-v1:{path}:{identifier}"
            body = unpack(key, context + ":request", outer["data"])
            request = body.get("request")
            if not isinstance(request, str) or not ID_PATTERN.fullmatch(request):
                raise ValueError("invalid request")
        except (KeyError, TypeError, ValueError, CryptoError, socket.timeout):
            self.close_connection = True
            self.json(400, {"error": "invalid"})
            return
        try:
            if joining:
                claim, name = body.get("claim"), body.get("name")
                if not isinstance(claim, str) or not ID_PATTERN.fullmatch(claim) or not isinstance(name, str):
                    raise HubError("invalid")
                device, session = hub.join(identifier, claim, name)
                result = {"ok": True, "id": device, "key": b64(session)}
            else:
                result = hub.operate(identifier, body)
        except HubError as error:
            result = {"ok": False, "error": error.code}
        self.json(200, {"data": pack(key, context + ":response", {**result, "request": request})})
