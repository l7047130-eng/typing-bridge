"""Start the Windows receiver."""

import argparse
import ipaddress
import socket
import sys
import threading
import time

from typing_http import TypingServer
from typing_hub import Hub
from typing_connections import Connections, https_origin
from typing_settings import HttpsSettings
from typing_updates import clear_update_cache


LAN_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
VIRTUAL_LAN = ipaddress.IPv4Network("100.64.0.0/10")


def lan_addresses():
    preferred = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # A UDP connect selects a local route without sending a packet.
            probe.connect(("1.1.1.1", 80))
            preferred = ipaddress.IPv4Address(probe.getsockname()[0])
    except OSError:
        pass
    try:
        candidates = {ipaddress.IPv4Address(entry[4][0])
                      for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        candidates = set()
    if preferred is not None:
        candidates.add(preferred)
    local = [address for address in candidates
             if address in VIRTUAL_LAN or any(address in network for network in LAN_NETWORKS)]
    # Prefer ordinary LAN addresses over overlay VPN addresses.
    return [str(address) for address in sorted(local, key=lambda ip: (ip in VIRTUAL_LAN, ip != preferred, ip))]


def main():
    parser = argparse.ArgumentParser(description="跨设备打字 Windows 接收端")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--address", type=ipaddress.IPv4Address, help="二维码显示的 Windows 局域网 IPv4 地址")
    parser.add_argument("--public-url", help="跨网络模式使用已有的 HTTPS 反向代理地址")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.exit(1, "接收端当前支持 Windows。\n")
    if not 0 <= args.port <= 65535:
        parser.error("--port 需要是 0 到 65535。")
    if args.public_url is not None:
        try:
            args.public_url = https_origin(args.public_url)
        except ValueError as error:
            parser.error(str(error))

    import tkinter as tk
    from tkinter import messagebox
    from typing_desktop import ReceiverWindow
    from typing_windows import dispatch_mouse, edit_text, insert_text, read_target, shortcut
    from typing_fields import FieldReader

    root = tk.Tk()
    root.withdraw()
    https_settings = HttpsSettings(override=args.public_url)
    update_cache = https_settings.path.parent / "updates"
    started = time.time()
    root.after(6000, lambda: clear_update_cache(update_cache, before=started))
    root.after(30000, lambda: clear_update_cache(update_cache, before=started))
    hub = Hub(read_target, insert_text, socket.gethostname(), mouse=dispatch_mouse, edit_text=edit_text,
              read_field=FieldReader(), shortcut=shortcut)
    hub.enable_pointer(https_settings.pointer_allowed)
    try:
        server = TypingServer(("0.0.0.0", args.port), hub)
    except OSError:
        messagebox.showerror("跨设备打字", f"无法打开端口 {args.port}。可用 --port 指定其他端口。")
        root.destroy()
        return 1
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    explicit_address = f"http://{args.address}:{server.server_port}" if args.address else ""
    connections = Connections(explicit_address, server, https_settings.address)
    stop_network_scan = threading.Event()

    def refresh_lan():
        while not stop_network_scan.is_set():
            connections.update_lan_addresses([f"http://{address}:{server.server_port}" for address in lan_addresses()])
            stop_network_scan.wait(4)

    if not explicit_address:
        threading.Thread(target=refresh_lan, daemon=True).start()

    def close_server():
        stop_network_scan.set()
        hub.enable_pointer(False)
        connections.close()
        server.shutdown()
        server.server_close()

    try:
        ReceiverWindow(root, hub, connections, close_server, https_settings)
        root.deiconify()
        root.mainloop()
    finally:
        if worker.is_alive():
            close_server()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
