"""Read and verify Windows updates from the project's GitHub Releases."""

from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


VERSION = "1.2.0"
RELEASES = "https://github.com/l7047130-eng/typing-bridge/releases"
RELEASE_PAGE = f"{RELEASES}/latest"
API = "https://api.github.com/repos/l7047130-eng/typing-bridge/releases"
INSTALLER = "TypingBridge-Windows-x64-Setup.exe"
MAX_SIZE = 256 * 1024 * 1024
HOSTED_ASSETS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com",
                 "github-releases.githubusercontent.com"}


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Update:
    version: str
    size: int
    digest: str


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, accept="application/vnd.github+json"):
    headers = {"Accept": accept, "User-Agent": "TypingBridge-Updater"}
    return build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=15)


def version_tuple(version):
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version):
        raise ValueError("invalid version")
    return tuple(map(int, version.split(".")))


def github_error(error):
    if isinstance(error, HTTPError):
        return UpdateError(f"GitHub 返回 HTTP {error.code}，请稍后重试或打开发布页。")
    return UpdateError("连接 GitHub 失败，请检查网络后重试。")


def check_update():
    try:
        with request(f"{API}/latest") as response:
            release = json.loads(response.read(512 * 1024))
        version = release["tag_name"].removeprefix("v")
        if version_tuple(version) <= version_tuple(VERSION):
            return None
        asset = next(item for item in release["assets"] if item["name"] == INSTALLER)
        size, digest = asset["size"], asset["digest"]
        if type(size) is not int or not 0 < size <= MAX_SIZE or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
            raise ValueError("invalid asset")
        return Update(version, size, digest[7:].lower())
    except HTTPError as error:
        error.close()
        raise github_error(error) from error
    except (URLError, OSError, HTTPException) as error:
        raise github_error(error) from error
    except (AttributeError, KeyError, StopIteration, TypeError, ValueError, RecursionError) as error:
        raise UpdateError("GitHub 发布版本缺少有效的 Windows 安装包或校验值。") from error


def asset_response(update):
    try:
        return request(f"{RELEASES}/download/v{update.version}/{INSTALLER}", accept="application/octet-stream")
    except HTTPError as error:
        target = error.headers.get("Location", "")
        if error.code not in (301, 302, 303, 307, 308):
            raise
        error.close()
        redirect = urlsplit(target)
        if (redirect.scheme != "https" or redirect.hostname not in HOSTED_ASSETS
                or redirect.username is not None or redirect.port not in (None, 443)):
            raise UpdateError("GitHub 安装包的下载地址无效。") from error
        return request(target, accept="application/octet-stream")


def download_update(update, folder):
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / f"TypingBridge-{update.version}-{update.digest[:12]}-Setup.exe"
    digest = hashlib.sha256()
    received = 0
    pending = None
    try:
        with asset_response(update) as source:
            with NamedTemporaryFile(dir=folder, suffix=".download", delete=False) as output:
                pending = Path(output.name)
                while chunk := source.read(64 * 1024):
                    received += len(chunk)
                    if received > update.size:
                        raise UpdateError("安装包大小校验失败。")
                    digest.update(chunk)
                    output.write(chunk)
        if received != update.size or digest.hexdigest() != update.digest:
            raise UpdateError("安装包校验失败。请重新下载。")
        pending.replace(destination)
        return destination
    except HTTPError as error:
        error.close()
        raise github_error(error) from error
    except (URLError, TimeoutError, HTTPException) as error:
        raise github_error(error) from error
    except ValueError as error:
        raise UpdateError("GitHub 安装包的下载地址无效。") from error
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
