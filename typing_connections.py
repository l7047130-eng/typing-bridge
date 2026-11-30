"""Choose a local, USB, or HTTPS address for the pairing QR."""

from http.client import HTTPException, HTTPSConnection
import json
import re
import shutil
import socket
import ssl
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlsplit


QUICK_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LAN = "局域网连接"
USB = "Android USB"
HTTPS = "跨网络 HTTPS"


def https_origin(value):
    problem = "请输入完整的 HTTPS 域名地址，地址不要带路径。"
    if not isinstance(value, str) or re.search(r"[\s\\\x00-\x1f\x7f]", value.strip()):
        raise ValueError(problem)
    try:
        parsed = urlsplit(value.strip())
    except ValueError as error:
        raise ValueError(problem) from error
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("HTTPS 端口无效。") from error
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or "?" in value or "#" in value):
        raise ValueError(problem)
    if port == 0:
        raise ValueError("HTTPS 端口无效。")
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    else:
        try:
            host = host.encode("idna").decode("ascii").lower()
        except UnicodeError as error:
            raise ValueError(problem) from error
        if not re.fullmatch(r"[a-z0-9.-]+", host):
            raise ValueError(problem)
    return f"https://{host}" + (f":{port}" if port not in (None, 443) else "")


class ConnectionSetupError(Exception):
    pass


def check_public_url(address, instance_id):
    parsed = urlsplit(https_origin(address))
    connection = HTTPSConnection(parsed.hostname, parsed.port, timeout=5)
    try:
        connection.request("GET", "/api/status")
        response = connection.getresponse()
        if response.status != 200:
            raise ConnectionSetupError(f"固定域名返回 HTTP {response.status}。请检查隧道和接收端的端口。")
        status = json.loads(response.read(512))
    except socket.gaierror as error:
        raise ConnectionSetupError("无法解析固定域名，请检查 DNS 记录。") from error
    except ssl.SSLCertVerificationError as error:
        raise ConnectionSetupError("固定域名的 HTTPS 证书验证失败。") from error
    except (OSError, HTTPException) as error:
        raise ConnectionSetupError("无法连接固定域名，请检查网络、隧道和接收端。") from error
    except (ValueError, RecursionError) as error:
        raise ConnectionSetupError("固定域名没有转发到当前的接收端。") from error
    finally:
        connection.close()
    if not isinstance(status, dict) or status.get("receiver") != instance_id:
        raise ConnectionSetupError("固定域名没有转发到当前的接收端。")


class Connections:
    def __init__(self, local_address, server, public_url=None):
        self.local = local_address
        self.local_options = (local_address,) if local_address else ()
        self.local_selection = None
        self.server = server
        self.custom = https_origin(public_url) if public_url else None
        self.lock = threading.RLock()
        self.address = local_address
        self.mode = LAN
        self.error = ""
        self.started = ""
        self.job = 0
        self.process = None
        self.reverse = None

    def view(self):
        with self.lock:
            return self.mode, self.address, self.started, self.error

    def lan_view(self):
        with self.lock:
            return self.local_options, self.local_selection

    def update_lan_addresses(self, addresses):
        with self.lock:
            self.local_options = tuple(addresses)
            if self.local_selection not in self.local_options:
                self.local_selection = None
            self.refresh_lan_address()

    def select_lan_address(self, address):
        with self.lock:
            if address is None or address in self.local_options:
                self.local_selection = address
                self.refresh_lan_address()

    def refresh_lan_address(self):
        address = self.local_selection or next(iter(self.local_options), "")
        if address == self.local:
            return
        self.local = address
        if self.mode == LAN:
            self.address = address
            if not self.started:
                self.server.hub.rotate_invite()

    def choose(self, mode):
        with self.lock:
            self.job += 1
            job = self.job
            self.started = mode if mode != LAN else ""
            self.error = ""
            old_process, old_reverse = self.process, self.reverse
            self.process, self.reverse = None, None
            self.address, self.mode = self.local, LAN
            self.server.set_external_origin(None)
            self.server.hub.rotate_invite()
            address = self.custom
        threading.Thread(target=self.configure, args=(job, mode, address, old_process, old_reverse), daemon=True).start()

    def set_public_url(self, address):
        with self.lock:
            self.custom = address
            if self.mode == HTTPS or self.started == HTTPS:
                self.choose(HTTPS)

    def configure(self, job, mode, address, process, reverse):
        self.cleanup(process, reverse)
        try:
            if mode == USB:
                self.usb(job)
            elif mode == HTTPS:
                if address:
                    check_public_url(address, self.server.instance_id)
                    self.publish(job, mode, address)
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
                self.publish(job, USB, f"http://127.0.0.1:{port}")
                return
        self.cleanup(None, reverse)

    def tunnel_stopped(self, job, reason):
        with self.lock:
            if job != self.job:
                return
            self.process = None
            self.server.set_external_origin(None)
            self.address, self.mode = self.local, LAN
            self.started = ""
            self.error = reason
            self.server.hub.rotate_invite()

    def tunnel(self, job):
        executable = shutil.which("cloudflared")
        portable = Path(__file__).with_name(".tools") / "cloudflared.exe"
        if not executable and portable.is_file():
            executable = str(portable)
        if not executable:
            raise ConnectionSetupError("找不到 cloudflared。可安装后重试，或配置固定域名。")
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
        reason = "临时 HTTPS 通道已停止。可重试、使用局域网连接或配置固定域名。"
        try:
            with process.stdout:
                for line in process.stdout:
                    match = QUICK_URL.search(line)
                    if match:
                        address = match.group()
                    if "Registered tunnel connection" in line:
                        connected = True
                    if "provisioning failed with status 429" in line:
                        reason = "Cloudflare 临时通道限流（429）。可稍后重试，或配置固定域名。"
                    if address and connected:
                        self.publish(job, HTTPS, address)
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
