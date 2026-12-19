import ctypes
import sys
import unittest
from unittest.mock import Mock, patch

from typing_hub import HubError, Target

if sys.platform == "win32":
    import typing_windows as windows
    from typing_fields import editable_text, snapshot


@unittest.skipUnless(sys.platform == "win32", "Win32 only")
class WindowsInputTests(unittest.TestCase):
    def test_same_box_empty_then_text_with_dynamic_accessible_name(self):
        target = Target(1, 2, 3, "测试")
        automation, ui = Mock(), Mock()
        ui.UIA_EditControlTypeId = 50004
        element = automation.GetFocusedElement.return_value
        element.CurrentControlType = 50004
        element.CurrentIsPassword = False
        element.CurrentHelpText = ""
        element.GetRuntimeId.return_value = (1, 2)
        pattern = element.GetCurrentPattern.return_value.QueryInterface.return_value
        pattern.CurrentIsReadOnly = False
        selection = pattern.GetSelection.return_value
        selection.Length = 1
        selected = selection.GetElement.return_value
        selected.GetAttributeValue.return_value = False
        selected.GetText.return_value = ""
        document = pattern.DocumentRange
        document.GetAttributeValue.side_effect = OSError("style not supported")
        with patch("typing_fields.read_target", return_value=target), \
                patch("typing_fields.classic_edit", return_value=NotImplemented):
            for text, pos in [("", 0), ("正文", 2), ("正文", 1)]:
                pattern.CurrentValue = element.CurrentName = text
                document.GetText.return_value = text + "\r" if text else "\ufffc"
                document.Clone.return_value.GetText.return_value = text[:pos]
                self.assertEqual(snapshot(automation, ui, target),
                                 {"id": "1.2", "text": text, "start": pos, "end": pos})

    def test_placeholder_never_becomes_editable_text(self):
        self.assertEqual(editable_text("\ufffc", "", ["发送消息"], False), "")
        self.assertEqual(editable_text("建议下一步", "", [], False), "")
        self.assertIsNone(editable_text("建议下一步\n", "建议下一步\n", [], True))
        self.assertIsNone(editable_text("试试这个", "试试这个", ["试试这个"], False))
        self.assertIsNone(editable_text("灰字正文", "正文", [], False))
        self.assertEqual(editable_text("正文", "正文", ["给我一些建议"], False), "正文")

    def test_keep_real_breaks_without_chromium_layout_break(self):
        self.assertEqual(editable_text("第一行\r\n\r\n", "第一行\n", [], False), "第一行\n")
        self.assertEqual(editable_text("第一行\n\n", "第一行\n\n", [], False), "第一行\n\n")
        self.assertEqual(editable_text("\n", "\n", [], False), "\n")

    def test_edit_batches_backspace_and_unicode_without_an_input_method(self):
        target = Target(3, 4, 5, "编辑器")
        def capture(count, data, size):
            self.assertEqual(size, 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
            keys = [(event.kind, event.keyboard.key, event.keyboard.scan, event.keyboard.flags) for event in data]
            self.assertEqual(keys[:2], [(1, 8, 0, 0), (1, 8, 0, 2)])
            units = [ord("中"), 0xD83D, 0xDE42]
            self.assertEqual(keys[2:-4], [(1, 0, char, flag) for char in units for flag in (4, 6)])
            self.assertEqual(keys[-4:], [(1, 16, 0, 0), (1, 13, 0, 0), (1, 13, 0, 2), (1, 16, 0, 2)])
            return count
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture) as send:
            windows.edit_text(target, 1, "中🙂\n")
            send.assert_called_once()

    def test_target_mismatch_never_sends_an_edit(self):
        target = Target(1, 2, 3, "编辑器")
        other = Target(1, 9, 3, "另一输入框")
        with patch.object(windows, "read_target", return_value=other), patch.object(windows, "send_input") as send:
            with self.assertRaisesRegex(HubError, "target_changed"):
                windows.edit_text(target, 2, "旧草稿")
            send.assert_not_called()

    def test_send_emits_a_real_enter_key_after_the_last_character(self):
        target = Target(3, 4, 5, "编辑器")
        def capture(count, data, size):
            self.assertEqual([(event.keyboard.key, event.keyboard.flags) for event in data],
                             [(0, 4), (0, 6), (13, 0), (13, 2)])
            return count
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture):
            windows.edit_text(target, 0, "末", enter=True)

    def test_physical_modifier_does_not_turn_remote_backspace_into_a_shortcut(self):
        target = Target(3, 4, 5, "编辑器")
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", side_effect=lambda key: -1 if key == 0x11 else 0), \
                patch.object(windows, "send_input") as send:
            with self.assertRaisesRegex(HubError, "modifier_held"):
                windows.edit_text(target, 1, "")
            send.assert_not_called()

    def test_arrow_uses_extended_key_events(self):
        target = Target(3, 4, 5, "编辑器")
        def capture(count, data, size):
            self.assertEqual([(event.keyboard.key, event.keyboard.flags) for event in data], [(0x25, 1), (0x25, 3)])
            return count
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture):
            windows.edit_text(target, 0, "", arrow="left")

    def test_caret_moves_before_text_edit_and_before_enter(self):
        target = Target(3, 4, 5, "编辑器")

        def capture(count, data, size):
            self.assertEqual([(event.keyboard.key, event.keyboard.scan, event.keyboard.flags) for event in data], [
                (0x25, 0, 1), (0x25, 0, 3), (0x25, 0, 1), (0x25, 0, 3),
                (8, 0, 0), (8, 0, 2), (0, ord("中"), 4), (0, ord("中"), 6),
                (0x27, 0, 1), (0x27, 0, 3), (13, 0, 0), (13, 0, 2),
            ])
            return count

        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture):
            windows.edit_text(target, 1, "中", enter=True, move_before=-2, move_after=1)

    def test_partial_newline_releases_enter_and_shift(self):
        target = Target(3, 4, 5, "编辑器")
        releases = []
        def capture(count, data, size):
            if count == 4:
                return 2
            key = ctypes.cast(data, ctypes.POINTER(windows.Input)).contents.keyboard
            releases.append((key.key, key.flags))
            return count
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture):
            with self.assertRaisesRegex(HubError, "ime_unknown"):
                windows.edit_text(target, 0, "\n")
        self.assertEqual(releases, [(13, 2), (16, 2)])

    def test_shortcut_uses_extended_keys_and_reverse_release_order(self):
        target = Target(1, 2, 3, "测试")
        def capture(count, data, size):
            self.assertEqual([(item.keyboard.key, item.keyboard.flags) for item in data],
                             [(91, 1), (16, 0), (37, 1), (37, 3), (16, 2), (91, 3)])
            return count
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture):
            windows.shortcut(target, (91, 16, 37))

    def test_individual_keys_and_modifier_combinations(self):
        from typing_shortcuts import CATALOG, resolve_shortcut
        self.assertEqual(len(CATALOG["实体键"]), 100)
        for key in CATALOG["实体键"]:
            self.assertEqual(len(resolve_shortcut(key)), 1)
        self.assertEqual(resolve_shortcut("Ctrl+Shift+K"), (17, 16, 75))
        for invalid in ("Shift+Shift+Z", "Alt+Ctrl+Delete", "Ctrl+Alt", "A+B", "Ctrl+Play", None):
            self.assertIsNone(resolve_shortcut(invalid))
        target = Target(1, 2, 3, "测试")
        captured = []
        def capture(count, data, size):
            captured.extend((item.keyboard.key, item.keyboard.flags) for item in data)
            return count
        with patch.object(windows, "read_target", return_value=target), \
                patch.object(windows, "key_state", return_value=0), \
                patch.object(windows, "send_input", side_effect=capture):
            for name in ("Shift", "Tab", "NumEnter"):
                windows.shortcut(target, resolve_shortcut(name))
        self.assertEqual(captured, [(16, 0), (16, 2), (9, 0), (9, 2), (13, 1), (13, 3)])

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
