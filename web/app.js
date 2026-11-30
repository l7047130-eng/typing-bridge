"use strict";

const $ = (id) => document.getElementById(id);
const draft = $("draft");
const recipient = $("recipient");
const live = $("live");
const send = $("send");
const write = $("write");
const encode = new TextEncoder();
const decode = new TextDecoder();
const cursor = "cursor";
const savedDevice = "typing-bridge-session";
const pairTicket = new URLSearchParams(location.hash.slice(1)).get("pair");
const pageOptions = new URLSearchParams(location.search);
const floating = pageOptions.get("floating") === "1";
const initialTouchpad = pageOptions.get("view") === "touchpad";
const segmenter = typeof Intl.Segmenter === "function" ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;

let credentials = null;
let pairing = null;
let sequence = 0;
let target = { status: "idle", generation: 0, label: "" };
let devicesKey = "";
let inboxId = null;
let inbox = [];
let paired = false;
let online = false;
let syncing = false;
let composing = false;
let editTimer = 0;
let committed = "";
let committedCaret = 0;
let pending = null;
let busy = false;
let inDoubt = false;
let claim = "";
let extraDeletes = 0;
let resetVersion = 0;
if (floating || pageOptions.get("client") === "android") live.checked = true;

const touchpad = window.createTouchpad({
  send(frame) {
    if (!credentials) return Promise.resolve({ ok: false, error: "pointer_disabled" });
    return exchange("/api/session", credentials, { ...frame, request: id() });
  },
});

const messages = {
  target_changed: "电脑光标已切换，草稿还在。确认当前输入位置后再发送。",
  no_device: "这个设备已移除，请重新选择。",
  ime_inactive: "请在电脑上点一下要输入文字的位置。",
  ime_rejected: "此输入位置暂未接收文字。请点一下目标输入框后重试，也可改发收件箱。",
  ime_unknown: "电脑尚未确认写入结果。请在电脑核对，再决定是否重发。",
  invalid_text: "一次最多传输 4000 个字符。",
  invite_used: "这个二维码已经使用，请扫描电脑上新的二维码。",
  device_limit: "配对设备已达上限，请先在电脑移除一个设备。",
  unauthorized: "连接已失效，请扫描电脑上的新二维码。",
  stale: "这次发送状态已过期，请先核对目标应用。",
  modifier_held: "请先松开电脑的 Ctrl、Alt、Shift 或 Windows 键。",
};

function storage(store, action, ...args) {
  try {
    return window[store][action](...args);
  } catch {
    return null;
  }
}

function bytesAsText(bytes) {
  return sodium.to_base64(bytes, sodium.base64_VARIANT_URLSAFE_NO_PADDING);
}

function bytesFromText(value) {
  return sodium.from_base64(value, sodium.base64_VARIANT_URLSAFE_NO_PADDING);
}

function id() {
  return bytesAsText(sodium.randombytes_buf(18));
}

function seal(payload, context, key) {
  const nonce = sodium.randombytes_buf(24);
  const ciphertext = sodium.crypto_aead_xchacha20poly1305_ietf_encrypt(
    encode.encode(JSON.stringify(payload)), encode.encode(context), null, nonce, key,
  );
  const frame = new Uint8Array(24 + ciphertext.length);
  frame.set(nonce);
  frame.set(ciphertext, 24);
  return bytesAsText(frame);
}

async function exchange(path, auth, payload) {
  const context = `typing-bridge-v1:${path}:${auth.id}`;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4500);
  try {
    const response = await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
      body: JSON.stringify({ id: auth.id, data: seal(payload, context + ":request", auth.key) }),
    });
    if (response.status === 401) return { ok: false, error: "unauthorized" };
    if (!response.ok) throw new Error("request failed");
    const frame = bytesFromText((await response.json()).data);
    const plaintext = sodium.crypto_aead_xchacha20poly1305_ietf_decrypt(
      null, frame.subarray(24), encode.encode(context + ":response"), frame.subarray(0, 24), auth.key,
    );
    const result = JSON.parse(decode.decode(plaintext));
    if (result.request !== payload.request) throw new Error("reply did not match request");
    return result;
  } finally {
    clearTimeout(timeout);
  }
}

function feedback(text, error = false) {
  $("feedback").textContent = text;
  $("feedback").dataset.error = String(error);
}

function connection(text, connected = false) {
  $("connection").textContent = text;
  $("connection").dataset.online = String(connected);
}

function showPairing(text, allowPair = Boolean(pairing)) {
  paired = online = false;
  clearTimeout(editTimer);
  touchpad.settings(false, 0, false);
  $("workspace").hidden = true;
  $("pairing").hidden = false;
  $("pair-form").hidden = !allowPair;
  $("pair-status").textContent = text;
  connection("待连接");
}

function forgetDevice() {
  credentials = null;
  storage("localStorage", "removeItem", savedDevice);
  showPairing(messages.unauthorized, false);
}

function acceptTarget(next) {
  if (!next) return;
  if (next.generation < target.generation) return;
  let resumeDraft = false;
  if (next.generation !== target.generation) {
    clearTimeout(editTimer);
    if (live.checked && recipient.value === cursor && (committed || draft.value || extraDeletes)) {
      resumeDraft = !floating && target.status !== "ready" && !committed && !pending && !inDoubt;
      if (!resumeDraft) {
        discardLive();
        feedback("电脑输入位置已切换，可以继续输入。");
      }
    }
  }
  target = next;
  renderComposer();
  if (resumeDraft) scheduleEdit();
}

function setDevices(devices) {
  const signature = JSON.stringify(devices);
  if (signature === devicesKey) return;
  devicesKey = signature;
  const previous = recipient.value || cursor;
  const options = [["电脑光标", cursor], ...devices.map((device) => [
    device.id === "desktop" ? "电脑收件箱" : device.name + (device.online ? "" : " · 离线"),
    device.id,
  ])];
  recipient.replaceChildren(...options.map(([label, value]) => new Option(label, value)));
  if (!options.some((option) => option[1] === previous) && previous !== cursor) {
    recipient.value = "desktop";
    feedback(messages.no_device, true);
  } else {
    recipient.value = previous;
  }
}

function renderComposer() {
  const insert = recipient.value === cursor;
  const present = target.status === "ready";
  const editing = live.checked && insert;
  const hasText = draft.value.length > 0;
  $("target-panel").hidden = !insert;
  $("target-title").textContent = present ? target.label : messages.ime_inactive;
  $("mode-label").hidden = !insert;
  live.disabled = busy || Boolean(pending) || Boolean(committed) || inDoubt;
  recipient.disabled = busy || Boolean(pending) || Boolean(committed) || inDoubt;
  $("reset").disabled = busy || Boolean(pending) || !hasText;
  $("clear-inbox").disabled = busy || Boolean(pending) || !online;
  write.hidden = !insert || editing;
  write.disabled = busy || !online || Boolean(pending) || composing || inDoubt || !present || !hasText;
  send.textContent = pending ? "重试上一条" : "发送";
  send.disabled = busy || !online || (!pending && (
    composing || inDoubt || (insert ? !present : !draft.value.trim())
  ));
}

function renderInbox() {
  const list = $("messages");
  $("inbox-empty").hidden = inbox.length > 0;
  $("clear-inbox").hidden = inbox.length === 0;
  list.replaceChildren(...[...inbox].reverse().map((item) => {
    const entry = document.createElement("li");
    const header = document.createElement("header");
    const label = document.createElement("span");
    label.className = "subtle";
    label.textContent = item.from + " · " + new Date(item.time * 1000).toLocaleTimeString([], {
      hour: "2-digit", minute: "2-digit",
    });
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "small";
    copy.textContent = "复制";
    copy.addEventListener("click", async () => {
      copy.textContent = await copyText(item.text) ? "已复制" : "请长按文字复制";
      setTimeout(() => { copy.textContent = "复制"; }, 1800);
    });
    const text = document.createElement("p");
    text.textContent = item.text;
    header.append(label, copy);
    entry.append(header, text);
    return entry;
  }));
}

async function copyText(text) {
  if (window.isSecureContext && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch { /* Older browsers can use the selected text below. */ }
  }
  const selection = document.createElement("textarea");
  selection.value = text;
  selection.readOnly = true;
  selection.hidden = false;
  selection.className = "clipboard-helper";
  document.body.append(selection);
  selection.select();
  selection.setSelectionRange(0, text.length);
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch { /* The visible message remains selectable. */ }
  selection.remove();
  return copied;
}

async function sync() {
  if (!credentials || syncing) return;
  syncing = true;
  try {
    const result = await exchange("/api/session", credentials, { op: "sync", request: id(), inbox_id: inboxId });
    if (!result.ok) {
      if (result.error === "unauthorized") forgetDevice();
      else throw new Error("sync failed");
      return;
    }
    const wasOnline = online;
    online = paired = true;
    sequence = Math.max(sequence, result.seq);
    setDevices(result.devices);
    acceptTarget(result.target);
    touchpad.settings(result.pointer, result.pointer_seq);
    if (result.inbox !== null) {
      inbox = result.inbox;
      inboxId = result.inbox_id;
      renderInbox();
    }
    $("pairing").hidden = true;
    $("workspace").hidden = false;
    connection(`${result.name} · 已连接`, true);
    if (!wasOnline && (draft.value || committed || extraDeletes)) scheduleEdit();
  } catch {
    online = false;
    touchpad.settings(false, 0, false);
    connection("正在重连");
    if (!paired) {
      $("pairing").hidden = false;
      $("pair-form").hidden = true;
      $("pair-status").textContent = "请确认电脑接收端在运行，且设备连接到同一 Wi-Fi。";
    }
  } finally {
    syncing = false;
    renderComposer();
  }
}

function mutate(op, params = {}) {
  return { op, ...params, request: id(), seq: ++sequence };
}

function scheduleEdit() {
  clearTimeout(editTimer);
  if (composing || busy || pending || inDoubt || !online || recipient.value !== cursor || target.status !== "ready") return;
  const generation = target.generation;
  editTimer = setTimeout(async () => {
    if (composing || busy || pending || recipient.value !== cursor || target.status !== "ready"
      || generation !== target.generation) return;
    if (live.checked) {
      await queueSend(true);
      return;
    }
    try {
      const response = await exchange("/api/session", credentials, mutate("preview", {
        text: draft.value.slice(committed.length), generation,
      }));
      if (!response.ok && response.error === "unauthorized") forgetDevice();
    } catch { /* A preview can expire. Sending a draft has its own acknowledgement. */ }
  }, live.checked ? 30 : 140);
}

function changed() {
  if (!floating && !composing && !draft.value && !committed && !extraDeletes) {
    resetDraft();
    return;
  }
  if (draft.value && recipient.value === cursor && target.status !== "ready") {
    feedback(messages.ime_inactive);
  } else if (!pending && !busy) {
    feedback("");
  }
  renderComposer();
  scheduleEdit();
}

function discardLive() {
  clearTimeout(editTimer);
  draft.value = "";
  committed = "";
  committedCaret = 0;
  extraDeletes = 0;
  resetVersion++;
  inDoubt = false;
}

function resetDraft(keepFeedback = false) {
  discardLive();
  if (!keepFeedback) feedback("");
  if (!floating && online && target.status === "ready" && recipient.value === cursor) {
    exchange("/api/session", credentials, mutate("preview", { text: "", generation: target.generation })).catch(() => {});
  }
  renderComposer();
}

function graphemes(value) {
  return segmenter ? Array.from(segmenter.segment(value), (item) => item.segment) : Array.from(value);
}

function caretIndex(parts, offset) {
  let index = 0;
  for (const part of parts) {
    if (offset < part.length) break;
    offset -= part.length;
    index++;
  }
  return index;
}

function liveDelta(full) {
  const old = graphemes(committed);
  const next = graphemes(full);
  const offset = draft.selectionDirection === "backward" ? draft.selectionStart : draft.selectionEnd;
  const caret = floating ? next.length : caretIndex(next, offset);
  let prefix = 0;
  while (prefix < old.length && prefix < next.length && old[prefix] === next[prefix]) prefix++;
  let oldEnd = old.length;
  let nextEnd = next.length;
  while (!floating && oldEnd > prefix && nextEnd > prefix && old[oldEnd - 1] === next[nextEnd - 1]) {
    oldEnd--;
    nextEnd--;
  }
  const changedText = oldEnd > prefix || nextEnd > prefix || extraDeletes > 0;
  return {
    delete: oldEnd - prefix + extraDeletes,
    text: next.slice(prefix, nextEnd).join(""),
    move_before: changedText ? oldEnd - committedCaret : 0,
    move_after: caret - (changedText ? nextEnd : committedCaret),
    caret,
  };
}

function canSubmit() {
  return floating && online && !pending && !busy && !inDoubt && target.status === "ready";
}

async function queueSend(automatic = false, enter = false, arrow = null) {
  if (busy || !online || (composing && !pending) || inDoubt) return;
  clearTimeout(editTimer);
  if (!pending) {
    const full = draft.value;
    const insert = recipient.value === cursor;
    const editing = insert && live.checked;
    const deletes = editing ? extraDeletes : 0;
    const { caret, ...delta } = editing ? liveDelta(full) : { text: full };
    if ((!delta.text && !delta.delete && !delta.move_before && !delta.move_after && !enter && !arrow)
        || (!insert && !delta.text.trim())) return;
    if (insert && target.status !== "ready") return;
    const payload = insert ? mutate(editing || enter ? "edit" : "insert", { ...delta, enter, arrow, generation: target.generation })
      : mutate("relay", { text: delta.text, to: recipient.value });
    pending = { payload, full, automatic, insert, editing, deletes, caret, enter, arrow, version: resetVersion };
  }
  const transaction = pending;
  busy = true;
  if (!transaction.automatic) draft.readOnly = true;
  renderComposer();
  let scheduleAgain = false;
  try {
    const result = await exchange("/api/session", credentials, transaction.payload);
    pending = null;
    acceptTarget(result.target);
    if (result.ok) {
      feedback(transaction.enter ? "已在电脑按下回车" : transaction.insert ? "已提交到电脑目标应用" : "已送到设备收件箱");
      if (transaction.editing) {
        if (transaction.version === resetVersion) {
          committed = transaction.full;
          committedCaret = transaction.caret;
          extraDeletes = Math.max(0, extraDeletes - transaction.deletes);
          if ((transaction.enter || transaction.arrow) && draft.value === committed && !extraDeletes) discardLive();
        }
        scheduleAgain = !floating || draft.value !== committed || extraDeletes > 0;
      } else {
        resetDraft(true);
      }
    } else {
      if (result.error === "unauthorized") forgetDevice();
      inDoubt = result.error === "ime_unknown" || result.error === "stale";
      feedback(messages[result.error] || "发送失败，草稿保留。", true);
    }
  } catch {
    feedback("暂时无法确认结果，请核对电脑后重试。", true);
  } finally {
    busy = false;
    draft.readOnly = false;
    renderComposer();
    if (scheduleAgain) scheduleEdit();
  }
}

draft.addEventListener("compositionstart", () => {
  composing = true;
  clearTimeout(editTimer);
  renderComposer();
});
draft.addEventListener("compositionend", () => {
  composing = false;
  changed();
});
draft.addEventListener("input", (event) => {
  if (composing || event.isComposing) return;
  changed();
});
function caretChanged() {
  if (!floating && live.checked && document.activeElement === draft && draft.selectionStart === draft.selectionEnd) {
    scheduleEdit();
  }
}
draft.addEventListener("selectionchange", caretChanged);
draft.addEventListener("click", caretChanged);
draft.addEventListener("keyup", caretChanged);
recipient.addEventListener("change", () => {
  if (recipient.value !== cursor && target.status === "ready") {
    exchange("/api/session", credentials, mutate("preview", { text: "", generation: target.generation })).catch(() => {});
  }
  feedback("");
  renderComposer();
  scheduleEdit();
});
live.addEventListener("change", () => {
  renderComposer();
  scheduleEdit();
});
$("reset").addEventListener("click", () => resetDraft());
write.addEventListener("click", () => queueSend());
send.addEventListener("click", () => queueSend(false, recipient.value === cursor));

window.typingBridgeLive = {
  state: () => ({
    online, ready: target.status === "ready", paired: Boolean(credentials), reset: resetVersion,
    canSubmit: canSubmit(), retry: Boolean(pending && !busy),
    message: $("feedback").dataset.error === "true" ? $("feedback").textContent : "",
  }),
  input(value, deletes, version) {
    if (!floating || version !== resetVersion) return false;
    if (!online || target.status !== "ready" || inDoubt || typeof value !== "string" || value.length > 4000) {
      if (!pending && !inDoubt) discardLive();
      return false;
    }
    draft.value = value;
    extraDeletes = Math.min(4000, extraDeletes + deletes);
    changed();
    return true;
  },
  resume() {
    if (floating && !pending && !busy && (inDoubt || (draft.value === committed && !extraDeletes))) resetDraft();
    if (floating) sync();
  },
  submit(version) {
    if (version !== resetVersion || !canSubmit()) return false;
    queueSend(true, true);
    return true;
  },
  arrow(direction, version) {
    if (version !== resetVersion || !canSubmit() || !["up", "down", "left", "right"].includes(direction)) return false;
    queueSend(true, false, direction);
    return true;
  },
  retry() {
    if (floating && pending) queueSend(true);
  },
};

function showMode(mouse) {
  $("keyboard-mode").setAttribute("aria-pressed", String(!mouse));
  $("mouse-mode").setAttribute("aria-pressed", String(mouse));
  $("keyboard-panel").hidden = mouse;
  $("mouse-panel").hidden = !mouse;
  touchpad.visible(mouse);
  if (mouse) {
    clearTimeout(editTimer);
    draft.blur();
  }
}

$("keyboard-mode").addEventListener("click", () => showMode(false));
$("mouse-mode").addEventListener("click", () => showMode(true));
if (initialTouchpad) showMode(true);

$("clear-inbox").addEventListener("click", async () => {
  if (pending || busy || !online) return;
  clearTimeout(editTimer);
  busy = true;
  renderComposer();
  try {
    const result = await exchange("/api/session", credentials, mutate("clear"));
    if (!result.ok) throw new Error("clear failed");
    inbox = [];
    inboxId = "";
    renderInbox();
  } catch {
    feedback("暂时无法清空收件箱。", true);
  } finally {
    busy = false;
    renderComposer();
  }
});

$("pair-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = $("device-name").value.trim();
  if (!pairing || !name) return;
  $("pair-button").disabled = true;
  try {
    const result = await exchange("/api/join", pairing, { name, claim, request: id() });
    if (!result.ok) {
      $("pair-status").textContent = messages[result.error] || "配对失败，请重新扫码。";
      return;
    }
    credentials = { id: result.id, key: bytesFromText(result.key) };
    storage("localStorage", "setItem", savedDevice, JSON.stringify({ id: result.id, key: result.key }));
    storage("sessionStorage", "removeItem", "typing-bridge-claim");
    history.replaceState(null, "", location.pathname + location.search);
    pairing = null;
    await sync();
  } catch {
    $("pair-status").textContent = "连接暂时失败。确认两端在同一个 Wi-Fi 后重试。";
  } finally {
    $("pair-button").disabled = false;
  }
});

async function start() {
  await sodium.ready;
  if (pairTicket) {
    try {
      const [ticket, secret] = pairTicket.split(".");
      const key = bytesFromText(secret);
      if (!ticket || key.length !== 32) throw new Error("invalid pairing ticket");
      pairing = { id: ticket, key };
      claim = storage("sessionStorage", "getItem", "typing-bridge-claim") || id();
      storage("sessionStorage", "setItem", "typing-bridge-claim", claim);
      showPairing("为这台手机或平板起个名字，方便选择发送目标。");
    } catch {
      showPairing("连接无效，请重新扫描电脑上的二维码。", false);
    }
  } else {
    try {
      const saved = JSON.parse(storage("localStorage", "getItem", savedDevice));
      if (saved?.id && saved?.key) credentials = { id: saved.id, key: bytesFromText(saved.key) };
    } catch { /* Pairing below can replace invalid local data. */ }
    if (credentials) await sync();
    else showPairing("请用手机或平板扫描电脑上的二维码。");
  }
  async function poll() {
    await sync();
    setTimeout(poll, floating ? 550 : 1100);
  }
  setTimeout(poll, floating ? 550 : 1100);
}

start().catch(() => showPairing("加密组件加载失败，请在系统浏览器里重新打开。", false));
