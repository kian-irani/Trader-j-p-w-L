#!/usr/bin/env python3
"""Dependency-free smoke validation for the Trader Journal PWA."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import json
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"

class Audit(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inline_scripts = []
        self.active_script = None
        self.resources = []
        self.meta = {}
        self.title_seen = False
        self.in_title = False
        self.title_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            if not attrs.get("src"):
                self.active_script = []
            else:
                self.resources.append(attrs["src"])
        if tag == "link" and attrs.get("href"):
            self.resources.append(attrs["href"])
        if tag == "img" and attrs.get("src"):
            self.resources.append(attrs["src"])
        if tag == "meta":
            key = attrs.get("name") or attrs.get("property")
            if key:
                self.meta[key] = attrs.get("content", "")
        if tag == "title":
            self.title_seen = True
            self.in_title = True

    def handle_data(self, data):
        if self.active_script is not None:
            self.active_script.append(data)
        if self.in_title:
            self.title_text.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.active_script is not None:
            self.inline_scripts.append("".join(self.active_script))
            self.active_script = None
        if tag == "title":
            self.in_title = False

def fail(message):
    raise SystemExit("FAIL: " + message)

if not HTML.is_file():
    fail("index.html is missing")

source = HTML.read_text(encoding="utf-8")
audit = Audit()
audit.feed(source)
audit.close()

if 'lang="fa"' not in source or 'dir="rtl"' not in source:
    fail("Persian language and RTL document attributes are required")
if not audit.title_seen or not "".join(audit.title_text).strip():
    fail("document title is missing")
if not audit.meta.get("description"):
    fail("meta description is missing")
if not audit.meta.get("og:title") or not audit.meta.get("og:description"):
    fail("Open Graph title/description are missing")

for raw in audit.resources:
    if not raw or raw.startswith(("#", "data:", "https://", "http://", "mailto:", "tel:", "javascript:")):
        continue
    path = urlsplit(raw).path
    if not path:
        continue
    target = (ROOT / path.lstrip("/")).resolve()
    if not target.is_file():
        fail(f"local asset referenced by HTML does not exist: {raw}")

manifest_path = ROOT / "manifest.webmanifest"
sw_path = ROOT / "sw.js"
if not manifest_path.is_file() or not sw_path.is_file():
    fail("manifest.webmanifest or sw.js is missing")
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
if manifest.get("display") not in ("standalone", "fullscreen", "minimal-ui"):
    fail("PWA display mode is not installable")
for icon in manifest.get("icons", []):
    icon_path = ROOT / icon.get("src", "")
    if not icon_path.is_file():
        fail(f"manifest icon is missing: {icon.get('src')}")

with tempfile.TemporaryDirectory(prefix="pwa-js-") as tmp:
    temp = Path(tmp)
    for index, script in enumerate(audit.inline_scripts):
        script_file = temp / f"inline-{index}.js"
        script_file.write_text(script, encoding="utf-8")
        result = subprocess.run(["node", "--check", str(script_file)], capture_output=True, text=True)
        if result.returncode:
            fail(f"inline JavaScript #{index + 1} syntax error:\n{result.stderr}")
    result = subprocess.run(["node", "--check", str(sw_path)], capture_output=True, text=True)
    if result.returncode:
        fail("service worker syntax error:\n" + result.stderr)

print(f"PASS: HTML metadata, {len(audit.resources)} asset references, PWA manifest/icons and {len(audit.inline_scripts)} inline JS block(s) validated.")
