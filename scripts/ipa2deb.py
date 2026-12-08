#!/usr/bin/env python3
"""يحوّل ملف IPA إلى حزمة deb لتطبيق جيلبريك (roothide / rootless / rootful).

python3 ipa2deb.py app.ipa out_dir [scheme] [ldid_path]
"""
import os, plistlib, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

ipa, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
scheme = sys.argv[3] if len(sys.argv) > 3 else "roothide"
ldid = sys.argv[4] if len(sys.argv) > 4 else "ldid"
ARCH = {"roothide": "iphoneos-arm64e", "rootless": "iphoneos-arm64", "rootful": "iphoneos-arm"}[scheme]
PREFIX = {"roothide": "", "rootless": "var/jb/", "rootful": ""}[scheme]

ENTS = {
    "application-identifier": None,  # filled below
    "platform-application": True,
    "com.apple.private.security.no-container": True,
    "com.apple.private.security.storage.AppDataContainers": True,
    "get-task-allow": False,
}

work = Path(tempfile.mkdtemp())
with zipfile.ZipFile(ipa) as z:
    z.extractall(work / "ipa")
apps = list((work / "ipa" / "Payload").glob("*.app"))
if len(apps) != 1:
    sys.exit("expected exactly one .app in Payload/")
app = apps[0]
info = plistlib.load(open(app / "Info.plist", "rb"))
bid = info["CFBundleIdentifier"]
exe = info["CFBundleExecutable"]
name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or exe
ver = info.get("CFBundleShortVersionString", "1.0")
build = info.get("CFBundleVersion", "1")
minos = info.get("MinimumOSVersion", "14.0")
version = os.environ.get("VERSION") or (ver if build in ("", ver) else f"{ver}-{build}")

root = work / "pkg"
dest = root / PREFIX / "Applications" / app.name
shutil.copytree(app, dest, symlinks=True)
for junk in ("_CodeSignature", "embedded.mobileprovision", "SC_Info"):
    p = dest / junk
    if p.is_dir():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()

ENTS["application-identifier"] = bid
ent_file = work / "ents.plist"
plistlib.dump(ENTS, open(ent_file, "wb"))
# sign nested Mach-O files (frameworks/plugins) first, then the main executable
machos = []
for p in dest.rglob("*"):
    if p.is_file() and not p.is_symlink():
        with open(p, "rb") as f:
            m = f.read(4)
        if m in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
            machos.append(p)
main = dest / exe
for p in sorted(machos, key=lambda x: -len(x.parts)):
    if p == main:
        continue
    subprocess.run([ldid, "-S", str(p)], check=True)
subprocess.run([ldid, f"-S{ent_file}", str(main)], check=True)
os.chmod(main, 0o755)

deb = root / "DEBIAN"
deb.mkdir(parents=True)
(deb / "control").write_text(
    f"Package: {bid}\nName: {name}\nVersion: {version}\nArchitecture: {ARCH}\n"
    f"Description: {name} app\nMaintainer: bakr\nAuthor: bakr\nSection: Applications\n"
    f"Depends: firmware (>= {minos}), uikittools\n", encoding="utf-8")
script = "#!/bin/sh\nuicache -a >/dev/null 2>&1 || true\nexit 0\n"
for s in ("postinst", "postrm"):
    (deb / s).write_text(script)
    os.chmod(deb / s, 0o755)

icon_dir = os.environ.get("ICON_DIR")
if icon_dir:
    icons = sorted(app.glob("AppIcon*.png"), key=lambda x: x.stat().st_size, reverse=True)
    target = Path(icon_dir) / f"{bid}.png"
    if icons and not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(icons[0], target)

out_dir.mkdir(parents=True, exist_ok=True)
out = out_dir / f"{exe}_{version}_{scheme}.deb"
subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-b", str(root), str(out)], check=True)
print(out)
