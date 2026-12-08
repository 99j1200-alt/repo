#!/usr/bin/env python3
"""يبني ملفات السورس (Packages / Release / الصفحات) من ملفات debs/*.deb إلى مجلد _site.

الاستخدام:
    BASE_URL=https://USER.github.io/REPO/ python3 scripts/build_repo.py
"""
import bz2, gzip, hashlib, html, json, lzma, os, re, shutil, subprocess, sys
from email.utils import formatdate
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
BASE = os.environ.get("BASE_URL", "").rstrip("/") + "/"
if BASE == "/":
    sys.exit("BASE_URL is required, e.g. https://user.github.io/repo/")

cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
NAME, DESC = cfg.get("name", "Repo"), cfg.get("description", "")
AUTHOR, TINT = cfg.get("author", ""), cfg.get("tint", "#0A84FF")

FIELD_ORDER = ["Package", "Name", "Version", "Architecture", "Description", "Maintainer", "Author",
               "Section", "Depends", "Pre-Depends", "Conflicts", "Replaces", "Provides", "Breaks",
               "Icon", "Depiction", "SileoDepiction", "Homepage", "Installed-Size",
               "Filename", "Size", "MD5sum", "SHA1", "SHA256"]


def control_of(deb: Path) -> dict:
    raw = subprocess.run(["dpkg-deb", "-f", str(deb)], check=True, capture_output=True, text=True).stdout
    fields, key = {}, None
    for line in raw.splitlines():
        if line[:1] in (" ", "\t") and key:
            fields[key] += "\n" + line
        elif ":" in line:
            key, val = line.split(":", 1)
            fields[key.strip()] = val.strip()
    return fields


def vkey(v: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"[.\-+~:]", v)]


def hashes(path: Path):
    data = path.read_bytes()
    return len(data), hashlib.md5(data).hexdigest(), hashlib.sha1(data).hexdigest(), hashlib.sha256(data).hexdigest()


def md_to_html(md: str) -> str:
    out, in_list = [], False
    for line in md.splitlines():
        t = html.escape(line.strip())
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        if t.startswith("- "):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append(f"<li>{t[2:]}</li>")
        else:
            if in_list:
                out.append("</ul>"); in_list = False
            if t:
                out.append(f"<p>{t}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


PAGE_CSS = f"""body{{font-family:-apple-system,system-ui,sans-serif;margin:0;background:#f2f2f7;color:#111}}
@media(prefers-color-scheme:dark){{body{{background:#000;color:#eee}}.card{{background:#1c1c1e!important}}}}
.wrap{{max-width:640px;margin:0 auto;padding:20px}}.card{{background:#fff;border-radius:14px;padding:16px 18px;margin:14px 0}}
h1{{font-size:24px;margin:8px 0}}.muted{{opacity:.6;font-size:14px}}img.icon{{width:72px;height:72px;border-radius:16px}}
a.btn{{display:block;text-align:center;background:{TINT};color:#fff;text-decoration:none;padding:14px;border-radius:12px;font-weight:600;margin:8px 0}}
.row{{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid rgba(128,128,128,.2)}}.row:last-child{{border:0}}
.pkg{{display:flex;gap:12px;align-items:center;color:inherit;text-decoration:none}}.pkg img{{width:48px;height:48px;border-radius:11px}}"""


def page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{PAGE_CSS}</style></head>'
            f'<body><div class="wrap">{body}</div></body></html>')


def solid_png(color: str, size: int = 180) -> bytes:
    """أيقونة افتراضية بلون واحد إن لم توجد CydiaIcon.png"""
    import struct, zlib
    r, g, b = (int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    raw = b"".join(b"\x00" + bytes((r, g, b)) * size for _ in range(size))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "debs").mkdir(parents=True)
    (OUT / "depictions").mkdir()
    (OUT / "icons").mkdir()
    if (ROOT / "CydiaIcon.png").exists():
        shutil.copy(ROOT / "CydiaIcon.png", OUT / "CydiaIcon.png")
    else:
        (OUT / "CydiaIcon.png").write_bytes(solid_png(TINT))

    debs = sorted((ROOT / "debs").glob("*.deb"))
    entries, latest = [], {}
    for deb in debs:
        c = control_of(deb)
        pid = c.get("Package")
        if not pid:
            print(f"skip (no Package field): {deb.name}"); continue
        shutil.copy(deb, OUT / "debs" / deb.name)
        size, md5, sha1, sha256 = hashes(deb)

        icon_src = ROOT / "info" / f"{pid}.png"
        if icon_src.exists():
            shutil.copy(icon_src, OUT / "icons" / f"{pid}.png")
            c.setdefault("Icon", f"{BASE}icons/{pid}.png")
        c["Depiction"] = f"{BASE}depictions/{pid}.html"
        c["SileoDepiction"] = f"{BASE}depictions/{pid}.json"
        c.setdefault("Name", pid)
        c.setdefault("Author", AUTHOR)
        c.update({"Filename": f"debs/{deb.name}", "Size": str(size),
                  "MD5sum": md5, "SHA1": sha1, "SHA256": sha256})
        entries.append(c)
        if pid not in latest or vkey(c.get("Version", "0")) > vkey(latest[pid].get("Version", "0")):
            latest[pid] = c
        print(f"added {pid} {c.get('Version')} [{c.get('Architecture')}]")

    # Packages
    blocks = []
    for c in entries:
        keys = [k for k in FIELD_ORDER if k in c] + [k for k in c if k not in FIELD_ORDER]
        blocks.append("\n".join(f"{k}: {c[k]}" for k in keys))
    packages = ("\n\n".join(blocks) + "\n").encode("utf-8")
    files = {"Packages": packages,
             "Packages.gz": gzip.compress(packages, 9),
             "Packages.bz2": bz2.compress(packages, 9),
             "Packages.xz": lzma.compress(packages)}
    for n, data in files.items():
        (OUT / n).write_bytes(data)

    # Release
    archs = sorted({c.get("Architecture", "") for c in entries if c.get("Architecture")}) or ["iphoneos-arm64"]
    rel = [f"Origin: {NAME}", f"Label: {NAME}", "Suite: stable", "Version: 1.0", "Codename: ios",
           f"Architectures: {' '.join(archs)}", "Components: main", f"Description: {DESC}",
           f"Date: {formatdate(usegmt=True)}"]
    for algo, fn in (("MD5Sum", hashlib.md5), ("SHA256", hashlib.sha256)):
        rel.append(f"{algo}:")
        for n, data in files.items():
            rel.append(f" {fn(data).hexdigest()} {len(data)} {n}")
    (OUT / "Release").write_text("\n".join(rel) + "\n", encoding="utf-8")

    # Depictions
    for pid, c in latest.items():
        md_path = ROOT / "info" / f"{pid}.md"
        md = md_path.read_text(encoding="utf-8") if md_path.exists() else c.get("Description", "")
        versions = sorted({e["Version"] for e in entries if e["Package"] == pid}, key=vkey, reverse=True)
        sileo = {
            "minVersion": "0.1", "class": "DepictionTabView", "tintColor": TINT,
            "tabs": [{
                "tabname": "التفاصيل", "class": "DepictionStackView",
                "views": [
                    {"class": "DepictionMarkdownView", "markdown": md, "useSpacing": True},
                    {"class": "DepictionSeparatorView"},
                    {"class": "DepictionTableTextView", "title": "الإصدار", "text": c.get("Version", "")},
                    {"class": "DepictionTableTextView", "title": "المطوّر", "text": c.get("Author", AUTHOR)},
                    {"class": "DepictionTableTextView", "title": "المعمارية", "text": c.get("Architecture", "")},
                    {"class": "DepictionTableTextView", "title": "يعتمد على", "text": c.get("Depends", "—")},
                ]}, {
                "tabname": "الإصدارات", "class": "DepictionStackView",
                "views": [{"class": "DepictionMarkdownView", "markdown": "\n".join(f"- {v}" for v in versions)}]
            }]}
        (OUT / "depictions" / f"{pid}.json").write_text(json.dumps(sileo, ensure_ascii=False, indent=1), encoding="utf-8")
        icon = f'<img class="icon" src="{BASE}icons/{pid}.png">' if (OUT / "icons" / f"{pid}.png").exists() else ""
        rows = "".join(f'<div class="row"><span>{k}</span><span>{html.escape(v)}</span></div>' for k, v in (
            ("الإصدار", c.get("Version", "")), ("المطوّر", c.get("Author", AUTHOR)),
            ("المعمارية", c.get("Architecture", "")), ("يعتمد على", c.get("Depends", "—"))))
        body = (f'<div class="card">{icon}<h1>{html.escape(c["Name"])}</h1>'
                f'<div class="muted">{html.escape(pid)}</div></div>'
                f'<div class="card">{md_to_html(md)}</div><div class="card">{rows}</div>')
        (OUT / "depictions" / f"{pid}.html").write_text(page(c["Name"], body), encoding="utf-8")

    # Landing page
    items = ""
    for pid, c in sorted(latest.items(), key=lambda kv: kv[1]["Name"].lower()):
        ic = f'<img src="{BASE}icons/{pid}.png">' if (OUT / "icons" / f"{pid}.png").exists() else f'<img src="{BASE}CydiaIcon.png">'
        items += (f'<a class="pkg card" href="depictions/{pid}.html">{ic}<div><b>{html.escape(c["Name"])}</b>'
                  f'<div class="muted">{html.escape(c.get("Version",""))}</div></div></a>')
    body = (f'<div class="card"><img class="icon" src="CydiaIcon.png"><h1>{html.escape(NAME)}</h1>'
            f'<div class="muted">{html.escape(DESC)}</div></div>'
            f'<a class="btn" href="sileo://source/{BASE}">إضافة إلى Sileo</a>'
            f'<a class="btn" href="zbra://sources/add/{BASE}">إضافة إلى Zebra</a>'
            f'<div class="card muted">رابط السورس: <b dir="ltr">{BASE}</b></div>'
            f'<h3>الأدوات ({len(latest)})</h3>{items}')
    (OUT / "index.html").write_text(page(NAME, body), encoding="utf-8")
    (OUT / ".nojekyll").write_text("")
    print(f"done: {len(entries)} deb(s), {len(latest)} package(s) -> {OUT}")


if __name__ == "__main__":
    main()
