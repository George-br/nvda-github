# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for GitHub Notifications operations and dialog."""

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

from github.auth import AuthError
from github.notification_ops import (
    NotificationsDialog,
    apiUrlToWebUrl,
    fetchResource,
    getReasonLabel,
    getTypeLabel,
    listNotifications,
    markAllNotificationsRead,
    markNotificationRead,
)


class TestNotificationOpsAPI(unittest.TestCase):
    """Test API helper functions for notifications."""

    @patch("github.notification_ops._build_opener")
    def test_list_notifications_success(self, mock_opener):
        sample_data = [
            {
                "id": "12345",
                "unread": True,
                "reason": "mention",
                "updated_at": "2026-10-30T10:00:00Z",
                "repository": {
                    "full_name": "owner/repo",
                    "html_url": "https://github.com/owner/repo",
                },
                "subject": {
                    "title": "Bug found in parser",
                    "type": "Issue",
                    "url": "https://api.github.com/repos/owner/repo/issues/1",
                },
            }
        ]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        items = listNotifications("fake_token", all_notifications=False)
        self.assertEqual(len(items), 1)
        notif = items[0]
        self.assertEqual(notif["id"], "12345")
        self.assertTrue(notif["unread"])
        self.assertEqual(notif["reason"], "mention")
        self.assertEqual(notif["repository"], "owner/repo")
        self.assertEqual(notif["subject_title"], "Bug found in parser")
        self.assertEqual(notif["subject_type"], "Issue")
        self.assertEqual(notif["subject_url"], "https://api.github.com/repos/owner/repo/issues/1")

    @patch("github.notification_ops._build_opener")
    def test_list_notifications_auth_error(self, mock_opener):
        mock_opener.return_value.open.side_effect = urllib.error.HTTPError(
            "url", 401, "Unauthorized", {}, None
        )
        with self.assertRaises(AuthError) as ctx:
            listNotifications("bad_token")
        self.assertEqual(ctx.exception.code, "unauthorized")

    @patch("github.notification_ops._build_opener")
    def test_mark_notification_read_success(self, mock_opener):
        mock_response = MagicMock()
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = markNotificationRead("fake_token", "12345")
        self.assertTrue(res)
        req = mock_opener.return_value.open.call_args[0][0]
        self.assertEqual(req.get_method(), "PATCH")
        self.assertIn("12345", req.full_url)

    @patch("github.notification_ops._build_opener")
    def test_mark_all_notifications_read_success(self, mock_opener):
        mock_response = MagicMock()
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = markAllNotificationsRead("fake_token")
        self.assertTrue(res)
        req = mock_opener.return_value.open.call_args[0][0]
        self.assertEqual(req.get_method(), "PUT")
        self.assertEqual(req.full_url, "https://api.github.com/notifications")

    @patch("github.notification_ops._build_opener")
    def test_fetch_resource_success(self, mock_opener):
        sample_json = {"id": 1, "title": "Test Issue"}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_json).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = fetchResource("fake_token", "https://api.github.com/test")
        self.assertEqual(res, sample_json)

    @patch("github.notification_ops._build_opener")
    def test_fetch_resource_failure(self, mock_opener):
        mock_opener.return_value.open.side_effect = Exception("network fail")
        res = fetchResource("fake_token", "https://api.github.com/test")
        self.assertIsNone(res)

    @patch("github.notification_ops._build_opener")
    def test_fetch_resource_blocks_untrusted_host_and_http(self, mock_opener):
        with self.assertRaises(AuthError):
            fetchResource("secret_token", "https://evil.example.com/repos/a/b/issues/1")
        with self.assertRaises(AuthError):
            fetchResource("secret_token", "http://api.github.com/repos/a/b/issues/1")
        mock_opener.assert_not_called()

    def test_labels(self):
        self.assertNotEqual(getReasonLabel("mention"), "")
        self.assertNotEqual(getTypeLabel("Issue"), "")
        self.assertEqual(getReasonLabel("unknown_xyz"), "unknown_xyz")
        self.assertEqual(getTypeLabel("unknown_xyz"), "unknown_xyz")

    def test_api_url_to_web_url_targets_specific_resource(self):
        self.assertEqual(
            apiUrlToWebUrl("https://api.github.com/repos/owner/repo/issues/42", "Issue", "https://github.com/owner/repo"),
            "https://github.com/owner/repo/issues/42",
        )
        self.assertEqual(
            apiUrlToWebUrl("https://api.github.com/repos/owner/repo/pulls/17", "PullRequest", "https://github.com/owner/repo"),
            "https://github.com/owner/repo/pull/17",
        )
        self.assertEqual(
            apiUrlToWebUrl("https://api.github.com/repos/owner/repo/commits/abcdef1", "Commit", "https://github.com/owner/repo"),
            "https://github.com/owner/repo/commit/abcdef1",
        )
        self.assertEqual(
            apiUrlToWebUrl("https://api.github.com/repos/owner/repo/releases/99", "Release", "https://github.com/owner/repo"),
            "https://github.com/owner/repo/releases",
        )

    @patch("github.notification_ops._build_opener")
    def test_list_notifications_handles_null_repo_and_subject(self, mock_opener):
        sample_data = [{"id": "99", "unread": False, "reason": None, "updated_at": None, "repository": None, "subject": None}]
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(sample_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        items = listNotifications("fake_token")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "99")
        self.assertEqual(items[0]["repository"], "")


class TestNotificationsDialog(unittest.TestCase):
    """Test NotificationsDialog UI flow and modal dismissal."""

    def setUp(self):
        self.mock_service = MagicMock()
        self.mock_service.getAccessToken.return_value = "fake_token"
        self.mock_service.loadNotifications.return_value = [
            {
                "id": "1",
                "unread": True,
                "reason": "mention",
                "updated_at": "2026-10-30T10:00:00Z",
                "repository": "owner/repo",
                "subject_title": "Issue title",
                "subject_type": "Issue",
                "subject_url": "https://api.github.com/repos/owner/repo/issues/1",
                "html_url": "https://github.com/owner/repo",
            }
        ]

    def test_dialog_init_and_close(self):
        import wx
        dlg = NotificationsDialog(None, self.mock_service)
        self.assertIsNotNone(dlg.filter_choice)
        self.assertIsNotNone(dlg.notif_list)
        self.assertIsNotNone(dlg.open_btn)
        self.assertIsNotNone(dlg.mark_read_btn)
        self.assertIsNotNone(dlg.mark_all_btn)
        self.assertIsNotNone(dlg.web_btn)
        self.assertIsNotNone(dlg.close_btn)

        # Ensure close dismisses modal with ID_CANCEL
        with patch.object(dlg, "EndModal") as mock_end_modal:
            dlg._onClose(None)
            mock_end_modal.assert_called_once_with(wx.ID_CANCEL)

    def test_dialog_key_navigation_escape(self):
        import wx
        dlg = NotificationsDialog(None, self.mock_service)
        evt = MagicMock()
        evt.GetKeyCode.return_value = wx.WXK_ESCAPE
        evt.GetModifiers.return_value = 0

        with patch.object(dlg, "_onClose") as mock_close:
            dlg._onCharHook(evt)
            mock_close.assert_called_once()

    @patch("github.notification_ops._build_opener")
    def test_mark_notification_read_rejects_path_traversal_and_invalid_ids(self, mock_opener):
        for bad_id in ("", "   ", "../../repos/owner/repo", "123/456", "id?foo=1"):
            with self.assertRaises(AuthError) as ctx:
                markNotificationRead("fake_token", bad_id)
            self.assertEqual(ctx.exception.code, "invalid_response")
        mock_opener.assert_not_called()

    @patch("webbrowser.open")
    def test_api_url_to_web_url_and_open_web_block_unsafe_schemes_and_hosts(self, mock_wb):
        for unsafe in ("javascript:alert(1)", "file:///C:/Windows/win.ini", "https://evil.example.com/repo", "http://github.com/o/r"):
            self.assertEqual(apiUrlToWebUrl("", "Issue", unsafe), "")
            dlg = NotificationsDialog(None, self.mock_service)
            dlg._onNotificationsLoaded([
                {
                    "id": "1",
                    "unread": True,
                    "reason": "mention",
                    "updated_at": "2026-10-30",
                    "repository": "owner/repo",
                    "subject_title": "Test",
                    "subject_type": "Discussion",
                    "subject_url": "",
                    "repo_html_url": unsafe,
                    "html_url": unsafe,
                }
            ])
            dlg._onOpenWeb(None)
        mock_wb.assert_not_called()

    @patch("webbrowser.open")
    def test_post_close_callbacks_do_not_reopen_web_or_reload(self, mock_wb):
        dlg = NotificationsDialog(None, self.mock_service)
        dlg._onNotificationsLoaded(self.mock_service.loadNotifications.return_value)
        dlg.cancelAndClose()
        dlg.Destroy()
        self.mock_service.loadNotifications.reset_mock()
        dlg.loadNotifications()
        self.assertFalse(self.mock_service.loadNotifications.called)
        dlg._openIssueInAddon("owner/repo", "https://api.github.com/repos/owner/repo/issues/1")
        mock_wb.assert_not_called()

    def test_unread_state_column_and_open_marks_read_in_list(self):
        items = [
            {
                "id": "10",
                "unread": True,
                "reason": "mention",
                "updated_at": "2026-10-30T10:00:00Z",
                "repository": "owner/repo",
                "subject_title": "Unread Issue",
                "subject_type": "Commit",
                "subject_url": "",
                "html_url": "https://github.com/owner/repo/commit/abc",
            },
            {
                "id": "11",
                "unread": False,
                "reason": "author",
                "updated_at": "2026-10-30T10:00:00Z",
                "repository": "owner/repo",
                "subject_title": "Read Issue",
                "subject_type": "Commit",
                "subject_url": "",
                "html_url": "https://github.com/owner/repo/commit/def",
            },
        ]
        dlg = NotificationsDialog(None, self.mock_service)
        dlg._onNotificationsLoaded(items)
        self.assertEqual(dlg.notif_list._list_rows[0][1], "Unread")
        self.assertEqual(dlg.notif_list._list_rows[1][1], "Read")
        with patch("webbrowser.open"):
            dlg.notif_list.Select(0)
            dlg._onOpenNotification(None)
        self.assertEqual(dlg.notif_list._list_rows[0][1], "Read")

    @patch("github.notification_ops._build_opener")
    def test_fetch_resource_401_triggers_account_service_token_refresh(self, mock_opener):
        from github.accounts import AccountService
        settings = MagicMock()
        vault = MagicMock()
        flow = MagicMock()
        settings.getAccount.return_value = {"id": 1, "credentialId": "cred1"}
        vault.read.side_effect = [
            {"access_token": "expired_tok", "refresh_token": "ref_tok"},
            {"access_token": "expired_tok", "refresh_token": "ref_tok"},
        ]
        flow.refresh.return_value = {"access_token": "fresh_tok", "refresh_token": "ref_tok2"}

        ok_resp = MagicMock()
        ok_resp.read.return_value = b'{"number": 7, "title": "Refreshed Issue"}'
        ok_resp.__enter__.return_value = ok_resp

        mock_opener.return_value.open.side_effect = [
            urllib.error.HTTPError("https://api.github.com/repos/o/r/issues/7", 401, "Unauthorized", {}, None),
            ok_resp,
        ]
        svc = AccountService(settings, vault, flow=flow)
        data = svc.fetchNotificationResource("https://api.github.com/repos/o/r/issues/7")
        self.assertEqual(data["number"], 7)
        flow.refresh.assert_called_once()


if __name__ == "__main__":
    unittest.main()
