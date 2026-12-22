# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for file operations (create, upload, delete, sha lookup)."""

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
from github.file_ops import (
    DeleteConfirmDialog,
    NewFileDialog,
    UploadConfirmDialog,
    UploadFolderConfirmDialog,
    createOrUpdateFile,
    deleteFile,
    getFileSha,
)


class TestFileOpsAPI(unittest.TestCase):
    @patch("github.file_ops._build_opener")
    def test_create_file(self, mock_opener):
        response_data = {"content": {"name": "test.txt", "path": "test.txt"}}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = createOrUpdateFile(
            token="token123",
            full_name="owner/repo",
            file_path="docs/test.txt",
            content_bytes=b"Hello GitHub",
            commit_message="Add test.txt",
        )
        self.assertEqual(res, response_data)

        # Verify PUT request
        req = mock_opener.return_value.open.call_args[0][0]
        self.assertEqual(req.get_method(), "PUT")
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["message"], "Add test.txt")
        self.assertEqual(payload["content"], "SGVsbG8gR2l0SHVi")  # Base64 for "Hello GitHub"

    @patch("github.file_ops._build_opener")
    def test_update_file_with_sha(self, mock_opener):
        response_data = {"commit": {"sha": "new_commit_sha"}}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = createOrUpdateFile(
            token="token123",
            full_name="owner/repo",
            file_path="README.md",
            content_bytes=b"# Updated README",
            commit_message="Update README",
            sha="existing_blob_sha",
        )
        self.assertEqual(res, response_data)

        req = mock_opener.return_value.open.call_args[0][0]
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["sha"], "existing_blob_sha")

    @patch("github.file_ops._build_opener")
    def test_delete_file(self, mock_opener):
        response_data = {"commit": {"sha": "delete_commit_sha"}}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        res = deleteFile(
            token="token123",
            full_name="owner/repo",
            file_path="old.txt",
            sha="blob_sha_123",
            commit_message="Remove old.txt",
        )
        self.assertEqual(res, response_data)

        req = mock_opener.return_value.open.call_args[0][0]
        self.assertEqual(req.get_method(), "DELETE")
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["sha"], "blob_sha_123")

    @patch("github.file_ops._build_opener")
    def test_get_file_sha(self, mock_opener):
        response_data = {"name": "sample.py", "sha": "sample_sha_xyz"}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        sha = getFileSha("token123", "owner/repo", "sample.py")
        self.assertEqual(sha, "sample_sha_xyz")

    def test_invalid_repo(self):
        with self.assertRaises(AuthError):
            createOrUpdateFile("tok", "bad/repo/name", "f.txt", b"", "msg")
    @patch("github.file_ops._build_opener")
    def test_get_raw_file_content(self, mock_opener):
        from github.file_ops import getRawFileContent
        mock_resp = MagicMock()
        mock_resp.read.return_value = b"binary or text data"
        mock_opener.return_value.open.return_value.__enter__.return_value = mock_resp

        data = getRawFileContent("token123", "owner/repo", "doc/readme.html")
        self.assertEqual(data, b"binary or text data")


    @patch("github.file_ops._build_opener")
    def test_create_file_http_422_maps_to_conflict(self, mock_opener):
        import io
        import urllib.error
        body = io.BytesIO(b'{"message": "Invalid request. \\"sha\\" wasn\'t supplied."}')
        mock_opener.return_value.open.side_effect = urllib.error.HTTPError(
            "https://api.github.com/repos/owner/repo/contents/README.md", 422, "Unprocessable Entity", {}, body
        )
        with self.assertRaises(AuthError) as ctx:
            createOrUpdateFile("tok", "owner/repo", "README.md", b"text", "msg")
        self.assertEqual(ctx.exception.code, "conflict")

    @patch("github.file_ops._build_opener")
    def test_delete_file_http_422_maps_to_conflict(self, mock_opener):
        import io
        import urllib.error
        body = io.BytesIO(b'{"message": "README.md does not match sha"}')
        mock_opener.return_value.open.side_effect = urllib.error.HTTPError(
            "https://api.github.com/repos/owner/repo/contents/README.md", 422, "Unprocessable Entity", {}, body
        )
        with self.assertRaises(AuthError) as ctx:
            deleteFile("tok", "owner/repo", "README.md", "stale_sha", "del")
        self.assertEqual(ctx.exception.code, "conflict")

    @patch("github.file_ops._build_opener")
    def test_get_file_sha_http_403_too_large_maps_to_file_too_large(self, mock_opener):
        import io
        import urllib.error
        body = io.BytesIO(b'{"errors": [{"code": "too_large"}]}')
        mock_opener.return_value.open.side_effect = urllib.error.HTTPError(
            "https://api.github.com/repos/owner/repo/contents/big.bin", 403, "Forbidden", {}, body
        )
        with self.assertRaises(AuthError) as ctx:
            getFileSha("tok", "owner/repo", "big.bin")
        self.assertEqual(ctx.exception.code, "file_too_large")


class TestFileOpsDialogs(unittest.TestCase):
    def test_dialog_instances(self):
        new_dlg = NewFileDialog(None, "owner/repo", "docs")
        self.assertEqual(new_dlg.current_dir, "docs")

        upload_dlg = UploadConfirmDialog(None, "pic.png", "owner/repo", "assets")
        self.assertEqual(upload_dlg.filename, "pic.png")

        upload_batch_dlg = UploadConfirmDialog(None, "pic.png", "owner/repo", "assets", file_count=3)
        self.assertEqual(upload_batch_dlg.file_count, 3)
        self.assertEqual(upload_batch_dlg.getCommitMessage(), "Upload 3 files")

        from github.file_ops import UploadFolderConfirmDialog
        folder_dlg = UploadFolderConfirmDialog(None, "projem", 12, "owner/repo", "src")
        self.assertEqual(folder_dlg.folder_name, "projem")
        self.assertEqual(folder_dlg.file_count, 12)
        self.assertEqual(folder_dlg.getCommitMessage(), "Upload folder projem")

        del_dlg = DeleteConfirmDialog(None, "temp.log", "owner/repo")
        self.assertEqual(del_dlg.filename, "temp.log")
        from github.file_ops import RenameMoveDialog
        rename_dlg = RenameMoveDialog(None, "notes.txt", "owner/repo")
        self.assertEqual(rename_dlg.old_path, "notes.txt")
        rename_dlg.path_ctrl.SetValue("sub/notes.txt")
        rename_dlg._onPathChanged(MagicMock())
        self.assertIn("Move notes.txt to sub/notes.txt", rename_dlg.msg_ctrl.GetValue())
        rename_dlg.path_ctrl.SetValue("renamed.txt")
        rename_dlg._onPathChanged(MagicMock())
        self.assertIn("Rename notes.txt to renamed.txt", rename_dlg.msg_ctrl.GetValue())
        res_path, res_msg = rename_dlg.getResult()
        self.assertEqual(res_path, "renamed.txt")

        # Folder rename/move instance and validation
        folder_rename_dlg = RenameMoveDialog(None, "addon", "owner/repo", is_folder=True)
        self.assertEqual(folder_rename_dlg.old_path, "addon")
        self.assertTrue(folder_rename_dlg.is_folder)
        self.assertIn("Folder", folder_rename_dlg.GetTitle())
        folder_rename_dlg.path_ctrl.SetValue("src/addon")
        folder_rename_dlg._onPathChanged(MagicMock())
        self.assertIn("Move addon to src/addon", folder_rename_dlg.msg_ctrl.GetValue())

        # Guard: moving folder into itself
        import wx
        folder_rename_dlg.path_ctrl.SetValue("addon/sub")
        with patch.object(wx, "MessageBox") as mock_box:
            folder_rename_dlg._onOk(None)
            mock_box.assert_called()

        # CopyDialog: file and folder copying tests
        from github.file_ops import CopyDialog
        copy_dlg = CopyDialog(None, "notes.txt", "owner/repo")
        self.assertEqual(copy_dlg.old_path, "notes.txt")
        self.assertFalse(copy_dlg.is_folder)
        self.assertIn("Copy File", copy_dlg.GetTitle())
        copy_dlg.path_ctrl.SetValue("sub/notes.txt")
        copy_dlg._onPathChanged(MagicMock())
        self.assertIn("Copy notes.txt to sub/notes.txt", copy_dlg.msg_ctrl.GetValue())

        # Trailing slash auto-appends filename for files
        copy_dlg.path_ctrl.SetValue("addon/")
        self.assertEqual(copy_dlg._cleanPath(), "addon/notes.txt")
        res_copy_path, res_copy_msg = copy_dlg.getResult()
        self.assertEqual(res_copy_path, "addon/notes.txt")

        # Guard: identical destination path
        copy_dlg.path_ctrl.SetValue("notes.txt")
        with patch.object(wx, "MessageBox") as mock_box:
            copy_dlg._onOk(None)
            mock_box.assert_called()

        # Folder copy instance and guards
        folder_copy_dlg = CopyDialog(None, "doc", "owner/repo", is_folder=True)
        self.assertEqual(folder_copy_dlg.old_path, "doc")
        self.assertTrue(folder_copy_dlg.is_folder)
        self.assertIn("Copy Folder", folder_copy_dlg.GetTitle())
        folder_copy_dlg.path_ctrl.SetValue("addon/doc")
        folder_copy_dlg._onPathChanged(MagicMock())
        self.assertIn("Copy folder doc to addon/doc", folder_copy_dlg.msg_ctrl.GetValue())

        # Guard: copying folder into itself or its subfolder
        folder_copy_dlg.path_ctrl.SetValue("doc/sub")
        with patch.object(wx, "MessageBox") as mock_box:
            folder_copy_dlg._onOk(None)
            mock_box.assert_called()


    def test_new_file_dialog_rejects_dot_dotdot_and_existing_names(self):
        import wx
        dlg = NewFileDialog(None, "owner/repo", "", existing_names={"README.md"})
        with patch.object(wx, "MessageBox") as mock_box, patch.object(dlg, "EndModal") as mock_end:
            for invalid_name in (".", "..", "README.md"):
                dlg.name_ctrl.SetValue(invalid_name)
                dlg._onSave(None)
            mock_end.assert_not_called()
            self.assertEqual(mock_box.call_count, 3)

    def test_upload_folder_dialog_interactive_progress_and_completion(self):
        import ui
        import wx
        mock_service = MagicMock()
        files = [("/local/file1.txt", "file1.txt"), ("/local/file2.txt", "file2.txt")]
        folder_dlg = UploadFolderConfirmDialog(
            None, "projem", 2, "owner/repo", "src", files_to_upload=files, service=mock_service
        )
        self.assertFalse(folder_dlg._is_uploading)
        self.assertEqual(folder_dlg.gauge.GetRange(), 2)

        # Progress simulation
        folder_dlg._onWorkerProgress(1, 2, "Uploading 1 of 2")
        self.assertEqual(folder_dlg.gauge.GetValue(), 1)
        self.assertEqual(folder_dlg.status_label._label, "Uploading 1 of 2")

        # Success completion
        with patch.object(folder_dlg, "EndModal") as mock_end:
            folder_dlg._onWorkerSuccess("src/projem")
            self.assertTrue(folder_dlg._is_completed)
            self.assertEqual(folder_dlg.gauge.GetValue(), 2)
            self.assertIn("Upload complete", folder_dlg.status_label._label)
            self.assertIn("src/projem", folder_dlg.status_label._label)
            self.assertEqual(folder_dlg.cancel_btn._label, "&Close")

            # Closing completed dialog returns ID_OK
            folder_dlg._onCancel(None)
            mock_end.assert_called_with(wx.ID_OK)

    def test_upload_folder_dialog_cancellation(self):
        import wx
        mock_service = MagicMock()
        files = [("/local/file1.txt", "file1.txt")]
        folder_dlg = UploadFolderConfirmDialog(
            None, "projem", 1, "owner/repo", "", files_to_upload=files, service=mock_service
        )
        folder_dlg._is_uploading = True
        folder_dlg._onCancel(None)
        self.assertTrue(folder_dlg.cancel_event.is_set())

        folder_dlg._onWorkerCancelled()
        self.assertTrue(folder_dlg._is_cancelled)
        self.assertIn("Upload cancelled", folder_dlg.status_label._label)
        self.assertEqual(folder_dlg.cancel_btn._label, "&Close")

        with patch.object(folder_dlg, "EndModal") as mock_end:
            folder_dlg._onCancel(None)
            mock_end.assert_called_with(wx.ID_CANCEL)

    def test_upload_file_dialog_interactive_progress_and_completion(self):
        import wx
        mock_service = MagicMock()
        paths = ["/local/a.txt", "/local/b.txt"]
        dlg = UploadConfirmDialog(
            None, "a.txt", "owner/repo", current_dir="docs", file_count=2, local_paths=paths, service=mock_service
        )
        dlg._onWorkerProgress(1, 2, "Uploading file 1 of 2")
        self.assertEqual(dlg.gauge.GetValue(), 1)

        with patch.object(dlg, "EndModal") as mock_end:
            dlg._onWorkerSuccess()
            self.assertTrue(dlg._is_completed)
            self.assertIn("Upload complete", dlg.status_label._label)
            self.assertIn("docs", dlg.status_label._label)
            self.assertEqual(dlg.cancel_btn._label, "&Close")

            dlg._onCancel(None)
            mock_end.assert_called_with(wx.ID_OK)


if __name__ == "__main__":
    unittest.main()
