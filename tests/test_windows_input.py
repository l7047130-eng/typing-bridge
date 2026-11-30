import ctypes
import struct
import sys
import unittest
from unittest.mock import patch

from typing_hub import HubError, Target

if sys.platform == "win32":
    import typing_windows as windows


@unittest.skipUnless(sys.platform == "win32", "Win32 only")
class WindowsInputTests(unittest.TestCase):
    def test_commit_waits_for_tsf_ack_without_sending_text_twice(self):
        target = Target(3, 4, 5, "编辑器", 6)
        sample = "中🙂\nB"
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "ticks", return_value=2000), \
                patch.object(windows, "packet_result", side_effect=(1, 1, 2)) as messages:
            windows.insert_text(target, sample)
        first, second, third = [call.args for call in messages.call_args_list]
        self.assertEqual(first[0], target.endpoint)
        packet_id, window, control, expires = struct.unpack("<QQQQ", first[1][:32])
        self.assertTrue(packet_id)
        self.assertEqual((window, control, expires), (3, 4, 3350))
        self.assertEqual(first[1][32:].decode("utf-16-le"), sample)
        self.assertEqual(second[1], first[1][:32])
        self.assertEqual(third[1], first[1][:32])

    def test_target_mismatch_never_touches_tsf(self):
        target = Target(1, 2, 3, "编辑器", 6)
        other = Target(1, 9, 3, "另一输入框", 6)
        with patch.object(windows, "read_target", return_value=other), patch.object(windows, "packet_result") as send:
            with self.assertRaisesRegex(HubError, "target_changed"):
                windows.insert_text(target, "旧草稿")
            send.assert_not_called()

    def test_mouse_native_abi_scroll_and_releases(self):
        def capture(count, data, size):
            self.assertEqual(size, 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
            self.assertEqual(
                [(event.mouse.flags, event.mouse.x, event.mouse.y, event.mouse.data) for event in data],
                [(1, 4, -2, 0), (0x0800, 0, 0, 0xFFFFFF88), (0x1000, 0, 0, 120),
                 (4, 0, 0, 0), (8, 0, 0, 0), (16, 0, 0, 0)],
            )
            return count
        with patch.object(windows, "send_input", side_effect=capture):
            windows.dispatch_mouse(4, -2, -120, 120, "right", False)


if __name__ == "__main__":
    unittest.main()
