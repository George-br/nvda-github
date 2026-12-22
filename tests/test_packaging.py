# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for clean .nvda-addon packaging and manifest consistency."""

import os
import re
import sys
import tempfile
import unittest
import zipfile

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from build_addon import build_addon_package, read_manifest_meta
from github.application import ADDON_VERSION, USER_AGENT


class TestPackagingAndManifest(unittest.TestCase):
    def test_version_and_user_agent_match_manifest(self):
        name, version = read_manifest_meta(ADDON_ROOT)
        self.assertEqual(name, "github")
        self.assertEqual(version, ADDON_VERSION)
        self.assertEqual(USER_AGENT, f"NVDA-GitHub/{version}")

    def test_localized_manifests_have_updated_descriptions(self):
        for lang in ("tr", "en"):
            path = os.path.join(ADDON_ROOT, "locale", lang, "manifest.ini")
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            m = re.search(r'description\s*=\s*"""([\s\S]+?)"""', text)
            if not m:
                m = re.search(r'description\s*=\s*"([^"]+)"', text)
            self.assertIsNotNone(m, f"Missing description in {lang}/manifest.ini")
            self.assertGreater(len(m.group(1)), 90, f"{lang}/manifest.ini description looks outdated")

    def test_build_addon_excludes_tests_and_caches(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pkg = build_addon_package(tmpdir, ADDON_ROOT)
            self.assertTrue(os.path.isfile(pkg))
            with zipfile.ZipFile(pkg, "r") as zf:
                names = zf.namelist()
            self.assertIn("manifest.ini", names)
            self.assertIn("LICENSE", names)
            self.assertIn("globalPlugins/github/__init__.py", names)
            self.assertIn("locale/tr/LC_MESSAGES/nvda.mo", names)
            self.assertIn("locale/en/LC_MESSAGES/nvda.mo", names)
            self.assertIn("doc/tr/readme.html", names)
            self.assertIn("doc/en/readme.html", names)
            for entry in names:
                self.assertFalse(entry.startswith("tests/"), f"Unexpected test file in package: {entry}")
                self.assertNotIn("__pycache__", entry)
                self.assertFalse(entry.endswith(".pyc"))


if __name__ == "__main__":
    unittest.main()
