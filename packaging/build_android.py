"""Build and verify the Android APK using the Windows Android SDK tools."""

from pathlib import Path
import secrets
import shutil
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools" / "packaging"
SOURCE = ROOT / "android" / "src" / "main"
WORK = ROOT / "build" / "android"
OUTPUT = ROOT / "dist" / "TypingBridge-Android.apk"


def run(*args):
    subprocess.run([str(part) for part in args], cwd=ROOT, check=True)


def relative(path):
    # Some Windows SDK binaries open their arguments with the ANSI file APIs.
    return path.relative_to(ROOT).as_posix()


def signing_key():
    folder = ROOT / ".tools" / "signing"
    folder.mkdir(parents=True, exist_ok=True)
    password = folder / "android-password.txt"
    key = folder / "typingbridge-android.p12"
    if key.exists() and not password.exists():
        raise SystemExit("The Android signing password file is missing.")
    if not password.exists():
        password.write_text(secrets.token_urlsafe(30) + "\n", encoding="ascii")
    if not key.exists():
        run("keytool", "-genkeypair", "-noprompt", "-storetype", "PKCS12", "-keystore", relative(key),
            "-storepass:file", relative(password), "-alias", "typingbridge", "-keyalg", "RSA", "-keysize", "3072",
            "-validity", "10000", "-dname", "CN=TypingBridge Local Release")
    return key, password


def main():
    android = TOOLS / "android-build-tools"
    platform = TOOLS / "android-35.jar"
    zxing = TOOLS / "zxing-core-3.5.3.jar"
    license_file = TOOLS / "zxing-license.txt"
    for file in (android / "aapt2.exe", android / "lib" / "d8.jar",
                 android / "lib" / "apksigner.jar", android / "zipalign.exe", platform, zxing, license_file):
        if not file.is_file():
            raise SystemExit(f"Required build dependency missing: {file.name}")
    for command in ("java", "javac", "jar", "keytool"):
        if not shutil.which(command):
            raise SystemExit(f"Install a JDK and add {command} to PATH.")

    for folder in (WORK, WORK / "classes", WORK / "dex", WORK / "generated", OUTPUT.parent):
        folder.mkdir(parents=True, exist_ok=True)
    classes, dex = WORK / "classes", WORK / "dex"
    compiled, resources = WORK / "resources.zip", WORK / "resources.apk"
    source_files = sorted((SOURCE / "java").rglob("*.java"))
    generated = WORK / "generated"
    resource_archive = WORK / "resource-source.zip"
    with ZipFile(resource_archive, "w", ZIP_DEFLATED) as resources_zip:
        for file in sorted((SOURCE / "res").rglob("*")):
            if file.is_file():
                resources_zip.write(file, file.relative_to(SOURCE).as_posix())
        resources_zip.write(ROOT / "web" / "icon.png", "res/drawable-nodpi/ic_typingbridge.png")
    run(android / "aapt2.exe", "compile", "--no-crunch", "--zip", relative(resource_archive), "-o", relative(compiled))
    run(android / "aapt2.exe", "link", "-o", relative(resources), "-I", relative(platform),
        "--manifest", relative(SOURCE / "AndroidManifest.xml"), "--java", relative(generated), relative(compiled))
    source_files.append(generated / "io" / "typingbridge" / "mobile" / "R.java")
    run("javac", "--release", "8", "-encoding", "UTF-8", "-classpath", f"{relative(platform)};{relative(zxing)}",
        "-d", relative(classes), *(relative(file) for file in source_files))
    java_bundle = WORK / "typingbridge.jar"
    run("jar", "--create", "--file", relative(java_bundle), "-C", relative(classes), ".")
    run("java", "-cp", relative(android / "lib" / "d8.jar"), "com.android.tools.r8.D8", "--release",
        "--min-api", "26", "--lib", relative(platform), "--output", relative(dex),
        relative(java_bundle), relative(zxing))

    unsigned = WORK / "unsigned.apk"
    shutil.copyfile(resources, unsigned)
    with ZipFile(unsigned, "a", compression=ZIP_DEFLATED) as apk:
        for file in sorted(dex.glob("classes*.dex")):
            apk.write(file, file.name)
        apk.write(license_file, "assets/licenses/zxing.txt")
    aligned, signed = WORK / "aligned.apk", WORK / "signed.apk"
    run(android / "zipalign.exe", "-f", "4", relative(unsigned), relative(aligned))
    key, password = signing_key()
    signer = ("java", "-jar", relative(android / "lib" / "apksigner.jar"))
    run(*signer, "sign", "--ks", relative(key), "--ks-key-alias", "typingbridge",
        "--ks-pass", f"file:{relative(password)}", "--out", relative(signed), relative(aligned))
    run(*signer, "verify", "--verbose", "--print-certs", relative(signed))
    run(android / "zipalign.exe", "-c", "4", relative(signed))
    shutil.copyfile(signed, OUTPUT)
    print(f"APK: {OUTPUT}")


if __name__ == "__main__":
    main()
