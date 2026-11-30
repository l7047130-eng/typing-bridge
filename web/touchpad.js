"use strict";

window.createTouchpad = function createTouchpad(actions) {
  const surface = document.getElementById("touch-surface");
  const status = document.getElementById("pad-status");
  const left = document.getElementById("left-click");
  const right = document.getElementById("right-click");
  const drag = document.getElementById("drag");
  const contacts = new Map();
  const taps = [];
  let gesture = null;
  let x = 0, y = 0, scroll = 0, horizontal = 0;
  let permission = false;
  let connected = false;
  let fault = "";
  let shown = false;
  let dragging = false;
  let busy = false;
  let timer = 0;
  let waitingForHeartbeat = false;
  let sequence = 0;
  let dirty = false;

  function controls() {
    const ready = permission && shown;
    surface.dataset.enabled = String(ready);
    left.disabled = right.disabled = !ready || dragging;
    drag.disabled = !ready;
    drag.setAttribute("aria-pressed", String(dragging));
    drag.textContent = dragging ? "松开左键" : "按住拖动";
    status.textContent = !connected ? "正在连接电脑"
      : !permission ? "请在 Windows 接收端顶部勾选「允许手机触控板」"
      : fault || "已启用";
  }

  function schedule(delay = 0) {
    if (busy || (timer && (!waitingForHeartbeat || delay))) return;
    clearTimeout(timer);
    waitingForHeartbeat = delay > 0;
    timer = setTimeout(flush, delay);
  }

  async function flush() {
    timer = 0;
    if (!permission || busy) return;
    const amount = (n) => Math.max(-1100, Math.min(1100, Math.trunc(n)));
    const frame = {
      op: "pointer", seq: ++sequence, dx: amount(x), dy: amount(y),
      wheel: amount(scroll), horizontal: amount(horizontal), tap: taps.shift() ?? null, hold: dragging,
    };
    x -= frame.dx; y -= frame.dy; scroll -= frame.wheel; horizontal -= frame.horizontal;
    dirty = false;
    busy = true;
    try {
      const result = await actions.send(frame);
      if (!result.ok) {
        if (result.error === "pointer_disabled") settings(false, sequence);
        else {
          fault = result.error === "pointer_busy" ? "另一台设备正在拖动"
            : result.error === "pointer_failed" ? "Windows 未接收鼠标操作，请切到普通窗口再试"
            : "电脑暂未接收指针";
          controls();
        }
      } else {
        fault = "";
        controls();
      }
    } catch {
      settings(false, sequence, false);
    } finally {
      busy = false;
      if (dirty || taps.length || [x, y, scroll, horizontal].some((value) => Math.abs(value) >= 1)) schedule();
      else if (dragging) schedule(280);
    }
  }

  function queueTap(button) {
    if (!permission || !shown || dragging) return;
    if (taps.length < 8) taps.push(button);
    schedule(0);
  }

  function stopGesture(release) {
    gesture = null;
    contacts.clear();
    x = y = scroll = horizontal = 0;
    taps.length = 0;
    if (release && dragging) {
      dragging = false;
      dirty = true;
      schedule();
    }
  }

  function settings(next, lastSequence, online = true) {
    sequence = Math.max(sequence, lastSequence || 0);
    next = Boolean(next) && online;
    if (permission && !next) {
      stopGesture(false);
      dragging = false;
      dirty = false;
      clearTimeout(timer);
      timer = 0;
    }
    if (permission !== next || connected !== online) fault = "";
    permission = next;
    connected = online;
    controls();
  }

  function visible(show) {
    shown = show;
    if (!shown) stopGesture(true);
    controls();
  }

  surface.addEventListener("contextmenu", (event) => event.preventDefault());
  surface.addEventListener("pointerdown", (event) => {
    if (!permission || !shown || (event.pointerType === "mouse" && event.button !== 0)) return;
    event.preventDefault();
    try { surface.setPointerCapture(event.pointerId); } catch { /* Pointer may have ended. */ }
    if (!contacts.size) gesture = { start: performance.now(), travel: 0, count: 0 };
    contacts.set(event.pointerId, [event.clientX, event.clientY]);
    gesture.count = Math.max(gesture.count, contacts.size);
  });

  surface.addEventListener("pointermove", (event) => {
    if (!gesture || !contacts.has(event.pointerId)) return;
    const [lastX, lastY] = contacts.get(event.pointerId);
    const dx = event.clientX - lastX;
    const dy = event.clientY - lastY;
    contacts.set(event.pointerId, [event.clientX, event.clientY]);
    gesture.travel += Math.hypot(dx, dy);
    if (contacts.size === 1 && gesture.count === 1) {
      x += dx * 1.65;
      y += dy * 1.65;
    } else if (contacts.size === 2) {
      scroll -= dy * 3;
      horizontal += dx * 3;
    } else {
      return;
    }
    dirty = true;
    schedule();
  });

  surface.addEventListener("pointerup", (event) => {
    if (!gesture || !contacts.delete(event.pointerId) || contacts.size) return;
    if (gesture.travel < 11 && performance.now() - gesture.start < 360) {
      if (gesture.count === 1) queueTap("left");
      if (gesture.count === 2) queueTap("right");
    }
    gesture = null;
  });
  surface.addEventListener("pointercancel", () => stopGesture(true));
  surface.addEventListener("lostpointercapture", (event) => {
    if (contacts.has(event.pointerId)) stopGesture(true);
  });
  surface.addEventListener("wheel", (event) => {
    if (!permission || !shown) return;
    event.preventDefault();
    const scale = event.deltaMode === 1 ? 30 : event.deltaMode === 2 ? 240 : 1.3;
    scroll -= event.deltaY * scale;
    horizontal += event.deltaX * scale;
    dirty = true;
    schedule();
  }, { passive: false });

  left.addEventListener("click", () => queueTap("left"));
  right.addEventListener("click", () => queueTap("right"));
  drag.addEventListener("click", () => {
    if (!permission || !shown) return;
    dragging = !dragging;
    taps.length = 0;
    dirty = true;
    controls();
    schedule();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopGesture(true);
  });
  window.addEventListener("blur", () => stopGesture(true));
  controls();
  return { settings, visible };
};
