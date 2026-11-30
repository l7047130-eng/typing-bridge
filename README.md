# 跨设备打字

手机或平板用自己习惯的输入法打字，Windows 通过系统输入法把内容写到当前光标。移动网页也可以当电脑触控板。

## 开源来源

- **复用的代码**：浏览器加密库 `web/sodium.js` 来自 [PhoneMic `d0161bd`](https://github.com/franj/PhoneMic/commit/d0161bd488cc6bee797efd8344c8a2c42b5f4986)。Apache 2.0 及库内依赖的许可随项目放在 [`licenses/`](licenses/)。
- **功能和交互参考**：手机成字、配对与触控板参考了 [LAN Wireless Keyboard `5841bbf`](https://github.com/ShingenF/lan-wireless-keyboard/commit/5841bbf8e6539a427d83936776288c39f96cca11)、[Remoboard `8d3b48c`](https://github.com/everettjf/remoboard/commit/8d3b48c463081c3e21af9abdaf1cee548b6af548) 和 [TwinDesk `2318e5a`](https://github.com/InukaAsith/TwinDesk/commit/2318e5a2db060941225efe822755aba35b365eb1)。跨设备打字实现了 Windows TSF 光标写入、移动网页、Android 客户端和多种连接方式。

## 安装包

在 [GitHub Releases](https://github.com/l7047130-eng/typing-bridge/releases) 下载 Windows 安装程序和 Android APK。从源码构建的安装包会保存在 `dist/`。

- **Windows 10 / 11 x64**：运行 `TypingBridge-Windows-x64-Setup.exe`，选择接收端的安装目录，再决定是否创建桌面快捷方式。开始菜单会添加「跨设备打字」。安装需要管理员权限，系统输入法组件保存在 Program Files。升级时会沿用接收端的原目录，如需换盘，请先退出接收端、切换到其他输入法并卸载旧版，再选择新目录安装。
- **Android 8.0 及以上**：安装 `TypingBridge-Android.apk`。打开应用后可以扫描电脑二维码，也可以粘贴配对链接。应用内使用 Android WebView 打开同一套打字和触控板界面，并使用系统当前输入法。相机权限只在扫码时请求。

### 应用内更新

Windows 接收端窗口和 Android 连接首页都有「应用更新」。点「检查更新」，发现新版本后选「下载并安装」。应用从公开的 GitHub Releases 下载并校验安装包，再打开系统安装程序。「打开发布页」可以改用浏览器下载。

新版直接覆盖安装，Windows 保留原安装位置，Android 沿用应用包名和签名。Android 首次可能提示允许此应用安装更新，授权后返回点「启动安装」。

## 用手机在 Windows 光标处输入

1. 打开接收端，手机或平板扫描二维码。Android 可在应用内扫码，其他设备可继续用浏览器。
2. 在电脑点进要输入的位置，通过任务栏输入法菜单或 **Win + 空格** 选择「跨设备打字」。如果刚注册后列表尚未刷新，注销再登录，或到简体中文的语言选项里查看键盘列表。
3. 手机页面选择「电脑光标」，用自己的输入法输入。点「写入电脑」整段上屏，或打开「选字后实时上屏」。电脑换输入框后会跟随新的焦点。发送瞬间切换窗口时，旧请求作废，草稿保留。

Android 相机扫码时可以轻点画面对焦，也可以用「从图片识别二维码」读取完整截图。识别到二维码后，相机会停止，屏幕中央显示结果。点「连接电脑」开始连接，也可直接点「重新扫码」。二维码过期时可在电脑上点「换二维码」。

这版使用 Windows 文本服务框架（TSF）写入编辑区。没有可编辑光标时，可以改发电脑收件箱。已识别的密码区不接收写入。现代浏览器、自绘编辑器、管理员应用和受保护窗口的覆盖范围，以实机验收为准。退出接收端后，可用 Win + 空格切回原输入法。用 Windows 的「已安装的应用」可卸载接收端和输入法。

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

在 Windows 接收端勾选「允许手机触控板」，在手机切到「触控板」。

- 单指滑动移动指针，轻点左击。
- 双指滑动滚动，双指轻点右击。
- 点「按住拖动」，再单指滑动。点「松开左键」结束，离开页面、撤销设备或断线也会释放。

也可以从接收端向手机或平板发字。移动网页可选电脑收件箱或另一台移动设备。接收方点「复制」后粘贴。

## 构建和测试

```powershell
.\native\build-ime.cmd x64
.\native\build-ime.cmd x86
python -m unittest discover -s tests
python tests/browser_smoke.py
.\.tools\windows-build-venv\Scripts\python.exe packaging/build_windows.py
python packaging/build_android.py
python packaging/build_update_manifest.py
```

输入法编译需要 Visual Studio 的 C++ 桌面开发工作负载。Windows 打包使用 PyInstaller 和 NSIS 3.11。Android 打包使用 JDK、Android SDK Platform 35、Build Tools 35.0.0 和 ZXing Core 3.5.3。SDK 命令行工具和 NSIS 位于 `.tools/packaging`。Android 构建在 `.tools/signing` 保留本地签名材料，重打同一 APK 时应保留该目录以支持覆盖安装。浏览器测试需要 Playwright 和 Chrome。

发布时把生成的 `TypingBridge-Update.json` 和两个安装包一起上传到同一 GitHub Release。更新清单提供安装包的大小与 SHA-256，客户端通过发布附件检查更新。

从源码启动 Windows 接收端可用「启动跨设备打字.cmd」。纯 x86 的 Windows 可从源码运行并单独使用管理员输入法注册脚本。
