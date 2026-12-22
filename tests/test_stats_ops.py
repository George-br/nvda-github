# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for repository statistics (stats_ops)."""

import io
import json
import os
import sys
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from github.stats_ops import RepositoryStatsDialog, fetchRepositoryStatistics, formatStatisticsReport


class _FakeHTTPResp:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return io.BytesIO(self._data).read(n)


class TestRepositoryStatisticsAPI(unittest.TestCase):
    def test_fetch_repository_statistics_full(self):
        responses = {
            "https://api.github.com/repos/me/demo": {
                "full_name": "me/demo",
                "stargazers_count": 25,
                "forks_count": 4,
                "subscribers_count": 7,
                "open_issues_count": 2,
                "size": 2048,
                "created_at": "2025-01-10T10:00:00Z",
                "updated_at": "2026-12-20T12:00:00Z",
                "pushed_at": "2026-12-21T12:00:00Z",
            },
            "https://api.github.com/repos/me/demo/releases?per_page=100&page=1": [
                {
                    "tag_name": "2026.12.22",
                    "name": "Demo 2026.12.22",
                    "published_at": "2026-12-22T08:00:00Z",
                    "assets": [{"name": "demo-2026.12.22.nvda-addon", "download_count": 40}],
                },
                {
                    "tag_name": "2026.11.01",
                    "name": "Demo 2026.11.01",
                    "published_at": "2026-11-01T08:00:00Z",
                    "assets": [{"name": "demo-2026.11.01.nvda-addon", "download_count": 110}],
                },
            ],
            "https://api.github.com/repos/me/demo/languages": {"Python": 8000, "HTML": 2000},
            "https://api.github.com/repos/me/demo/traffic/views": {"count": 320, "uniques": 95},
            "https://api.github.com/repos/me/demo/traffic/clones": {"count": 18, "uniques": 9},
            "https://api.github.com/repos/me/demo/traffic/popular/referrers": [
                {"referrer": "github.com", "count": 120, "uniques": 50},
            ],
        }

        opener = MagicMock()
        opener.open.side_effect = lambda req, timeout=30: _FakeHTTPResp(responses[req.full_url])

        with patch("github.stats_ops._build_opener", return_value=opener):
            stats = fetchRepositoryStatistics("tok", "me/demo")

        self.assertEqual(stats["stars"], 25)
        self.assertEqual(stats["forks"], 4)
        self.assertEqual(stats["watchers"], 7)
        self.assertEqual(stats["total_releases"], 2)
        self.assertEqual(stats["total_downloads"], 150)
        self.assertEqual(stats["releases"][0]["downloads"], 40)
        self.assertEqual(stats["releases"][1]["downloads"], 110)
        self.assertTrue(stats["traffic_available"])
        self.assertEqual(stats["views_count"], 320)
        self.assertEqual(stats["clones_count"], 18)
        self.assertEqual(stats["languages"][0]["name"], "Python")
        self.assertAlmostEqual(stats["languages"][0]["percent"], 80.0)

        report = formatStatisticsReport(stats)
        self.assertIn("me/demo", report)
        self.assertIn("150", report)
        self.assertIn("demo-2026.12.22.nvda-addon", report)
        self.assertIn("demo-2026.11.01.nvda-addon", report)
        self.assertIn("320", report)
        self.assertIn("Python: 80.0%", report)

    def test_traffic_403_handled_gracefully(self):
        def fake_open(req, timeout=30):
            if "/traffic/" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
            if req.full_url.endswith("/repos/other/proj"):
                return _FakeHTTPResp({"full_name": "other/proj", "stargazers_count": 5})
            if "/releases" in req.full_url:
                return _FakeHTTPResp([])
            if "/languages" in req.full_url:
                return _FakeHTTPResp({})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        opener = MagicMock()
        opener.open.side_effect = fake_open

        with patch("github.stats_ops._build_opener", return_value=opener):
            stats = fetchRepositoryStatistics("tok", "other/proj")

        self.assertFalse(stats["traffic_available"])
        self.assertEqual(stats["total_releases"], 0)
        report = formatStatisticsReport(stats)
        self.assertIn("other/proj", report)


class TestRepositoryStatsDialog(unittest.TestCase):
    def test_dialog_loads_and_displays_statistics(self):
        service = MagicMock()
        service.loadRepositoryStatistics.return_value = {
            "full_name": "me/demo",
            "stars": 10,
            "forks": 2,
            "watchers": 3,
            "open_issues": 1,
            "size_kb": 512,
            "created_at": "2026-01-01",
            "updated_at": "2026-12-22",
            "total_releases": 1,
            "total_downloads": 42,
            "releases": [
                {
                    "tag_name": "2026.12.22",
                    "name": "2026.12.22",
                    "published_at": "2026-12-22",
                    "downloads": 42,
                    "assets": [{"name": "demo.nvda-addon", "download_count": 42}],
                }
            ],
            "languages": [{"name": "Python", "bytes": 1000, "percent": 100.0}],
            "traffic_available": False,
            "referrers": [],
        }

        with patch("github.stats_ops.threading.Thread") as mock_thread:
            def run_sync(target=None, **kwargs):
                m = MagicMock()
                m.start.side_effect = lambda: target()
                return m

            mock_thread.side_effect = run_sync
            dlg = RepositoryStatsDialog(None, service, "me/demo")
            self.assertIn("42", dlg._reportText)
            self.assertIn("demo.nvda-addon", dlg._reportText)
            dlg._closeDialog()


if __name__ == "__main__":
    unittest.main()
