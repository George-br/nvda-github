# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Clean .nvda-addon package builder for the GitHub NVDA Add-on.

Usage:
    python -B tests/build_addon.py [output_directory]
"""

import os
import re
import sys
import zipfile

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))

EXCLUDED_DIRS = {"tests", "__pycache__", ".git", ".github", ".vscode", ".idea"}
EXCLUDED_FILES = {"update.json", "settings.json"}
EXCLUDED_EXTENSIONS = {".pyc", ".pyo", ".nvda-addon"}


def read_manifest_meta(addon_root=ADDON_ROOT):
    manifest_path = os.path.join(addon_root, "manifest.ini")
    name = "github"
    version = "2026.12.22"
    with open(manifest_path, "r", encoding="utf-8") as f:
        for line in f:
            m_name = re.match(r'^\s*name\s*=\s*"([^"]+)"', line)
            if m_name:
                name = m_name.group(1)
            m_ver = re.match(r'^\s*version\s*=\s*"([^"]+)"', line)
            if m_ver:
                version = m_ver.group(1)
    return name, version


def build_addon_package(output_dir=None, addon_root=ADDON_ROOT):
    """Build a clean .nvda-addon archive excluding tests, caches, and build artifacts."""
    name, version = read_manifest_meta(addon_root)
    if output_dir is None:
        output_dir = os.path.dirname(addon_root)
    os.makedirs(output_dir, exist_ok=True)
    archive_path = os.path.join(output_dir, f"{name}-{version}.nvda-addon")

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(addon_root):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith("."))
            for filename in sorted(files):
                if filename.startswith(".") or filename in EXCLUDED_FILES:
                    continue
                _, ext = os.path.splitext(filename)
                if ext.lower() in EXCLUDED_EXTENSIONS:
                    continue
                full_path = os.path.join(root, filename)
                if os.path.abspath(full_path) == os.path.abspath(archive_path):
                    continue
                arcname = os.path.relpath(full_path, addon_root).replace(os.sep, "/")
                zf.write(full_path, arcname)

    return archive_path


if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else None
    out = build_addon_package(target_dir)
    print(f"Built NVDA add-on package: {out}")
