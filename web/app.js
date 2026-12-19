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
let field = null;
let fieldRevision = null;
let sharing = false;
let mirrorPaused = false;
let expectedBreak = null;
let fieldReason = null;
const readMessages = {
  unsupported: "此控件不提供正文读取",
  selection: "暂未读到电脑光标",
  length: "内容超过 4000 字符",
  ambiguous: "无法区分提示与正文",
  provider: "控件读取失败，正在重试",
  timeout: "电脑响应较慢，正在重试",
};
let catalog = null;
let editRevision = 0;
let nextRead = 0;
let ignoreComposition = false;
if (floating || pageOptions.get("client") === "android") live.checked = true;

const touchpad = window.createTouchpad({
  send(frame) {
    if (!credentials) return Promise.resolve({ ok: false, error: "pointer_disabled" });
    return exchange("/api/session", credentials, { ...frame, request: id() });
  },
});

const messages = {
  field_changed: "电脑输入框或光标已变化，本次修改未写入。正在重新读取。",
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

function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function feedback(text, error = false) {
  setText($("feedback"), text);
  if ($("feedback").dataset.error !== String(error)) $("feedback").dataset.error = String(error);
}

function connection(text, connected = false) {
  setText($("connection"), text);
  if ($("connection").dataset.online !== String(connected)) $("connection").dataset.online = String(connected);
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
  if (next.generation !== target.generation) {
    clearModifiers();
    fieldReason = null;
  }
  if (next.generation !== target.generation && live.checked && recipient.value === cursor) {
    if (composing) ignoreComposition = true;
    if (field) discardLive();
  }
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
  // All callers render after updating the transaction and mirror state.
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
  setText($("target-title"), present ? target.label : messages.ime_inactive);
  $("mode-label").hidden = !insert;
  const locked = busy || Boolean(pending) || (!field && Boolean(committed)) || inDoubt;
  live.disabled = recipient.disabled = locked;
  $("mirror-row").hidden = !editing || floating;
  $("mirror-toggle").hidden = !sharing;
  setText($("mirror-toggle"), mirrorPaused ? "恢复回读" : "暂停回读");
  setText($("mirror-status"), !sharing ? "未允许读取 · 仅发送输入"
    : mirrorPaused ? "已暂停回读 · 仅发送输入"
    : expectedBreak?.waiting ? "正在等待电脑确认换行"
    : readMessages[fieldReason] || (field ? "已允许读取 · 原文和光标已同步" : "已允许读取 · 暂未读到原文"));
  setText($("key-target"), present ? target.label : messages.ime_inactive);
  setText($("reset"), field ? "退出回读" : "清空");
  $("reset").disabled = busy || Boolean(pending) || (!hasText && !field && !inDoubt);
  $("clear-inbox").disabled = busy || Boolean(pending) || !online;
  write.hidden = !insert || editing;
  write.disabled = busy || !online || Boolean(pending) || composing || inDoubt || !present || !hasText;
  const syncingEdit = busy && pending?.automatic && !pending.enter && !pending.arrow;
  const retry = Boolean(pending && !busy);
  setText(send, retry ? "重试上一条" : "发送");
  const disabled = (busy && !syncingEdit) || !online || (!retry && (
    (!editing && composing) || inDoubt || (insert ? !present : !draft.value.trim())
  ));
  if (send.disabled !== disabled) send.disabled = disabled;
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

function wantsField() {
  return !floating && !mirrorPaused && live.checked && (!recipient.value || recipient.value === cursor)
    && !$("keyboard-panel").hidden && !document.hidden;
}

// A textarea hides its native cursor when unfocused. Show the PC selection
// without opening the soft keyboard or stealing focus from other controls.
const remoteSelection = $("remote-selection");
function showRemoteSelection(reveal = false) {
  if (!field || draft.value !== field.text || composing) {
    remoteSelection.hidden = true;
    remoteSelection.replaceChildren();
    return;
  }
  const { text, start, end } = field;
  const marker = document.createElement("span");
  marker.textContent = text.slice(start, end);
  remoteSelection.replaceChildren(text.slice(0, start), marker, text.slice(end) + "\u200b");
  remoteSelection.hidden = false;
  remoteSelection.scrollTop = draft.scrollTop;
  if (reveal) {
    const box = remoteSelection.getBoundingClientRect();
    const point = marker.getBoundingClientRect();
    if (point.top < box.top || point.top + 24 > box.bottom) {
      draft.scrollTop += point.top - box.top - box.height / 2;
      remoteSelection.scrollTop = draft.scrollTop;
    }
  }
}
draft.addEventListener("scroll", () => { remoteSelection.scrollTop = draft.scrollTop; });
draft.addEventListener("blur", () => showRemoteSelection());

function acceptField(next) {
  // A chat editor can omit a final empty line or expose a layout-only break.
  // Never undo a local newline or retry Shift+Enter on an ambiguous echo.
  if (expectedBreak && (!next || next.id === expectedBreak.before.id)) {
    const { before, after } = expectedBreak;
    const unchanged = next && next.text === before.text && next.start === before.start && next.end === before.end;
    const layoutBreak = next && next.text === after + "\n" && next.end === after.length;
    if (!next || unchanged || layoutBreak) {
      if (Date.now() >= expectedBreak.until) {
        expectedBreak.waiting = true;
        // Keep polling. Use the actual computer state for the next guarded edit.
        field = next;
        showRemoteSelection();
      }
      return false;
    }
  }
  expectedBreak = null;
  if (!next) {
    if (field) discardLive();
    return;
  }
  // A confirmed live draft can predate permission or a working UIA provider.
  if (draft.value !== committed || extraDeletes) return;
  if (field && draft.value === next.text && field.id === next.id && field.text === next.text &&
      field.start === next.start && field.end === next.end) return;
  clearTimeout(editTimer);
  field = next;
  if (draft.value !== next.text) draft.value = next.text;
  committed = next.text;
  committedCaret = caretIndex(graphemes(committed), next.end);
  if (draft.selectionStart !== next.start || draft.selectionEnd !== next.end) {
    draft.setSelectionRange(next.start, next.end);
  }
  showRemoteSelection(true);
}

async function sync() {
  if (!credentials || syncing) return;
  syncing = true;
  try {
    const revision = editRevision;
    const mirror = wantsField() && !pending && !busy && !composing && !inDoubt && Date.now() >= nextRead;
    const result = await exchange("/api/session", credentials, {
      op: "sync", request: id(), inbox_id: inboxId, mirror, revision: fieldRevision, catalog: !catalog && !floating,
    });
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
    if (!catalog && result.shortcuts) setupKeys(result.shortcuts);
    sharing = Boolean(result.sharing);
    if (!sharing && (field || expectedBreak)) discardLive();
    if (mirror && wantsField() && revision === editRevision && result.target.generation === target.generation
        && !pending && !busy && !composing && !inDoubt && draft.value === committed) {
      fieldReason = result.field_reason;
      if (fieldReason !== "timeout" && fieldReason !== "provider" &&
          (!result.revision || result.revision !== fieldRevision)) {
        if (acceptField(result.field) !== false) fieldRevision = field ? result.revision : null;
      }
    }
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
  editRevision++;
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
  expectedBreak = null;
  field = null;
  showRemoteSelection();
  fieldRevision = null;
  editRevision++;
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
  const selected = field && field.start !== field.end;
  const collapse = Boolean(selected && (full !== committed || draft.selectionStart === draft.selectionEnd));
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
    ...(field ? { base: field, collapse } : {}),
    delete: oldEnd - prefix + extraDeletes,
    text: next.slice(prefix, nextEnd).join(""),
    move_before: changedText ? oldEnd - committedCaret : 0,
    move_after: selected && !collapse ? 0 : caret - (changedText ? nextEnd : committedCaret),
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
    if ((!delta.text && !delta.delete && !delta.move_before && !delta.move_after && !delta.collapse && !enter && !arrow)
        || (!insert && !delta.text.trim())) return;
    if (insert && target.status !== "ready") return;
    const payload = insert ? mutate(editing || enter ? "edit" : "insert", { ...delta, enter, arrow, generation: target.generation })
      : mutate("relay", { text: delta.text, to: recipient.value });
    editRevision++;
    pending = { payload, offset: draft.selectionEnd, full, automatic, insert, editing, deletes, caret, enter, arrow, version: resetVersion };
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
      if (!transaction.automatic || transaction.enter) {
        feedback(transaction.enter ? "已在电脑按下回车" : transaction.insert ? "已提交到电脑目标应用" : "已送到设备收件箱");
      }
      if (transaction.editing) {
        if (transaction.version === resetVersion) {
          committed = transaction.full;
          committedCaret = transaction.caret;
          const previous = expectedBreak?.before || field;
          expectedBreak = previous && transaction.payload.text.includes("\n") && transaction.full.endsWith("\n")
            ? { before: previous, after: transaction.full, until: Date.now() + 650 } : null;
          if (field) {
            fieldRevision = null;
            field = { id: field.id, text: committed, start: transaction.offset, end: transaction.offset };
            if (document.activeElement !== draft) showRemoteSelection();
            nextRead = Date.now() + 75;
          }
          extraDeletes = Math.max(0, extraDeletes - transaction.deletes);
          if ((transaction.enter || transaction.arrow) && draft.value === committed && !extraDeletes) discardLive();
        }
        scheduleAgain = !floating || draft.value !== committed || extraDeletes > 0;
      } else {
        resetDraft(true);
      }
    } else {
      if (result.error === "unauthorized") forgetDevice();
      if (result.error === "field_changed" && field) discardLive();
      inDoubt = result.error === "ime_unknown" || result.error === "stale";
      feedback(messages[result.error] || "发送失败，草稿保留。", true);
    }
  } catch {
    feedback("暂时无法确认结果，请核对电脑后重试。", true);
  } finally {
    busy = false;
    if (!transaction.automatic) draft.readOnly = false;
    renderComposer();
    if (scheduleAgain && transaction.sendAfter && transaction.version === resetVersion &&
        transaction.payload.generation === target.generation && transaction.sendAfter.text === draft.value &&
        !composing && online) {
      queueSend(false, true);
    } else if (scheduleAgain) scheduleEdit();
    delete transaction.sendAfter;
  }
}

function insertNewline() {
  if (draft.readOnly || composing || inDoubt || (pending && !busy)) return;
  const { selectionStart: start, selectionEnd: end } = draft;
  if (draft.value.length - (end - start) >= draft.maxLength) {
    feedback(messages.invalid_text, true);
    return;
  }
  draft.focus({ preventScroll: true });
  draft.setRangeText("\n", start, end, "end");
  changed();
  if (draft.selectionEnd === draft.value.length) draft.scrollTop = draft.scrollHeight;
}
$("newline").addEventListener("mousedown", event => event.preventDefault());
$("newline").addEventListener("click", insertNewline);
draft.addEventListener("beforeinput", event => {
  if (!event.cancelable || composing || event.isComposing ||
      !["insertLineBreak", "insertParagraph"].includes(event.inputType)) return;
  event.preventDefault();
  insertNewline();
});

draft.addEventListener("compositionstart", () => {
  composing = true;
  clearTimeout(editTimer);
  renderComposer();
});
draft.addEventListener("compositionend", () => {
  composing = false;
  if (ignoreComposition) {
    ignoreComposition = false;
    discardLive();
    return;
  }
  changed();
});
draft.addEventListener("input", (event) => {
  if (composing || event.isComposing) return;
  changed();
});
function caretChanged() {
  if (!floating && live.checked && document.activeElement === draft && draft.selectionStart === draft.selectionEnd) {
    if (field && draft.selectionEnd !== field.end) editRevision++;
    scheduleEdit();
  }
}
draft.addEventListener("selectionchange", caretChanged);
draft.addEventListener("click", caretChanged);
draft.addEventListener("keyup", caretChanged);
recipient.addEventListener("change", () => {
  if (field) discardLive();
  if (recipient.value !== cursor && target.status === "ready") {
    exchange("/api/session", credentials, mutate("preview", { text: "", generation: target.generation })).catch(() => {});
  }
  feedback("");
  renderComposer();
  scheduleEdit();
});
live.addEventListener("change", () => {
  if (field) discardLive();
  if (live.checked) sync();
  renderComposer();
  scheduleEdit();
});
$("mirror-toggle").addEventListener("click", () => {
  if (busy || composing || pending || inDoubt || draft.value !== committed) {
    feedback("请先完成当前输入，再切换回读。");
    return;
  }
  mirrorPaused = !mirrorPaused;
  discardLive();
  feedback(mirrorPaused ? "仅同步手机接下来输入的文字。" : "");
  renderComposer();
  if (!mirrorPaused) sync();
});
$("reset").addEventListener("click", () => {
  if (field) live.checked = false;
  resetDraft();
});
write.addEventListener("click", () => queueSend());
send.addEventListener("click", () => {
  if (composing) {
    feedback("请先完成选词，再点发送。");
    return;
  }
  // Bind a tap during live sync to this edit only. Failed or stale edits must never send Enter.
  if (busy && pending?.automatic && !pending.enter && !pending.arrow) {
    pending.sendAfter = { text: draft.value };
    return;
  }
  queueSend(false, recipient.value === cursor);
});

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

function setupKeys(groups) {
  catalog = groups;
  $("key-group").replaceChildren(...Object.keys(groups).map(name => new Option(name, name)));
  renderKeys();
}

const modifierButtons = Array.from($("key-modifiers").querySelectorAll("button"));
function clearModifiers() {
  confirmation = null;
  for (const button of modifierButtons) button.setAttribute("aria-pressed", "false");
}
for (const button of modifierButtons) {
  button.addEventListener("click", () => {
    confirmation = null;
    button.setAttribute("aria-pressed", String(button.getAttribute("aria-pressed") !== "true"));
    $("key-feedback").textContent = "";
  });
}

function renderKeys() {
  if (!catalog) return;
  const query = $("key-search").value.trim().toLowerCase().replaceAll(" ", "");
  clearModifiers();
  $("key-combo").hidden = $("key-group").value !== "实体键" || Boolean(query);
  const keys = query ? Object.assign({}, ...Object.values(catalog)) : catalog[$("key-group").value];
  const buttons = [];
  for (const [name, label] of Object.entries(keys)) {
    if (!(label + name).toLowerCase().includes(query)) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    const chord = document.createElement("small");
    chord.textContent = name;
    button.append(chord);
    button.addEventListener("click", () => pressShortcut(name, label));
    buttons.push(button);
  }
  $("key-grid").replaceChildren(...buttons);
  $("key-grid").scrollTop = 0;
  $("key-feedback").textContent = buttons.length ? "" : "没有匹配的快捷键";
}

let confirmation = null;
async function pressShortcut(name, label) {
  const status = $("key-feedback");
  if (!online || target.status !== "ready" || pending || busy || composing || inDoubt) {
    status.textContent = !online ? "等待连接" : target.status !== "ready" ? messages.ime_inactive : "请先完成当前输入";
    return;
  }
  if (live.checked && recipient.value === cursor && (draft.value !== committed || extraDeletes)) {
    status.textContent = "正在同步文字，请稍后再按";
    scheduleEdit();
    return;
  }
  const modifiers = modifierButtons.filter(b => b.getAttribute("aria-pressed") === "true").map(b => b.textContent);
  if (modifiers.length) {
    if (modifierButtons.some(b => b.textContent === name)) {
      status.textContent = "请选择普通键，或取消上方已选的修饰键";
      return;
    }
    name = [...modifiers, name].join("+");
    label = name;
    if (modifiers.includes("Ctrl") && modifiers.includes("Alt") && name.endsWith("+Delete")) {
      status.textContent = "Windows 不支持模拟 Ctrl+Alt+Delete";
      clearModifiers();
      return;
    }
  }
  const prior = confirmation;
  confirmation = null;
  if (["Alt+F4", "Ctrl+W", "Win+Ctrl+F4", "Shift+Delete", "Win+L"].includes(name)
      && !(prior?.name === name && prior.generation === target.generation && prior.until > Date.now())) {
    confirmation = { name, generation: target.generation, until: Date.now() + 3000 };
    status.textContent = `3 秒内再按一次，确认${label} · ${target.label}`;
    setTimeout(() => {
      if (confirmation && Date.now() >= confirmation.until) status.textContent = "";
    }, 3050);
    return;
  }
  clearModifiers();
  busy = true;
  draft.readOnly = true;
  editRevision++;
  clearTimeout(editTimer);
  renderComposer();
  try {
    const result = await exchange("/api/session", credentials, mutate("shortcut", { name, generation: target.generation }));
    acceptTarget(result.target);
    if (result.ok) {
      if (live.checked && recipient.value === cursor) discardLive();
      status.textContent = "已发送 " + name;
    } else {
      if (result.error === "unauthorized") forgetDevice();
      status.textContent = messages[result.error] || "快捷键发送失败";
    }
  } catch {
    status.textContent = "未确认执行结果，请核对电脑";
  } finally {
    busy = false;
    draft.readOnly = false;
    renderComposer();
    setTimeout(sync, 65);
  }
}

$("keys-mode").addEventListener("click", () => {
  const panel = $("keys-panel");
  clearModifiers();
  panel.hidden = !panel.hidden;
  $("keys-mode").setAttribute("aria-expanded", String(!panel.hidden));
  if (!catalog) $("key-feedback").textContent = "等待接收端提供快捷键，请确认已更新电脑端";
});
$("key-search").addEventListener("input", renderKeys);
$("key-group").addEventListener("change", () => {
  $("key-search").value = "";
  renderKeys();
});

function showMode(mouse) {
  $("keyboard-mode").setAttribute("aria-pressed", String(!mouse));
  $("mouse-mode").setAttribute("aria-pressed", String(mouse));
  $("keyboard-panel").hidden = mouse;
  $("mouse-panel").hidden = !mouse;
  touchpad.visible(mouse);
  if (mouse) {
    if (field && !busy && !pending && draft.value === committed) discardLive();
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
    const active = online && (floating || !document.hidden);
    setTimeout(poll, active ? (floating || wantsField() || !$("keys-panel").hidden ? 120 : 320) : 1200);
  }
  setTimeout(poll, 120);
  document.addEventListener("visibilitychange", () => {
    clearModifiers();
    if (!document.hidden) sync();
    else if (field && !pending && !busy && draft.value === committed) discardLive();
  });
}

start().catch(() => showPairing("加密组件加载失败，请在系统浏览器里重新打开。", false));
