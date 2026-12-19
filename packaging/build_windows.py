"""Freeze the Windows receiver and compile the installable EXE."""

from pathlib import Path
import runpy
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
    if not nsis.is_file():
        raise SystemExit(f"Required build dependency missing: {nsis}")
    WORK.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)

    from PIL import Image
    from comtypes.client import GetModule
    GetModule("UIAutomationCore.dll")

    icon = WORK / "TypingBridge.ico"
    with Image.open(ROOT / "web" / "icon.png") as artwork:
        artwork.save(icon, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])

    arguments = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
        "--hidden-import", "comtypes.gen.UIAutomationClient",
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
    # The installer compares these files individually before replacing them.
    adb = bundle / "_internal" / ".tools" / "adb"
    adb_include = WORK / "install-adb.nsh"
    adb_include.write_text("".join(
        f'!insertmacro InstallAdbFile {nsis_string(file.name)}\n'
        for file in sorted(adb.glob("*")) if file.is_file()
    ), encoding="utf-8-sig")
    variables = {
        "ADB_FILES": adb_include,
        "APP_ICON": icon, "PAYLOAD": bundle, "UNINSTALL_PAYLOAD": uninstall, "ROOT": ROOT,
        "APP_VERSION": runpy.run_path(str(ROOT / "typing_updates.py"))["VERSION"],
        "OUTPUT": OUTPUT / "TypingBridge-Windows-x64-Setup.exe",
    }
    include = WORK / "packaging.nsh"
    include.write_text("\n".join(f"!define {key} {nsis_string(value)}" for key, value in variables.items())
                       + "\n", encoding="utf-8-sig")
    run(nsis, "/INPUTCHARSET", "UTF8", "/V2", f"/DPACKAGE_SETTINGS={include}", ROOT / "packaging" / "windows.nsi")
    print(f"Installer: {variables['OUTPUT']}")


if __name__ == "__main__":
    main()
