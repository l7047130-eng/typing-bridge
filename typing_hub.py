"""In-memory pairing, text relay, and Windows target state."""

from collections import deque
from dataclasses import dataclass, field
from functools import wraps
import base64
import hashlib
import secrets
import threading
import time

from typing_shortcuts import CATALOG, resolve_shortcut


DESKTOP = "desktop"
MAX_TEXT = 4000


def token(size=18):
    return base64.urlsafe_b64encode(secrets.token_bytes(size)).decode().rstrip("=")


def synchronized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return call


class HubError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class FieldUnavailable:
    reason: str


@dataclass(frozen=True)
class Target:
    window: int
    control: int
    pid: int
    label: str = field(compare=False)


@dataclass
class Peer:
    name: str
    key: bytes
    invite: str
    claim: str
    invite_key: bytes
    seen_at: float
    seq: int = 0
    last_request: str = ""
    last_result: dict = field(default_factory=dict)
    inbox: deque = field(default_factory=lambda: deque(maxlen=24))
    pointer_seq: int = 0


class Hub:
    def __init__(self, read_target, insert_text, desktop_name="这台电脑", mouse=None, edit_text=None,
                 read_field=None, shortcut=None):
        self.lock = threading.RLock()
        self.read_target = read_target
        self.insert_text = insert_text
        self.edit_text = edit_text
        self.read_field = read_field
        self.shortcut = shortcut
        self.shared_device = None
        self.desktop_name = desktop_name
        self.peers = {}
        self.desktop_inbox = deque(maxlen=24)
        self.target = None
        self.generation = 0
        self.preview = None
        self.mouse = mouse
        self.pointer_enabled = False
        self.drag_device = None
        self.drag_expires = 0.0
        self.rotate_invite()

    @synchronized
    def rotate_invite(self):
        self.invite_id = token()
        self.invite_key = secrets.token_bytes(32)
        self.invite_expires = time.monotonic() + 600
        return self.invite_link_token()

    @synchronized
    def invite_link_token(self):
        if time.monotonic() >= self.invite_expires:
            return self.rotate_invite()
        return f"{self.invite_id}.{base64.urlsafe_b64encode(self.invite_key).decode().rstrip('=')}"

    @synchronized
    def join_key(self, invite):
        if invite == self.invite_id and time.monotonic() < self.invite_expires:
            return self.invite_key
        return next((p.invite_key for p in self.peers.values() if p.invite == invite), None)

    @synchronized
    def join(self, invite, claim, name):
        for device, peer in self.peers.items():
            if peer.invite == invite:
                if peer.claim != claim:
                    raise HubError("invite_used")
                peer.seen_at = time.monotonic()
                return device, peer.key
        if invite != self.invite_id or time.monotonic() >= self.invite_expires:
            raise HubError("invite_used")
        if len(self.peers) >= 12:
            raise HubError("device_limit")
        device = token()
        key = secrets.token_bytes(32)
        name = " ".join(name.split())[:24] or "移动设备"
        self.peers[device] = Peer(name, key, invite, claim, self.invite_key, time.monotonic())
        self.rotate_invite()
        return device, key

    @synchronized
    def session_key(self, device):
        peer = self.peers.get(device)
        return peer.key if peer is not None else None

    @synchronized
    def share_field(self, device):
        self.shared_device = device if device in self.peers else None

    @synchronized
    def revoke(self, device):
        if self.shared_device == device:
            self.shared_device = None
        if self.drag_device == device:
            self.release_pointer()
        self.peers.pop(device, None)
        if self.preview and self.preview["device"] == device:
            self.preview = None

    def refresh_target(self):
        target = self.read_target()
        if self.target != target:
            self.target = target
            self.generation += 1
            self.preview = None
        elif target is not None:
            self.target = target

    def target_state(self):
        return {
            "generation": self.generation,
            "status": "ready" if self.target else "idle",
            "label": self.target.label if self.target else "",
        }

    def devices(self):
        now = time.monotonic()
        return [
            {"id": device, "name": peer.name, "online": now - peer.seen_at < 12}
            for device, peer in self.peers.items()
        ]

    @synchronized
    def desktop_state(self):
        self.refresh_target()
        self.expire_pointer()
        preview = self.preview
        if preview and time.monotonic() - preview["updated"] > 8:
            self.preview = preview = None
        return {
            "target": self.target_state(),
            "preview": preview,
            "devices": self.devices(),
            "inbox": list(self.desktop_inbox),
            "pointer": self.pointer_enabled, "shared_device": self.shared_device,
        }

    @synchronized
    def enable_pointer(self, enabled):
        self.pointer_enabled = bool(enabled) and self.mouse is not None
        if not self.pointer_enabled:
            self.release_pointer()

    def release_pointer(self):
        if self.drag_device is None:
            return
        try:
            self.mouse(0, 0, 0, 0, None, False)
        except HubError:
            # Retain the lease so the desktop polling loop can retry release.
            self.drag_expires = time.monotonic() + 0.12
            return
        self.drag_device = None
        self.drag_expires = 0.0

    def expire_pointer(self):
        if self.drag_device is not None and time.monotonic() >= self.drag_expires:
            self.release_pointer()

    def move_pointer(self, device, peer, body):
        sequence = body.get("seq")
        if type(sequence) is not int or not peer.pointer_seq < sequence <= 2**53 - 1:
            raise HubError("pointer_stale")
        peer.pointer_seq = sequence
        self.expire_pointer()
        if not self.pointer_enabled:
            raise HubError("pointer_disabled")
        if self.drag_device not in (None, device):
            raise HubError("pointer_busy")
        values = [body.get(name, 0) for name in ("dx", "dy", "wheel", "horizontal")]
        tap, hold = body.get("tap"), body.get("hold", False)
        if (any(type(value) is not int or abs(value) > 1200 for value in values)
                or tap not in (None, "left", "right") or type(hold) is not bool
                or (hold and tap is not None)):
            raise HubError("invalid")
        held = self.drag_device == device
        self.mouse(*values, tap, hold if held != hold else None)
        if hold:
            self.drag_device = device
            self.drag_expires = time.monotonic() + 1.5
        else:
            self.drag_device = None
        return {"ok": True}

    @synchronized
    def desktop_send(self, device, text):
        self.deliver(DESKTOP, device, self.clean_text(text))

    @synchronized
    def clear_desktop_inbox(self):
        self.desktop_inbox.clear()

    def clean_text(self, text):
        if not isinstance(text, str):
            raise HubError("invalid")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(text) > MAX_TEXT or any(
            (ord(ch) < 32 and ch not in "\n\t") or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF
            for ch in text
        ):
            raise HubError("invalid_text")
        return text

    def deliver(self, sender, recipient, text):
        if not text.strip():
            raise HubError("empty")
        if recipient == DESKTOP:
            inbox = self.desktop_inbox
        elif recipient != sender and (peer := self.peers.get(recipient)):
            inbox = peer.inbox
        else:
            raise HubError("no_device")
        sender_name = self.desktop_name if sender == DESKTOP else self.peers[sender].name
        inbox.append({"id": token(9), "from": sender_name, "text": text, "time": int(time.time())})

    def apply(self, device, body):
        op = body.get("op")
        if not isinstance(op, str):
            raise HubError("invalid")
        if op == "clear":
            self.peers[device].inbox.clear()
            return
        text = "" if op == "shortcut" else self.clean_text(body.get("text"))
        if op == "relay":
            recipient = body.get("to")
            if not isinstance(recipient, str):
                raise HubError("invalid")
            self.deliver(device, recipient, text)
            return
        if op not in {"preview", "insert", "edit", "shortcut"}:
            raise HubError("invalid")
        self.refresh_target()
        expected = body.get("generation")
        if not self.target:
            raise HubError("ime_inactive")
        if type(expected) is not int or expected != self.generation:
            raise HubError("target_changed")
        if op == "shortcut":
            keys = resolve_shortcut(body.get("name"))
            if not self.shortcut or not keys:
                raise HubError("invalid")
            self.preview = None
            self.shortcut(self.target, keys)
            return
        if op == "edit" and "base" in body:
            if (device != self.shared_device or not self.read_field or not isinstance(body["base"], dict)
                    or self.read_field(self.target) != body["base"]):
                raise HubError("field_changed")
        if op == "preview":
            if text:
                self.preview = {
                    "text": text[-300:], "from": self.peers[device].name,
                    "device": device, "updated": time.monotonic(),
                }
            elif self.preview and self.preview["device"] == device:
                self.preview = None
            return
        delete = body.get("delete", 0) if op == "edit" else 0
        enter = body.get("enter", False) if op == "edit" else False
        arrow = body.get("arrow") if op == "edit" else None
        move_before = body.get("move_before", 0) if op == "edit" else 0
        move_after = body.get("move_after", 0) if op == "edit" else 0
        if (type(delete) is not int or not 0 <= delete <= MAX_TEXT or type(enter) is not bool
                or any(type(steps) is not int or abs(steps) > MAX_TEXT for steps in (move_before, move_after))
                or arrow not in (None, "up", "down", "left", "right") or (enter and arrow is not None)):
            raise HubError("invalid")
        base = body.get("base") if op == "edit" else None
        collapse = base and base["start"] != base["end"] and body.get("collapse") is True
        moving = move_before or move_after or collapse
        if not (text or delete or enter or arrow or moving):
            raise HubError("empty")
        # The platform rechecks the foreground immediately before sending one batch.
        try:
            if delete or enter or arrow or moving:
                if self.edit_text is None:
                    raise HubError("invalid")
                if collapse:
                    self.edit_text(self.target, delete, text, enter, arrow, move_before, move_after, True)
                elif moving:
                    self.edit_text(self.target, delete, text, enter, arrow, move_before, move_after)
                elif arrow is not None:
                    self.edit_text(self.target, delete, text, False, arrow)
                elif enter:
                    self.edit_text(self.target, delete, text, True)
                else:
                    self.edit_text(self.target, delete, text)
            else:
                self.insert_text(self.target, text)
        except HubError as error:
            if error.code == "target_changed":
                self.refresh_target()
            self.preview = None
            raise
        self.preview = None

    def operate(self, device, body):
        # Slow accessibility providers must not block the mouse or desktop refresh.
        field = None
        generation = None
        if body.get("op") == "sync" and body.get("mirror") is True and self.read_field:
            with self.lock:
                if device in self.peers and device == self.shared_device:
                    self.refresh_target()
                    target, generation = self.target, self.generation
            if generation is not None and target:
                field = self.read_field(target)
        with self.lock:
            return self._operate(device, body, generation, field)

    def _operate(self, device, body, generation, field):
        peer = self.peers.get(device)
        if peer is None:
            raise HubError("unauthorized")
        peer.seen_at = time.monotonic()
        if body.get("op") == "pointer":
            return self.move_pointer(device, peer, body)
        self.refresh_target()
        if body.get("op") == "sync":
            inbox_id = peer.inbox[-1]["id"] if peer.inbox else ""
            if device != self.shared_device or generation != self.generation:
                field = None
            reason = None
            if isinstance(field, FieldUnavailable):
                reason, field = field.reason, None
            revision = hashlib.sha256(repr(field).encode()).hexdigest() if field else None
            return {
                "ok": True, "name": peer.name, "seq": peer.seq, "pointer": self.pointer_enabled,
                "pointer_seq": peer.pointer_seq,
                "shortcuts": CATALOG if self.shortcut and body.get("catalog") else None,
                "sharing": device == self.shared_device,
                "field_reason": reason,
                "revision": revision,
                "field": field if revision != body.get("revision") else None,
                "target": self.target_state(), "inbox_id": inbox_id,
                "inbox": list(peer.inbox) if inbox_id != body.get("inbox_id") else None,
                "devices": [{"id": DESKTOP, "name": self.desktop_name, "online": True}]
                + [item for item in self.devices() if item["id"] != device],
            }
        sequence, request = body.get("seq"), body.get("request")
        if type(sequence) is not int or not 0 < sequence <= 2**53 - 1:
            raise HubError("invalid")
        if sequence == peer.seq and request == peer.last_request:
            return peer.last_result
        if sequence <= peer.seq:
            return {"ok": False, "error": "stale", "target": self.target_state()}
        try:
            self.apply(device, body)
            result = {"ok": True, "target": self.target_state()}
        except HubError as error:
            result = {"ok": False, "error": error.code, "target": self.target_state()}
        peer.seq = sequence
        peer.last_request = request
        peer.last_result = result
        return result
