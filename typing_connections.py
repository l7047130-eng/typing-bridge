"""Choose a local, USB, or HTTPS address for the pairing QR."""

import re
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlsplit


QUICK_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def https_origin(value):
    parsed = urlsplit(value.strip())
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("HTTPS 端口无效。") from error
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("请输入完整的 HTTPS 域名地址，地址不要带路径。")
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    return f"https://{host}" + (f":{port}" if port not in (None, 443) else "")


class ConnectionSetupError(Exception):
    pass


class Connections:
    def __init__(self, local_address, server, public_url=None):
        self.local = local_address
        self.server = server
        self.custom = https_origin(public_url) if public_url else None
        self.lock = threading.RLock()
        self.address = local_address
        self.mode = "直连"
        self.error = ""
        self.started = ""
        self.job = 0
        self.process = None
        self.reverse = None

    def view(self):
        with self.lock:
            return self.mode, self.address, self.started, self.error

    def choose(self, mode):
        with self.lock:
            self.job += 1
            job = self.job
            self.started = mode if mode != "直连" else ""
            self.error = ""
            old_process, old_reverse = self.process, self.reverse
            self.process, self.reverse = None, None
            self.address, self.mode = self.local, "直连"
            self.server.set_external_origin(None)
            self.server.hub.rotate_invite()
        threading.Thread(target=self.configure, args=(job, mode, old_process, old_reverse), daemon=True).start()

    def configure(self, job, mode, process, reverse):
        self.cleanup(process, reverse)
        try:
            if mode == "Android USB":
                self.usb(job)
            elif mode == "跨网络 HTTPS":
                if self.custom:
                    self.publish(job, mode, self.custom)
                else:
                    self.tunnel(job)
        except (ConnectionSetupError, OSError) as error:
            with self.lock:
                if job == self.job:
                    self.error = str(error)
                    self.started = ""

    def adb_output(self, adb, *args):
        try:
            response = subprocess.run([adb, *args], capture_output=True, text=True,
                                      timeout=7, creationflags=HIDDEN, errors="replace")
        except subprocess.TimeoutExpired as error:
            raise ConnectionSetupError("等待 Android 超时，请检查 USB 调试授权。") from error
        if response.returncode:
            raise ConnectionSetupError("未能连接已授权的 Android USB 设备。请只连接一台，并确认手机上的调试授权。")
        return response.stdout.strip()

    def usb(self, job):
        adb = shutil.which("adb")
        portable = Path(__file__).with_name(".tools") / "adb" / "adb.exe"
        if not adb and portable.is_file():
            adb = str(portable)
        if not adb:
            raise ConnectionSetupError("找不到 adb。安装 Android Platform-Tools 后把 adb 加入 PATH。")
        serial = self.adb_output(adb, "-d", "get-serialno")
        port = self.adb_output(adb, "-s", serial, "reverse", "--no-rebind", "tcp:0",
                               f"tcp:{self.server.server_port}")
        if not port.isdecimal() or not 0 < int(port) < 65536:
            raise ConnectionSetupError("adb 没有返回有效的 USB 转发端口。请更新 Platform-Tools。")
        reverse = (adb, serial, port)
        with self.lock:
            if job == self.job:
                self.reverse = reverse
                self.publish(job, "Android USB", f"http://127.0.0.1:{port}")
                return
        self.cleanup(None, reverse)

    def tunnel_stopped(self, job, reason):
        with self.lock:
            if job != self.job:
                return
            self.process = None
            self.server.set_external_origin(None)
            self.address, self.mode = self.local, "直连"
            self.started = ""
            self.error = reason
            self.server.hub.rotate_invite()

    def tunnel(self, job):
        executable = shutil.which("cloudflared")
        portable = Path(__file__).with_name(".tools") / "cloudflared.exe"
        if not executable and portable.is_file():
            executable = str(portable)
        if not executable:
            raise ConnectionSetupError("找不到 cloudflared。可安装后重试，或启动时指定 --public-url。")
        process = subprocess.Popen([
            executable, "tunnel", "--protocol", "http2",
            "--url", f"http://127.0.0.1:{self.server.server_port}",
        ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", creationflags=HIDDEN)
        with self.lock:
            if job != self.job:
                process.terminate()
                process.communicate(timeout=4)
                return
            self.process = process

        def startup_timeout():
            with self.lock:
                if job == self.job and self.started and process.poll() is None:
                    process.terminate()

        timer = threading.Timer(28, startup_timeout)
        timer.daemon = True
        timer.start()
        address = None
        connected = False
        reason = "HTTPS 通道已停止。可重试、使用直连，或指定自己的 HTTPS 代理。"
        try:
            with process.stdout:
                for line in process.stdout:
                    match = QUICK_URL.search(line)
                    if match:
                        address = match.group()
                    if "Registered tunnel connection" in line:
                        connected = True
                    if "provisioning failed with status 429" in line:
                        reason = "Cloudflare 临时通道限流（429）。可稍后重试，或使用自有 HTTPS 代理。"
                    if address and connected:
                        self.publish(job, "跨网络 HTTPS", address)
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=4)
        finally:
            timer.cancel()
            self.tunnel_stopped(job, reason)

    def publish(self, job, mode, address):
        with self.lock:
            if job != self.job:
                return
            self.mode, self.address, self.started = mode, address, ""
            self.server.set_external_origin(address if address.startswith("https://") else None)

    @staticmethod
    def cleanup(process, reverse):
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass
        if reverse:
            adb, serial, port = reverse
            try:
                subprocess.run([adb, "-s", serial, "reverse", "--remove", f"tcp:{port}"],
                               capture_output=True, timeout=2, creationflags=HIDDEN)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def close(self):
        with self.lock:
            self.job += 1
            process, reverse = self.process, self.reverse
            self.process = self.reverse = None
            self.server.set_external_origin(None)
        self.cleanup(process, reverse)
