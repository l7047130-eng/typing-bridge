"""Generate the public update metadata from the two finished installers."""

import hashlib
import json
from pathlib import Path
import runpy
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def main():
    updater = runpy.run_path(str(ROOT / "typing_updates.py"))
    version = updater["VERSION"]
    android = ET.parse(ROOT / "android" / "src" / "main" / "AndroidManifest.xml").getroot()
    if android.attrib["{http://schemas.android.com/apk/res/android}versionName"] != version:
        raise SystemExit("The Windows and Android versions must match before publishing an update.")

    dist = ROOT / "dist"
    assets = []
    for name in (updater["INSTALLER"], "TypingBridge-Android.apk"):
        with (dist / name).open("rb") as package:
            digest = hashlib.file_digest(package, "sha256").hexdigest()
        assets.append({"name": name, "size": (dist / name).stat().st_size, "digest": f"sha256:{digest}"})
    manifest = dist / updater["MANIFEST"]
    manifest.write_text(json.dumps({"tag_name": f"v{version}", "assets": assets}, indent=2) + "\n", encoding="utf-8")
    print(f"Update manifest: {manifest}")


if __name__ == "__main__":
    main()
