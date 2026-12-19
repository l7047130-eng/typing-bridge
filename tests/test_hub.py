import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from nacl.exceptions import CryptoError

from typing_http import pack, unpack
from typing_hub import DESKTOP, FieldUnavailable, Hub, HubError, Target, token


class TypingHubTests(unittest.TestCase):
    def setUp(self):
        self.first = Target(11, 12, 10, "编辑器")
        self.second = Target(21, 22, 20, "聊天窗口")
        self.active = self.first
        self.writes = []
        self.hub = Hub(lambda: self.active, lambda target, text: self.writes.append((target, text)))

    def pair(self, name):
        invite = self.hub.invite_id
        return self.hub.join(invite, token(), name)[0]

    def send(self, peer, op, sequence, **fields):
        return self.hub.operate(peer, {"op": op, "request": token(), "seq": sequence, **fields})

    def test_mirror_is_opt_in_per_device_and_rejects_stale_field(self):
        phone, tablet = self.pair("手机"), self.pair("平板")
        field = {"id": "a", "text": "中🙂", "start": 3, "end": 3}
        self.hub.read_field = lambda _: field.copy()
        request = {"op": "sync", "mirror": True}
        self.assertIsNone(self.hub.operate(phone, request)["field"])
        self.hub.share_field(phone)
        self.assertIsNone(self.hub.operate(tablet, request)["field"])
        result = self.hub.operate(phone, request)
        self.assertEqual(result["field"], field)
        unchanged = self.hub.operate(phone, dict(request, revision=result["revision"]))
        self.assertIsNone(unchanged["field"])
        self.assertEqual(unchanged["revision"], result["revision"])
        field["id"] = "b"
        stale = self.send(phone, "edit", 1, generation=1, base=result["field"], text="旧")
        self.assertEqual(stale["error"], "field_changed")
        self.assertFalse(self.writes)
        self.assertTrue(self.send(phone, "edit", 2, generation=1, base=field, text="新")["ok"])
        self.hub.revoke(phone)
        self.assertIsNone(self.hub.shared_device)

    def test_read_error_cannot_be_used_as_an_edit_base(self):
        phone, tablet = self.pair("手机"), self.pair("平板")
        self.hub.share_field(phone)
        self.hub.read_field = lambda _: FieldUnavailable("selection")
        request = {"op": "sync", "mirror": True}
        result = self.hub.operate(phone, request)
        self.assertEqual(result["field_reason"], "selection")
        self.assertIsNone(result["field"])
        self.assertIsNone(self.hub.operate(tablet, request)["field_reason"])
        reply = self.send(phone, "edit", 1, generation=1, text="a", base={"reason": "selection"})
        self.assertEqual(reply["error"], "field_changed")
        self.assertFalse(self.writes)

    def test_switch_while_reading_discards_snapshot(self):
        phone = self.pair("手机")
        self.hub.share_field(phone)
        def switched(_):
            self.active = self.second
            return {"id": "a", "text": "旧内容", "start": 0, "end": 0}
        self.hub.read_field = switched
        result = self.hub.operate(phone, {"op": "sync", "mirror": True})
        self.assertIsNone(result["field"])
        self.assertEqual(result["target"]["generation"], 2)

    def test_shortcuts_are_named_deduplicated_and_bound_to_target(self):
        phone = self.pair("手机")
        calls = []
        self.hub.shortcut = lambda *args: calls.append(args)
        body = dict(op="shortcut", request=token(), seq=1, generation=1, name="Win+Shift+S")
        self.assertTrue(self.hub.operate(phone, body)["ok"])
        self.assertTrue(self.hub.operate(phone, body)["ok"])
        self.assertEqual(self.send(phone, "shortcut", 2, generation=1, name="bad")["error"], "invalid")
        self.active = self.second
        self.assertEqual(self.send(phone, "shortcut", 3, generation=1, name="Ctrl+V")["error"], "target_changed")
        self.assertEqual(calls, [(self.first, (91, 16, 83))])

    def test_invite_is_one_time_but_same_claim_can_retry(self):
        invite = self.hub.invite_id
        claim = token()
        first = self.hub.join(invite, claim, "手机")
        self.assertEqual(first, self.hub.join(invite, claim, "手机"))
        self.assertNotEqual(invite, self.hub.invite_id)
        with self.assertRaisesRegex(HubError, "invite_used"):
            self.hub.join(invite, token(), "另一手机")

    def test_relay_between_three_devices_and_revocation(self):
        phone = self.pair("手机")
        tablet = self.pair("平板")
        self.hub.desktop_send(phone, "电脑 → 手机")
        self.assertTrue(self.send(phone, "relay", 1, to=tablet, text="手机 → 平板")["ok"])
        self.assertTrue(self.send(tablet, "relay", 1, to=DESKTOP, text="平板 → 电脑")["ok"])
        phone_data = self.hub.operate(phone, {"op": "sync"})
        self.assertEqual(phone_data["inbox"][0]["text"], "电脑 → 手机")
        seen = self.hub.operate(phone, {"op": "sync", "inbox_id": phone_data["inbox_id"]})
        self.assertIsNone(seen["inbox"])
        self.assertEqual(self.hub.operate(tablet, {"op": "sync"})["inbox"][0]["text"], "手机 → 平板")
        self.assertEqual(self.hub.desktop_state()["inbox"][0]["text"], "平板 → 电脑")
        self.hub.revoke(tablet)
        self.assertIsNone(self.hub.session_key(tablet))
        self.assertEqual(self.send(phone, "relay", 2, to=tablet, text="无接收端")["error"], "no_device")

    def test_stale_target_is_rejected_and_next_send_follows_current_focus(self):
        phone = self.pair("手机")
        self.assertTrue(self.send(phone, "preview", 1, generation=1, text="预览")["ok"])
        self.active = self.second
        rejected = self.send(phone, "insert", 2, generation=1, text="旧草稿")
        self.assertEqual(rejected["error"], "target_changed")
        self.assertIsNone(self.hub.desktop_state()["preview"])
        self.assertEqual(self.send(phone, "insert", 3, generation=1, text="旧草稿")["error"], "target_changed")
        self.assertTrue(self.send(phone, "insert", 4, generation=2, text="新目标")["ok"])
        self.assertEqual(self.writes, [(self.second, "新目标")])

    def test_retry_concurrently_inserts_once(self):
        phone = self.pair("手机")
        question = {"op": "insert", "seq": 1, "request": token(), "generation": 1, "text": "中文🙂\n下一行"}
        barrier = threading.Barrier(2)

        def send_again():
            barrier.wait()
            return self.hub.operate(phone, question)

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(send_again) for _ in range(2)]
            self.assertTrue(all(task.result()["ok"] for task in futures))
        self.assertEqual(self.writes, [(self.first, question["text"])])
        self.assertEqual(self.send(phone, "insert", 1, generation=1, text="changed")["error"], "stale")

    def test_live_deletion_is_idempotent_and_does_not_follow_a_changed_focus(self):
        phone = self.pair("手机")
        edits = []
        self.hub.edit_text = lambda *edit: edits.append(edit)
        deletion = {"op": "edit", "seq": 1, "request": token(), "generation": 1, "text": "", "delete": 2}
        self.assertTrue(self.hub.operate(phone, deletion)["ok"])
        self.assertTrue(self.hub.operate(phone, deletion)["ok"])
        self.active = self.second
        self.assertEqual(self.send(phone, "edit", 2, generation=1, text="", delete=1)["error"], "target_changed")
        self.assertEqual(self.send(phone, "edit", 3, generation=2, text="", delete=-1)["error"], "invalid")
        self.assertEqual(edits, [(self.first, 2, "")])

    def test_mouse_has_local_permission_and_releases_after_a_disconnect(self):
        phone = self.pair("手机")
        other = self.pair("平板")
        events = []
        self.hub.mouse = lambda *frame: events.append(frame)
        with self.assertRaisesRegex(HubError, "pointer_disabled"):
            self.send(phone, "pointer", 1, hold=True)
        self.hub.enable_pointer(True)
        self.assertTrue(self.send(phone, "pointer", 2, dx=30, hold=True)["ok"])
        self.assertEqual(events, [(30, 0, 0, 0, None, True)])
        with self.assertRaisesRegex(HubError, "pointer_stale"):
            self.send(phone, "pointer", 2, tap="left")
        with self.assertRaisesRegex(HubError, "pointer_busy"):
            self.send(other, "pointer", 1, hold=False, tap="left")
        self.hub.drag_expires = 0
        self.hub.desktop_state()
        self.assertEqual(events[-1], (0, 0, 0, 0, None, False))
        self.assertTrue(self.send(other, "pointer", 2, wheel=-120, tap="right")["ok"])
        self.assertEqual(events[-1], (0, 0, -120, 0, "right", None))

    def test_ciphertext_rejects_wrong_direction_and_key(self):
        key = bytes(range(32))
        frame = pack(key, "request", {"text": "中文🙂"})
        self.assertEqual(unpack(key, "request", frame), {"text": "中文🙂"})
        with self.assertRaises(CryptoError):
            unpack(key, "response", frame)
        with self.assertRaises(CryptoError):
            unpack(bytes(32), "request", frame)


if __name__ == "__main__":
    unittest.main()
