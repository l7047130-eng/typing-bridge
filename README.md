# 跨设备打字

手机或平板用自己习惯的输入法打字，Windows 通过系统输入法把内容写到当前光标。移动网页也可以当电脑触控板。

## 安装包

在 [GitHub Releases](https://github.com/l7047130-eng/typing-bridge/releases) 下载 Windows 安装程序和 Android APK。从源码构建的安装包会保存在 `dist/`。

- **Windows 10 / 11 x64**：运行 `TypingBridge-Windows-x64-Setup.exe`，选择接收端的安装目录，再决定是否创建桌面快捷方式。开始菜单会添加「跨设备打字」。安装需要管理员权限，系统输入法组件保存在 Program Files。升级时会沿用接收端的原目录，如需换盘，请先退出接收端、切换到其他输入法并卸载旧版，再选择新目录安装。
- **Android 8.0 及以上**：安装 `TypingBridge-Android.apk`。打开应用后可以扫描电脑二维码，也可以粘贴配对链接。应用内使用 Android WebView 打开同一套打字和触控板界面，并使用系统当前输入法。相机权限只在扫码时请求。

## 用手机在 Windows 光标处输入

1. 打开接收端，手机或平板扫描二维码。Android 可在应用内扫码，其他设备可继续用浏览器。
2. 在电脑点进要输入的位置，通过任务栏输入法菜单或 **Win + 空格** 选择「跨设备打字」。如果刚注册后列表尚未刷新，注销再登录，或到简体中文的语言选项里查看键盘列表。
3. 手机页面选择「电脑光标」，用自己的输入法输入。点「写入电脑」整段上屏，或打开「选字后实时上屏」。电脑换输入框后会跟随新的焦点。发送瞬间切换窗口时，旧请求作废，草稿保留。

这版使用 Windows 文本服务框架（TSF）写入编辑区。没有可编辑光标时，可以改发电脑收件箱。已识别的密码区不接收写入。现代浏览器、自绘编辑器、管理员应用和受保护窗口的覆盖范围，以实机验收为准。退出接收端后，可用 Win + 空格切回原输入法。用 Windows 的「已安装的应用」可卸载接收端和输入法。

## 连接方式

| 方式 | 什么时候用 | 怎么连 |
| --- | --- | --- |
| **直连** | 同一 Wi-Fi、电脑连手机热点，或两个设备已在同一虚拟组网 | 选「直连」扫码。若电脑有多块网卡，可以用 `python app.py --address 192.168.1.20` 指定可达的 IPv4。 |
| **Android USB** | 两端没有共享网络，需要用线连接 | 用数据线连接一台已开启 USB 调试且已授权的 Android 设备，选「Android USB」，随后扫新二维码。Windows 安装包含 `adb`，从源码运行时也可使用 PATH 里的工具。 |
| **跨网络 HTTPS** | 手机用流量，或设备在不同地点 | 选「跨网络 HTTPS」启动临时通道。接收端从 PATH 或项目内 `.tools/cloudflared.exe` 找工具。也可把自己的 HTTPS 代理指向本地服务，再以 `python app.py --public-url https://typing.example.com` 启动并选择 HTTPS。 |

自行组网时用电脑在组网内的地址，移动端需能访问该地址。Cloudflare 临时 HTTPS 通道有独立地址，关闭模式或退出接收端时停止本程序创建的通道。每次扫码配对的二维码都只供一台设备使用，会在成功后换新。内容使用每台设备独立的加密会话，由电脑接收端解密或转发。配对和收件箱只存在内存中。切换连接方式时，新的浏览器地址需要重新扫码。[Cloudflare 官方下载](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)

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
```

输入法编译需要 Visual Studio 的 C++ 桌面开发工作负载。Windows 打包使用 PyInstaller 和 NSIS 3.11。Android 打包使用 JDK、Android SDK Platform 35、Build Tools 35.0.0 和 ZXing Core 3.5.3。SDK 命令行工具和 NSIS 位于 `.tools/packaging`。Android 构建在 `.tools/signing` 保留本地签名材料，重打同一 APK 时应保留该目录以支持覆盖安装。浏览器测试需要 Playwright 和 Chrome。

从源码启动 Windows 接收端仍可用「启动跨设备打字.cmd」。纯 x86 的 Windows 可从源码运行并单独使用管理员输入法注册脚本。项目内置的浏览器加密库来自 [PhoneMic](https://github.com/franj/PhoneMic) 的 `d0161bd` 提交，许可在 `licenses`。成字事件、触控板协议和配对流程参考了 LAN Wireless Keyboard、Remoboard 和 TwinDesk。
