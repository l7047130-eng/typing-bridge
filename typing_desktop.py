"""Windows receiver window, pairing QR, and floating preview."""

from datetime import datetime
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk
import pystray
import qrcode

from typing_connections import HTTPS, LAN, USB, ConnectionSetupError, check_public_url, https_origin
from typing_hub import HubError
from typing_update_dialog import show_update
from typing_windows import show_without_activation


BG = "#edf1f7"
CARD = "#ffffff"
INK = "#17223c"
MUTED = "#4e627f"
ACCENT = "#2159d3"


class ReceiverWindow:
    def __init__(self, root, hub, connections, stop, https_settings):
        self.root, self.hub, self.connections, self.stop = root, hub, connections, stop
        self.https_settings = https_settings
        self.events = queue.SimpleQueue()
        self.closed = False
        self.invite = self.last_view = self.last_preview = None
        self.device_ids = []
        self.last_link = None
        self.root.title("跨设备打字")
        with Image.open(Path(__file__).with_name("web") / "icon.png") as icon:
            self.icon = icon.convert("RGBA")
        self.window_icon = ImageTk.PhotoImage(self.icon.resize((48, 48), Image.Resampling.LANCZOS))
        self.root.iconphoto(True, self.window_icon)
        self.title_icon = ImageTk.PhotoImage(self.icon.resize((34, 34), Image.Resampling.LANCZOS))
        self.root.geometry("810x650")
        self.root.minsize(755, 615)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.option_add("*Font", ("Microsoft YaHei UI", 10))
        self.setup_theme()
        self.build()
        self.build_preview()
        self.build_tray()
        self.tick()

    def setup_theme(self):
        self.style = ttk.Style(self.root)
        self.style.theme_use("clam")
        self.style.configure("TButton", padding=(10, 7), foreground=INK, background="#e9eff9", borderwidth=0)
        self.style.map("TButton", background=[("active", "#dce7fb")])
        self.style.configure("Primary.TButton", foreground="#ffffff", background=ACCENT)
        self.style.map("Primary.TButton", background=[("active", "#164ab9")])
        self.style.configure("TCombobox", padding=5, fieldbackground="#f6f8fb", foreground=INK)

    def label(self, parent, text="", *, size=10, weight="normal", color=INK, bg=CARD, **kwargs):
        return tk.Label(parent, text=text, fg=color, bg=bg,
                        font=("Microsoft YaHei UI", size, weight), anchor="w", **kwargs)

    def card(self, parent):
        return tk.Frame(parent, bg=CARD, padx=17, pady=15)

    def build(self):
        outer = tk.Frame(self.root, bg=BG, padx=23, pady=18)
        outer.pack(fill="both", expand=True)
        top = tk.Frame(outer, bg=BG)
        top.pack(fill="x", pady=(0, 14))
        tk.Label(top, image=self.title_icon, bg=BG).pack(side="left", padx=(0, 8))
        self.label(top, "跨设备打字", size=22, weight="bold", bg=BG).pack(side="left")
        ttk.Button(top, text="收起到托盘", command=self.minimize).pack(side="right")
        ttk.Button(top, text="应用更新", command=lambda: show_update(self)).pack(side="right", padx=(0, 6))
        self.pointer = tk.BooleanVar(value=self.https_settings.pointer_allowed)
        tk.Checkbutton(top, text="允许手机触控板", variable=self.pointer, command=self.toggle_pointer,
                       bg=BG, fg=INK, activebackground=BG, selectcolor=CARD).pack(side="right", padx=(0, 12))

        columns = tk.Frame(outer, bg=BG)
        columns.pack(fill="both", expand=True)
        columns.columnconfigure(1, weight=1)
        columns.rowconfigure(0, weight=1)
        left = tk.Frame(columns, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        pairing = self.card(left)
        pairing.pack(fill="x", pady=(0, 12))
        self.label(pairing, "手机或平板扫码", size=12, weight="bold").pack(fill="x")
        modes = tk.Frame(pairing, bg=CARD)
        modes.pack(fill="x", pady=(6, 4))
        self.link_mode = ttk.Combobox(modes, state="readonly", width=14, values=(LAN, USB, HTTPS))
        self.link_mode.current(0)
        self.link_mode.pack(side="left", fill="x", expand=True)
        self.link_mode.bind("<<ComboboxSelected>>", lambda _event: self.connections.choose(self.link_mode.get()))
        ttk.Button(modes, text="HTTPS 设置", command=self.open_https_settings).pack(side="left", padx=(5, 0))
        self.link_info = self.label(pairing, color=MUTED, wraplength=206, justify="left")
        self.link_info.pack(fill="x", pady=(3, 4))
        self.qr = tk.Label(pairing, bg=CARD, highlightthickness=0)
        self.qr.pack(padx=5)
        address_row = tk.Frame(pairing, bg=CARD)
        address_row.pack(fill="x", pady=(2, 8))
        self.link_address = self.label(address_row, color=MUTED, wraplength=206, justify="left")
        self.link_address.pack(fill="x")
        self.lan_address = ttk.Combobox(address_row, state="readonly", width=23)
        self.lan_address.bind("<<ComboboxSelected>>", lambda _event: self.connections.select_lan_address(
            self.lan_address.get() if self.lan_address.current() > 0 else None))
        invite_row = tk.Frame(pairing, bg=CARD)
        invite_row.pack(fill="x")
        self.copy_link = ttk.Button(invite_row, text="复制连接", command=self.copy_invite)
        self.copy_link.pack(side="left")
        ttk.Button(invite_row, text="换二维码", command=self.hub.rotate_invite).pack(side="right")

        target_card = self.card(left)
        target_card.pack(fill="x")
        self.label(target_card, "电脑输入位置", size=12, weight="bold").pack(fill="x")
        self.target = self.label(target_card, color=MUTED, wraplength=195, justify="left")
        self.target.pack(fill="x", pady=(6, 8))

        right = self.card(columns)
        right.grid(row=0, column=1, sticky="nsew")
        self.label(right, "发送到手机或平板", size=12, weight="bold").pack(fill="x")
        self.device = ttk.Combobox(right, state="readonly")
        self.device.pack(fill="x", pady=(8, 8))
        permission = tk.Frame(right, bg=CARD)
        permission.pack(fill="x", pady=(0, 6))
        self.label(permission, "读取电脑输入框").pack(side="left")
        self.share_status = self.label(permission, weight="bold")
        self.share_status.pack(side="left", padx=10)
        self.share_button = ttk.Button(permission, command=self.toggle_share, width=9)
        self.share_button.pack(side="right")
        self.share_state = None
        self.device.bind("<<ComboboxSelected>>", lambda _: self.render_share(self.hub.desktop_state()))
        self.outbound = self.textbox(right, 3)
        self.outbound.pack(fill="x")
        actions = tk.Frame(right, bg=CARD)
        actions.pack(fill="x", pady=(8, 15))
        ttk.Button(actions, text="发送文字", style="Primary.TButton", command=self.send).pack(side="right")
        ttk.Button(actions, text="移除设备", command=self.remove).pack(side="left")

        inbox_title = tk.Frame(right, bg=CARD)
        inbox_title.pack(fill="x")
        self.label(inbox_title, "收到的文字", size=12, weight="bold").pack(side="left")
        ttk.Button(inbox_title, text="清空", command=self.hub.clear_desktop_inbox).pack(side="right")
        ttk.Button(inbox_title, text="复制所选", command=self.copy_message).pack(side="right", padx=(0, 7))
        self.inbox = tk.Listbox(right, height=4, bg="#f4f7fb", fg=INK, bd=0, highlightthickness=0,
                                selectbackground="#d9e6fb", selectforeground=INK, exportselection=False)
        self.inbox.pack(fill="both", expand=True, pady=(7, 5))
        self.inbox.bind("<Double-Button-1>", lambda _event: self.copy_message())
        self.inbox_items = []
        self.status = self.label(right, "等待设备扫码", color=MUTED, wraplength=382, justify="left")
        self.status.pack(fill="x", pady=(3, 0))

    def textbox(self, parent, height):
        return tk.Text(parent, height=height, wrap="word", bg="#f4f7fb", fg=INK, insertbackground=INK,
                       padx=8, pady=7, bd=0, highlightbackground="#d9e3f2", highlightthickness=1,
                       highlightcolor=ACCENT, undo=True)

    def toggle_share(self):
        index = self.device.current()
        if 0 <= index < len(self.device_ids):
            device = self.device_ids[index]
            shared = self.hub.desktop_state()["shared_device"]
            self.hub.share_field(None if shared == device else device)
            self.render_share(self.hub.desktop_state())

    def render_share(self, view):
        index = self.device.current()
        valid = 0 <= index < len(self.device_ids)
        allowed = valid and self.device_ids[index] == view["shared_device"]
        if self.share_state == (valid, allowed):
            return
        self.share_state = (valid, allowed)
        self.share_status.configure(text=("已允许" if allowed else "未允许") if valid else "未选择设备",
                                    fg="#13734f" if allowed else MUTED)
        self.share_button.configure(text="取消允许" if allowed else "允许读取",
                                    state="normal" if valid else "disabled")

    def toggle_pointer(self):
        enabled = self.pointer.get()
        self.hub.enable_pointer(enabled)
        try:
            self.https_settings.save_pointer(enabled)
        except OSError:
            self.status.configure(text="无法保存触控板设置，本次开关已生效。")
        else:
            self.status.configure(text="触控板已允许，手机可立即操作。" if enabled else "已关闭手机触控板。")

    def build_preview(self):
        self.preview = tk.Toplevel(self.root)
        self.preview.withdraw()
        self.preview.overrideredirect(True)
        self.preview.configure(bg="#14233f")
        self.preview_title = self.label(self.preview, size=9, color="#acc8ff", bg="#14233f")
        self.preview_title.pack(fill="x", padx=13, pady=(8, 1))
        self.preview_body = self.label(self.preview, size=11, color="#ffffff", bg="#14233f",
                                       wraplength=395, justify="left")
        self.preview_body.pack(fill="x", padx=13, pady=(1, 11))

    def build_tray(self):
        image = self.icon.resize((64, 64), Image.Resampling.LANCZOS)
        self.tray = pystray.Icon("TypingBridge", image, "跨设备打字", pystray.Menu(
            pystray.MenuItem("打开", lambda: self.events.put("open"), default=True),
            pystray.MenuItem("退出", lambda: self.events.put("close")),
        ))
        threading.Thread(target=self.tray.run, daemon=True).start()

    def open_https_settings(self):
        settings = self.https_settings
        dialog = tk.Toplevel(self.root, bg=CARD)
        dialog.title("跨网络 HTTPS 设置")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        panel = self.card(dialog)
        panel.pack(fill="both", expand=True)
        method = tk.StringVar(dialog, "fixed" if settings.address else "temporary")
        address = tk.StringVar(dialog, settings.address or "")
        options = tk.Frame(panel, bg=CARD)
        options.pack(fill="x", pady=(0, 8))
        for name, value in (("临时地址", "temporary"), ("固定域名", "fixed")):
            option = ttk.Radiobutton(options, text=name, variable=method, value=value)
            option.pack(side="left", padx=(0, 13))
            if settings.locked:
                option.state(["disabled"])
        self.label(panel, "HTTPS 地址（例如 https://typing.example.com）").pack(fill="x")
        entry = ttk.Entry(panel, textvariable=address, width=47)
        entry.pack(fill="x", pady=(4, 8))
        initial = "当前地址由 --public-url 指定。" if settings.locked else settings.warning
        status = self.label(panel, initial, color=MUTED, wraplength=352, justify="left", height=2)
        status.pack(fill="x")
        actions = tk.Frame(panel, bg=CARD)
        actions.pack(fill="x", pady=(10, 0))
        running = False

        def save():
            try:
                settings.save(address.get() if method.get() == "fixed" else None)
            except ValueError as error:
                status.configure(text=str(error))
            except OSError:
                status.configure(text="无法保存 HTTPS 设置，请检查当前用户的文件权限。")
            else:
                self.connections.set_public_url(settings.address)
                dialog.destroy()

        def test():
            nonlocal running
            try:
                origin = https_origin(address.get())
            except ValueError as error:
                status.configure(text=str(error))
                return
            result = queue.SimpleQueue()
            running = True
            status.configure(text="正在测试固定域名…")
            testing.state(["disabled"])

            def probe():
                try:
                    check_public_url(origin, self.connections.server.instance_id)
                except ConnectionSetupError as error:
                    result.put(str(error))
                else:
                    result.put("测试成功。域名已转发到当前接收端。")

            def show_result():
                nonlocal running
                if not dialog.winfo_exists():
                    return
                try:
                    message = result.get_nowait()
                except queue.Empty:
                    self.root.after(80, show_result)
                    return
                running = False
                update_controls()
                if method.get() == "fixed" and address.get().strip() == entered:
                    status.configure(text=message)

            entered = address.get().strip()
            threading.Thread(target=probe, daemon=True).start()
            self.root.after(80, show_result)

        testing = ttk.Button(actions, text="测试连接", command=test)
        testing.pack(side="left")
        ttk.Button(actions, text="关闭" if settings.locked else "取消", command=dialog.destroy).pack(side="right")
        if not settings.locked:
            ttk.Button(actions, text="保存", style="Primary.TButton", command=save).pack(side="right", padx=(0, 5))

        def update_controls(*_):
            fixed = method.get() == "fixed"
            entry.configure(state="readonly" if settings.locked else ("normal" if fixed else "disabled"))
            testing.configure(state="normal" if fixed and not running else "disabled")
            status.configure(text=initial)

        method.trace_add("write", update_controls)
        update_controls()
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.grab_set()
        dialog.focus_set()

    def url(self, address):
        return f"{address}/#pair={self.hub.invite_link_token()}"

    def clipboard(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def copy_invite(self):
        _, address, pending, _ = self.connections.view()
        if address and not pending:
            self.clipboard(self.url(address))
            self.status.configure(text="已复制一次性配对链接。")

    def copy_message(self):
        selected = self.inbox.curselection()
        if selected:
            self.clipboard(self.inbox_items[selected[0]]["text"])
            self.status.configure(text="已复制收到的文字")

    def remove(self):
        selected = self.device.current()
        if selected >= 0:
            self.hub.revoke(self.device_ids[selected])
            self.status.configure(text="已移除设备，重新连接需要扫码。")

    def send(self):
        selected = self.device.current()
        if selected < 0:
            self.status.configure(text="请先选择已配对的设备。")
            return
        try:
            self.hub.desktop_send(self.device_ids[selected], self.outbound.get("1.0", "end-1c"))
        except HubError as error:
            self.status.configure(text={
                "empty": "请输入要发送的文字。",
                "invalid_text": "一次可发送 4000 个字符。",
                "no_device": "设备已移除，请重新扫码。",
            }.get(error.code, "发送失败，请重试。"))
            return
        self.outbound.delete("1.0", "end")
        self.status.configure(text="已送到设备收件箱")

    def render(self, view):
        target = view["target"]
        if self.last_view is None or target != self.last_view["target"]:
            title = target["label"]
            text = f"当前输入窗口 · {title}" if title else "在电脑上点一下要输入文字的位置。"
            self.target.configure(text=text, fg=ACCENT if target["status"] == "ready" else MUTED)

        if self.last_view is None or view["devices"] != self.last_view["devices"]:
            current = self.device.current()
            old_id = self.device_ids[current] if 0 <= current < len(self.device_ids) else None
            peers = view["devices"]
            self.device_ids = [item["id"] for item in peers]
            self.device.configure(values=[f"{item['name']}  ·  {'在线' if item['online'] else '离线'}" for item in peers])
            if old_id in self.device_ids:
                self.device.current(self.device_ids.index(old_id))
            elif peers:
                self.device.current(0)
                if self.status.cget("text") == "等待设备扫码":
                    self.status.configure(text="已连接设备，可向它发送文字。")
            else:
                self.device.set("暂无配对设备")

        self.render_share(view)
        newest = list(reversed(view["inbox"]))
        if newest != self.inbox_items:
            self.inbox_items = newest
            self.inbox.delete(0, "end")
            for item in newest:
                time = datetime.fromtimestamp(item["time"]).strftime("%H:%M")
                snippet = " ".join(item["text"].split())[:60]
                self.inbox.insert("end", f"{time}  {item['from']}  ·  {snippet}")
        self.render_preview(view["preview"], target["label"])

    def render_connection(self):
        link = self.connections.view()
        mode, address, pending, error = link
        options, selection = self.connections.lan_view()
        state = (link, options, selection)
        if state != self.last_link:
            labels = {
                LAN: ("手机需能访问下方电脑地址。地址不可达时可试 USB 或跨网络 HTTPS。"
                      if address else "正在查找局域网地址。请确认电脑已连上 Wi-Fi、热点或虚拟组网。"),
                USB: "通过已授权的 USB 数据线连接",
                HTTPS: "可在手机流量或其他网络上使用",
            }
            self.link_info.configure(text=error or (f"正在启动 {pending}…" if pending else labels[mode]))
            if not pending and mode == LAN and len(options) > 1:
                self.link_address.pack_forget()
                self.lan_address.configure(values=(f"自动 · {options[0].removeprefix('http://')}", *options))
                self.lan_address.current(options.index(selection) + 1 if selection in options else 0)
                self.lan_address.pack(fill="x")
            else:
                self.lan_address.pack_forget()
                self.link_address.configure(text="" if pending else address)
                self.link_address.pack(fill="x")
            self.copy_link.configure(state="disabled" if pending or not address else "normal")
            if not pending and self.link_mode.get() != mode:
                self.link_mode.set(mode)
            self.last_link = state
        invite = self.url(address) if address and not pending else None
        if invite == self.invite:
            return
        self.invite = invite
        if not invite:
            self.qr.configure(image="")
            return
        qr = qrcode.QRCode(border=4)
        qr.add_data(invite)
        qr.make(fit=True)
        qr.box_size = max(3, 246 // (qr.modules_count + 2 * qr.border))
        self.qr_image = ImageTk.PhotoImage(qr.make_image(fill_color="black", back_color="white").get_image())
        self.qr.configure(image=self.qr_image)

    def render_preview(self, item, target):
        signature = (item["text"], item["from"], target) if item else None
        if signature == self.last_preview:
            return
        self.last_preview = signature
        if not item:
            self.preview.withdraw()
            return
        self.preview_title.configure(text=f"{item['from']} → {target[:48]}")
        self.preview_body.configure(text="\n".join(item["text"].splitlines()[-4:]))
        self.preview.update_idletasks()
        width, height = self.preview.winfo_reqwidth(), self.preview.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = self.root.winfo_screenheight() - height - 86
        self.preview.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        show_without_activation(self.preview)

    def tick(self):
        if self.closed:
            return
        for _ in range(8):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "close":
                self.close()
                return
            self.root.deiconify()
            self.root.lift()

        self.render_connection()
        view = self.hub.desktop_state()
        self.render(view)
        self.last_view = view
        self.root.after(100, self.tick)

    def minimize(self):
        if self.tray.visible:
            self.root.withdraw()
        else:
            self.root.iconify()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.tray.stop()
        self.stop()
        self.root.destroy()
