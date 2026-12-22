# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for GitHub Releases operations (listing releases, viewing notes, downloading assets, dialogs)."""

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

from github.auth import AuthError
from github.release_ops import (
    NewReleaseDialog,
    ReleaseDetailDialog,
    ReleasesDialog,
    createRelease,
    formatFileSize,
    listReleases,
    uploadReleaseAsset,
)


class TestReleaseOpsAPI(unittest.TestCase):
    """Test API helper functions for releases."""

    @patch("github.release_ops._build_opener")
    def test_list_releases_success(self, mock_opener):
        sample_data = [
            {
                "id": 101,
                "name": "Version 1.0",
                "tag_name": "v1.0",
                "author": {"login": "developer1"},
                "created_at": "2026-10-30T10:00:00Z",
                "published_at": "2026-10-30T10:05:00Z",
                "body": "Initial release with exciting features.",
                "html_url": "https://github.com/owner/repo/releases/tag/v1.0",
                "draft": False,
                "prerelease": False,
                "assets": [
                    {
                        "id": 501,
                        "name": "addon-1.0.nvda-addon",
                        "size": 1500000,
                        "download_count": 42,
                        "browser_download_url": "https://github.com/owner/repo/releases/download/v1.0/addon-1.0.nvda-addon",
                    }
                ],
            }
        ]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        releases = listReleases("fake_token", "owner/repo")
        self.assertEqual(len(releases), 1)
        rel = releases[0]
        self.assertEqual(rel["name"], "Version 1.0")
        self.assertEqual(rel["tag_name"], "v1.0")
        self.assertEqual(rel["author"], "developer1")
        self.assertEqual(len(rel["assets"]), 1)
        self.assertEqual(rel["assets"][0]["name"], "addon-1.0.nvda-addon")
        self.assertEqual(rel["assets"][0]["download_count"], 42)

    @patch("github.release_ops._build_opener")
    def test_draft_release_and_null_author_do_not_crash(self, mock_opener):
        """Draft releases (published_at=None) and deleted authors (author=None) must render cleanly."""
        sample_data = [
            {
                "id": 999,
                "name": None,
                "tag_name": "v2.0-draft",
                "author": None,
                "created_at": "2026-10-30T11:00:00Z",
                "published_at": None,
                "body": None,
                "html_url": "https://github.com/owner/repo/releases/tag/v2.0-draft",
                "draft": True,
                "prerelease": False,
                "assets": None,
            }
        ]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        releases = listReleases("fake_token", "owner/repo")
        self.assertEqual(len(releases), 1)
        rel = releases[0]
        self.assertEqual(rel["author"], "")
        self.assertEqual(rel["published_at"], "2026-10-30T11:00:00Z")

        # Also verify ReleaseDetailDialog & ReleasesDialog handle explicit published_at=None
        rel_explicit_none = dict(rel, published_at=None)
        detail = ReleaseDetailDialog(None, rel_explicit_none, "owner/repo", MagicMock())
        self.assertIn("v2.0-draft", detail._buildFullText(rel_explicit_none))

        service = MagicMock()
        service.loadReleases.return_value = []
        list_dlg = ReleasesDialog(None, "owner/repo", service)
        list_dlg._onReleasesLoaded([rel_explicit_none])
        self.assertEqual(len(list_dlg.releases), 1)

    def test_invalid_repo_name(self):
        with self.assertRaises(AuthError):
            listReleases("token", "invalid..repo")
        with self.assertRaises(AuthError):
            listReleases("token", "invalid")

    def test_format_file_size(self):
        self.assertEqual(formatFileSize(500), "500 B")
        self.assertEqual(formatFileSize(2048), "2.0 KB")
        self.assertEqual(formatFileSize(5 * 1024 * 1024), "5.0 MB")

    @patch("github.release_ops._build_opener")
    def test_create_release_success(self, mock_opener):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"id": 201, "tag_name": "v1.1"}).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = createRelease("token", "owner/repo", "v1.1", name="Release 1.1", body="Notes")
        self.assertEqual(res["id"], 201)
        self.assertEqual(res["tag_name"], "v1.1")

    def test_create_release_empty_tag(self):
        with self.assertRaises(AuthError):
            createRelease("token", "owner/repo", "   ")


class TestReleaseDialogs(unittest.TestCase):
    """Test dialog initialization, event handling and modal closing for releases."""

    def test_release_detail_dialog_text_rendering(self):
        release = {
            "name": "Version 2.0",
            "tag_name": "v2.0",
            "author": "mehmet",
            "published_at": "2026-10-30",
            "prerelease": False,
            "body": "Fixed all reported bugs.",
            "assets": [
                {"name": "tool.zip", "size": 1024, "download_count": 5}
            ],
        }
        release["assets"][0]["browser_download_url"] = "https://example.com/tool.zip"
        dlg = ReleaseDetailDialog(None, release, "owner/repo", MagicMock())
        text = dlg._buildFullText(release)
        self.assertIn("Version 2.0 (v2.0)", text)
        self.assertIn("mehmet", text)
        self.assertIn("Fixed all reported bugs.", text)

        # Test copy download link
        with patch("wx.TheClipboard") as mock_clip, patch("ui.message") as mock_ui:
            mock_clip.Open.return_value = True
            mock_clip.SetData.return_value = True
            dlg._onCopyAssetLink()
            self.assertTrue(mock_clip.SetData.called)
            mock_ui.assert_called_with("Download link copied to clipboard.")

        # Test copy SHA256 hash
        fake_sha = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        dlg.service.computeReleaseAssetSha256.return_value = fake_sha
        with patch("wx.TheClipboard") as mock_clip, patch("ui.message") as mock_ui:
            mock_clip.Open.return_value = True
            mock_clip.SetData.return_value = True
            dlg._onCopyAssetSha()
            if hasattr(dlg, "_sha_worker"):
                dlg._sha_worker.join(timeout=2.0)
            self.assertEqual(dlg.assets[0].get("_sha256"), fake_sha)

            # Second call should use cache immediately without calling service again
            dlg.service.computeReleaseAssetSha256.reset_mock()
            dlg._onCopyAssetSha()
            self.assertFalse(dlg.service.computeReleaseAssetSha256.called)

        # Test context menu creation
        with patch.object(dlg, "PopupMenu") as mock_popup:
            dlg._onAssetContextMenu()
            mock_popup.assert_called_once()

        # Test modal close
        dlg._onClose()
        self.assertTrue(getattr(dlg, "_modal_ended", False))

    def test_releases_dialog_init_and_close(self):
        service = MagicMock()
        service.loadReleases.return_value = []
        dlg = ReleasesDialog(None, "owner/repo", service)
        self.assertIn("owner/repo", dlg.GetTitle())

        dlg._onClose()
        self.assertTrue(getattr(dlg, "_modal_ended", False))

    def test_releases_dialog_load_releases_calls_service(self):
        service = MagicMock()
        service.loadReleases.return_value = [
            {
                "name": "v1.0",
                "tag_name": "v1.0",
                "author": "dev",
                "published_at": "2026-10-30",
                "assets": [],
            }
        ]
        dlg = ReleasesDialog(None, "owner/repo", service)
        dlg.loadReleases()
        service.loadReleases.assert_called_with("owner/repo")


    def test_new_release_dialog(self):
        dlg = NewReleaseDialog(None, "owner/repo", default_branch="main")
        self.assertIn("owner/repo", dlg.GetTitle())
        self.assertEqual(dlg.branch_ctrl.GetValue(), "main")

        dlg.tag_ctrl.GetValue = lambda: "v1.2"
        dlg.title_ctrl.GetValue = lambda: "Release 1.2"
        dlg.body_ctrl.GetValue = lambda: "Notes text"
        dlg.file_ctrl.GetValue = lambda: ""
        data = dlg.getData()
        self.assertEqual(data["tag"], "v1.2")
        self.assertEqual(data["name"], "Release 1.2")
        self.assertEqual(data["body"], "Notes text")

        dlg._onClose()
        self.assertTrue(getattr(dlg, "_modal_ended", False))

    def test_releases_dialog_draft_prerelease_badges_post_close_guard_and_validation(self):
        import wx
        service = MagicMock()
        service.loadReleases.return_value = []
        dlg = ReleasesDialog(None, "owner/repo", service)
        dlg._onReleasesLoaded([
            {"name": "Rel 1", "tag_name": "v1.0-rc1", "draft": True, "prerelease": True, "assets": []},
            {"name": "Rel 2", "tag_name": "v1.0", "draft": False, "prerelease": False, "assets": []},
        ])
        self.assertIn("[Draft / Pre-release]", dlg.releases_list._list_rows[0][0])
        self.assertEqual(dlg.releases_list._list_rows[1][0], "Rel 2")

        detail = ReleaseDetailDialog(
            None,
            {"name": "Draft Rel", "tag_name": "v0.9", "draft": True, "prerelease": False, "assets": []},
            "owner/repo",
            service,
        )
        self.assertIn("[Draft]", detail._buildFullText(detail.release))

        with patch("ui.message") as mock_msg:
            dlg._onReleasesError(AuthError("network"))
            self.assertIn("internet connection", mock_msg.call_args[0][0])

        dlg.cancelAndClose()
        dlg.Destroy()
        service.loadReleases.reset_mock()
        dlg.loadReleases()
        self.assertFalse(service.loadReleases.called)

        new_dlg = NewReleaseDialog(None, "owner/repo")
        with patch.object(wx, "MessageBox") as mock_box, patch.object(new_dlg, "EndModal") as mock_end:
            new_dlg.tag_ctrl.SetValue("   ")
            new_dlg._onSubmit(None)
            mock_end.assert_not_called()
            mock_box.assert_called_once()


class TestAccountServiceReleases(unittest.TestCase):
    """Test AccountService releases delegation."""

    @patch("github.accounts.listReleases")
    def test_account_service_load_releases(self, mock_list):
        from github.accounts import AccountService
        settings = MagicMock()
        vault = MagicMock()
        settings.getAccount.return_value = {"id": 123, "credentialId": "cred1"}
        vault.read.return_value = {"access_token": "token_abc"}
        service = AccountService(settings, vault)
        service.restore = MagicMock(return_value={"id": 123})

        mock_list.return_value = [{"name": "Release 1", "tag_name": "v1.0"}]
        result = service.loadReleases("owner/repo")
        self.assertEqual(len(result), 1)
        mock_list.assert_called_with("token_abc", "owner/repo", cancel=None)

    @patch("github.accounts.createRelease")
    def test_account_service_create_release(self, mock_create):
        from github.accounts import AccountService
        settings = MagicMock()
        vault = MagicMock()
        settings.getAccount.return_value = {"id": 123, "credentialId": "cred1"}
        vault.read.return_value = {"access_token": "token_abc"}
        service = AccountService(settings, vault)
        service.restore = MagicMock(return_value={"id": 123})

        mock_create.return_value = {"id": 301, "tag_name": "v1.5"}
        res = service.createRelease("owner/repo", "v1.5", name="Title", body="Notes")
        self.assertEqual(res["id"], 301)
        mock_create.assert_called_with(
            "token_abc",
            "owner/repo",
            "v1.5",
            name="Title",
            body="Notes",
            target_commitish=None,
            prerelease=False,
            cancel=None,
        )


if __name__ == "__main__":
    unittest.main()
