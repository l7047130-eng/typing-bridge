"""Connect the receiver to the selected TSF input method and the Windows mouse."""

import ctypes as c
from ctypes import wintypes as w
import os
import secrets
import struct
import time

from typing_hub import HubError, Target


user32 = c.WinDLL("user32", use_last_error=True)
kernel32 = c.WinDLL("kernel32")
UPTR = c.c_size_t
WINDOW_CLASS = "TypingBridge.TSF.7832EF12"
ACTIVE_PROPERTY = "TypingBridge.CurrentInput"
PROTOCOL = 0x54424631
QUEUED, INSERTED, REJECTED = 1, 2, 3


class GUIThreadInfo(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("flags", w.DWORD), ("active", w.HWND), ("focus", w.HWND),
        ("capture", w.HWND), ("menu", w.HWND), ("move", w.HWND), ("caret", w.HWND),
        ("caret_rect", w.RECT),
    ]


class CopyData(c.Structure):
    _fields_ = [("protocol", UPTR), ("length", w.DWORD), ("buffer", c.c_void_p)]


class MouseInput(c.Structure):
    _fields_ = [
        ("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
        ("time", w.DWORD), ("extra", UPTR),
    ]


class Input(c.Structure):
    _fields_ = [("kind", w.DWORD), ("mouse", MouseInput)]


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
find_window = native("FindWindowExW", w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
get_property = native("GetPropW", w.HANDLE, w.HWND, w.LPCWSTR)
set_window_pos = native("SetWindowPos", w.BOOL, w.HWND, w.HWND, *([c.c_int] * 4), w.UINT)
send_input = native("SendInput", w.UINT, w.UINT, c.POINTER(Input), c.c_int)
send_message_timeout = native(
    "SendMessageTimeoutW", c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM,
    w.UINT, w.UINT, c.POINTER(UPTR),
)
ticks = kernel32.GetTickCount64
ticks.restype = c.c_uint64
ticks.argtypes = ()


def ime_endpoint(threads, process):
    found = None
    while True:
        found = find_window(w.HWND(-3), found, WINDOW_CLASS, None)
        if not found:
            return None
        identified = w.DWORD()
        thread = thread_id(found, c.byref(identified))
        if thread in threads and identified.value == process and get_property(found, ACTIVE_PROPERTY):
            return found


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
    control = info.focus or window
    kind = c.create_unicode_buffer(128)
    window_class(control, kind, len(kind))
    if "edit" in kind.value.lower() and get_style(control, -16) & 0x20:
        return None
    endpoint = ime_endpoint({thread, thread_id(control, None)}, pid.value)
    if not endpoint:
        return None
    title = c.create_unicode_buffer(120)
    window_text(window, title, len(title))
    return Target(window, control, pid.value, title.value.strip() or "当前应用", endpoint)


def packet_result(endpoint, packet, timeout=160):
    buffer = c.create_string_buffer(packet)
    message = CopyData(PROTOCOL, len(packet), c.cast(buffer, c.c_void_p))
    result = UPTR()
    delivered = send_message_timeout(
        endpoint, 0x004A, 0, c.addressof(message), 0x0001 | 0x0002 | 0x0020, timeout, c.byref(result),
    )
    return result.value if delivered else None


def insert_text(target, text):
    if read_target() != target:
        raise HubError("target_changed")
    expiration = ticks() + 1350
    header = struct.pack("<QQQQ", secrets.randbits(63) or 1, target.window, target.control, expiration)
    status = packet_result(target.endpoint, header + text.encode("utf-16-le"))
    while status in {QUEUED, None} and ticks() < expiration + 180:
        time.sleep(0.025)
        queried = packet_result(target.endpoint, header, 120)
        # A reply of zero after timeout can mean that the focus switched and the old TIP unloaded.
        if queried not in {0, None}:
            status = queried
    if status == INSERTED:
        return
    if status in {REJECTED, 0}:
        raise HubError("ime_rejected")
    raise HubError("ime_unknown")


def mouse_event(flags, x=0, y=0, data=0):
    return Input(0, MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, 0))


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
