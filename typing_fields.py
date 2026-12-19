"""Read only the focused editable field through Windows UI Automation."""

from concurrent.futures import Future
from queue import Queue, Full
import threading
import sys
from _ctypes import COMError

from typing_hub import FieldUnavailable, MAX_TEXT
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
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2029", "\n").replace("\u2028", "\n")


def optional_property(read):
    # UIA providers need not implement style or description attributes.
    try:
        return read()
    except (COMError, OSError, AttributeError, TypeError, ValueError):
        return None


def editable_text(raw, value, hints, ambiguous):
    """TextPattern may include placeholder objects, CSS hints and a final layout break."""
    text = normalize(raw)
    if value is not None:
        value = normalize(value)
        if not value:
            return ""
        if text == value + "\n":
            text = value
        elif text.replace("\xa0", " ") == value.replace("\xa0", " "):
            text = value
        elif text != value:
            return None
    if "\ufffc" in text or ambiguous:
        return None
    # Some rich editors expose a pseudo-element as both the value and the
    # document. Don't use ambiguous content as an editable baseline.
    visible = text.strip()
    if visible and any(visible == (hint or "").strip() for hint in hints):
        return None
    return text


def possible_hint(automation, ui, document):
    """Unsupported foreground color is not evidence of generated content."""
    attribute = ui.UIA_ForegroundColorAttributeId
    color = document.GetAttributeValue(attribute)
    if isinstance(color, int) or color != automation.ReservedMixedAttributeValue:
        return False
    # Ordinary rich text may contain several styles. Check the edges where
    # Chromium exposes generated placeholders and completion suffixes.
    for start, end in ((0, 1), (1, 0)):
        edge = document.Clone()
        edge.MoveEndpointByRange(end, document, start)
        edge.MoveEndpointByUnit(end, ui.TextUnit_Character, end - start)
        color = edge.GetAttributeValue(attribute)
        if isinstance(color, int):
            channels = [(color >> shift) & 255 for shift in (0, 8, 16)]
            if max(channels) - min(channels) <= 20 and 48 <= min(channels) <= 220:
                return True
    return False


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
        return FieldUnavailable("unsupported")
    pattern = pattern.QueryInterface(ui.IUIAutomationTextPattern)
    document = pattern.DocumentRange
    selection = pattern.GetSelection()
    if not selection or selection.Length != 1:
        return FieldUnavailable("selection")
    selected = selection.GetElement(0)
    if selected.GetAttributeValue(ui.UIA_IsReadOnlyAttributeId) != False:
        return None
    raw = document.GetText(MAX_TEXT + 2)
    if len(raw) > MAX_TEXT:
        return FieldUnavailable("length")
    if "\x00" in raw:
        return None
    value_pattern = element.GetCurrentPattern(ui.UIA_ValuePatternId)
    value = None
    if value_pattern:
        value_pattern = value_pattern.QueryInterface(ui.IUIAutomationValuePattern)
        if value_pattern.CurrentIsReadOnly:
            return None
        value = value_pattern.CurrentValue
    # CurrentName can be a live copy of the actual input. It is not a
    # placeholder. Only use a separate help description as a hint.
    ambiguous = bool(raw) and value != "" and optional_property(lambda: possible_hint(automation, ui, document))
    text = editable_text(raw, value, (optional_property(lambda: element.CurrentHelpText),), ambiguous)
    if text is None:
        return FieldUnavailable("ambiguous")
    if len(text.encode("utf-16-le")) > MAX_TEXT * 2:
        return FieldUnavailable("length")
    prefix = document.Clone()
    prefix.MoveEndpointByRange(ui.TextPatternRangeEndpoint_End, selected, ui.TextPatternRangeEndpoint_Start)
    before = normalize(prefix.GetText(MAX_TEXT + 2))
    marked = normalize(selected.GetText(MAX_TEXT + 2))
    if not text and value == "":
        before = marked = ""
    elif normalize(raw) == text + "\n" and before + marked == text + "\n":
        if marked:
            marked = marked[:-1]
        else:
            before = before[:-1]
    if not text.replace("\xa0", " ").startswith((before + marked).replace("\xa0", " ")):
        return FieldUnavailable("selection")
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
                value = FieldUnavailable("provider")
            result.set_result(value)
            del value, result

    def __call__(self, target):
        result = Future()
        try:
            self.requests.put_nowait((target, result))
            return result.result(timeout=0.35)
        except (Full, TimeoutError):
            result.cancel()
            return FieldUnavailable("timeout")
