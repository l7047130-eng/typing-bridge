"""Send keyboard and mouse input to the active Windows desktop."""

import ctypes as c
from ctypes import wintypes as w
import os

from typing_hub import HubError, Target


user32 = c.WinDLL("user32", use_last_error=True)
UPTR = c.c_size_t
ARROWS = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


class GUIThreadInfo(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("flags", w.DWORD), ("active", w.HWND), ("focus", w.HWND),
        ("capture", w.HWND), ("menu", w.HWND), ("move", w.HWND), ("caret", w.HWND),
        ("caret_rect", w.RECT),
    ]


class MouseInput(c.Structure):
    _fields_ = [
        ("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
        ("time", w.DWORD), ("extra", UPTR),
    ]


class KeyboardInput(c.Structure):
    _fields_ = [("key", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", UPTR)]


class InputData(c.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class Input(c.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("kind", w.DWORD), ("data", InputData)]


def native(name, result, *args):
    function = getattr(user32, name)
    function.restype = result
    function.argtypes = args
    return function


foreground = native("GetForegroundWindow", w.HWND)
thread_id = native("GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
thread_info = native("GetGUIThreadInfo", w.BOOL, w.DWORD, c.POINTER(GUIThreadInfo))
window_text = native("GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
window_class = native("GetClassNameW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
get_style = native("GetWindowLongW", w.LONG, w.HWND, c.c_int)
set_style = native("SetWindowLongW", w.LONG, w.HWND, c.c_int, w.LONG)
ancestor = native("GetAncestor", w.HWND, w.HWND, w.UINT)
set_window_pos = native("SetWindowPos", w.BOOL, w.HWND, w.HWND, *([c.c_int] * 4), w.UINT)
send_input = native("SendInput", w.UINT, w.UINT, c.POINTER(Input), c.c_int)
key_state = native("GetAsyncKeyState", c.c_short, c.c_int)


def read_target():
    window = foreground()
    if not window:
        return None
    pid = w.DWORD()
    thread = thread_id(window, c.byref(pid))
    if not thread or pid.value == os.getpid():
        return None
    info = GUIThreadInfo()
    info.size = c.sizeof(info)
    if not thread_info(thread, c.byref(info)) or info.flags & 0x1E:
        return None
    control = info.focus
    if not control:
        return None
    kind = c.create_unicode_buffer(128)
    window_class(control, kind, len(kind))
    if "edit" in kind.value.lower() and get_style(control, -16) & 0x20:
        return None
    title = c.create_unicode_buffer(120)
    window_text(window, title, len(title))
    return Target(window, control, pid.value, title.value.strip() or "当前应用")


def insert_text(target, text):
    edit_text(target, 0, text)


def key_event(key=0, scan=0, flags=0):
    return Input(1, InputData(keyboard=KeyboardInput(key, scan, flags, 0, 0)))


def key_press(key, flags=0):
    return (key_event(key=key, flags=flags), key_event(key=key, flags=flags | 2))


def horizontal_keys(steps):
    if steps:
        key = ARROWS["left"] if steps < 0 else ARROWS["right"]
        for _ in range(abs(steps)):
            yield from key_press(key, flags=1)


def edit_text(target, delete, text, enter=False, arrow=None, move_before=0, move_after=0, collapse=False):
    events = list(key_press(ARROWS["right"], flags=1)) if collapse else []
    events.extend(horizontal_keys(move_before))
    for _ in range(delete):
        events.extend(key_press(8))
    encoded = text.encode("utf-16-le")
    for offset in range(0, len(encoded), 2):
        unit = int.from_bytes(encoded[offset:offset + 2], "little")
        if unit == 10:
            events.extend((key_event(key=0x10), *key_press(13), key_event(key=0x10, flags=2)))
        else:
            events.extend((key_event(scan=unit, flags=4), key_event(scan=unit, flags=6)))
    events.extend(horizontal_keys(move_after))
    if enter:
        events.extend(key_press(13))
    if arrow:
        events.extend(key_press(ARROWS[arrow], flags=1))
    dispatch_keys(target, events)


def shortcut(target, keys):
    presses = [(key & 0xff, int(33 <= key <= 46 or key in (91, 93, 111, 144, 0x10D)
                                or 173 <= key <= 179)) for key in keys]
    events = [key_event(key, flags=flags) for key, flags in presses]
    events.extend(key_event(key, flags=flags | 2) for key, flags in reversed(presses))
    dispatch_keys(target, events)


def dispatch_keys(target, events):
    if not events:
        return
    batch = (Input * len(events))(*events)
    if read_target() != target:
        raise HubError("target_changed")
    if any(key_state(key) < 0 for key in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        raise HubError("modifier_held")
    sent = send_input(len(events), batch, c.sizeof(Input))
    if sent == 0:
        raise HubError("ime_rejected")
    if sent != len(events):
        held = {}
        for event in events[:sent]:
            key = event.keyboard
            identity = (key.key, key.scan, key.flags & ~2)
            if key.flags & 2:
                held.pop(identity, None)
            else:
                held[identity] = None
        for vk, scan, flags in reversed(held):
            release = key_event(vk, scan, flags | 2)
            send_input(1, c.byref(release), c.sizeof(Input))
        raise HubError("ime_unknown")


def mouse_event(flags, x=0, y=0, data=0):
    return Input(0, InputData(mouse=MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, 0)))


def dispatch_mouse(dx, dy, wheel, horizontal, tap, hold_change):
    events = []
    if hold_change is True:
        events.append(mouse_event(0x0002))
    if dx or dy:
        events.append(mouse_event(0x0001, dx, dy))
    if wheel:
        events.append(mouse_event(0x0800, data=wheel))
    if horizontal:
        events.append(mouse_event(0x1000, data=horizontal))
    if hold_change is False:
        events.append(mouse_event(0x0004))
    if tap == "left":
        events.extend((mouse_event(0x0002), mouse_event(0x0004)))
    elif tap == "right":
        events.extend((mouse_event(0x0008), mouse_event(0x0010)))
    if not events:
        return
    batch = (Input * len(events))(*events)
    sent = send_input(len(events), batch, c.sizeof(Input))
    if sent != len(events):
        flags = {event.mouse.flags for event in events[:sent]}
        if 0x0002 in flags and (0x0004 not in flags or hold_change is True):
            release = mouse_event(0x0004)
            send_input(1, c.byref(release), c.sizeof(Input))
        if 0x0008 in flags and 0x0010 not in flags:
            release = mouse_event(0x0010)
            send_input(1, c.byref(release), c.sizeof(Input))
        raise HubError("pointer_failed")


def show_without_activation(widget):
    handle = widget.winfo_id()
    handle = ancestor(handle, 2) or handle
    ex_style = get_style(handle, -20)
    set_style(handle, -20, ex_style | 0x08000000 | 0x00000080 | 0x00000020)
    widget.deiconify()
    set_window_pos(handle, w.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)
