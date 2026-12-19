"""Read only the focused editable field through Windows UI Automation."""

from concurrent.futures import Future
from queue import Queue, Full
import threading
import sys

from typing_hub import MAX_TEXT
from typing_windows import read_target, native, c, w, UPTR, window_class, get_style

send_timeout = native("SendMessageTimeoutW", w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM,
                      w.UINT, w.UINT, c.POINTER(UPTR))


def classic_edit(target):
    """Standard Edit controls may expose ValuePattern without TextPattern."""
    handle = target.control
    kind = c.create_unicode_buffer(128)
    window_class(handle, kind, len(kind))
    name = kind.value.lower()
    if name != "edit" and not name.startswith("windowsforms10.edit."):
        return NotImplemented
    if get_style(handle, -16) & 0x820:  # ES_PASSWORD | ES_READONLY
        return None

    def message(code, first=0, second=0):
        result = UPTR()
        if not send_timeout(handle, code, first, second, 2, 40, c.byref(result)):
            raise OSError("Edit control unresponsive")
        return result.value

    if message(0x00D2):  # EM_GETPASSWORDCHAR
        return None
    buffer = c.create_unicode_buffer(MAX_TEXT + 2)
    length = message(0x000D, len(buffer), c.addressof(buffer))  # WM_GETTEXT
    selection = message(0x00B0)  # EM_GETSEL
    start, end = selection & 0xffff, selection >> 16
    if length > MAX_TEXT or not 0 <= start <= end <= length or read_target() != target:
        return None
    def offset(index):
        return index - buffer[:index].count("\r\n")
    return {"id": f"edit.{handle}", "text": normalize(buffer.value), "start": offset(start), "end": offset(end)}


def normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def editable_text(raw, value, hints, mixed):
    """TextPattern may include placeholder objects, CSS hints and a final layout break."""
    text = normalize(raw)
    if value is not None:
        value = normalize(value)
        if not value:
            return ""
        if text == value + "\n" and value.endswith("\n"):
            text = value
        elif text != value:
            return None
    if "\ufffc" in text or mixed:
        return None
    # Some rich editors expose a pseudo-element as both the value and the
    # document. Don't use ambiguous content as an editable baseline.
    visible = text.strip()
    if visible and any(visible == (hint or "").strip() for hint in hints):
        return None
    return text


def snapshot(automation, ui, target):
    element = automation.GetFocusedElement()
    if (not element or not element.CurrentHasKeyboardFocus or element.CurrentIsPassword
            or not element.CurrentIsEnabled or element.CurrentControlType not in
            (ui.UIA_EditControlTypeId, ui.UIA_DocumentControlTypeId)):
        return None
    classic = classic_edit(target)
    if classic is not NotImplemented:
        return classic
    identity = tuple(element.GetRuntimeId())
    if not identity:
        return None
    pattern = element.GetCurrentPattern(ui.UIA_TextPatternId)
    if not pattern:
        return None
    pattern = pattern.QueryInterface(ui.IUIAutomationTextPattern)
    document = pattern.DocumentRange
    selection = pattern.GetSelection()
    if not selection or selection.Length != 1:
        return None
    selected = selection.GetElement(0)
    if selected.GetAttributeValue(ui.UIA_IsReadOnlyAttributeId) != False:
        return None
    raw = document.GetText(MAX_TEXT + 2)
    if len(raw) > MAX_TEXT or "\x00" in raw:
        return None
    value_pattern = element.GetCurrentPattern(ui.UIA_ValuePatternId)
    value = None
    if value_pattern:
        value_pattern = value_pattern.QueryInterface(ui.IUIAutomationValuePattern)
        if value_pattern.CurrentIsReadOnly:
            return None
        value = value_pattern.CurrentValue
    color = document.GetAttributeValue(ui.UIA_ForegroundColorAttributeId)
    text = editable_text(raw, value, (element.CurrentHelpText, element.CurrentName),
                         not isinstance(color, int) and bool(raw))
    if text is None or len(text.encode("utf-16-le")) > MAX_TEXT * 2:
        return None
    prefix = document.Clone()
    prefix.MoveEndpointByRange(ui.TextPatternRangeEndpoint_End, selected, ui.TextPatternRangeEndpoint_Start)
    before = normalize(prefix.GetText(MAX_TEXT + 2))
    marked = normalize(selected.GetText(MAX_TEXT + 2))
    if not text and value == "":
        before = marked = ""
    if not text.startswith(before + marked):
        return None
    current = automation.GetFocusedElement()
    if not current or current.CurrentIsPassword or not automation.CompareElements(element, current):
        return None
    if read_target() != target:
        return None
    start = len(before.encode("utf-16-le")) // 2
    return {"id": ".".join(map(str, identity)), "text": text, "start": start,
            "end": start + len(marked.encode("utf-16-le")) // 2}


class FieldReader:
    """Keep COM on one thread and bound waiting for unresponsive providers."""

    def __init__(self):
        self.requests = Queue(maxsize=2)
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        import comtypes
        from comtypes.client import CreateObject, GetModule
        comtypes.CoInitialize()
        if getattr(sys, "frozen", False):
            from comtypes.gen import UIAutomationClient as ui
        else:
            ui = GetModule("UIAutomationCore.dll")
        automation = CreateObject(ui.CUIAutomation, interface=ui.IUIAutomation)
        while True:
            target, result = self.requests.get()
            if not result.set_running_or_notify_cancel():
                continue
            try:
                value = snapshot(automation, ui, target) if read_target() == target else None
            except (OSError, ValueError, AttributeError, TypeError, comtypes.COMError):
                value = None
            result.set_result(value)
            del value, result

    def __call__(self, target):
        result = Future()
        try:
            self.requests.put_nowait((target, result))
            return result.result(timeout=0.18)
        except (Full, TimeoutError):
            result.cancel()
            return None
