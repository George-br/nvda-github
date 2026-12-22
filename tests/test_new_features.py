# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for Stage 1-4 GitHub operations:
- FileEditorDialog and in-addon editing
- Branch creation, deletion and NewBranchDialog
- Commits list, detail and CommitsDialog
- Release update, delete and EditReleaseDialog
- Repo settings, archiving, safe deletion
- Pull requests list, creation, merge, and dialogs
- Global search, starring, forking and dialogs
"""

import io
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
import wx

from github.auth import AuthError
from github.commit_ops import CommitDetailDialog, CommitsDialog, getCommitDetail, listCommits
from github.pr_ops import (
    NewPullRequestDialog,
    PullRequestDetailDialog,
    PullRequestsDialog,
    createPullRequest,
    getPullRequest,
    getPullRequestFiles,
    listPullRequests,
    mergePullRequest,
    setPullRequestState,
)
from github.release_ops import EditReleaseDialog, deleteRelease, updateRelease
from github.repo_ops import (
    DeleteRepoConfirmDialog,
    NewBranchDialog,
    RepoSettingsDialog,
    createBranch,
    deleteBranch,
    deleteRepository,
    updateRepository,
)
from github.search_ops import (
    GlobalRepoDetailDialog,
    GlobalSearchDialog,
    forkRepository,
    isRepoStarred,
    searchRepositories,
    starRepository,
)
from github.viewer import FileEditorDialog


class TestFileEditor(unittest.TestCase):
    def test_file_editor_dialog_init_and_get_data(self):
        parent = wx.Dialog(None)
        dlg = FileEditorDialog(parent, "hello.py", "owner/repo", "print('hello')")
        self.assertEqual(dlg.file_name, "hello.py")
        self.assertEqual(dlg.repo_name, "owner/repo")
        self.assertEqual(dlg.text_ctrl.GetValue(), "print('hello')")
        self.assertEqual(dlg.commit_ctrl.GetValue(), "Update hello.py")

        # Simulate editing and saving
        dlg.text_ctrl.SetValue("print('world')")
        dlg.commit_ctrl.SetValue("Custom commit")
        dlg._onSave(None)

        data = dlg.getData()
        self.assertIsNotNone(data)
        content_bytes, commit_msg, text = data
        self.assertEqual(content_bytes, b"print('world')")
        self.assertEqual(commit_msg, "Custom commit")
        self.assertEqual(text, "print('world')")


class TestBranchOps(unittest.TestCase):
    def test_new_branch_dialog_validation(self):
        parent = wx.Dialog(None)
        dlg = NewBranchDialog(parent, "owner/repo", ["main", "dev"], current_branch="main")
        self.assertEqual(dlg.source_choice.GetStringSelection(), "main")

        # Empty name rejected
        dlg.name_ctrl.SetValue("")
        with patch.object(wx, "MessageBox") as mock_box:
            dlg._onCreate(None)
            mock_box.assert_called()

        # Existing name rejected
        dlg.name_ctrl.SetValue("dev")
        with patch.object(wx, "MessageBox") as mock_box:
            dlg._onCreate(None)
            mock_box.assert_called()

        # Valid name accepted
        dlg.name_ctrl.SetValue("feature/new-ui")
        dlg._onCreate(None)
        data = dlg.getData()
        self.assertEqual(data["name"], "feature/new-ui")
        self.assertEqual(data["source"], "main")

    @patch("github.repo_ops._build_opener")
    def test_create_branch_api(self, mock_opener):
        # 1. Mock GET ref main
        resp_ref = MagicMock()
        resp_ref.read.return_value = json.dumps({"object": {"sha": "sha12345"}}).encode("utf-8")
        resp_ref.__enter__.return_value = resp_ref

        # 2. Mock POST new ref
        resp_create = MagicMock()
        resp_create.read.return_value = json.dumps({"ref": "refs/heads/feature", "object": {"sha": "sha12345"}}).encode("utf-8")
        resp_create.__enter__.return_value = resp_create

        mock_opener.return_value.open.side_effect = [resp_ref, resp_create]

        res = createBranch("token123", "owner/repo", "feature", source_branch="main")
        self.assertEqual(res["ref"], "refs/heads/feature")

    @patch("github.repo_ops._build_opener")
    def test_delete_branch_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = b""
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        res = deleteBranch("token123", "owner/repo", "feature")
        self.assertTrue(res)


class TestCommitOps(unittest.TestCase):
    @patch("github.commit_ops._build_opener")
    def test_list_commits_api(self, mock_opener):
        raw_commits = [
            {
                "sha": "1234567890abcdef",
                "commit": {
                    "message": "Initial commit\n\nMore details",
                    "author": {"name": "Mehmet", "date": "2026-10-30T10:00:00Z"},
                },
                "author": {"login": "mehmet"},
            }
        ]
        resp = MagicMock()
        resp.read.return_value = json.dumps(raw_commits).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        commits = listCommits("token123", "owner/repo")
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]["short_sha"], "1234567")
        self.assertEqual(commits[0]["message"], "Initial commit")
        self.assertEqual(commits[0]["author"], "Mehmet")

    @patch("github.commit_ops._build_opener")
    def test_get_commit_detail_api(self, mock_opener):
        raw_detail = {
            "sha": "1234567890abcdef",
            "commit": {
                "message": "Fix typo",
                "author": {"name": "Author", "date": "2026-10-30T12:00:00Z"},
            },
            "author": {"login": "dev"},
            "stats": {"total": 5, "additions": 3, "deletions": 2},
            "files": [{"filename": "readme.md", "status": "modified", "additions": 3, "deletions": 2, "patch": "@@ -1 +1 @@"}],
        }
        resp = MagicMock()
        resp.read.return_value = json.dumps(raw_detail).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        detail = getCommitDetail("token123", "owner/repo", "1234567890abcdef")
        self.assertEqual(detail["sha"], "1234567890abcdef")
        self.assertEqual(detail["additions"], 3)
        self.assertEqual(len(detail["files"]), 1)

    def test_commit_detail_dialog_text_rendering(self):
        parent = wx.Dialog(None)
        d = {
            "sha": "abcdef123456",
            "author": "mehmet",
            "date": "2026-10-30",
            "message": "Add new feature",
            "additions": 10,
            "deletions": 2,
            "files": [{"filename": "app.py", "status": "modified", "additions": 10, "deletions": 2, "patch": "+new line"}],
        }
        dlg = CommitDetailDialog(parent, d)
        text = dlg.text_ctrl.GetValue()
        self.assertIn("abcdef123456", text)
        self.assertIn("Add new feature", text)
        self.assertIn("app.py", text)
        self.assertIn("+new line", text)


class TestReleaseOpsAdditions(unittest.TestCase):
    @patch("github.release_ops._build_opener")
    def test_update_release_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = json.dumps({"id": 42, "tag_name": "v1.1.0", "name": "Version 1.1.0"}).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        res = updateRelease("token123", "owner/repo", 42, tag_name="v1.1.0", name="Version 1.1.0")
        self.assertEqual(res["tag_name"], "v1.1.0")

    @patch("github.release_ops._build_opener")
    def test_delete_release_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = b""
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        res = deleteRelease("token123", "owner/repo", 42)
        self.assertTrue(res)

    def test_edit_release_dialog_get_data(self):
        parent = wx.Dialog(None)
        release_dict = {"id": 1, "tag_name": "v1.0.0", "name": "Release 1", "body": "Notes", "prerelease": False}
        dlg = EditReleaseDialog(parent, release_dict)
        self.assertEqual(dlg.tag_ctrl.GetValue(), "v1.0.0")
        dlg.tag_ctrl.SetValue("v1.0.1")
        dlg.title_ctrl.SetValue("Release 1.0.1")
        dlg._onSubmit(None)
        data = dlg.getData()
        self.assertEqual(data["tag_name"], "v1.0.1")
        self.assertEqual(data["name"], "Release 1.0.1")


class TestRepoSettings(unittest.TestCase):
    def test_repo_settings_dialog_actions(self):
        parent = wx.Dialog(None)
        repo_dict = {"full_name": "owner/repo", "description": "My project", "private": True, "archived": False}
        dlg = RepoSettingsDialog(parent, repo_dict)
        self.assertEqual(dlg.desc_ctrl.GetValue(), "My project")
        self.assertEqual(dlg.vis_box.GetSelection(), 1)
        self.assertFalse(dlg.archive_cb.IsChecked())

        # Test save action
        dlg.desc_ctrl.SetValue("Updated description")
        dlg.archive_cb.SetValue(True)
        dlg._onSave(None)
        self.assertEqual(dlg.getAction(), "save")
        data = dlg.getData()
        self.assertEqual(data["description"], "Updated description")
        self.assertTrue(data["archived"])

    def test_delete_repo_confirm_dialog(self):
        parent = wx.Dialog(None)
        dlg = DeleteRepoConfirmDialog(parent, "owner/my-cool-repo")
        self.assertEqual(dlg.repo_short, "my-cool-repo")

        # Empty or mismatched input keeps delete button disabled
        dlg.confirm_ctrl.SetValue("wrong-name")
        dlg._onTextChanged(None)
        self.assertFalse(dlg.delete_btn.IsEnabled())

        # Matching input enables delete button and confirms
        dlg.confirm_ctrl.SetValue("my-cool-repo")
        dlg._onTextChanged(None)
        self.assertTrue(dlg.delete_btn.IsEnabled())
        dlg._onDelete(None)
        self.assertEqual(dlg._modal_result, wx.ID_OK)


class TestPullRequestsOps(unittest.TestCase):
    @patch("github.pr_ops._build_opener")
    def test_list_pull_requests_api(self, mock_opener):
        raw_prs = [
            {
                "number": 10,
                "title": "Add feature X",
                "state": "open",
                "user": {"login": "contributor"},
                "head": {"ref": "feature-x"},
                "base": {"ref": "main"},
                "created_at": "2026-10-30T10:00:00Z",
                "body": "PR description",
            }
        ]
        resp = MagicMock()
        resp.read.return_value = json.dumps(raw_prs).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        prs = listPullRequests("token123", "owner/repo")
        self.assertEqual(len(prs), 1)
        self.assertEqual(prs[0]["number"], 10)
        self.assertEqual(prs[0]["head"], "feature-x")
        self.assertEqual(prs[0]["base"], "main")

    @patch("github.pr_ops._build_opener")
    def test_create_pull_request_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = json.dumps({"number": 11, "title": "New PR"}).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        res = createPullRequest("token123", "owner/repo", "New PR", "feature", "main", body="Details")
        self.assertEqual(res["number"], 11)

    @patch("github.pr_ops._build_opener")
    def test_merge_pull_request_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = json.dumps({"sha": "merge_sha", "merged": True, "message": "Pull Request successfully merged"}).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        res = mergePullRequest("token123", "owner/repo", 11)
        self.assertTrue(res["merged"])

    def test_new_pull_request_dialog_validation(self):
        parent = wx.Dialog(None)
        dlg = NewPullRequestDialog(parent, "owner/repo", ["main", "dev", "feature"], current_branch="feature")
        self.assertEqual(dlg.head_choice.GetStringSelection(), "feature")
        self.assertEqual(dlg.base_choice.GetStringSelection(), "main")

        # Empty title rejected
        dlg.title_ctrl.SetValue("")
        with patch.object(wx, "MessageBox") as mock_box:
            dlg._onSubmit(None)
            mock_box.assert_called()

        # Same head and base rejected
        dlg.title_ctrl.SetValue("Title")
        dlg.head_choice.SetSelection(dlg.branches.index("main"))
        with patch.object(wx, "MessageBox") as mock_box:
            dlg._onSubmit(None)
            mock_box.assert_called()

        # Valid input accepted
        dlg.head_choice.SetSelection(dlg.branches.index("feature"))
        dlg._onSubmit(None)
        data = dlg.getData()
        self.assertEqual(data["title"], "Title")
        self.assertEqual(data["head"], "feature")
        self.assertEqual(data["base"], "main")


class TestSearchAndSocialOps(unittest.TestCase):
    @patch("github.search_ops._build_opener")
    def test_search_repositories_api(self, mock_opener):
        raw_res = {
            "total_count": 1,
            "items": [
                {
                    "full_name": "google/demo-repo",
                    "stargazers_count": 999,
                    "forks_count": 100,
                    "language": "Python",
                    "description": "Agentic coding",
                    "html_url": "https://github.com/google/demo-repo",
                    "default_branch": "main",
                }
            ],
        }
        resp = MagicMock()
        resp.read.return_value = json.dumps(raw_res).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        results = searchRepositories("token123", "demo-repo")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["full_name"], "google/demo-repo")
        self.assertEqual(results[0]["stars"], 999)

    @patch("github.search_ops._build_opener")
    def test_star_and_unstar_repo_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = b""
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        # Star
        starred = starRepository("token123", "google/demo-repo", star=True)
        self.assertTrue(starred)

        # Unstar
        unstarred = starRepository("token123", "google/demo-repo", star=False)
        self.assertTrue(unstarred)

    @patch("github.search_ops._build_opener")
    def test_fork_repo_api(self, mock_opener):
        resp = MagicMock()
        resp.read.return_value = json.dumps({"full_name": "user/demo-repo"}).encode("utf-8")
        resp.__enter__.return_value = resp
        mock_opener.return_value.open.return_value = resp

        res = forkRepository("token123", "google/demo-repo")
        self.assertEqual(res["full_name"], "user/demo-repo")

    def test_global_search_dialog_issues_and_new_issue(self):
        service = MagicMock()
        dlg = GlobalSearchDialog(None, service)
        self.assertTrue(hasattr(dlg, "issues_btn"))
        self.assertTrue(hasattr(dlg, "new_issue_btn"))

        # Populate search results
        repo = {"full_name": "owner/repo", "stars": 10, "forks": 2, "language": "Python", "description": "Test"}
        dlg._onSearchLoaded([repo], "test")
        dlg.results_list.GetFirstSelected = lambda: 0

        # Test context menu
        with patch.object(dlg, "PopupMenu") as mock_popup:
            dlg._onContextMenu(None)
            mock_popup.assert_called()

        # Test _onOpenIssues
        with patch.object(dlg, "_runNestedModal") as mock_nested:
            dlg._onOpenIssues(None)
            mock_nested.assert_called()

        # Test _onNewIssue
        with patch("github.issue_ops.NewIssueDialog") as mock_new_issue_cls:
            mock_dlg_inst = MagicMock()
            mock_dlg_inst.ShowModal.return_value = wx.ID_OK
            mock_dlg_inst.getData.return_value = {"title": "Bug in search", "body": "Details"}
            mock_new_issue_cls.return_value = mock_dlg_inst

            with patch("threading.Thread") as mock_thread:
                dlg._onNewIssue(None)
                mock_thread.assert_called()

        # Test _onListKey shortcuts
        key_event = MagicMock()
        key_event.GetKeyCode.return_value = ord('I')
        key_event.ControlDown.return_value = True
        with patch.object(dlg, "_onOpenIssues") as mock_open_issues:
            dlg._onListKey(key_event)
            mock_open_issues.assert_called_with(None)

        key_event.GetKeyCode.return_value = ord('N')
        key_event.ControlDown.return_value = True
        with patch.object(dlg, "_onNewIssue") as mock_open_new:
            dlg._onListKey(key_event)
            mock_open_new.assert_called_with(None)

        dlg.cancelAndClose()
        dlg.Destroy()


class TestAuditFixesAndRobustness(unittest.TestCase):
    def test_device_flow_repositories_preserves_attributes(self):
        from github.auth import DeviceFlow
        flow = DeviceFlow("client_id")
        raw_items = [
            {
                "id": 1,
                "name": "my-repo",
                "full_name": "owner/my-repo",
                "default_branch": "main",
                "private": True,
                "archived": True,
                "description": "Important project",
            }
        ]
        with patch.object(flow, "transport", return_value=raw_items):
            repos = flow.repositories({"access_token": "token123"}, None)
            self.assertEqual(len(repos), 1)
            self.assertTrue(repos[0]["private"])
            self.assertTrue(repos[0]["archived"])
            self.assertEqual(repos[0]["description"], "Important project")

    def test_accounts_create_branch_kwargs_compatibility(self):
        from github.accounts import AccountService
        svc = AccountService(MagicMock(), MagicMock())
        svc._getValidBundle = MagicMock(return_value={"access_token": "token123", "expiresAt": 9999999999})
        with patch("github.accounts.createBranch", return_value={"name": "v1.0"}) as mock_create:
            svc.createBranch("owner/repo", "v1.0", sourceBranch="main")
            mock_create.assert_called_with("token123", "owner/repo", "v1.0", "main", cancel=None)

            svc.createBranch("owner/repo", "v1.0", source_branch="develop")
            mock_create.assert_called_with("token123", "owner/repo", "v1.0", "develop", cancel=None)

    def test_turkish_filter_repositories(self):
        from github.repo_ops import filterRepositories
        repos = [
            {"name": "illede-roman", "full_name": "owner/illede-roman", "description": "Roman"},
            {"name": "isik-projesi", "full_name": "owner/isik-projesi", "description": "Proje"},
        ]
        # Turkish capital I with dot 'İ' matching lowercase 'i'
        matched1 = filterRepositories(repos, "İlle")
        self.assertEqual(len(matched1), 1)
        self.assertEqual(matched1[0]["name"], "illede-roman")

        # Turkish dotless 'ı' matching 'i' or vice versa
        matched2 = filterRepositories(repos, "ışık")
        self.assertEqual(len(matched2), 1)
        self.assertEqual(matched2[0]["name"], "isik-projesi")

    def test_git_ref_branch_name_validation(self):
        from github.repo_ops import isValidBranchName
        self.assertTrue(isValidBranchName("main"))
        self.assertTrue(isValidBranchName("feature/login"))
        self.assertTrue(isValidBranchName("v1.2.3"))

        self.assertFalse(isValidBranchName(""))
        self.assertFalse(isValidBranchName("feature..test"))
        self.assertFalse(isValidBranchName(".hidden"))
        self.assertFalse(isValidBranchName("test.lock"))
        self.assertFalse(isValidBranchName("/leading/slash"))
        self.assertFalse(isValidBranchName("trailing/slash/"))
        self.assertFalse(isValidBranchName("has space"))
        self.assertFalse(isValidBranchName("has~tilde"))
        self.assertFalse(isValidBranchName("has^caret"))
        self.assertFalse(isValidBranchName("has:colon"))
        self.assertFalse(isValidBranchName("has?question"))
        self.assertFalse(isValidBranchName("has*asterisk"))
        self.assertFalse(isValidBranchName("has[bracket"))

    def test_global_plugin_terminate_safe_when_tray_destroyed(self):
        import github
        plugin = github.GlobalPlugin()
        mock_dlg = MagicMock()
        plugin._dialog = mock_dlg
        with patch("gui.mainFrame", create=True) as mock_frame:
            mock_frame.sysTrayIcon = None
            plugin.terminate()
            mock_dlg.shutdown.assert_called_once()
            self.assertIsNone(plugin._dialog)

    @patch("github.pr_ops._build_opener")
    def test_create_pull_request_422_maps_to_pr_exists(self, mock_opener):
        from urllib.error import HTTPError
        err = HTTPError("url", 422, "Unprocessable Entity", {}, io.BytesIO(b'{"message": "Validation Failed"}'))
        mock_opener.return_value.open.side_effect = err
        with self.assertRaises(AuthError) as ctx:
            createPullRequest("token123", "owner/repo", "Title", "head", "base")
        self.assertEqual(ctx.exception.code, "pr_exists_or_invalid")

    @patch("github.release_ops._build_opener")
    def test_create_release_422_maps_to_tag_exists(self, mock_opener):
        from urllib.error import HTTPError
        from github.release_ops import createRelease
        err = HTTPError("url", 422, "Unprocessable Entity", {}, io.BytesIO(b'{"message": "Validation Failed"}'))
        mock_opener.return_value.open.side_effect = err
        with self.assertRaises(AuthError) as ctx:
            createRelease("token123", "owner/repo", "v1.0")
        self.assertEqual(ctx.exception.code, "release_tag_exists")

    @patch("github.search_ops._build_opener")
    def test_search_repositories_422_maps_to_invalid_query(self, mock_opener):
        from urllib.error import HTTPError
        err = HTTPError("url", 422, "Unprocessable Entity", {}, io.BytesIO(b'{"message": "Validation Failed"}'))
        mock_opener.return_value.open.side_effect = err
        with self.assertRaises(AuthError) as ctx:
            searchRepositories("token123", "invalid-syntax:")
        self.assertEqual(ctx.exception.code, "invalid_search_query")


if __name__ == "__main__":
    unittest.main()
