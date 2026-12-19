"""Exercise the real USB installer macro without touching the installed app."""

import ctypes
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
NSIS = ROOT / ".tools/packaging/nsis/makensis.exe"


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        work = Path(folder)
        relative = Path("_internal/.tools/adb/AdbWinApi.dll")
        source = work / "payload" / relative
        source.parent.mkdir(parents=True)
        source.write_bytes(b"new version")
        dest = work / "test 安装" / relative
        script = work / "test.nsi"
        script.write_text(r'''
Unicode true
RequestExecutionLevel user
SilentInstall silent
OutFile "usb-test.exe"
!include "LogicLib.nsh"
!define PAYLOAD "payload"
!include "INSTALL_MACRO"
Section
  StrCpy $INSTDIR "$EXEDIR\test 安装"
  !insertmacro InstallAdbFile "AdbWinApi.dll"
  SetOutPath "$INSTDIR"
  File /r /x adb "payload\*"
SectionEnd
'''.replace("INSTALL_MACRO", str(ROOT / "packaging/install-adb.nsh")), encoding="utf-8-sig")
        (work / "payload/main.txt").write_bytes(b"app")
        subprocess.run([NSIS, "/V2", script], cwd=work, check=True)

        def install():
            return subprocess.run([work / "usb-test.exe"], cwd=work, timeout=20).returncode

        assert install() == 0 and dest.read_bytes() == source.read_bytes()
        assert (work / "test 安装/main.txt").read_bytes() == b"app"
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = ctypes.c_void_p

        def locked_install():
            # Allow reading but deny replacement, like a DLL loaded by adb.
            handle = kernel.CreateFileW(str(dest), 0x80000000, 1, None, 3, 0, None)
            assert handle != ctypes.c_void_p(-1).value
            try:
                return install()
            finally:
                kernel.CloseHandle(ctypes.c_void_p(handle))

        assert locked_install() == 0
        dest.write_bytes(b"old version")
        assert locked_install() != 0 and dest.read_bytes() == b"old version"
        assert install() == 0 and dest.read_bytes() == source.read_bytes()
        print("PASS | fresh install, unchanged locked DLL, changed locked DLL, retry")


if __name__ == "__main__":
    main()
