"""Exercise the shipped page on a normal insecure LAN-style origin."""

from pathlib import Path
import sys
import threading
import time

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from typing_http import TypingServer
from typing_hub import Hub, Target


def wait_for(predicate):
    expires = time.monotonic() + 5
    while time.monotonic() < expires:
        if predicate():
            return
        time.sleep(0.03)
    raise AssertionError("expected state not reached")


def main():
    first = Target(1, 10, 2, "编辑器")
    second = Target(3, 30, 4, "新窗口")
    active = [first]
    writes = []
    edits = []
    mouse = []
    shortcuts = []
    field = [None]
    hub = Hub(lambda: active[0], lambda saved, text: writes.append((saved, text)),
              mouse=lambda *frame: mouse.append(frame), read_field=lambda _: field[0],
              shortcut=lambda *args: shortcuts.append(args), edit_text=lambda *edit: edits.append(edit))
    server = TypingServer(("127.0.0.1", 0), hub)
    address = f"http://typing.test:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def pair(context, name):
        page = context.new_page()
        page.set_default_timeout(7000)
        page.on("pageerror", lambda error: print(f"Browser error: {error}", file=sys.stderr))
        page.goto(address + "#pair=" + hub.invite_link_token())
        assert page.locator("h1 img").evaluate("image => image.naturalWidth") == 256
        expect(page.locator("#pair-form")).to_be_visible(timeout=5000)
        page.locator("#device-name").fill(name)
        page.locator("#pair-button").click()
        expect(page.locator("#draft")).to_be_visible()
        assert page.url == address
        assert page.evaluate("window.isSecureContext") is False
        return page

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", args=[
                "--no-proxy-server", "--host-resolver-rules=MAP typing.test 127.0.0.1",
            ])
            phone = pair(browser.new_context(viewport={"width": 375, "height": 780}, is_mobile=True, has_touch=True), "手机")
            tablet = pair(browser.new_context(viewport={"width": 768, "height": 900}, has_touch=True), "平板")
            sent_bodies = []
            phone.on("request", lambda req: sent_bodies.append(req.post_data) if req.method == "POST" else None)
            editor = phone.locator("#draft")
            text = "安静打字🙂\n第二行"
            editor.fill(text)
            wait_for(lambda: (hub.desktop_state()["preview"] or {}).get("text") == text)
            assert not writes
            phone.get_by_role("button", name="写入电脑").click()
            wait_for(lambda: writes == [(first, text)])
            expect(editor).to_have_value("")
            assert all("安静打字" not in body for body in sent_bodies)

            editor.fill("要保护的草稿")
            active[0] = None
            expect(phone.locator("#target-title")).to_contain_text("输入文字")
            expect(phone.get_by_role("button", name="写入电脑")).to_be_disabled()
            active[0] = second
            expect(phone.locator("#target-title")).to_contain_text("新窗口")
            expect(editor).to_have_value("要保护的草稿")
            assert len(writes) == 1
            phone.get_by_role("button", name="写入电脑").click()
            wait_for(lambda: len(writes) == 2)
            assert writes[-1] == (second, "要保护的草稿")

            phone.locator("#live").check()
            editor.evaluate("""input => {
                input.dispatchEvent(new CompositionEvent("compositionstart", {bubbles: true}));
                input.value = "nihao";
                input.dispatchEvent(new InputEvent("input", {bubbles: true, isComposing: true}));
            }""")
            phone.wait_for_timeout(450)
            assert len(writes) == 2
            editor.evaluate("""input => {
                input.value = "你好";
                input.dispatchEvent(new CompositionEvent("compositionend", {bubbles: true}));
                input.dispatchEvent(new InputEvent("input", {bubbles: true}));
            }""")
            wait_for(lambda: len(writes) == 3)
            assert writes[-1] == (second, "你好")
            expect(phone.get_by_role("button", name="发送")).to_be_enabled()
            editor.fill("你好呀🙂")
            wait_for(lambda: len(writes) == 4)
            assert writes[-1] == (second, "呀🙂")
            editor.fill("您好🙂")
            wait_for(lambda: edits == [(second, 3, "您好", False, None, -1, 1)])
            assert len(writes) == 4
            editor.fill("")
            wait_for(lambda: edits[-1] == (second, 3, ""))

            phone.locator("#recipient").select_option(label="平板")
            editor.fill("<b>文字从手机到平板🙂</b>")
            phone.locator("#send").click()
            expect(tablet.locator("#messages p").first).to_have_text("<b>文字从手机到平板🙂</b>")
            device = next(peer["id"] for peer in hub.desktop_state()["devices"] if peer["name"] == "手机")
            hub.desktop_send(device, "电脑发给手机")
            expect(phone.locator("#messages p").first).to_have_text("电脑发给手机")
            phone.reload()
            expect(phone.locator("#messages p").first).to_have_text("电脑发给手机")
            tablet.locator("#recipient").select_option("desktop")
            tablet.locator("#draft").fill("平板发给电脑")
            tablet.locator("#send").click()
            wait_for(lambda: bool(hub.desktop_state()["inbox"]))
            assert hub.desktop_state()["inbox"][-1]["text"] == "平板发给电脑"
            phone.locator("#mouse-mode").click()
            expect(phone.locator("#left-click")).to_be_disabled()
            hub.enable_pointer(True)
            expect(phone.locator("#left-click")).to_be_enabled()
            surface = phone.locator("#touch-surface")
            surface.evaluate("""pad => {
                const fire = (type, pointerId, x, y) => pad.dispatchEvent(new PointerEvent(type, {
                    pointerId, clientX:x, clientY:y, pointerType:"touch", button:0, bubbles:true,
                }));
                fire("pointerdown", 1, 50, 50);
                fire("pointermove", 1, 84, 71);
                fire("pointerup", 1, 84, 71);
            }""")
            wait_for(lambda: any(frame[0] > 0 and frame[1] > 0 for frame in mouse))
            surface.evaluate("""pad => {
                const fire = (type, id, x, y) => pad.dispatchEvent(new PointerEvent(type, {
                    pointerId:id, clientX:x, clientY:y, pointerType:"touch", button:0, bubbles:true,
                }));
                fire("pointerdown", 1, 50, 50); fire("pointerdown", 2, 80, 50);
                fire("pointermove", 1, 50, 75); fire("pointermove", 2, 80, 75);
                fire("pointerup", 1, 50, 75); fire("pointerup", 2, 80, 75);
            }""")
            wait_for(lambda: any(frame[2] < 0 for frame in mouse))
            phone.locator("#right-click").click()
            wait_for(lambda: any(frame[4] == "right" for frame in mouse))
            phone.locator("#drag").click()
            wait_for(lambda: any(frame[5] is True for frame in mouse))
            phone.locator("#keyboard-mode").click()
            wait_for(lambda: any(frame[5] is False for frame in mouse))
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")

            phone.goto(address + "?client=android")
            expect(phone.locator("#keyboard-panel")).to_be_visible()
            expect(phone.locator("#live")).to_be_checked()
            expect(phone.get_by_role("button", name="发送")).to_be_visible()
            active[0] = None
            expect(phone.locator("#send")).to_be_disabled()
            editor.fill("等待电脑光标")
            active[0] = second
            wait_for(lambda: writes[-1] == (second, "等待电脑光标"))
            phone.get_by_role("button", name="发送").click()
            expect(editor).to_have_value("")
            editor.fill("ABCD")
            wait_for(lambda: writes[-1] == (second, "ABCD"))
            middle = editor.evaluate("""input => {
                const style = getComputedStyle(input);
                const context = document.createElement("canvas").getContext("2d");
                context.font = style.fontSize + " " + style.fontFamily;
                return parseFloat(style.paddingLeft) + context.measureText("AB").width + 1;
            }""")
            editor.tap(position={"x": middle, "y": 19})
            assert editor.evaluate("input => input.selectionStart") == 2
            wait_for(lambda: edits[-1] == (second, 0, "", False, None, 0, -2))
            editor.press("X")
            expect(editor).to_have_value("ABXCD")
            wait_for(lambda: writes[-1] == (second, "X"))
            editor.press("Backspace")
            expect(editor).to_have_value("ABCD")
            wait_for(lambda: edits[-1] == (second, 1, ""))
            editor.press("End")
            wait_for(lambda: edits[-1] == (second, 0, "", False, None, 0, 2))
            phone.get_by_role("button", name="发送").click()
            wait_for(lambda: edits[-1] == (second, 0, "", True))
            expect(editor).to_have_value("")

            # Observe a composition and an intentionally delayed live acknowledgement.
            wait_for(lambda: phone.evaluate("!busy && !pending"))
            editor.focus()
            editor.evaluate("""input => {
                window.sendMutations = 0;
                const send = document.getElementById("send");
                new MutationObserver(records => window.sendMutations += records.length)
                    .observe(send, {attributes:true, childList:true, subtree:true});
                window.draftTop = input.getBoundingClientRect().top;
                window.pageHeight = document.documentElement.scrollHeight;
                input.dispatchEvent(new CompositionEvent("compositionstart"));
                input.value = "中文";
                input.dispatchEvent(new CompositionEvent("compositionend"));
            }""")
            wait_for(lambda: writes[-1] == (second, "中文"))
            wait_for(lambda: phone.evaluate("!busy && committed === '中文'"))
            changes = editor.evaluate("""input => [window.sendMutations,
                input.getBoundingClientRect().top - window.draftTop,
                document.documentElement.scrollHeight - window.pageHeight]""")
            assert changes == [0, 0, 0], changes
            phone.evaluate("""() => {
                const original = exchange;
                exchange = async (...args) => {
                    const result = await original(...args);
                    if (args[2].op === "edit") {
                        exchange = original;
                        await new Promise(resolve => window.releaseEdit = resolve);
                    }
                    return result;
                };
            }""")
            editor.fill("中文输入")
            wait_for(lambda: phone.evaluate("typeof window.releaseEdit === 'function'"))
            assert phone.evaluate("window.sendMutations") == 0
            send_count = len(edits)
            phone.locator("#send").click()
            phone.evaluate("window.releaseEdit()")
            expect(editor).to_have_value("")
            assert edits[send_count:] == [(second, 0, "", True)]

            editor.fill("中🙂文")
            wait_for(lambda: phone.evaluate("!busy && committed === '中🙂文'"))
            hub.share_field(device)
            field[0] = {"id": "one", "text": "中🙂文", "start": 3, "end": 3}
            wait_for(lambda: editor.evaluate("e => e.selectionStart === 3"))
            before = len(writes), len(edits)
            field[0] = dict(field[0], start=1, end=1)
            wait_for(lambda: editor.evaluate("e => e.selectionStart === 1 && e.selectionEnd === 1"))
            editor.evaluate("e => e.blur()")
            expect(phone.locator("#remote-selection")).to_be_visible()
            field[0] = dict(field[0], end=3)
            expect(phone.locator("#remote-selection span")).to_have_text("🙂")
            assert editor.evaluate("e => e.selectionStart === 1 && e.selectionEnd === 3")
            field[0] = {"id": "two", "text": "同窗新框", "start": 2, "end": 2}
            expect(editor).to_have_value("同窗新框")
            active[0] = first
            field[0] = {"id": "three", "text": "切换窗口", "start": 2, "end": 2}
            expect(editor).to_have_value("切换窗口", timeout=950)
            assert before == (len(writes), len(edits))
            editor.focus()
            field[0] = dict(field[0], start=4, end=4)
            wait_for(lambda: phone.evaluate("!busy && committedCaret === 4"))
            count = len(writes)
            editor.press("Enter")
            wait_for(lambda: len(writes) > count)
            expect(phone.locator("#mirror-status")).to_contain_text("等待电脑确认")
            expect(phone.locator("#mirror-toggle")).to_have_text("暂停回读")
            assert editor.input_value() == "切换窗口\n"
            assert writes[count:] == [(first, "\n")]
            phone.locator("#newline").click()
            wait_for(lambda: len(writes) == count + 2)
            assert editor.input_value() == "切换窗口\n\n"
            assert writes[-1] == (first, "\n")
            wait_for(lambda: phone.evaluate("!busy"))
            # A delayed or absent newline echo must not turn off all later reads.
            expect(phone.locator("#mirror-status")).to_contain_text("等待电脑确认")
            field[0] = dict(field[0], text="切换窗口\n\n", start=6, end=6)
            expect(phone.locator("#mirror-status")).to_contain_text("已同步")
            field[0] = dict(field[0], start=1, end=1)
            wait_for(lambda: editor.evaluate("e => e.selectionStart === 1"))
            field[0] = dict(field[0], text="切换窗口", start=4, end=4)
            expect(editor).to_have_value("切换窗口")
            editor.press("Enter")
            expect(phone.locator("#mirror-status")).to_contain_text("等待电脑确认")
            field[0] = dict(field[0], id="four", text="同窗口切换", start=2, end=2)
            expect(editor).to_have_value("同窗口切换")
            active[0] = second
            field[0] = dict(field[0], id="five", text="第二个窗口", start=1, end=1)
            expect(editor).to_have_value("第二个窗口")
            active[0] = first
            field[0] = dict(field[0], id="three", text="切换窗口", start=2, end=2)
            expect(editor).to_have_value("切换窗口")
            phone.locator("#mirror-toggle").click()
            field[0] = dict(field[0], text="自动推荐的下一句话", start=0, end=0)
            phone.wait_for_timeout(350)
            expect(editor).to_have_value("")
            field[0] = dict(field[0], text="切换窗口", start=2, end=2)
            phone.locator("#mirror-toggle").click()
            expect(editor).to_have_value("切换窗口")
            editor.press("X")
            wait_for(lambda: writes[-1] == (first, "X") or writes[-1] == (first, "x"))
            field[0] = {"id": "three", "text": "切X换窗口", "start": 2, "end": 2}
            phone.locator("#keys-mode").click()
            phone.locator("#key-grid button").filter(has_text="Ctrl+C").first.click()
            wait_for(lambda: shortcuts == [(first, (17, 67))])
            phone.locator("#key-search").fill("关闭窗口")
            phone.locator("#key-grid button").click()
            expect(phone.locator("#key-feedback")).to_contain_text("再按一次")
            assert len(shortcuts) == 1
            phone.locator("#key-group").select_option("实体键")
            expect(phone.locator("#key-grid button")).to_have_count(100)
            shift = phone.locator("#key-modifiers button").filter(has_text="Shift")
            tab = phone.locator("#key-grid button").filter(has_text="Tab")
            phone.locator("#key-grid button").filter(has_text="Shift").click()
            expect(phone.locator("#key-feedback")).to_have_text("已发送 Shift")
            shift.click()
            tab.click()
            expect(phone.locator("#key-feedback")).to_have_text("已发送 Shift+Tab")
            expect(shift).to_have_attribute("aria-pressed", "false")
            tab.click()
            expect(phone.locator("#key-feedback")).to_have_text("已发送 Tab")
            assert shortcuts[-3:] == [(first, (16,)), (first, (16, 9)), (first, (9,))]
            phone.locator("#keys-mode").click()
            hub.share_field(None)
            expect(editor).to_have_value("")
            active[0] = second
            expect(phone.locator("#target-title")).to_contain_text("新窗口")
            phone.locator("#live").uncheck()
            editor.fill("手动发送")
            phone.get_by_role("button", name="发送").click()
            wait_for(lambda: edits[-1] == (second, 0, "手动发送", True))
            phone.goto(address + "?view=touchpad")
            expect(phone.locator("#mouse-panel")).to_be_visible()
            expect(phone.locator("#keyboard-panel")).to_be_hidden()
            hub.enable_pointer(False)
            expect(phone.locator("#pad-status")).to_contain_text("接收端顶部")
            expect(phone.locator("#left-click")).to_be_disabled()
            hub.enable_pointer(True)
            expect(phone.locator("#left-click")).to_be_enabled()
            touchscreen = phone.context.new_cdp_session(phone)
            box = phone.locator("#touch-surface").bounding_box()
            point = {"x": box["x"] + 40, "y": box["y"] + 50, "id": 1}
            start_count = len(mouse)
            touchscreen.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [point]})
            new_point = {**point, "x": point["x"] + 50, "y": point["y"] + 32}
            touchscreen.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [new_point]})
            touchscreen.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            wait_for(lambda: any(frame[0] > 0 and frame[1] > 0 for frame in mouse[start_count:]))
            touchscreen.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [point]})
            touchscreen.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            wait_for(lambda: any(frame[4] == "left" for frame in mouse[start_count:]))

            phone.goto(address + "?floating=1")
            wait_for(lambda: phone.evaluate("window.typingBridgeLive?.state().online"))
            def floating_input(text, deletes=0):
                return phone.evaluate("""([value, deletes]) => {
                    const keyboard = window.typingBridgeLive;
                    return keyboard.input(value, deletes, keyboard.state().reset);
                }""", [text, deletes])
            assert floating_input("悬浮球")
            wait_for(lambda: writes[-1] == (second, "悬浮球"))
            assert floating_input("悬浮")
            wait_for(lambda: edits[-1] == (second, 1, ""))
            assert floating_input("")
            wait_for(lambda: edits[-1] == (second, 2, ""))
            assert floating_input("", 1)
            wait_for(lambda: edits[-1] == (second, 1, ""))
            wait_for(lambda: phone.evaluate("window.typingBridgeLive.state().canSubmit"))
            assert phone.evaluate("""() => {
                const keyboard = window.typingBridgeLive;
                const version = keyboard.state().reset;
                keyboard.input("发送测试", 0, version);
                return keyboard.submit(version) && !keyboard.submit(version);
            }""")
            wait_for(lambda: edits[-1] == (second, 0, "发送测试", True))
            wait_for(lambda: phone.evaluate("window.typingBridgeLive.state().canSubmit"))
            assert phone.evaluate("""() => {
                const keyboard = window.typingBridgeLive;
                const version = keyboard.state().reset;
                keyboard.input("第一行\\n第二行", 0, version);
                return keyboard.arrow("up", version);
            }""")
            wait_for(lambda: edits[-1] == (second, 0, "第一行\n第二行", False, "up"))
            print("PASS | composition, in-app caret and Send, floating input, relay and touchpad")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
