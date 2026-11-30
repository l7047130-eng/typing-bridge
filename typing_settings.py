"""Store the receiver's HTTPS address and touchpad permission for this Windows user."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from typing_connections import https_origin


class HttpsSettings:
    def __init__(self, path=None, override=None):
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        self.path = path if path is not None else local / "TypingBridge" / "settings.json"
        self.locked = override is not None
        self.address = override
        self.saved_address = None
        self.pointer_allowed = False
        self.warning = ""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("invalid settings")
            self.pointer_allowed = data.get("pointer_allowed") is True
            value = data.get("public_url")
            self.saved_address = https_origin(value) if value is not None else None
            if not self.locked:
                self.address = self.saved_address
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, RecursionError):
            if not self.locked:
                self.warning = "无法读取已保存的 HTTPS 设置，当前使用临时地址。"

    def save(self, address):
        if self.locked:
            raise ValueError("当前地址由 --public-url 指定。")
        address = https_origin(address) if address is not None else None
        self.write(address, self.pointer_allowed)
        self.saved_address = self.address = address
        self.warning = ""

    def save_pointer(self, enabled):
        self.write(self.saved_address, enabled)
        self.pointer_allowed = enabled

    def write(self, address, pointer_allowed):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        pending = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as output:
                pending = Path(output.name)
                json.dump({"public_url": address, "pointer_allowed": pointer_allowed}, output, ensure_ascii=False)
                output.write("\n")
            pending.replace(self.path)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
