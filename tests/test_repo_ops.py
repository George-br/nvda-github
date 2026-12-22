# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for repository creation and repo_ops module."""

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
from github.repo_ops import DeleteRepoConfirmDialog, NewRepositoryDialog, createRepository, deleteRepository, filterRepositories, listBranches


class TestListBranches(unittest.TestCase):
    @patch("github.repo_ops._build_opener")
    def test_list_branches_success(self, mock_opener):
        response_data = [
            {"name": "main", "commit": {"sha": "sha1"}},
            {"name": "dev", "commit": {"sha": "sha2"}},
            {"name": "v1.0", "commit": {"sha": "sha3"}},
        ]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        branches = listBranches("token123", "owner/repo")
        self.assertEqual(branches, ["main", "dev", "v1.0"])

        req = mock_opener.return_value.open.call_args[0][0]
        self.assertIn("branches", req.full_url)

    def test_invalid_repo_for_branches(self):
        with self.assertRaises(AuthError):
            listBranches("token123", "invalid_repo_name")


class TestRepoFilter(unittest.TestCase):
    def test_filter_repositories(self):
        repos = [
            {"id": 1, "name": "nvda-addon", "full_name": "user/nvda-addon"},
            {"id": 2, "name": "python-tool", "full_name": "user/python-tool"},
            {"id": 3, "name": "nvda-guide", "full_name": "user/nvda-guide"},
            {"id": 4, "name": "website", "full_name": "org/website"},
        ]

        # Case-insensitive substring match
        matched = filterRepositories(repos, "NVDA")
        self.assertEqual(len(matched), 2)
        self.assertEqual([r["id"] for r in matched], [1, 3])

        # Match by org/user prefix
        matched_org = filterRepositories(repos, "org/")
        self.assertEqual(len(matched_org), 1)
        self.assertEqual(matched_org[0]["id"], 4)

        # Empty or whitespace query returns all
        self.assertEqual(len(filterRepositories(repos, "")), 4)
        self.assertEqual(len(filterRepositories(repos, "   ")), 4)

        # No match
        self.assertEqual(len(filterRepositories(repos, "nonexistent")), 0)


class TestRepoOpsAPI(unittest.TestCase):
    @patch("github.repo_ops._build_opener")
    def test_create_repository_public_default(self, mock_opener):
        response_data = {
            "id": 123456,
            "name": "my-new-repo",
            "full_name": "username/my-new-repo",
            "private": False,
        }
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = createRepository(
            token="token123",
            name="my-new-repo",
            description="My cool project",
            private=False,
            auto_init=True,
        )
        self.assertEqual(res, response_data)

        req = mock_opener.return_value.open.call_args[0][0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.full_url, "https://api.github.com/user/repos")
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["name"], "my-new-repo")
        self.assertEqual(payload["description"], "My cool project")
        self.assertFalse(payload["private"])
        self.assertTrue(payload["auto_init"])

    @patch("github.repo_ops._build_opener")
    def test_create_repository_private(self, mock_opener):
        response_data = {
            "id": 999999,
            "name": "secret-repo",
            "full_name": "username/secret-repo",
            "private": True,
        }
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = createRepository(
            token="token123",
            name="secret-repo",
            private=True,
            auto_init=False,
        )
        self.assertEqual(res, response_data)

        req = mock_opener.return_value.open.call_args[0][0]
        payload = json.loads(req.data.decode("utf-8"))
        self.assertTrue(payload["private"])
        self.assertFalse(payload["auto_init"])

    def test_invalid_repo_names(self):
        # Empty name
        with self.assertRaises(AuthError) as ctx:
            createRepository("tok", "")
        self.assertEqual(ctx.exception.code, "invalid_repo_name")

        # Name with slashes
        with self.assertRaises(AuthError) as ctx:
            createRepository("tok", "owner/name")
        self.assertEqual(ctx.exception.code, "invalid_repo_name")

        # Name with spaces
        with self.assertRaises(AuthError) as ctx:
            createRepository("tok", "bad name")
        self.assertEqual(ctx.exception.code, "invalid_repo_name")

        # Reserved dot names
        for bad in (".", ".."):
            with self.assertRaises(AuthError) as ctx:
                createRepository("tok", bad)
            self.assertEqual(ctx.exception.code, "invalid_repo_name")


class TestRepoOpsDialog(unittest.TestCase):
    def test_dialog_init(self):
        dlg = NewRepositoryDialog(None)
        data = dlg.getData()
        self.assertIn("name", data)
        self.assertIn("description", data)
        self.assertIn("private", data)
        self.assertIn("auto_init", data)
        self.assertIn("license_template", data)

    @patch("github.repo_ops._build_opener")
    def test_create_repository_with_license(self, mock_opener):
        response_data = {"id": 111, "name": "licensed-repo", "private": False}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = createRepository(
            token="token123",
            name="licensed-repo",
            license_template="gpl-2.0",
        )
        self.assertEqual(res, response_data)
        req = mock_opener.return_value.open.call_args[0][0]
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["license_template"], "gpl-2.0")
        self.assertTrue(payload["auto_init"])

    def test_delete_repo_confirm_dialog_case_insensitive_and_enter(self):
        import wx
        dlg = DeleteRepoConfirmDialog(None, "MehmetAykurt/my-repo")
        self.assertFalse(dlg.delete_btn.IsEnabled())

        # Lowercase match for mixed-case full_name/repo_short
        dlg.confirm_ctrl.SetValue("MY-REPO")
        dlg._onTextChanged(None)
        self.assertTrue(dlg.delete_btn.IsEnabled())

        # Enter on matching name triggers EndModal with ID_OK
        with patch.object(dlg, "EndModal") as mock_end:
            dlg._onEnter(None)
            mock_end.assert_called_once_with(wx.ID_OK)

        # Enter on mismatch warns and keeps focus
        dlg.confirm_ctrl.SetValue("wrong-name")
        dlg._onTextChanged(None)
        self.assertFalse(dlg.delete_btn.IsEnabled())
        with patch.object(wx, "MessageBox") as mock_box, patch.object(dlg, "EndModal") as mock_end2:
            dlg._onEnter(None)
            mock_box.assert_called_once()
            mock_end2.assert_not_called()

    def test_dialog_rejects_dot_and_dotdot_names(self):
        import wx
        dlg = NewRepositoryDialog(None)
        with patch.object(wx, "MessageBox") as mock_box, patch.object(dlg, "EndModal") as mock_end:
            for bad in (".", ".."):
                dlg.name_ctrl.SetValue(bad)
                dlg._onCreate(None)
            mock_end.assert_not_called()
            self.assertEqual(mock_box.call_count, 2)


class TestBranchNavigation(unittest.TestCase):
    def test_branch_context_menu_opens(self):
        from github.dialogs import GitHubDialog
        service = MagicMock()
        service.settings.getAccount.return_value = None
        dlg = GitHubDialog(None, MagicMock(), service)
        dlg._selectedRepository = MagicMock(return_value={"id": 1, "full_name": "owner/repo"})
        dlg._currentBranch = "main"

        with patch.object(dlg._branchChoice, "PopupMenu") as mock_popup:
            dlg._onBranchContext()
            mock_popup.assert_called_once()

    def test_branch_key_navigation_down_and_up(self):
        from github.dialogs import GitHubDialog
        import wx
        service = MagicMock()
        service.settings.getAccount.return_value = None
        dlg = GitHubDialog(None, MagicMock(), service)

        dlg._branchChoice.Append("main")
        dlg._branchChoice.Append("dev")
        dlg._branchChoice.Append("staging")
        dlg._branchChoice.SetSelection(0)
        dlg._currentBranch = "main"

        dlg._loadDirectory = MagicMock()
        evt = MagicMock()
        evt.GetKeyCode.return_value = wx.WXK_DOWN
        evt.HasAnyModifiers.return_value = False
        dlg._onBranchKey(evt)

        self.assertEqual(dlg._branchChoice.GetSelection(), 1)
        self.assertEqual(dlg._currentBranch, "dev")

        evt.GetKeyCode.return_value = wx.WXK_UP
        dlg._onBranchKey(evt)

        self.assertEqual(dlg._branchChoice.GetSelection(), 0)
        self.assertEqual(dlg._currentBranch, "main")

    def test_branch_key_navigation_single_branch_announces(self):
        from github.dialogs import GitHubDialog
        import wx
        service = MagicMock()
        service.settings.getAccount.return_value = None
        dlg = GitHubDialog(None, MagicMock(), service)

        dlg._branchChoice.Append("main")
        dlg._branchChoice.SetSelection(0)
        dlg._currentBranch = "main"

        evt = MagicMock()
        evt.GetKeyCode.return_value = wx.WXK_DOWN
        evt.HasAnyModifiers.return_value = False

        with patch("ui.message") as mock_msg:
            dlg._onBranchKey(evt)
            mock_msg.assert_called_with("main (1 / 1)")

    def test_load_branches_selects_default_branch_over_alphabetical_first(self):
        """When branches are ['dev', 'main'] and default_branch is 'main', 'main' must be selected."""
        from github.dialogs import GitHubDialog
        service = MagicMock()
        service.settings.getAccount.return_value = None
        service.loadBranches.return_value = ["dev", "main"]
        service.loadContents.return_value = []
        dlg = GitHubDialog(None, MagicMock(), service)
        repo = {"id": 1, "name": "demo", "full_name": "owner/demo", "default_branch": "main"}
        dlg._selectedRepository = lambda: repo

        def sync_run_task(window, work, on_success, on_error, slot=None):
            res = work(MagicMock(is_set=lambda: False), lambda *a: None)
            on_success(res)

        with patch("github.dialogs.runTask", side_effect=sync_run_task):
            dlg._onRepositorySelected(None)
            dlg._loadDirectory(repo, "")

        self.assertEqual(dlg._currentBranch, "main")
        self.assertEqual(dlg._branchChoice.GetStringSelection(), "main")
        service.loadContents.assert_called_with("owner/demo", "", unittest.mock.ANY, ref="main")

    def test_empty_folder_context_menu_offers_upload_and_new_file(self):
        """Context menu on an empty repository/folder must still offer New File, Upload File(s), and Upload Folder."""
        from github.dialogs import GitHubDialog
        service = MagicMock()
        service.settings.getAccount.return_value = None
        dlg = GitHubDialog(None, MagicMock(), service)
        repo = {"id": 1, "name": "demo", "full_name": "owner/demo"}
        dlg._selectedRepository = lambda: repo
        dlg._contentRows = []

        with patch.object(dlg._contents, "PopupMenu") as mock_popup:
            dlg._onContentContext(MagicMock())
            mock_popup.assert_called_once()
            menu = mock_popup.call_args[0][0]
            self.assertEqual(len(menu.items), 3)

    def test_settings_store_custom_client_id(self):
        """SettingsStore.getClientId() must return custom clientId when configured in settings.json."""
        import tempfile
        from github.settings import CLIENT_ID, SettingsStore
        with tempfile.TemporaryDirectory() as tmpdir:
            store = SettingsStore(tmpdir)
            self.assertEqual(store.getClientId(), CLIENT_ID)
            store.setClientId("Iv23liCustomClient999")
            self.assertEqual(store.getClientId(), "Iv23liCustomClient999")

    def test_view_file_does_not_cancel_active_download_and_mutating_guards_writes(self):
        """Viewing a file (_viewCancel) must never cancel an in-flight download (_downloadCancel)."""
        import threading
        from github.dialogs import GitHubDialog, runTask
        service = MagicMock()
        service.settings.getAccount.return_value = {"login": "mehmet", "id": 1, "credentialId": "a" * 32}
        service.settings.hasAccounts.return_value = True
        dlg = GitHubDialog(None, MagicMock(), service)
        repo = {"id": 1, "name": "demo", "full_name": "mehmet/demo", "default_branch": "main"}
        dlg._selectedRepository = lambda: repo

        started = threading.Event()
        proceed = threading.Event()
        delivered = []

        def slow_download(cancel, report):
            started.set()
            proceed.wait(2.0)
            self.assertFalse(cancel.is_set())
            return "demo.zip"

        t_dl = runTask(
            dlg,
            slow_download,
            lambda r: delivered.append(("dl", r)),
            lambda e: delivered.append(("dl_err", e)),
            slot="_downloadCancel",
        )
        started.wait(1.0)
        dlg._viewFile({"name": "README.md", "path": "README.md", "type": "file", "size": 120})
        proceed.set()
        t_dl.join(1.0)
        self.assertIn(("dl", "demo.zip"), delivered)

        # Also verify concurrent mutation guard
        dlg._mutating = True
        with patch("ui.message") as mock_msg:
            dlg._onCreateFile(None)
            self.assertTrue(mock_msg.called)

    def test_no_duplicate_speech_during_file_delete_and_submodule_handling(self):
        """Status announcements must speak once per transition, and submodules must be safely guarded."""
        import threading
        import wx
        from github import file_ops
        from github.dialogs import GitHubDialog
        service = MagicMock()
        service.settings.getAccount.return_value = {"login": "mehmet", "id": 1, "credentialId": "a" * 32}
        service.settings.hasAccounts.return_value = True
        service.loadContents.return_value = []
        dlg = GitHubDialog(None, MagicMock(), service)
        repo = {"id": 1, "name": "demo", "full_name": "mehmet/demo", "default_branch": "main"}
        dlg._selectedRepository = lambda: repo
        dlg._contentRows = [
            {"name": "not.txt", "path": "not.txt", "type": "file", "sha": "abc123"},
            {"name": "ext-lib", "path": "ext-lib", "type": "submodule", "sha": "sub123"},
        ]
        dlg._contents.Select(0)

        def sync_run_task(owner, operation, onSuccess, onFailure, onCode=None, slot="_cancel"):
            res = operation(threading.Event(), lambda *a: None)
            onSuccess(res)

        spoken = []
        with patch("ui.message", side_effect=lambda m: spoken.append(m)):
            with patch("github.dialogs.runTask", side_effect=sync_run_task):
                with patch.object(file_ops.DeleteConfirmDialog, "ShowModal", return_value=wx.ID_OK):
                    dlg._onDeleteContent(None)
        self.assertEqual(
            spoken,
            ["Deleting file: not.txt…", "File deleted successfully: not.txt", "This folder is empty."],
        )

        # Submodule context menu must NOT offer View/Download/Delete file
        dlg._contentRows = [{"name": "ext-lib", "path": "ext-lib", "type": "submodule", "sha": "sub123"}]
        dlg._contents.Select(0)
        with patch.object(dlg._contents, "PopupMenu") as mock_popup:
            dlg._onContentContext(MagicMock())
            menu = mock_popup.call_args[0][0]
            labels = [it.GetItemLabelText() for it in menu.items]
            self.assertNotIn("&View file", labels)
            self.assertNotIn("&Download file…", labels)
            self.assertNotIn("&Delete file…", labels)

        # Submodule activate announces message instead of calling _viewFile
        evt = MagicMock()
        evt.GetIndex.return_value = 0
        with patch("ui.message") as mock_msg, patch.object(dlg, "_viewFile") as mock_view:
            dlg._onContentActivate(evt)
            mock_view.assert_not_called()
            self.assertIn("Submodules", mock_msg.call_args[0][0])

    def test_large_and_binary_file_download_targets_exact_item_and_timer_guard(self):
        """Prompting to download an oversized/binary file must download that exact item even if selection moved."""
        import wx
        from github.dialogs import GitHubDialog
        service = MagicMock()
        service.settings.getAccount.return_value = None
        dlg = GitHubDialog(None, MagicMock(), service)
        repo = {"id": 1, "name": "demo", "full_name": "mehmet/demo", "default_branch": "main"}
        dlg._selectedRepository = lambda: repo
        big_item = {"name": "movie.mp4", "path": "movie.mp4", "type": "file", "size": 10 * 1024 * 1024}
        other_item = {"name": "other.txt", "path": "other.txt", "type": "file", "size": 10}
        dlg._contentRows = [big_item, other_item]
        dlg._contents.Select(1)  # Selection moved to other.txt!

        with patch.object(dlg, "showMessage", return_value=wx.ID_YES), \
             patch.object(dlg, "_onDownloadContent") as mock_dl:
            dlg._viewFile(big_item)
            mock_dl.assert_called_once_with(targetItem=big_item)

        # Pending 180ms _contentTimer must block _onCreateFile until directory finishes loading
        dlg._contentTimer = object()
        with patch("ui.message") as mock_msg:
            dlg._onCreateFile(None)
            self.assertIn("finish loading", mock_msg.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
