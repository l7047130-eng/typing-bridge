from unittest import TestCase
from unittest.mock import Mock, patch
from io import StringIO

from typing_connections import Connections, https_origin
from typing_http import TypingServer
from typing_hub import Hub


class ConnectionTests(TestCase):
    def setUp(self):
        hub = Hub(lambda: None, lambda *_: None)
        self.server = TypingServer(("127.0.0.1", 0), hub)
        self.addCleanup(self.server.server_close)
        self.connections = Connections("http://192.168.1.10:8765", self.server)
        self.addCleanup(self.connections.close)

    def test_https_proxy_accepts_only_the_configured_external_origin(self):
        self.assertEqual(https_origin("https://Typing.Example.com:443/"), "https://typing.example.com")
        for bad in ("http://typing.example.com", "https://user@host", "https://host/a", "https://host/#key"):
            with self.assertRaises(ValueError):
                https_origin(bad)
        self.connections.publish(0, "跨网络 HTTPS", "https://typing.example.com")
        self.assertTrue(self.server.accepts_origin("https://typing.example.com", "localhost:8765"))
        self.assertFalse(self.server.accepts_origin("https://foreign.example.com", "localhost:8765"))
        self.connections.close()
        self.assertFalse(self.server.accepts_origin("https://typing.example.com", "localhost:8765"))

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

    def test_public_rate_limit_returns_to_direct_mode_with_clear_status(self):
        child = Mock(stdout=StringIO("quick tunnel provisioning failed with status 429\n"))
        with patch("typing_connections.shutil.which", return_value="cloudflared.exe"), \
                patch("typing_connections.subprocess.Popen", return_value=child):
            self.connections.tunnel(0)
        mode, url, pending, error = self.connections.view()
        self.assertEqual((mode, url, pending), ("直连", self.connections.local, ""))
        self.assertIn("429", error)
