"""Windows receiver window, pairing QR, and floating preview."""

from datetime import datetime
import queue
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk
import pystray
import qrcode

from typing_hub import HubError
from typing_windows import show_without_activation


BG = "#edf1f7"
CARD = "#ffffff"
INK = "#17223c"
MUTED = "#4e627f"
ACCENT = "#2159d3"


class ReceiverWindow:
    def __init__(self, root, hub, connections, stop):
        self.root, self.hub, self.connections, self.stop = root, hub, connections, stop
        self.events = queue.SimpleQueue()
        self.closed = False
        self.invite = self.last_view = self.last_preview = None
        self.device_ids = []
        self.last_link = None
        self.root.title("跨设备打字")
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
        self.label(top, "跨设备打字", size=22, weight="bold", bg=BG).pack(side="left")
        ttk.Button(top, text="收起到托盘", command=self.minimize).pack(side="right")

        columns = tk.Frame(outer, bg=BG)
        columns.pack(fill="both", expand=True)
        columns.columnconfigure(1, weight=1)
        columns.rowconfigure(0, weight=1)
        left = tk.Frame(columns, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        pairing = self.card(left)
        pairing.pack(fill="x", pady=(0, 12))
        self.label(pairing, "手机或平板扫码", size=12, weight="bold").pack(fill="x")
        self.link_mode = ttk.Combobox(pairing, state="readonly", width=22, values=[
            "直连", "Android USB", "跨网络 HTTPS",
        ])
        self.link_mode.current(0)
        self.link_mode.pack(fill="x", pady=(6, 4))
        self.link_mode.bind("<<ComboboxSelected>>", lambda _event: self.connections.choose(self.link_mode.get()))
        self.link_info = self.label(pairing, color=MUTED, wraplength=206, justify="left")
        self.link_info.pack(fill="x", pady=(3, 4))
        self.qr = tk.Label(pairing, bg=CARD, highlightthickness=0)
        self.qr.pack(padx=5)
        self.link_address = self.label(pairing, color=MUTED, wraplength=206, justify="left")
        self.link_address.pack(fill="x", pady=(2, 8))
        invite_row = tk.Frame(pairing, bg=CARD)
        invite_row.pack(fill="x")
        self.copy_link = ttk.Button(invite_row, text="复制连接", command=self.copy_invite)
        self.copy_link.pack(side="left")
        ttk.Button(invite_row, text="换二维码", command=self.hub.rotate_invite).pack(side="right")

        target_card = self.card(left)
        target_card.pack(fill="x")
        self.label(target_card, "Windows 输入法", size=12, weight="bold").pack(fill="x")
        self.target = self.label(target_card, color=MUTED, wraplength=195, justify="left")
        self.target.pack(fill="x", pady=(6, 8))
        self.pointer = tk.BooleanVar(value=False)
        tk.Checkbutton(
            target_card, text="允许手机触控板", variable=self.pointer,
            command=lambda: self.hub.enable_pointer(self.pointer.get()),
            bg=CARD, fg=INK, activebackground=CARD, selectcolor=CARD,
        ).pack(fill="x", anchor="w")

        right = self.card(columns)
        right.grid(row=0, column=1, sticky="nsew")
        self.label(right, "发送到手机或平板", size=12, weight="bold").pack(fill="x")
        self.device = ttk.Combobox(right, state="readonly")
        self.device.pack(fill="x", pady=(8, 8))
        self.outbound = self.textbox(right, 4)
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
        image = Image.new("RGB", (64, 64), ACCENT)
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((10, 16, 54, 47), radius=7, outline="white", width=3)
        for x in (17, 25, 33, 41):
            draw.line((x, 24, x + 4, 24), fill="white", width=3)
        draw.line((22, 36, 43, 36), fill="white", width=3)
        self.tray = pystray.Icon("TypingBridge", image, "跨设备打字", pystray.Menu(
            pystray.MenuItem("打开", lambda: self.events.put("open"), default=True),
            pystray.MenuItem("退出", lambda: self.events.put("close")),
        ))
        threading.Thread(target=self.tray.run, daemon=True).start()

    def url(self, address):
        return f"{address}/#pair={self.hub.invite_link_token()}"

    def clipboard(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def copy_invite(self):
        _, address, pending, _ = self.connections.view()
        if not pending:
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
            text = f"当前输入位置 · {title}" if title else "到目标应用按 Win + 空格，选择「跨设备打字」。"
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
        if link != self.last_link:
            labels = {
                "直连": "使用 Wi-Fi、手机热点或组网 VPN",
                "Android USB": "通过已授权的 USB 数据线连接",
                "跨网络 HTTPS": "可在手机流量或其他网络上使用",
            }
            self.link_info.configure(text=error or (f"正在启动 {pending}…" if pending else labels[mode]))
            self.link_address.configure(text="" if pending else address)
            self.copy_link.configure(state="disabled" if pending else "normal")
            if not pending and self.link_mode.get() != mode:
                self.link_mode.set(mode)
            self.last_link = link
        invite = None if pending else self.url(address)
        if invite == self.invite:
            return
        self.invite = invite
        if not invite:
            self.qr.configure(image="")
            return
        qr = qrcode.QRCode(box_size=4, border=3)
        qr.add_data(invite)
        qr.make(fit=True)
        self.qr_image = ImageTk.PhotoImage(qr.make_image(fill_color="#17223c", back_color="white").get_image())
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
