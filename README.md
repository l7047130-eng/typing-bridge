# 跨设备打字

手机或平板用自己习惯的输入法打字，文字和退格实时发送到 Windows 当前光标。Android 支持悬浮球输入，移动网页也可以当电脑触控板。

## 开源来源

- **复用的代码**：浏览器加密库 `web/sodium.js` 来自 [PhoneMic `d0161bd`](https://github.com/franj/PhoneMic/commit/d0161bd488cc6bee797efd8344c8a2c42b5f4986)。Apache 2.0 及库内依赖的许可随项目放在 [`licenses/`](licenses/)。
- **功能和交互参考**：手机成字、配对与触控板参考了 [LAN Wireless Keyboard `5841bbf`](https://github.com/ShingenF/lan-wireless-keyboard/commit/5841bbf8e6539a427d83936776288c39f96cca11)、[Remoboard `8d3b48c`](https://github.com/everettjf/remoboard/commit/8d3b48c463081c3e21af9abdaf1cee548b6af548) 和 [TwinDesk `2318e5a`](https://github.com/InukaAsith/TwinDesk/commit/2318e5a2db060941225efe822755aba35b365eb1)。跨设备打字实现了 Windows 光标写入、移动网页、Android 悬浮输入和多种连接方式。

## 安装包

在 [GitHub Releases](https://github.com/l7047130-eng/typing-bridge/releases) 下载 Windows 安装程序和 Android APK。从源码构建的安装包会保存在 `dist/`。

- **Windows 10 / 11 x64**：运行 `TypingBridge-Windows-x64-Setup.exe`，可选择接收端的安装目录及桌面快捷方式。安装需要管理员权限。覆盖升级沿用原安装目录，并尝试移除本项目旧版的任务栏输入法条目。如需换盘，请先退出并卸载旧版，再选择新目录安装。
- **Android 8.0 及以上**：安装 `TypingBridge-Android.apk` 后，可扫码或粘贴配对链接。配对后可在应用内输入、使用触控板和收件箱，也可以打开「悬浮球」打字。相机权限在扫码时请求，悬浮窗权限在首次开启悬浮球时请求。

### 应用内更新

Windows 接收端窗口和 Android 连接首页都有「应用更新」。点「检查更新」，发现新版本后选「下载并安装」。应用从公开的 GitHub Releases 下载并校验安装包，再打开系统安装程序。「打开发布页」可以改用浏览器下载。

新版直接覆盖安装，Windows 保留原安装位置，Android 沿用应用包名和签名。Windows 安装完成时默认打开接收端，两端会清理旧的应用内更新安装包。Android 首次可能提示允许此应用安装更新，授权后返回点「启动安装」。

## 用手机在 Windows 光标处输入

1. 打开 Windows 接收端，手机或平板扫码并完成配对。电脑继续使用平时的输入法，在目标程序内点出输入光标。
2. 在 Android 连接页可直接使用输入框，也可以点右上角「悬浮球」。首次开启悬浮球需允许显示在其他应用上层。轻点小球展开键盘，拖动小球可移动位置。展开后的上下左右和发送键竖排，「−」收起，「×」关闭。
3. 手机键盘上的回车按换行处理，向电脑发送 Shift + Enter；悬浮球的发送图标会在电脑按 Enter。文字、退格和改词仍可实时上屏。不同电脑应用可自行定义回车行为。
4. Android 应用内输入页默认开启「实时同步」。点选当前草稿中的文字，Windows 光标会移动到对应位置。目标为「电脑光标」时，输入框上方的「发送」会在电脑按 Enter。关闭实时同步后，可用「写入电脑」只提交文字。把目标改为收件箱时，「发送」会投递文字。

Android 相机扫码时可以轻点画面对焦，也可以用「从图片识别二维码」读取完整截图。识别到二维码后，相机会停止，屏幕中央显示结果。点「连接电脑」开始连接，也可直接点「重新扫码」。二维码过期时可在电脑上点「换二维码」。

手机发送的是当前光标处的键盘操作，请先在电脑上选好输入位置。配对后切换到其他窗口或控件，接收端会拒绝上一位置的迟到请求。接收端会跳过识别到的 Win32 密码框。部分管理员程序、受保护窗口或自绘编辑器可能拒绝 Windows 模拟键盘输入。[Microsoft SendInput 文档](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput)

## 跟随电脑输入框

1. 配对后，在 Windows 接收端选择自己的手机。「读取电脑输入框」旁显示这台设备的当前权限。点击「允许读取」后状态变为「已允许」，点击「取消允许」后变为「未允许」。一次只能授权一台设备，授权另一台、移除已授权设备或退出接收端都会撤销原授权。只给可信设备开启，处理私人内容前取消允许。
2. 在手机应用或网页选择「打字」→「电脑光标」，打开「实时同步」。看到「已同步电脑原文和光标」后，可以直接在已有文字中间修改。切换电脑窗口或同一页面里的输入框时，手机会跟随新位置。前台实时模式每次同步完成后约 120 毫秒再检查一次，实际延迟还取决于网络和目标程序。
3. 手机键盘回车或「换行」在光标处插入换行，实时输入时向电脑发送 Shift+Enter。「发送」才会单独按 Enter。若电脑未能确认末尾的换行，手机会保留文字、继续检查电脑输入框，不重复按键。电脑更新内容、移动光标或切换输入框后自动跟随。
4. 遇到空框推荐语或特殊编辑器，可以点「暂停回读」，清除手机上显示的电脑原文，后续打字仍实时发送。点「恢复回读」重新跟随电脑内容。切换回读不会删除电脑文字。「退出回读」则同时关闭实时同步。手机正在组词或有未确认的修改时，暂停回填。若电脑内容、选区或输入框已经变化，旧修改会被拒绝，需核对后重新输入。

接收端通过 Windows UI Automation 和标准 Edit 控件读取文字，不操作剪贴板。跳过已识别的密码框和只读框。超过 4000 个 UTF-16 单元、无法提供可靠光标位置的控件及部分自绘编辑器不回填，仍可尝试单向输入。悬浮球只发送输入，不显示电脑原文。

## Windows 快捷键

在手机「打字」或「触控板」页面点顶部「快捷键」，按分类选择，或搜索名称、按键组合。面板显示当前电脑目标，操作直接作用于该窗口，即使文字发送目标选了收件箱。Alt+F4、Ctrl+W、Win+Ctrl+F4、Shift+Delete 和 Win+L 需在 3 秒内再按一次。只与可信设备配对，已配对设备能发送快捷键。

在分类中选择「实体键」可直接点按 Tab、Shift、Ctrl、Alt、Win、字母、数字、标点、方向键、功能键和数字小键盘等 100 个键。例如，单击下方 Shift 会按下并松开 Shift。要发送 Shift+Tab，先在上方组合栏选中 Shift，再点下方 Tab。组合栏可以同时选多个修饰键，发送一次后自动清除。组合仅作用于该面板，手机输入法不受影响。

面板共提供 234 个不同的预设组合和单键。实际响应取决于 Windows 版本、键盘布局、系统设置及目标应用。无法模拟 Ctrl+Alt+Delete 等系统保护操作。Android 应用内页面从电脑加载，升级接收端后重新扫码即可使用。

## 连接方式

| 方式 | 什么时候用 | 怎么连 |
| --- | --- | --- |
| **局域网连接** | 两台设备能在同一 Wi-Fi、手机热点或虚拟组网内互相访问 | 选「局域网连接」扫码。接收端会随网络变化刷新地址。如果有多个地址，可在二维码下方选择电脑 Wi-Fi 所在的地址。命令行也可使用 `--address` 指定 IPv4。 |
| **Android USB** | 两端没有共享网络，需要用线连接 | 用数据线连接一台已开启 USB 调试且已授权的 Android 设备，选「Android USB」，随后扫新二维码。Windows 安装包含 `adb`，从源码运行时也可使用 PATH 里的工具。 |
| **跨网络 HTTPS** | 手机用流量，或设备在不同地点 | 选「跨网络 HTTPS」扫码。在「HTTPS 设置」中可选择临时地址或固定域名。 |

### 热点和校园网排查

由手机开热点、笔记本加入时，二维码里应当显示笔记本在热点上的 IPv4 地址。切换 Wi-Fi 或热点后，等接收端地址刷新再扫码。也可以在手机浏览器打开二维码下方的电脑地址，先确认能否打开配对页面。

覆盖安装 Windows 版时，可以勾选「允许手机通过 Windows 防火墙连接（含热点）」。它仅允许本地子网访问本应用的默认 TCP `8765` 端口，适用于 Windows 的专用和公用网络配置。使用其他端口时，规则需要对应调整。[Windows 防火墙文档](https://learn.microsoft.com/windows/security/operating-system-security/network-security/windows-firewall)

如果校园网限制同网设备互访，手机浏览器也会打不开电脑地址。可改用「Android USB」或「跨网络 HTTPS」。

### 跨网络 HTTPS 设置

**临时地址**是默认选项。Cloudflare 为每次启动分配一个地址，无需自有域名。切换连接方式或退出接收端时，本程序创建的临时通道会停止。Windows 安装包附带 `cloudflared`，源码运行也可使用 PATH 或项目内 `.tools/cloudflared.exe`。[Cloudflare 临时通道](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

**固定域名**以 `typing.example.com` 为例。电脑使用默认端口 `8765`，并保持接收端和 Cloudflare Tunnel 在线。连接由电脑发起，HTTP/2 使用出站 TCP `7844`，无需公网 IP 或路由器端口转发。[Cloudflare 防火墙要求](https://developers.cloudflare.com/tunnel/configuration/#firewall-rules)

1. 在 Cloudflare 管理的域名下创建一个 Tunnel 和独立子域名。添加 Published application 路由，将 `typing.example.com` 指向 `http://127.0.0.1:8765`。如果接收端改过端口，这里填同一个端口。[Cloudflare Tunnel 接入指南](https://developers.cloudflare.com/tunnel/get-started/)
2. 在运行接收端的同一台 Windows 电脑上按 Cloudflare 提供的命令启动 `cloudflared`，待面板显示 Tunnel 在线。隧道凭据由本机的 Cloudflare 连接器管理。
3. 在「HTTPS 设置」选择「固定域名」，填入 `https://typing.example.com`，点「测试连接」并保存。回到主界面选择「跨网络 HTTPS」，接收端确认 HTTPS 地址指向当前实例后会显示二维码。

固定地址按 Windows 用户保存在 `%LOCALAPPDATA%\TypingBridge\settings.json`。启动参数 `--public-url https://typing.example.com` 优先于保存的设置，也适用于指向同一接收端的现有 HTTPS 反向代理。固定域名测试失败时，可在「HTTPS 设置」里切回「临时地址」。

每张配对二维码供一台设备使用，成功后会换新。内容使用每台设备独立的加密会话，由电脑接收端解密或转发。配对和收件箱只存在内存中。切换连接方式时，用新的浏览器地址重新扫码。

蓝牙原生键鼠是另一条可行路线。Android 提供蓝牙 HID 外设 API，但需要原生 Android 客户端和有对应角色支持的设备。这版优先提供在 Android、iPhone 和 iPad 浏览器中都能使用的触控模式。[Android HID 文档](https://developer.android.com/reference/android/bluetooth/BluetoothHidDevice.html)

## 把手机当触控板

在 Windows 接收端顶部勾选「允许手机触控板」。接收端会记住这项选择。Android 配对后打开触控板，也可从首页点「触控板 · 打开上次连接」；浏览器内用「触控板」切换。

- 单指滑动移动指针，轻点左击。
- 双指滑动滚动，双指轻点右击。
- 点「按住拖动」，再单指滑动。点「松开左键」结束，离开页面、撤销设备或断线也会释放。

也可以从接收端向手机或平板发字。移动网页可选电脑收件箱或另一台移动设备。接收方点「复制」后粘贴。

## Windows 覆盖升级

安装程序会逐个比较自带的 ADB 文件，内容相同时直接保留，即使 USB 服务还在运行也无需覆盖。若 USB 组件确实需要更新且被占用，请退出接收端，在任务管理器中确认 adb.exe 来自当前安装目录的 `_internal\.tools\adb`，结束该进程后点「重试」。这会暂时断开使用该服务的 USB 调试连接。

## 构建和测试

```powershell
python -m unittest discover -s tests
python tests/browser_smoke.py
python tests/installer_smoke.py
.\.tools\windows-build-venv\Scripts\python.exe packaging/build_windows.py
python packaging/build_android.py
python packaging/build_update_manifest.py
```

Windows 打包使用 PyInstaller 和 NSIS 3.11。Android 打包使用 JDK、Android SDK Platform 35、Build Tools 35.0.0 和 ZXing Core 3.5.3。SDK 命令行工具和 NSIS 位于 `.tools/packaging`。Android 构建在 `.tools/signing` 保留本地签名材料，重打同一 APK 时应保留该目录以支持覆盖安装。浏览器测试需要 Playwright 和 Chrome。

发布时把生成的 `TypingBridge-Update.json` 和两个安装包一起上传到同一 GitHub Release。更新清单提供安装包的大小与 SHA-256，客户端通过发布附件检查更新。

从源码启动 Windows 接收端可用「启动跨设备打字.cmd」。
