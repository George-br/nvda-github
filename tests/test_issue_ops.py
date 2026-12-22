# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for GitHub Issues operations (listing, creating, comments, state changes, dialogs)."""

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
from github.issue_ops import (
    IssueDetailDialog,
    IssuesDialog,
    NewCommentDialog,
    NewIssueDialog,
    addIssueComment,
    createIssue,
    getIssueComments,
    listIssues,
    setIssueState,
    getIssueTemplates,
    _parse_issue_template,
)


class TestIssueOpsAPI(unittest.TestCase):
    """Test API helper functions for issues."""

    @patch("urllib.request.build_opener")
    def test_list_issues_filters_pull_requests(self, mock_opener_func):
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        sample_data = [
            {"number": 1, "title": "Real issue", "state": "open", "user": {"login": "user1"}, "comments": 2},
            {"number": 2, "title": "PR masquerading as issue", "pull_request": {}, "state": "open"},
            {"number": 3, "title": "Another issue", "state": "open", "user": {"login": "user2"}, "comments": 0},
        ]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_data).encode("utf-8")
        mock_opener.open.return_value.__enter__.return_value = mock_response

        issues = listIssues("fake_token", "owner/repo", state="open")
        self.assertEqual(len(issues), 2)
        self.assertEqual(issues[0]["number"], 1)
        self.assertEqual(issues[0]["title"], "Real issue")
        self.assertEqual(issues[1]["number"], 3)
        self.assertEqual(issues[1]["title"], "Another issue")

    @patch("urllib.request.build_opener")
    def test_list_issues_handles_deleted_user_and_paginates_past_prs(self, mock_opener_func):
        """listIssues must handle user=None without crashing and fetch next page if page 1 is full of PRs."""
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        page1 = [{"number": i, "title": f"PR {i}", "pull_request": {}, "state": "open"} for i in range(1, 101)]
        page2 = [{"number": 101, "title": "Ghost issue", "state": "open", "user": None, "body": None, "created_at": None}]

        resp1 = MagicMock()
        resp1.read.return_value = json.dumps(page1).encode("utf-8")
        resp2 = MagicMock()
        resp2.read.return_value = json.dumps(page2).encode("utf-8")

        cm1 = MagicMock()
        cm1.__enter__.return_value = resp1
        cm2 = MagicMock()
        cm2.__enter__.return_value = resp2
        mock_opener.open.side_effect = [cm1, cm2]

        issues = listIssues("fake_token", "owner/repo", state="open")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["number"], 101)
        self.assertEqual(issues[0]["user"], "")
        self.assertEqual(issues[0]["body"], "")

    def test_invalid_repo_name(self):
        with self.assertRaises(AuthError):
            listIssues("token", "invalid..repo")
        with self.assertRaises(AuthError):
            getIssueComments("token", "invalid", 1)
        with self.assertRaises(AuthError):
            createIssue("token", "bad/repo/extra", "Title")
        with self.assertRaises(AuthError):
            addIssueComment("token", "../bad", 1, "body")

    @patch("urllib.request.build_opener")
    def test_get_issue_comments(self, mock_opener_func):
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        sample_comments = [
            {"id": 101, "user": {"login": "commenter1"}, "body": "Great bug report!", "created_at": "2026-10-30T09:00:00Z"}
        ]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_comments).encode("utf-8")
        mock_opener.open.return_value.__enter__.return_value = mock_response

        comments = getIssueComments("fake_token", "owner/repo", 1)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["user"], "commenter1")
        self.assertEqual(comments[0]["body"], "Great bug report!")

    @patch("urllib.request.build_opener")
    def test_create_issue_success(self, mock_opener_func):
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"number": 42, "title": "New Bug"}).encode("utf-8")
        mock_opener.open.return_value.__enter__.return_value = mock_response

        res = createIssue("fake_token", "owner/repo", "New Bug", "Bug details")
        self.assertEqual(res["number"], 42)

    def test_create_issue_empty_title_raises(self):
        with self.assertRaises(AuthError):
            createIssue("token", "owner/repo", "   ")

    @patch("urllib.request.build_opener")
    def test_add_comment_success(self, mock_opener_func):
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"id": 201, "body": "New comment"}).encode("utf-8")
        mock_opener.open.return_value.__enter__.return_value = mock_response

        res = addIssueComment("fake_token", "owner/repo", 42, "New comment")
        self.assertEqual(res["id"], 201)

    @patch("urllib.request.build_opener")
    def test_set_issue_state(self, mock_opener_func):
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"number": 42, "state": "closed"}).encode("utf-8")
        mock_opener.open.return_value.__enter__.return_value = mock_response

        res = setIssueState("fake_token", "owner/repo", 42, "closed")
        self.assertEqual(res["state"], "closed")


class TestIssueDialogs(unittest.TestCase):
    """Test dialog initialization and event handling for issues."""

    def test_new_issue_dialog(self):
        dlg = NewIssueDialog(None, "owner/repo")
        self.assertIn("owner/repo", dlg.GetTitle())
        dlg.title_ctrl.GetValue = lambda: "Test Issue"
        dlg.body_ctrl.GetValue = lambda: "Test Body"
        data = dlg.getData()
        self.assertEqual(data["title"], "Test Issue")
        self.assertEqual(data["body"], "Test Body")

    def test_new_comment_dialog(self):
        dlg = NewCommentDialog(None, "Bug #1")
        self.assertIn("Bug #1", dlg.GetTitle())
        dlg.comment_ctrl.GetValue = lambda: "Test comment text"
        self.assertEqual(dlg.getCommentText(), "Test comment text")

    def test_issue_detail_dialog_text_rendering(self):
        issue = {
            "number": 5,
            "title": "Fix navbar",
            "state": "open",
            "user": "designer1",
            "created_at": "2026-10-30",
            "body": "Navbar is misaligned.",
        }
        comments = [
            {"id": 1, "user": "dev1", "created_at": "2026-10-30", "body": "I can reproduce this."}
        ]
        dlg = IssueDetailDialog(None, issue, comments, None, None)
        text = dlg._buildFullText(issue, comments)
        self.assertIn("#5: Fix navbar", text)
        self.assertIn("Navbar is misaligned.", text)
        self.assertIn("dev1", text)
        self.assertIn("I can reproduce this.", text)

    def test_issues_dialog_toggle_state_and_copy_link(self):
        service = MagicMock()
        dlg = IssuesDialog(None, "owner/repo", service)
        self.assertTrue(hasattr(dlg, "toggle_state_btn"))
        self.assertFalse(dlg.toggle_state_btn._enabled)

        # Load dummy issues
        issues = [
            {"number": 1, "title": "Open Issue", "state": "open", "html_url": "https://github.com/owner/repo/issues/1"},
            {"number": 2, "title": "Closed Issue", "state": "closed", "html_url": "https://github.com/owner/repo/issues/2"},
        ]
        dlg._onIssuesLoaded(issues)
        dlg.issues_list.GetFirstSelected = lambda: 0
        dlg._onItemSelected()

        self.assertTrue(dlg.toggle_state_btn._enabled)
        self.assertIn("Close", dlg.toggle_state_btn.GetLabel())

        # Toggle state
        with patch("threading.Thread") as mock_thread:
            dlg._onToggleState()
            mock_thread.assert_called()

        # Copy issue link
        with patch("wx.TheClipboard.Open", return_value=True), patch("wx.TheClipboard.SetData") as mock_set, patch("wx.TheClipboard.Close"):
            dlg._copyIssueLink(issues[0])
            mock_set.assert_called()

        # Context menu
        with patch.object(dlg, "PopupMenu") as mock_popup:
            dlg._onContextMenu(None)
            mock_popup.assert_called()

        dlg.cancelAndClose()
        dlg.Destroy()

    def test_issues_dialog_init(self):
        service = MagicMock()
        service.loadIssues.return_value = []
        dlg = IssuesDialog(None, "owner/repo", service)
        self.assertIn("owner/repo", dlg.GetTitle())
        self.assertEqual(dlg.filter_choice.GetSelection(), 0)

    def test_issues_dialog_close_button_ends_modal(self):
        service = MagicMock()
        service.loadIssues.return_value = []
        dlg = IssuesDialog(None, "owner/repo", service)
        dlg._onClose()
        self.assertTrue(getattr(dlg, "_modal_ended", False))

    def test_issue_detail_dialog_close_ends_modal(self):
        issue = {"number": 1, "title": "Bug", "user": "u", "comments": 0, "body": ""}
        dlg = IssueDetailDialog(None, issue, [], None, None)
        dlg._onClose()
        self.assertTrue(getattr(dlg, "_modal_ended", False))

    def test_issues_dialog_load_issues_calls_service(self):
        service = MagicMock()
        service.loadIssues.return_value = [{"number": 1, "title": "Test", "user": "u", "comments": 0, "created_at": "2026-10-30"}]
        dlg = IssuesDialog(None, "owner/repo", service)
        dlg.loadIssues()
        service.loadIssues.assert_called_with("owner/repo", state="open")

    def test_issues_dialog_state_column_post_close_guard_and_detailed_auth_error(self):
        service = MagicMock()
        service.loadIssues.return_value = []
        dlg = IssuesDialog(None, "owner/repo", service)
        dlg._onIssuesLoaded([
            {"number": 1, "state": "open", "title": "Open bug", "user": "u1", "comments": 2, "created_at": "2026-10-30"},
            {"number": 2, "state": "closed", "title": "Fixed bug", "user": "u2", "comments": 0, "created_at": "2026-10-29"},
        ])
        self.assertEqual(dlg.issues_list._list_rows[0][1], "Open")
        self.assertEqual(dlg.issues_list._list_rows[1][1], "Closed")

        with patch("ui.message") as mock_msg:
            dlg._onIssuesError(AuthError("limited"))
            self.assertIn("temporarily limited", mock_msg.call_args[0][0])

        dlg.cancelAndClose()
        dlg.Destroy()
        service.loadIssues.reset_mock()
        dlg.loadIssues()
        self.assertFalse(service.loadIssues.called)


class TestAccountServiceIssues(unittest.TestCase):
    """Test AccountService issues delegation."""

    @patch("github.accounts.listIssues")
    def test_account_service_load_issues(self, mock_list):
        from github.accounts import AccountService
        settings = MagicMock()
        vault = MagicMock()
        settings.getAccount.return_value = {"id": 123, "credentialId": "cred1"}
        vault.read.return_value = {"access_token": "token_abc"}
        service = AccountService(settings, vault)
        service.restore = MagicMock(return_value={"id": 123})

        mock_list.return_value = [{"number": 1, "title": "Issue 1"}]
        result = service.loadIssues("owner/repo", state="open")
        self.assertEqual(len(result), 1)
        mock_list.assert_called_with("token_abc", "owner/repo", state="open", cancel=None)

    @patch("github.accounts.createIssue")
    def test_account_service_create_issue(self, mock_create):
        from github.accounts import AccountService
        settings = MagicMock()
        vault = MagicMock()
        settings.getAccount.return_value = {"id": 123, "credentialId": "cred1"}
        vault.read.return_value = {"access_token": "token_abc"}
        service = AccountService(settings, vault)
        service.restore = MagicMock(return_value={"id": 123})

        mock_create.return_value = {"number": 99, "title": "New issue"}
        res = service.createIssue("owner/repo", "New issue", "body")
        self.assertEqual(res["number"], 99)
        mock_create.assert_called_with("token_abc", "owner/repo", "New issue", body="body", cancel=None)



class TestIssueTemplates(unittest.TestCase):
    """Test issue template parsing, API fetching, and NewIssueDialog template selection."""

    def test_parse_markdown_template_with_frontmatter(self):
        raw = """---
name: Bug Report
about: File a bug
title: "[BUG]: "
---
### Steps to reproduce
### Expected
"""
        tmpl = _parse_issue_template("bug.md", raw)
        self.assertEqual(tmpl["name"], "Bug Report")
        self.assertEqual(tmpl["about"], "File a bug")
        self.assertEqual(tmpl["title"], "[BUG]: ")
        self.assertIn("### Steps to reproduce", tmpl["body"])

    def test_parse_yaml_issue_form(self):
        raw = """name: Feature Request
description: Suggest an idea
title: "[FEATURE]: "
body:
  - type: markdown
    attributes:
      value: Thank you for suggesting a feature!
  - type: textarea
    attributes:
      label: Problem Statement
  - type: checkboxes
    attributes:
      label: Agreements
      options:
        - label: I searched existing issues
"""
        tmpl = _parse_issue_template("feature.yml", raw)
        self.assertEqual(tmpl["name"], "Feature Request")
        self.assertEqual(tmpl["about"], "Suggest an idea")
        self.assertEqual(tmpl["title"], "[FEATURE]: ")
        self.assertIn("Thank you for suggesting", tmpl["body"])
        self.assertIn("### Problem Statement", tmpl["body"])
        self.assertIn("- [ ] I searched existing issues", tmpl["body"])

    @patch("urllib.request.build_opener")
    def test_get_issue_templates_fetches_directory(self, mock_opener_func):
        mock_opener = MagicMock()
        mock_opener_func.return_value = mock_opener

        dir_listing = [
            {"name": "bug.md", "type": "file", "path": ".github/ISSUE_TEMPLATE/bug.md"},
            {"name": "config.yml", "type": "file", "path": ".github/ISSUE_TEMPLATE/config.yml"},
        ]
        file_content = "---\nname: Bug Report\n---\n### Describe bug".encode("utf-8")

        resp_dir = MagicMock()
        resp_dir.read.return_value = json.dumps(dir_listing).encode("utf-8")
        resp_file = MagicMock()
        resp_file.read.return_value = file_content

        mock_opener.open.side_effect = [
            MagicMock(__enter__=MagicMock(return_value=resp_dir)),
            MagicMock(__enter__=MagicMock(return_value=resp_file)),
        ]

        tmpls = getIssueTemplates("fake_token", "owner/repo")
        self.assertEqual(len(tmpls), 1)
        self.assertEqual(tmpls[0]["name"], "Bug Report")
        self.assertIn("### Describe bug", tmpls[0]["body"])

    def test_new_issue_dialog_template_selection(self):
        sample_tmpls = [
            {"name": "Bug Report", "title": "[BUG]: ", "body": "### Steps to reproduce\n1. Open app"},
            {"name": "Feature Request", "title": "[FEAT]: ", "body": "### Desired feature"},
        ]
        dlg = NewIssueDialog(None, "owner/repo", templates=sample_tmpls)
        # Verify template choice items
        self.assertEqual(dlg.template_choice.GetCount(), 3)
        self.assertEqual(dlg.template_choice.GetString(0), "Blank / Default form")
        self.assertEqual(dlg.template_choice.GetString(1), "Bug Report")
        self.assertEqual(dlg.template_choice.GetString(2), "Feature Request")

        # Select Bug Report
        dlg.template_choice.SetSelection(1)
        dlg._onTemplateChanged(None)
        self.assertEqual(dlg.title_ctrl.GetValue(), "[BUG]: ")
        self.assertEqual(dlg.body_ctrl.GetValue(), "### Steps to reproduce\n1. Open app")

        # Select Feature Request
        dlg.template_choice.SetSelection(2)
        dlg._onTemplateChanged(None)
        self.assertEqual(dlg.body_ctrl.GetValue(), "### Desired feature")

        data = dlg.getData()
        self.assertEqual(data["title"], "[BUG]:")
        self.assertEqual(data["body"], "### Desired feature")

        dlg.cancelAndClose()
        dlg.Destroy()


    def test_new_issue_dialog_add_file_attaches_collapsible_markdown(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as tf:
            tf.write("DEBUG: Traceback info\nERROR: Crash at line 42")
            temp_path = tf.name

        try:
            dlg = NewIssueDialog(None, "owner/repo")
            dlg.body_ctrl.SetValue("I encountered a bug.")

            with patch("ui.message") as mock_msg:
                dlg._onAddFile(filePath=temp_path)
                mock_msg.assert_called()

            val = dlg.body_ctrl.GetValue()
            self.assertIn("I encountered a bug.", val)
            self.assertIn("<details>", val)
            self.assertIn(f"<summary>Attachment: {os.path.basename(temp_path)}</summary>", val)
            self.assertIn("```log", val)
            self.assertIn("ERROR: Crash at line 42", val)
            self.assertIn("</details>", val)

            dlg.cancelAndClose()
            dlg.Destroy()
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    @patch("wx.MessageBox")
    def test_new_issue_dialog_add_file_rejects_oversized(self, mock_msgbox):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
            tf.write("Some text")
            temp_path = tf.name

        try:
            dlg = NewIssueDialog(None, "owner/repo")
            with patch("os.path.getsize", return_value=2 * 1024 * 1024):
                dlg._onAddFile(filePath=temp_path)

            mock_msgbox.assert_called()
            self.assertEqual(dlg.body_ctrl.GetValue(), "")
            dlg.cancelAndClose()
            dlg.Destroy()
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)


class TestAccountServiceTemplates(unittest.TestCase):
    """Test AccountService templates delegation."""

    @patch("github.accounts.getIssueTemplates")
    def test_account_service_get_issue_templates(self, mock_get):
        from github.accounts import AccountService
        settings = MagicMock()
        vault = MagicMock()
        settings.getAccount.return_value = {"id": 123, "credentialId": "cred1"}
        vault.read.return_value = {"access_token": "token_abc"}
        service = AccountService(settings, vault)
        service.restore = MagicMock(return_value={"id": 123})

        mock_get.return_value = [{"name": "Bug"}]
        res = service.getIssueTemplates("owner/repo")
        self.assertEqual(len(res), 1)
        mock_get.assert_called_with("token_abc", "owner/repo", cancel=None)


if __name__ == "__main__":

    unittest.main()
