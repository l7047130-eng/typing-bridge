"""Store the receiver's optional public HTTPS address for this Windows user."""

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
        self.warning = ""
        if self.locked:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            value = data["public_url"]
            self.address = https_origin(value) if value is not None else None
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            self.warning = "无法读取已保存的 HTTPS 设置，当前使用临时地址。"

    def save(self, address):
        if self.locked:
            raise ValueError("当前地址由 --public-url 指定。")
        address = https_origin(address) if address is not None else None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        pending = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as output:
                pending = Path(output.name)
                json.dump({"public_url": address}, output, ensure_ascii=False)
                output.write("\n")
            pending.replace(self.path)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
        self.address = address
        self.warning = ""
