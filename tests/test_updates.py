from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from typing_updates import INSTALLER, MANIFEST, RELEASE_PAGE, RELEASES, VERSION, Update, UpdateError
from typing_updates import asset_response, check_update, clear_update_cache, download_update, release_download


class UpdateTests(TestCase):
    def setUp(self):
        self.payload = b"test installer contents"
        self.digest = sha256(self.payload).hexdigest()
        self.version = "99.10.2"
        self.update = Update(self.version, len(self.payload), self.digest)

    def test_checks_only_the_windows_asset_on_a_new_release(self):
        release = {"tag_name": f"v{self.version}", "assets": [
            {"name": "TypingBridge-Android.apk", "id": 13},
            {"name": INSTALLER, "id": 12, "size": len(self.payload), "digest": f"sha256:{self.digest}"},
        ]}
        with patch("typing_updates.request", return_value=BytesIO(json.dumps(release).encode())):
            self.assertEqual(check_update(), self.update)
        release["tag_name"] = f"v{VERSION}"
        with patch("typing_updates.request", return_value=BytesIO(json.dumps(release).encode())):
            self.assertIsNone(check_update())
        release["tag_name"] = f"v{self.version}"
        release["assets"][1]["digest"] = None
        with patch("typing_updates.request", return_value=BytesIO(json.dumps(release).encode())):
            with self.assertRaises(UpdateError):
                check_update()

    def test_redirect_requires_an_https_github_asset_host(self):
        source = f"{RELEASES}/download/v{self.version}/{INSTALLER}"
        target = "https://release-assets.githubusercontent.com/example"
        redirect = HTTPError(source, 302, "Found", {"Location": target}, BytesIO())
        with patch("typing_updates.request", side_effect=[redirect, BytesIO(self.payload)]) as request:
            with asset_response(self.update) as response:
                self.assertEqual(response.read(), self.payload)
            request.assert_any_call(source)
            request.assert_called_with(target)
        redirect = HTTPError(source, 302, "Found", {"Location": "http://release-assets.githubusercontent.com/example"},
                             BytesIO())
        with patch("typing_updates.request", side_effect=redirect) as request:
            with self.assertRaises(UpdateError):
                asset_response(self.update)
            request.assert_called_once()

    def test_latest_manifest_can_redirect_via_the_versioned_release(self):
        start = f"{RELEASE_PAGE}/download/{MANIFEST}"
        versioned = f"{RELEASES}/download/v{self.version}/{MANIFEST}"
        cdn = "https://release-assets.githubusercontent.com/manifest"
        redirects = [HTTPError(start, 302, "Found", {"Location": versioned}, BytesIO()),
                     HTTPError(versioned, 302, "Found", {"Location": cdn}, BytesIO())]
        with patch("typing_updates.request", side_effect=[*redirects, BytesIO(b"{}")]):
            with release_download(start, MANIFEST) as response:
                self.assertEqual(response.read(), b"{}")

    def test_only_verified_download_becomes_an_installer(self):
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            with patch("typing_updates.asset_response", return_value=BytesIO(b"X" * self.update.size)):
                with self.assertRaises(UpdateError):
                    download_update(self.update, folder)
                self.assertEqual(list(folder.iterdir()), [])
            with patch("typing_updates.asset_response", return_value=BytesIO(self.payload)):
                installer = download_update(self.update, folder)
                self.assertEqual(installer.read_bytes(), self.payload)
                self.assertEqual(installer.suffix, ".exe")
                self.assertEqual(list(folder.iterdir()), [installer])

    def test_update_replaces_one_installer_and_prunes_legacy_downloads(self):
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            legacy = folder / "TypingBridge-1.3.0-0123456789ab-Setup.exe"
            legacy.write_bytes(b"old installer")
            untouched = folder / "notes.txt"
            untouched.write_text("keep", encoding="utf-8")
            with patch("typing_updates.asset_response", return_value=BytesIO(self.payload)):
                installer = download_update(self.update, folder)
            self.assertEqual(installer.name, INSTALLER)
            self.assertEqual(set(folder.iterdir()), {installer, untouched})
            clear_update_cache(folder, before=0)
            self.assertTrue(installer.exists())
            clear_update_cache(folder)
            self.assertEqual(list(folder.iterdir()), [untouched])
