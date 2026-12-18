"""Named Windows key combinations accepted from paired clients."""

GROUPS = {
    "常用": "Ctrl+C 复制|Ctrl+V 粘贴|Ctrl+X 剪切|Ctrl+A 全选|Ctrl+Z 撤销|Ctrl+Y 重做|Ctrl+S 保存|Ctrl+F 查找|Alt+Tab 切换窗口|Win+D 显示桌面|Win+Shift+S 截图|Win+V 剪贴板|Tab 下一项|Shift+Tab 上一项|Esc 取消|Enter 回车|Backspace 退格|Delete 删除",
    "实体键": (
        "Tab 制表|Shift 上档|Ctrl 控制|Alt 菜单|Win 开始|Esc 退出|Enter 回车|Space 空格|Backspace 退格|Delete 删除|"
        "Left ←|Up ↑|Right →|Down ↓|Home 行首|End 行尾|PgUp 上页|PgDn 下页|Insert 插入|CapsLock 大写锁定|"
        "NumLock 数字锁定|ScrollLock 滚动锁定|Pause 暂停|PrtSc 截屏|Menu 右键菜单|"
        + "|".join(f"F{i} F{i}" for i in range(1, 13))
        + "|" + "|".join(f"{key} {key}" for key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890")
        + "|Grave 反引号|Minus -|Plus =|BracketLeft [|BracketRight ]|Backslash 反斜杠|"
        "Semicolon 分号|Quote 单引号|Comma ,|Period .|Slash /|"
        + "|".join(f"Num{i} 小键盘{i}" for i in range(10))
        + "|NumAdd 加|NumSub 减|NumMul 乘|NumDiv 除|NumDot 小数点|NumEnter 小键盘回车"
    ),
    "编辑与文档": "Ctrl+N 新建|Ctrl+O 打开|Ctrl+Shift+S 另存为|Ctrl+P 打印|Ctrl+H 替换|Ctrl+G 跳转|Ctrl+K 插入链接|Ctrl+B 加粗|Ctrl+I 斜体|Ctrl+U 下划线|Ctrl+Shift+V 纯文本粘贴|Ctrl+Shift+Z 重做|Ctrl+Backspace 删前一词|Ctrl+Delete 删后一词|Shift+Enter 换行|Ctrl+Enter 提交|Ctrl+Home 文首|Ctrl+End 文末|Ctrl+Left 上一词|Ctrl+Right 下一词|Shift+Left 向左选|Shift+Right 向右选|Shift+Up 向上选|Shift+Down 向下选|Shift+Home 选到行首|Shift+End 选到行尾|Ctrl+Shift+Left 选前一词|Ctrl+Shift+Right 选后一词|Ctrl+Shift+Home 选到文首|Ctrl+Shift+End 选到文末",
    "窗口与桌面": "Alt+Shift+Tab 反向切换|Ctrl+Alt+Tab 窗口列表|Win+Tab 任务视图|Alt+F4 关闭窗口|Alt+Space 窗口菜单|Win+Left 靠左|Win+Right 靠右|Win+Up 最大化|Win+Down 还原或最小化|Win+Z 布局|Win+M 全部最小化|Win+Shift+M 还原窗口|Win+Home 仅留当前窗口|Win+Shift+Left 左侧屏幕|Win+Shift+Right 右侧屏幕|Win+Ctrl+D 新建桌面|Win+Ctrl+Left 上个桌面|Win+Ctrl+Right 下个桌面|Win+Ctrl+F4 关闭桌面|Win+T 任务栏|Win+B 通知区域",
    "浏览器与文件": "Ctrl+T 新标签|Ctrl+Shift+T 恢复标签|Ctrl+W 关闭标签|Ctrl+Tab 下一标签|Ctrl+Shift+Tab 上一标签|Ctrl+L 地址栏|Ctrl+R 刷新|Ctrl+Shift+R 强制刷新|Ctrl+D 收藏|Ctrl+J 下载|Ctrl+Shift+N 新文件夹或隐私窗口|Ctrl+Shift+B 书签栏|Ctrl+Plus 放大|Ctrl+Minus 缩小|Ctrl+0 重置缩放|Alt+Left 后退|Alt+Right 前进|Alt+Up 上级目录|Alt+Enter 属性|Alt+P 预览|Ctrl+Shift+E 展开目录|Shift+Delete 永久删除|Shift+F10 右键菜单|F2 重命名|F3 搜索|F5 刷新|F11 全屏",
    "系统": "Win 开始|Win+E 文件管理器|Win+I 设置|Win+S 搜索|Win+R 运行|Win+X 快捷菜单|Ctrl+Shift+Esc 任务管理器|Win+L 锁屏|Win+A 快速设置|Win+N 通知|Win+P 投影|Win+K 投放|Win+G 游戏栏|Win+H 语音输入|Win+Space 切换输入法|Ctrl+Space 输入法开关|Win+Period 表情|PrtSc 截屏|Alt+PrtSc 截窗口|Win+PrtSc 保存截屏|Win+Plus 放大镜|Win+Minus 缩小|Win+Esc 退出放大镜|Win+U 辅助功能|Win+Ctrl+O 屏幕键盘|Mute 静音|VolumeDown 音量减|VolumeUp 音量加|Play 暂停或播放|Prev 上一首|Next 下一首",
    "方向与功能键": "Left ←|Up ↑|Right →|Down ↓|Home 行首|End 行尾|PgUp 上页|PgDn 下页|Space 空格|Insert 插入|CapsLock 大写锁定|" + "|".join(f"F{i} F{i}" for i in range(1, 13)),
    "数字切换": "|".join(f"{mod}+{i} {label}{i}" for mod, label in (("Win", "任务栏"), ("Ctrl", "标签")) for i in range(1, 10)),
}
CATALOG = {group: dict(item.split(" ", 1) for item in items.split("|")) for group, items in GROUPS.items()}
KEYS = {
    "Ctrl": 17, "Shift": 16, "Alt": 18, "Win": 91, "Backspace": 8, "Tab": 9,
    "Enter": 13, "CapsLock": 20, "Esc": 27, "Space": 32, "PgUp": 33, "PgDn": 34,
    "End": 35, "Home": 36, "Left": 37, "Up": 38, "Right": 39, "Down": 40,
    "PrtSc": 44, "Insert": 45, "Delete": 46, "Plus": 187, "Minus": 189, "Period": 190,
    "Mute": 173, "VolumeDown": 174, "VolumeUp": 175, "Next": 176, "Prev": 177, "Play": 179,
    "Menu": 93, "Pause": 19, "NumLock": 144, "ScrollLock": 145,
    "Grave": 192, "BracketLeft": 219, "BracketRight": 221, "Backslash": 220,
    "Semicolon": 186, "Quote": 222, "Comma": 188, "Slash": 191,
    "NumAdd": 107, "NumSub": 109, "NumMul": 106, "NumDiv": 111, "NumDot": 110,
    "NumEnter": 0x100 | 13,  # Extended Return shares VK_RETURN with the main keyboard.
    **{f"Num{i}": 96 + i for i in range(10)},
    **{f"F{i}": 111 + i for i in range(1, 13)},
    **{char: ord(char) for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"},
}
SHORTCUTS = {name: tuple(KEYS[key] for key in name.split("+")) for group in CATALOG.values() for name in group}


def resolve_shortcut(name):
    if not isinstance(name, str) or len(name) > 64:
        return None
    if name in SHORTCUTS:
        return SHORTCUTS[name]
    *mods, key = name.split("+")
    allowed = {"Win", "Ctrl", "Alt", "Shift"}
    if (not mods or not set(mods) <= allowed or len(set(mods)) != len(mods)
            or key in allowed or key not in CATALOG["实体键"]
            or (key == "Delete" and {"Ctrl", "Alt"} <= set(mods))):
        return None
    return tuple(KEYS[item] for item in [*mods, key])
