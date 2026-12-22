# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for NVDA Add-on Store submission operations (store_ops)."""

import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from github import store_ops


class TestStoreOps(unittest.TestCase):

    def test_validate_store_submission_valid(self):
        ok, err = store_ops.validateStoreSubmission(
            download_url="https://github.com/user/repo/releases/download/v1.0/myaddon-1.0.nvda-addon",
            source_url="https://github.com/user/repo",
            publisher="Mehmet Aykurt",
        )
        self.assertTrue(ok)
        self.assertIsNone(err)

    def test_validate_store_submission_missing_download_url(self):
        ok, err = store_ops.validateStoreSubmission("", "https://github.com/user/repo", "Author")
        self.assertFalse(ok)
        self.assertEqual(err, "missing_download_url")

    def test_validate_store_submission_invalid_download_url_scheme(self):
        ok, err = store_ops.validateStoreSubmission("http://insecure.com/addon.nvda-addon", "https://github.com/user/repo", "Author")
        self.assertFalse(ok)
        self.assertEqual(err, "invalid_download_url")

    def test_validate_store_submission_invalid_extension(self):
        ok, err = store_ops.validateStoreSubmission("https://github.com/user/repo/addon.zip", "https://github.com/user/repo", "Author")
        self.assertFalse(ok)
        self.assertEqual(err, "invalid_download_url")

    def test_validate_store_submission_invalid_source_url(self):
        ok, err = store_ops.validateStoreSubmission(
            "https://github.com/user/repo/releases/download/v1/test.nvda-addon",
            "http://github.com/user/repo",
            "Author"
        )
        self.assertFalse(ok)
        self.assertEqual(err, "invalid_source_url")

    def test_validate_store_submission_missing_publisher(self):
        ok, err = store_ops.validateStoreSubmission(
            "https://github.com/user/repo/releases/download/v1/test.nvda-addon",
            "https://github.com/user/repo",
            ""
        )
        self.assertFalse(ok)
        self.assertEqual(err, "missing_publisher")

    def test_build_store_markdown(self):
        md = store_ops.buildStoreMarkdown(
            download_url="https://github.com/user/repo/releases/download/v1.0/test-1.0.nvda-addon",
            source_url="https://github.com/user/repo",
            publisher="Mehmet Aykurt",
            channel="stable",
            license_name="GPL v2",
            license_url="https://www.gnu.org/licenses/gpl-2.0.html",
        )
        self.assertIn("### Download URL\n\nhttps://github.com/user/repo/releases/download/v1.0/test-1.0.nvda-addon", md)
        self.assertIn("### Source URL\n\nhttps://github.com/user/repo", md)
        self.assertIn("### Publisher\n\nMehmet Aykurt", md)
        self.assertIn("### Channel\n\nstable", md)
        self.assertIn("### License Name\n\nGPL v2", md)
        self.assertIn("### License URL\n\nhttps://www.gnu.org/licenses/gpl-2.0.html", md)

    def test_build_store_web_url(self):
        url = store_ops.buildStoreWebUrl(
            title="[Submit add-on]: MyAddon 1.0",
            download_url="https://github.com/user/repo/releases/download/v1.0/test-1.0.nvda-addon",
            source_url="https://github.com/user/repo",
            publisher="Mehmet Aykurt",
            channel="beta",
        )
        self.assertTrue(url.startswith("https://github.com/nvaccess/addon-datastore/issues/new?"))
        self.assertIn("template=registerAddon.yml", url)
        self.assertIn("channel=beta", url)
        self.assertIn("publisher=Mehmet+Aykurt", url)
        self.assertIn("test-1.0.nvda-addon", url)

    @patch("github.store_ops._build_opener")
    def test_get_latest_addon_release_finds_addon(self, mock_build_opener):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "tag_name": "v2026.11.07",
            "name": "Release 2026.11.07",
            "assets": [
                {
                    "name": "source.zip",
                    "browser_download_url": "https://github.com/user/repo/archive/v1.zip",
                },
                {
                    "name": "myaddon-2026.11.07.nvda-addon",
                    "browser_download_url": "https://github.com/user/repo/releases/download/v2026.11.07/myaddon-2026.11.07.nvda-addon",
                }
            ]
        }).encode("utf-8")
        mock_opener = MagicMock()
        mock_opener.open.return_value.__enter__.return_value = mock_response
        mock_build_opener.return_value = mock_opener

        info = store_ops.getLatestAddonRelease("dummy_token", "MehmetAykurt/myaddon")
        self.assertIsNotNone(info)
        self.assertEqual(info["tag_name"], "v2026.11.07")
        self.assertEqual(info["version"], "2026.11.07")
        self.assertEqual(info["asset_name"], "myaddon-2026.11.07.nvda-addon")
        self.assertEqual(info["download_url"], "https://github.com/user/repo/releases/download/v2026.11.07/myaddon-2026.11.07.nvda-addon")
        self.assertEqual(info["source_url"], "https://github.com/MehmetAykurt/myaddon")
        self.assertIn("[Submit add-on]:", info["title"])

    @patch("github.store_ops._build_opener")
    def test_submit_addon_via_api(self, mock_build_opener):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "number": 12920,
            "html_url": "https://github.com/nvaccess/addon-datastore/issues/12920",
            "title": "[Submit add-on]: Test 1.0",
        }).encode("utf-8")
        mock_opener = MagicMock()
        mock_opener.open.return_value.__enter__.return_value = mock_response
        mock_build_opener.return_value = mock_opener

        result = store_ops.submitAddonViaApi(
            token="dummy_token",
            title="Test 1.0",
            download_url="https://github.com/user/repo/releases/download/v1.0/test-1.0.nvda-addon",
            source_url="https://github.com/user/repo",
            publisher="Mehmet Aykurt",
            channel="stable",
        )
        self.assertEqual(result["number"], 12920)
        self.assertIn("12920", result["html_url"])

    def test_submit_addon_dialog_init_and_get_data(self):
        initial_data = {
            "title": "[Submit add-on]: TestAddon 1.0",
            "download_url": "https://github.com/user/test/releases/download/v1.0/test-1.0.nvda-addon",
            "source_url": "https://github.com/user/test",
            "publisher": "Mehmet Aykurt",
            "channel": "stable",
            "license_name": "GPL v2",
            "license_url": "https://www.gnu.org/licenses/gpl-2.0.html",
        }
        dlg = store_ops.SubmitAddonDialog(None, full_name="user/test", initial_data=initial_data)
        self.assertIn("user/test", dlg.GetTitle())
        data = dlg.getData()
        self.assertEqual(data["title"], "[Submit add-on]: TestAddon 1.0")
        self.assertEqual(data["download_url"], "https://github.com/user/test/releases/download/v1.0/test-1.0.nvda-addon")
        self.assertEqual(data["source_url"], "https://github.com/user/test")
        self.assertEqual(data["publisher"], "Mehmet Aykurt")
        self.assertEqual(data["channel"], "stable")

    def test_submit_addon_dialog_validation_failure(self):
        dlg = store_ops.SubmitAddonDialog(None, full_name="user/test")
        # Empty title should fail validation
        dlg.title_ctrl.SetValue("")
        with patch("wx.MessageBox"):
            valid, data = dlg._validate()
            self.assertFalse(valid)
            self.assertIsNone(data)

    def test_submit_addon_dialog_web_submission(self):
        initial_data = {
            "title": "[Submit add-on]: TestAddon 1.0",
            "download_url": "https://github.com/user/test/releases/download/v1.0/test-1.0.nvda-addon",
            "source_url": "https://github.com/user/test",
            "publisher": "Mehmet Aykurt",
            "channel": "stable",
            "license_name": "GPL v2",
            "license_url": "https://www.gnu.org/licenses/gpl-2.0.html",
        }
        dlg = store_ops.SubmitAddonDialog(None, full_name="user/test", initial_data=initial_data)
        with patch("webbrowser.open") as mock_browser, \
             patch.object(dlg, "_copyToClipboard", return_value=True), \
             patch("ui.message"):
            dlg._onSubmitWeb()
            mock_browser.assert_called_once()
            opened_url = mock_browser.call_args[0][0]
            self.assertIn("nvaccess/addon-datastore", opened_url)
            self.assertIn("registerAddon.yml", opened_url)
            self.assertTrue(dlg._closing)

    def test_github_dialog_submit_store_action(self):
        from github.dialogs import GitHubDialog
        service = MagicMock()
        service.settings.getAccount.return_value = {"login": "MehmetAykurt", "name": "Mehmet Aykurt"}
        service.getAccessToken.return_value = "dummy_token"
        dlg = GitHubDialog(None, MagicMock(), service)
        dlg._selectedRepository = lambda: {"full_name": "MehmetAykurt/myaddon"}
        with patch.object(dlg, "_runChildModal") as mock_modal:
            dlg._onSubmitStore()
            mock_modal.assert_called_once()
            child = mock_modal.call_args[0][0]
            self.assertIsInstance(child, store_ops.SubmitAddonDialog)
            self.assertEqual(child.full_name, "MehmetAykurt/myaddon")
            self.assertEqual(child.token, "dummy_token")
