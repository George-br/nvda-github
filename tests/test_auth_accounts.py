# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for auth, accounts, credentials, plugin entry point, and Pass 3 audit fixes."""

import os
import ssl
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from unittest.mock import MagicMock, patch

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

import globalVars
import ui
import wx

import github as plugin_entry
from github import dialogs, downloader, issue_ops, notification_ops, release_ops, viewer
from github.accounts import AccountService
from github.auth import AuthError, DeviceFlow, createSslContext
from github.credentials import CredentialError, CredentialStore
from github.settings import SettingsError, SettingsStore


def _spoken_messages():
    msgs = getattr(ui, "_messages", None)
    if isinstance(msgs, list):
        return list(msgs)
    if hasattr(ui.message, "call_args_list"):
        return [c.args[0] for c in ui.message.call_args_list if c.args]
    return []


def _clear_spoken():
    msgs = getattr(ui, "_messages", None)
    if isinstance(msgs, list):
        msgs.clear()
    if hasattr(ui.message, "reset_mock"):
        ui.message.reset_mock()


class FakeKeyEvent:
    def __init__(self, key_code, shift=False, ctrl=False, alt=False):
        self._code = key_code
        self._shift = shift
        self._ctrl = ctrl
        self._alt = alt
        self.skipped = False

    def GetKeyCode(self):
        return self._code

    def ShiftDown(self):
        return self._shift

    def ControlDown(self):
        return self._ctrl

    def AltDown(self):
        return self._alt

    def HasAnyModifiers(self):
        return self._shift or self._ctrl or self._alt

    def Skip(self):
        self.skipped = True


class DummySettings:
    def __init__(self, account=None, client_id="Iv1.1234567890abcdef"):
        self._account = account
        self._client_id = client_id

    def getAccount(self):
        return self._account

    def hasAccounts(self):
        return self._account is not None

    def getClientId(self):
        return self._client_id


class DummyService:
    def __init__(self, account=None):
        self.settings = DummySettings(account=account)


class TestPass3KeyboardAndModalGuards(unittest.TestCase):
    """Regression tests for BULGU-301 and BULGU-305 (keyboard traps, disabled focus feedback, child modal guards)."""

    def test_no_keyboard_trap_when_search_and_branch_are_disabled(self):
        svc = DummyService(account=None)
        dlg = dialogs.GitHubDialog(None, lambda: None, svc)
        self.assertFalse(dlg._repoSearchCtrl.IsEnabled())
        self.assertFalse(dlg._branchChoice.IsEnabled())

        # Start on repository tree: Tab must skip disabled _branchChoice and focus _contents
        dlg._repositories.SetFocus()
        self.assertIs(wx.Window.FindFocus(), dlg._repositories)
        ev_tab = FakeKeyEvent(wx.WXK_TAB)
        dlg._onRepositoryKey(ev_tab)
        self.assertIs(wx.Window.FindFocus(), dlg._contents)

        # Shift+Tab on _contents when _branchChoice is disabled must move back to _repositories
        ev_content_back = FakeKeyEvent(wx.WXK_TAB, shift=True)
        dlg._onContentKey(ev_content_back)
        self.assertIs(wx.Window.FindFocus(), dlg._repositories)

        # Shift+Tab on _repositories when _repoSearchCtrl is disabled must wrap to _closeButton
        ev_repo_back = FakeKeyEvent(wx.WXK_TAB, shift=True)
        dlg._onRepositoryKey(ev_repo_back)
        self.assertIs(wx.Window.FindFocus(), dlg._closeButton)

    def test_ctrl_f_and_ctrl_b_announce_reason_when_disabled(self):
        svc = DummyService(account=None)
        dlg = dialogs.GitHubDialog(None, lambda: None, svc)

        _clear_spoken()
        dlg._onFocusSearch()
        self.assertIn("No account is connected.", _spoken_messages())

        _clear_spoken()
        dlg._onFocusBranch()
        self.assertIn("No account is connected.", _spoken_messages())

        # Connected account with empty branches
        svc2 = DummyService(account={"login": "mehmet"})
        dlg2 = dialogs.GitHubDialog(None, lambda: None, svc2)
        dlg2._selectedRepository = lambda: {"id": 1, "full_name": "mehmet/empty", "default_branch": "main"}
        dlg2._branchChoice.Enable(False)
        _clear_spoken()
        dlg2._onFocusBranch()
        self.assertIn("No branches found.", _spoken_messages())

    def test_download_and_view_handlers_respect_open_child_modal(self):
        svc = DummyService(account={"login": "mehmet"})
        dlg = dialogs.GitHubDialog(None, lambda: None, svc)
        dlg._selectedRepository = lambda: {"id": 1, "full_name": "mehmet/repo", "default_branch": "main"}
        dlg._contentRows = [{"name": "readme.md", "path": "readme.md", "type": "file", "size": 12}]
        dlg._contents.InsertItem(0, "readme.md")
        dlg._contents.Select(0)
        dlg._child = object()

        opened = []
        orig_fd = wx.FileDialog

        class SpyFD(orig_fd):
            def __init__(self, *a, **kw):
                opened.append(True)
                super().__init__(*a, **kw)

        wx.FileDialog = SpyFD
        try:
            dlg._onDownloadRepository(None)
            dlg._onDownloadContent(None)
            self.assertEqual(len(opened), 0)
        finally:
            wx.FileDialog = orig_fd

        viewer_dlg = viewer.FileViewerDialog(None, "readme.md", "mehmet/repo", "hello")
        viewer_dlg.cancelAndClose()
        self.assertTrue(getattr(viewer_dlg, "_modal_ended", False))


class TestPass3ReleaseDetailAndFocus(unittest.TestCase):
    """Regression tests for BULGU-302 and NewReleaseDialog default button."""

    def test_release_detail_preselects_first_asset_and_enter_key_downloads(self):
        downloaded = []

        class Svc:
            def downloadReleaseAsset(self, full_name, asset_id, target_path, downloadUrl=""):
                downloaded.append((full_name, asset_id, target_path, downloadUrl))

        rel = {
            "name": "v1.0.0",
            "tag_name": "v1.0.0",
            "author": "mehmet",
            "published_at": "2026-10-30T10:00:00Z",
            "body": "Notes",
            "assets": [
                {"id": 99, "name": "github-1.0.0.nvda-addon", "size": 2048, "download_count": 5, "browser_download_url": "https://github.com/a/b/releases/download/v1.0.0/github-1.0.0.nvda-addon"}
            ],
        }
        dlg = release_ops.ReleaseDetailDialog(None, rel, "mehmet/github", Svc())
        self.assertEqual(dlg.assets_list.GetFirstSelected(), 0)

        orig_fd = wx.FileDialog

        class OkFD(orig_fd):
            def ShowModal(self):
                return wx.ID_OK

            def GetPath(self):
                return "C:/tmp/github-1.0.0.nvda-addon"

        wx.FileDialog = OkFD
        try:
            ev_enter = FakeKeyEvent(wx.WXK_RETURN)
            dlg._onAssetKey(ev_enter)
            if hasattr(dlg, "_download_worker"):
                dlg._download_worker.join(timeout=2.0)
            self.assertEqual(len(downloaded), 1)
            self.assertEqual(downloaded[0][1], 99)
        finally:
            wx.FileDialog = orig_fd

        # Release with no assets speaks clear message if _onDownloadAsset is called directly
        empty_dlg = release_ops.ReleaseDetailDialog(None, {"name": "v1.0.1", "tag_name": "v1.0.1", "assets": []}, "mehmet/github", Svc())
        _clear_spoken()
        empty_dlg._onDownloadAsset(None)
        self.assertIn("No downloadable files available.", _spoken_messages())

    def test_empty_releases_focuses_new_button_and_new_release_sets_default_ok(self):
        class EmptySvc:
            def loadReleases(self, full_name):
                return []

        rdlg = release_ops.ReleasesDialog(None, "mehmet/github", EmptySvc())
        rdlg._onReleasesLoaded([])
        self.assertIs(wx.Window.FindFocus(), rdlg.new_btn)

        ndlg = release_ops.NewReleaseDialog(None, "mehmet/github", default_branch="main")
        self.assertTrue(getattr(ndlg.ok_btn, "_is_default", False))


class TestPass3ReentrancyAndAnnouncements(unittest.TestCase):
    """Regression tests for BULGU-303 (double Enter re-entrancy guards and start announcements)."""

    def test_issues_dialog_view_issue_blocks_double_open_and_announces_loading(self):
        gate = threading.Event()
        opened_modals = []

        class SlowIssueSvc:
            def loadIssues(self, full_name, state="open"):
                return [{"number": 3, "title": "Fix focus", "state": "open", "user": "mehmet", "comments": 1, "created_at": "2026-10-30", "body": "Body"}]

            def loadIssueComments(self, full_name, number):
                gate.wait(timeout=2.0)
                return []

        svc = SlowIssueSvc()
        dlg = issue_ops.IssuesDialog(None, "mehmet/repo", svc)
        dlg._onIssuesLoaded(svc.loadIssues("mehmet/repo"))
        dlg._runNestedModal = lambda child: opened_modals.append(child)

        _clear_spoken()
        dlg._onViewIssue(None)
        self.assertIn("Loading issue…", _spoken_messages())
        # Second Enter while comments are still loading must be ignored
        dlg._onViewIssue(None)
        gate.set()
        time.sleep(0.15)
        self.assertEqual(len(opened_modals), 1)

    def test_notifications_dialog_open_blocks_double_open_and_announces_loading(self):
        gate = threading.Event()
        opened_modals = []

        class SlowNotifSvc:
            def loadNotifications(self, all_notifications=False):
                return []

            def markNotificationRead(self, tid):
                pass

            def fetchNotificationResource(self, url):
                gate.wait(timeout=2.0)
                return {"number": 9, "title": "Issue notif", "state": "open", "user": {"login": "mehmet"}, "created_at": "2026-10-30", "body": "Hi"}

            def loadIssueComments(self, full_name, number):
                return []

        dlg = notification_ops.NotificationsDialog(None, SlowNotifSvc())
        dlg._onNotificationsLoaded([
            {
                "id": "500",
                "unread": True,
                "reason": "mention",
                "updated_at": "2026-10-30T10:00:00Z",
                "subject_title": "Issue notif",
                "subject_type": "Issue",
                "subject_url": "https://api.github.com/repos/mehmet/repo/issues/9",
                "repository": "mehmet/repo",
                "repo_html_url": "https://github.com/mehmet/repo",
                "html_url": "https://github.com/mehmet/repo/issues/9",
            }
        ])
        dlg._runNestedModal = lambda child: opened_modals.append(child)

        _clear_spoken()
        dlg._onOpenNotification(None)
        self.assertIn("Loading issue…", _spoken_messages())
        dlg._onOpenNotification(None)
        gate.set()
        time.sleep(0.15)
        self.assertEqual(len(opened_modals), 1)


class TestAuthAccountsAndPluginLifecycle(unittest.TestCase):
    """Direct unit tests for DeviceFlow, AccountService, CredentialStore, SettingsStore, and GlobalPlugin (BULGU-304)."""

    def test_device_flow_refresh_missing_client_id_raises_auth_error_not_key_error(self):
        flow = DeviceFlow(transport=lambda *a, **kw: {}, clock=lambda: 1000.0)
        bundle = {"access_token": "ghu_old", "refresh_token": "ghr_tok", "expiresAt": 100, "refreshExpiresAt": 5000}
        with self.assertRaises(AuthError) as ctx:
            flow.refresh(bundle)
        self.assertEqual(ctx.exception.code, "reauthorize")

    def test_account_service_supplies_configured_client_id_during_refresh(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            settings = SettingsStore(tmpdir)
            settings.setClientId("Iv1.custom123456")
            cred_id = "a" * 32
            settings.setAccount({"id": 42, "login": "mehmet", "credentialId": cred_id})

            vault_data = {
                cred_id: {
                    "access_token": "ghu_expired",
                    "refresh_token": "ghr_valid",
                    "expiresAt": 10,
                    "refreshExpiresAt": time.time() + 10000,
                    # Note: no 'clientId' in stored bundle!
                }
            }
            vault = MagicMock()
            vault.read.side_effect = lambda ref: vault_data.get(ref)
            vault.write.side_effect = lambda ref, b: vault_data.__setitem__(ref, b)

            seen_forms = []

            def fake_transport(url, form=None, token=None, query=None, **kw):
                if form is not None:
                    seen_forms.append(form)
                    return {
                        "access_token": "ghu_new",
                        "refresh_token": "ghr_new",
                        "expires_in": 3600,
                        "refresh_token_expires_in": 7200,
                    }
                return {"id": 42, "login": "mehmet"}

            flow = DeviceFlow(transport=fake_transport)
            svc = AccountService(settings, vault, flow=flow)
            profile = svc.restore(threading.Event())
            self.assertEqual(profile["login"], "mehmet")
            self.assertEqual(len(seen_forms), 1)
            self.assertEqual(seen_forms[0]["client_id"], "Iv1.custom123456")
            self.assertEqual(vault_data[cred_id]["access_token"], "ghu_new")

    def test_device_flow_authorize_and_directory_contents_sorting(self):
        responses = iter([
            {
                "device_code": "dev_123",
                "user_code": "ABCD-1234",
                "verification_uri": "https://github.com/login/device",
                "expires_in": 900,
                "interval": 1,
            },
            {"error": "authorization_pending"},
            {"access_token": "ghu_live", "token_type": "bearer"},
        ])
        sleeps = []
        codes_reported = []
        flow = DeviceFlow(
            transport=lambda *a, **kw: next(responses),
            monotonic=lambda: 100.0,
            clock=lambda: 1000.0,
            wait=lambda cancel, secs: (sleeps.append(secs) or False),
        )
        bundle = flow.authorize("Iv1.abc123", threading.Event(), lambda code, exp: codes_reported.append((code, exp)))
        self.assertEqual(bundle["access_token"], "ghu_live")
        self.assertEqual(codes_reported, [("ABCD-1234", 900)])

        # Directory contents sorting: folders before files, case-insensitive alphabetical
        flow_dir = DeviceFlow(
            transport=lambda *a, **kw: [
                {"name": "zebra.py", "path": "zebra.py", "type": "file", "size": 10, "sha": "1"},
                {"name": "docs", "path": "docs", "type": "dir", "sha": "2"},
                {"name": "Alpha.py", "path": "Alpha.py", "type": "file", "size": 20, "sha": "3"},
            ]
        )
        rows = flow_dir.directoryContents({"access_token": "tok"}, "mehmet/repo", "", threading.Event())
        self.assertEqual([r["name"] for r in rows], ["docs", "Alpha.py", "zebra.py"])

    def test_credential_store_rejects_invalid_reference_and_global_plugin_refreshes_settings(self):
        store = CredentialStore.__new__(CredentialStore)
        store._prefix = "NVDA/GitHub/test/"
        with self.assertRaises(CredentialError):
            store._target("not-a-valid-32-hex-ref")

        with tempfile.TemporaryDirectory() as tmpdir:
            orig_cfg = globalVars.appArgs.configPath
            orig_sec = globalVars.appArgs.secure
            try:
                globalVars.appArgs.configPath = tmpdir
                globalVars.appArgs.secure = True
                sec_plugin = plugin_entry.GlobalPlugin()
                self.assertIsNone(sec_plugin._menuItem)

                globalVars.appArgs.secure = False
                live_plugin = plugin_entry.GlobalPlugin()
                with patch.object(plugin_entry, "CredentialStore", return_value=MagicMock()):
                    live_plugin._openWindow()
                    first_settings = live_plugin._service.settings
                    live_plugin._dialog.shutdown()
                    self.assertIsNone(live_plugin._dialog)

                    # Reopen: _service.settings must be updated to the newly read SettingsStore
                    live_plugin._openWindow()
                    self.assertIsNot(live_plugin._service.settings, first_settings)
                    live_plugin.terminate()
                    self.assertIsNone(live_plugin._dialog)
            finally:
                globalVars.appArgs.configPath = orig_cfg
                globalVars.appArgs.secure = orig_sec


class TestPass3FolderZipStreamingAndDocs(unittest.TestCase):
    """Regression tests for BULGU-305 (chunked ZIP streaming, slash branch zipball) and BULGU-306 (readme consistency)."""

    @patch("github.downloader._build_opener")
    def test_download_folder_as_zip_enforces_size_limit_and_slash_branch_zipball(self, mock_opener):
        mock_flow = MagicMock()
        mock_flow.directoryContents.return_value = [
            {"name": "huge.bin", "path": "docs/huge.bin", "type": "file"},
        ]
        cancel = threading.Event()

        def read_then_cancel(size=-1):
            cancel.set()
            return b"chunk_before_cancel"

        cancelled_resp = MagicMock()
        cancelled_resp.read.side_effect = read_then_cancel
        cancelled_resp.__enter__.return_value = cancelled_resp
        mock_opener.return_value.open.return_value = cancelled_resp

        with tempfile.TemporaryDirectory() as tmpdir:
            target_zip = os.path.join(tmpdir, "out.zip")
            with self.assertRaises(Exception):
                downloader.downloadFolderAsZip(mock_flow, {"access_token": "tok"}, "mehmet/repo", "docs", target_zip, cancel=cancel)
            self.assertFalse(os.path.exists(target_zip))
            # Verify slash-containing branch ref in downloadRepositoryZip preserves '/'
            seen_urls = []

            def capture_open(req, timeout=30):
                seen_urls.append(req.full_url)
                r = MagicMock()
                r.read.side_effect = [b"PK\x03\x04", b""]
                r.__enter__.return_value = r
                return r

            mock_opener.return_value.open.side_effect = capture_open
            downloader.downloadRepositoryZip("tok", "mehmet/repo", os.path.join(tmpdir, "repo.zip"), ref="feature/accessibility")
            self.assertEqual(seen_urls[-1], "https://api.github.com/repos/mehmet/repo/zipball/feature/accessibility")

    def test_readme_files_match_actual_ui_labels_and_access_keys(self):
        en_readme = open(os.path.join(ADDON_ROOT, "doc", "en", "readme.html"), encoding="utf-8").read()
        tr_readme = open(os.path.join(ADDON_ROOT, "doc", "tr", "readme.html"), encoding="utf-8").read()

        self.assertIn("copy all content to clipboard with <strong>Alt+A</strong>", en_readme)
        self.assertNotIn("copy all content to clipboard with <strong>Alt+C</strong>", en_readme)
        self.assertIn("<strong>Genel</strong>", tr_readme)
        self.assertIn("<strong>Özel</strong>", tr_readme)
        self.assertIn("Ana Pencere / Sorunlar / Sürümler / Bildirimler", tr_readme)
        self.assertIn("Main Window / Issues / Releases / Notifications", en_readme)

    @patch("github.accounts.getRawFileContent", return_value=b"test data")
    def test_account_service_get_raw_file_content(self, mock_raw):
        service = AccountService(flow=MagicMock(), vault=MagicMock(), settings=MagicMock())
        service._getValidBundle = MagicMock(return_value={"access_token": "valid_token"})
        result = service.getRawFileContent("owner/repo", "docs/file.txt")
        self.assertEqual(result, b"test data")
        mock_raw.assert_called_once_with("valid_token", "owner/repo", "docs/file.txt", cancel=None, ref=None)

    def test_create_ssl_context_keeps_verification_and_clears_strict_flag(self):
        ctx = createSslContext()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        if hasattr(ssl, "VERIFY_X509_STRICT"):
            self.assertFalse(ctx.verify_flags & ssl.VERIFY_X509_STRICT)


if __name__ == "__main__":
    unittest.main()
