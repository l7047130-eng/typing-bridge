from io import StringIO
import json
from pathlib import Path
import socket
import ssl
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from app import lan_addresses
from typing_connections import HTTPS, LAN, ConnectionSetupError, Connections, check_public_url, https_origin
from typing_http import TypingServer
from typing_hub import Hub
from typing_settings import HttpsSettings


class ConnectionTests(TestCase):
    def setUp(self):
        hub = Hub(lambda: None, lambda *_: None)
        self.server = TypingServer(("127.0.0.1", 0), hub)
        self.addCleanup(self.server.server_close)
        self.connections = Connections("http://192.168.1.10:8765", self.server)
        self.addCleanup(self.connections.close)

    def test_https_proxy_accepts_only_the_configured_external_origin(self):
        self.assertEqual(https_origin("https://Typing.Example.com:443/"), "https://typing.example.com")
        for bad in ("http://typing.example.com", "https://user@host", "https://host/a", "https://host/#key",
                    "https://host?", "https://bad host", "https://host:0"):
            with self.assertRaises(ValueError):
                https_origin(bad)
        self.connections.publish(0, HTTPS, "https://typing.example.com")
        self.assertTrue(self.server.accepts_origin("https://typing.example.com", "localhost:8765"))
        self.assertFalse(self.server.accepts_origin("https://foreign.example.com", "localhost:8765"))
        self.connections.close()
        self.assertFalse(self.server.accepts_origin("https://typing.example.com", "localhost:8765"))

    def test_lan_discovery_skips_a_proxy_virtual_adapter(self):
        local = ("198.18.0.1", "192.168.43.10", "100.64.1.2", "127.0.0.1", "169.254.10.1")
        entries = [(socket.AF_INET, 0, 0, "", (address, 0)) for address in local]
        with patch("app.socket.socket") as probe, patch("app.socket.getaddrinfo", return_value=entries):
            probe.return_value.__enter__.return_value.getsockname.return_value = ("198.18.0.1", 0)
            self.assertEqual(lan_addresses(), ["192.168.43.10", "100.64.1.2"])

    def test_lan_refresh_preserves_manual_selection_and_rotates_stale_qr(self):
        wifi, hotspot = "http://10.0.0.9:8765", "http://192.168.43.10:8765"
        self.connections.update_lan_addresses([wifi, hotspot])
        self.assertEqual(self.connections.view()[:2], (LAN, wifi))
        self.connections.select_lan_address(hotspot)
        invite = self.server.hub.invite_link_token()
        self.connections.update_lan_addresses([wifi, hotspot])
        self.assertEqual(self.connections.view()[:2], (LAN, hotspot))
        self.assertEqual(self.server.hub.invite_link_token(), invite)
        self.connections.update_lan_addresses([wifi])
        self.assertEqual(self.connections.view()[:2], (LAN, wifi))
        self.assertNotEqual(self.server.hub.invite_link_token(), invite)
        self.connections.update_lan_addresses([])
        self.assertEqual(self.connections.view()[:2], (LAN, ""))

    def test_lan_refresh_does_not_interrupt_an_active_https_connection(self):
        address = "https://typing.example.com"
        self.connections.publish(0, HTTPS, address)
        previous = self.server.hub.invite_link_token()
        self.connections.update_lan_addresses(["http://192.168.43.10:8765"])
        self.assertEqual(self.connections.view()[:2], (HTTPS, address))
        self.assertEqual(self.server.hub.invite_link_token(), previous)

    def test_fixed_domain_is_published_only_after_receiver_and_certificate_are_verified(self):
        address = "https://typing.example.com"
        with patch("typing_connections.HTTPSConnection") as client:
            connection = client.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"receiver":"different"}'
            self.connections.started = HTTPS
            self.connections.configure(0, HTTPS, address, None, None)
            self.assertEqual(self.connections.view()[:3], (LAN, self.connections.local, ""))
            self.assertIn("没有转发到当前", self.connections.view()[3])
            self.assertIsNone(self.server.external_origin)

            response.read.return_value = json.dumps({"receiver": self.server.instance_id}).encode()
            self.connections.configure(0, HTTPS, address, None, None)
            self.assertEqual(self.connections.view()[:2], (HTTPS, address))
            self.assertEqual(self.server.external_origin, address)
            connection.request.assert_called_with("GET", "/api/status")
            connection.close.assert_called()

            connection.request.side_effect = ssl.SSLCertVerificationError()
            with self.assertRaisesRegex(ConnectionSetupError, "证书验证失败"):
                check_public_url(address, self.server.instance_id)

    def test_fixed_domain_probe_cannot_restore_a_cancelled_mode(self):
        address = "https://typing.example.com"
        self.connections.set_public_url(address)
        with patch("typing_connections.check_public_url", side_effect=lambda *_: self.connections.choose(LAN)):
            self.connections.configure(0, HTTPS, address, None, None)
        self.assertEqual(self.connections.view()[:3], (LAN, self.connections.local, ""))
        self.assertIsNone(self.server.external_origin)

    def test_quick_tunnel_publishes_when_it_connects(self):
        address = "https://example.trycloudflare.com"
        output = f"Quick URL: {address}\nRegistered tunnel connection\n"
        child = Mock(stdout=StringIO(output))
        with patch("typing_connections.shutil.which", return_value="cloudflared.exe"), \
                patch("typing_connections.subprocess.Popen", return_value=child), \
                patch.object(self.connections, "publish", wraps=self.connections.publish) as publish:
            self.connections.tunnel(0)
        publish.assert_called_once_with(0, HTTPS, address)

    def test_usb_creates_one_reverse_forward_and_only_removes_that_one(self):
        with patch("typing_connections.shutil.which", return_value="adb.exe"), \
                patch.object(self.connections, "adb_output", side_effect=["usb123", "52701"]) as adb, \
                patch("typing_connections.subprocess.run", new_callable=Mock) as cleanup:
            self.connections.usb(0)
            self.assertEqual(self.connections.view()[:2], ("Android USB", "http://127.0.0.1:52701"))
            self.assertEqual(adb.call_args.args, ("adb.exe", "-s", "usb123", "reverse", "--no-rebind", "tcp:0",
                                                  f"tcp:{self.server.server_port}"))
            self.connections.close()
            self.assertEqual(cleanup.call_args.args[0], ["adb.exe", "-s", "usb123", "reverse", "--remove", "tcp:52701"])

    def test_public_rate_limit_returns_to_lan_mode_with_clear_status(self):
        child = Mock(stdout=StringIO("quick tunnel provisioning failed with status 429\n"))
        with patch("typing_connections.shutil.which", return_value="cloudflared.exe"), \
                patch("typing_connections.subprocess.Popen", return_value=child):
            self.connections.tunnel(0)
        mode, url, pending, error = self.connections.view()
        self.assertEqual((mode, url, pending), (LAN, self.connections.local, ""))
        self.assertIn("429", error)

    def test_settings_reload_fixed_address_and_allow_switching_to_temporary(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            settings = HttpsSettings(path)
            self.assertIsNone(settings.address)
            settings.save("https://Typing.Example.com:443/")
            self.assertEqual(HttpsSettings(path).address, "https://typing.example.com")
            override = HttpsSettings(path, override="https://other.example.com")
            self.assertTrue(override.locked)
            self.assertEqual(override.address, "https://other.example.com")
            settings.save(None)
            self.assertIsNone(HttpsSettings(path).address)
            path.write_text('[]', encoding="utf-8")
            unreadable = HttpsSettings(path)
            self.assertIsNone(unreadable.address)
            self.assertIn("无法读取", unreadable.warning)

    def test_touchpad_opt_in_survives_restarts_and_https_changes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text('{"public_url":"https://typing.example.com"}', encoding="utf-8")
            settings = HttpsSettings(path)
            self.assertFalse(settings.pointer_allowed)
            settings.save_pointer(True)
            reloaded = HttpsSettings(path, override="https://other.example.com")
            self.assertTrue(reloaded.pointer_allowed)
            reloaded.save_pointer(False)
            settings = HttpsSettings(path)
            self.assertEqual(settings.address, "https://typing.example.com")
            self.assertFalse(settings.pointer_allowed)
            settings.save_pointer(True)
            settings.save(None)
            self.assertTrue(HttpsSettings(path).pointer_allowed)
