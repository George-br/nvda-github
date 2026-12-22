# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for viewer module."""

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
from github.viewer import FileViewerDialog, fetchFileContent


class TestViewerContent(unittest.TestCase):
    @patch("github.viewer._build_opener")
    def test_fetch_text_file(self, mock_opener):
        content = "print('Hello NVDA')\nLine 2\n".encode("utf-8")
        mock_response = MagicMock()
        mock_response.read.return_value = content
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        result = fetchFileContent("token123", "owner/repo", "main.py")
        self.assertFalse(result["is_binary"])
        self.assertEqual(result["text"], "print('Hello NVDA')\nLine 2\n")

    @patch("github.viewer._build_opener")
    def test_fetch_binary_file(self, mock_opener):
        # Binary data with null bytes
        content = b"\x00\x01\x02\x03\xff\xfe"
        mock_response = MagicMock()
        mock_response.read.return_value = content
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        result = fetchFileContent("token123", "owner/repo", "image.png")
        self.assertTrue(result["is_binary"])

    def test_invalid_repo_name(self):
        with self.assertRaises(AuthError) as ctx:
            fetchFileContent("token123", "invalid_repo_name", "main.py")
        self.assertEqual(ctx.exception.code, "invalid_response")


class TestViewerDialog(unittest.TestCase):
    def test_dialog_init(self):
        dialog = FileViewerDialog(None, "README.md", "owner/repo", "Test content")
        self.assertEqual(dialog.file_name, "README.md")
        self.assertEqual(dialog.content_text, "Test content")

    def test_modal_context_manager_close_no_double_destroy(self):
        """Closing modal FileViewerDialog inside 'with' block must EndModal cleanly without double Destroy."""
        with FileViewerDialog(None, "README.md", "owner/repo", "Test content") as dialog:
            dialog._onClose()
            self.assertTrue(getattr(dialog, "_modal_ended", False))
            self.assertFalse(getattr(dialog, "_destroyed", False))
        self.assertTrue(getattr(dialog, "_destroyed", False))


if __name__ == "__main__":
    unittest.main()
