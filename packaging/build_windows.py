"""Freeze the Windows receiver and compile the installable EXE."""

from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
WORK = ROOT / "build" / "windows"
OUTPUT = ROOT / "dist"


def run(*args):
    subprocess.run([str(part) for part in args], cwd=ROOT, check=True)


def nsis_string(path):
    text = str(path).replace("$", "$$").replace('"', '$\\"')
    return f'"{text}"'


def build_payload(bundle, uninstall):
    # Remove only paths that came from the bundle, leaving unrelated files alone.
    files = sorted(path.relative_to(bundle) for path in bundle.rglob("*") if path.is_file())
    folders = sorted({parent for path in files for parent in path.parents if parent != Path(".")},
                     key=lambda path: (-len(path.parts), str(path)))
    lines = [f'Delete /REBOOTOK "$INSTDIR\\{file}"' for file in files]
    lines.extend(f'RMDir /REBOOTOK "$INSTDIR\\{folder}"' for folder in folders)
    uninstall.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def main():
    nsis = TOOLS / "packaging" / "nsis" / "makensis.exe"
    for file in (nsis, ROOT / "native" / "bin" / "x64" / "TypingBridgeIME.dll",
                 ROOT / "native" / "bin" / "x86" / "TypingBridgeIME.dll"):
        if not file.is_file():
            raise SystemExit(f"Required build dependency missing: {file}")
    WORK.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)

    from PIL import Image, ImageDraw

    graphic = Image.new("RGB", (64, 64), "#2159d3")
    draw = ImageDraw.Draw(graphic)
    draw.rounded_rectangle((10, 17, 54, 48), radius=7, outline="white", width=3)
    for position in (17, 25, 33, 41):
        draw.line((position, 26, position + 4, 26), fill="white", width=3)
    draw.line((22, 37, 43, 37), fill="white", width=3)
    icon = WORK / "TypingBridge.ico"
    graphic.save(icon)

    arguments = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
        "--name", "TypingBridge", "--hidden-import", "pystray._win32", "--hidden-import", "_cffi_backend",
        "--add-data", f"{ROOT / 'web'}:web", "--add-data", f"{ROOT / 'licenses'}:licenses", "--icon", icon,
        "--distpath", WORK / "runtime", "--workpath", WORK / "pyinstaller",
        "--specpath", WORK,
    ]
    if (TOOLS / "cloudflared.exe").is_file():
        arguments.extend(("--add-data", f"{TOOLS / 'cloudflared.exe'}:.tools"))
    if (TOOLS / "packaging" / "adb" / "adb.exe").is_file():
        arguments.extend(("--add-data", f"{TOOLS / 'packaging' / 'adb'}:.tools/adb"))
    run(*arguments, "app.py")

    bundle = WORK / "runtime" / "TypingBridge"
    uninstall = WORK / "uninstall-payload.nsh"
    build_payload(bundle, uninstall)
    variables = {
        "APP_ICON": icon, "PAYLOAD": bundle, "UNINSTALL_PAYLOAD": uninstall, "ROOT": ROOT,
        "OUTPUT": OUTPUT / "TypingBridge-Windows-x64-Setup.exe",
    }
    include = WORK / "packaging.nsh"
    include.write_text("\n".join(f"!define {key} {nsis_string(value)}" for key, value in variables.items())
                       + "\n", encoding="utf-8-sig")
    run(nsis, "/INPUTCHARSET", "UTF8", "/V2", f"/DPACKAGE_SETTINGS={include}", ROOT / "packaging" / "windows.nsi")
    print(f"Installer: {variables['OUTPUT']}")


if __name__ == "__main__":
    main()
