# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for downloader module and accounts integration."""

import io
import os
import sys
import tempfile
import unittest
import urllib.request
from unittest.mock import MagicMock, patch

# Add globalPlugins to sys.path
ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from github.auth import AuthError
from github.downloader import (
    ALLOWED_REDIRECT_DOMAINS,
    _SafeRedirectHandler,
    computeReleaseAssetSha256,
    downloadFile,
    downloadFolderAsZip,
    downloadReleaseAsset,
    downloadRepositoryZip,
)


class TestDownloaderSecurity(unittest.TestCase):
    def test_redirect_handler_allowed_domain(self):
        handler = _SafeRedirectHandler()
        req = urllib.request.Request("https://api.github.com/repos/user/repo/zipball", headers={"Authorization": "Bearer 12345"})
        # Redirect to codeload
        new_req = handler.redirect_request(req, None, 302, "Found", {}, "https://codeload.github.com/user/repo/legacy.zip")
        self.assertIsNotNone(new_req)
        # Authorization header should be dropped on redirect away from api.github.com
        self.assertNotIn("Authorization", new_req.headers)

        # Redirect to release-assets.githubusercontent.com
        asset_req = handler.redirect_request(
            req, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/github-production-release-asset/pkg.nvda-addon"
        )
        self.assertIsNotNone(asset_req)
        self.assertNotIn("Authorization", asset_req.headers)

    def test_redirect_handler_blocked_domain(self):
        handler = _SafeRedirectHandler()
        req = urllib.request.Request("https://api.github.com/repos/user/repo/zipball", headers={"Authorization": "Bearer 12345"})
        # Redirect to untrusted domain
        new_req = handler.redirect_request(req, None, 302, "Found", {}, "https://evil.com/payload.zip")
        self.assertIsNone(new_req)

    def test_redirect_handler_blocked_http(self):
        handler = _SafeRedirectHandler()
        req = urllib.request.Request("https://api.github.com/repos/user/repo/zipball", headers={"Authorization": "Bearer 12345"})
        # Insecure HTTP
        new_req = handler.redirect_request(req, None, 302, "Found", {}, "http://codeload.github.com/user/repo/legacy.zip")
        self.assertIsNone(new_req)

    def test_invalid_repo_name(self):
        with self.assertRaises(AuthError) as ctx:
            downloadRepositoryZip("fake_token", "invalid/repo/name", "dummy.zip")
        self.assertEqual(ctx.exception.code, "invalid_response")

        with self.assertRaises(AuthError) as ctx:
            downloadFile("fake_token", "invalid/repo/name", "file.txt", "dummy.txt")
        self.assertEqual(ctx.exception.code, "invalid_response")


class TestFileDownload(unittest.TestCase):
    @patch("github.downloader._build_opener")
    def test_download_file_success(self, mock_opener):
        dummy_content = b"print('Hello, world!')\n"
        mock_response = MagicMock()
        mock_response.read.side_effect = [dummy_content, b""]
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "test.py")
            result = downloadFile("token123", "owner/repo", "src/test.py", target)
            self.assertEqual(result, target)
            self.assertTrue(os.path.exists(target))
            with open(target, "rb") as f:
                self.assertEqual(f.read(), dummy_content)


class TestRepositoryDownload(unittest.TestCase):
    @patch("github.downloader._build_opener")
    def test_download_repo_zip_success(self, mock_opener):
        dummy_zip_data = b"PK\x03\x04mock_zip_content"
        mock_response = MagicMock()
        mock_response.read.side_effect = [dummy_zip_data, b""]
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "repo.zip")
            result = downloadRepositoryZip("token123", "owner/repo", target)
            self.assertEqual(result, target)
            self.assertTrue(os.path.exists(target))
            with open(target, "rb") as f:
                self.assertEqual(f.read(), dummy_zip_data)


class TestFolderDownload(unittest.TestCase):
    @patch("github.downloader._build_opener")
    def test_download_folder_as_zip(self, mock_opener):
        mock_flow = MagicMock()
        mock_flow.directoryContents.side_effect = [
            # First call for "docs": returns 1 subfolder "sub" and 1 file "a.txt"
            [
                {"name": "sub", "path": "docs/sub", "type": "dir"},
                {"name": "a.txt", "path": "docs/a.txt", "type": "file"},
            ],
            # Second call for "docs/sub": returns 1 file "b.txt"
            [
                {"name": "b.txt", "path": "docs/sub/b.txt", "type": "file"},
            ],
        ]

        mock_response_a = MagicMock()
        mock_response_a.read.side_effect = [b"Content of A", b""]
        mock_response_a.__enter__.return_value = mock_response_a

        mock_response_b = MagicMock()
        mock_response_b.read.side_effect = [b"Content of B", b""]
        mock_response_b.__enter__.return_value = mock_response_b

        mock_opener.return_value.open.side_effect = [mock_response_a, mock_response_b]

        bundle = {"access_token": "token_xyz"}

        with tempfile.TemporaryDirectory() as tmpdir:
            import zipfile
            target_zip = os.path.join(tmpdir, "folder.zip")
            result = downloadFolderAsZip(mock_flow, bundle, "owner/repo", "docs", target_zip)
            self.assertEqual(result, target_zip)
            self.assertTrue(os.path.exists(target_zip))

            # Inspect zip contents
            with zipfile.ZipFile(target_zip, "r") as zf:
                namelist = zf.namelist()
                self.assertIn("a.txt", namelist)
                self.assertIn("sub/b.txt", namelist)
                self.assertEqual(zf.read("a.txt"), b"Content of A")
                self.assertEqual(zf.read("sub/b.txt"), b"Content of B")


class TestReleaseAssetDownload(unittest.TestCase):
    @patch("github.downloader._build_opener")
    def test_download_release_asset_uses_authenticated_api_endpoint_and_atomic_write(self, mock_opener):
        mock_response = MagicMock()
        mock_response.read.side_effect = [b"NVDA_ADDON_BINARY", b""]
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "pkg.nvda-addon")
            result = downloadReleaseAsset("secret_tok", "owner/private-repo", 987, target)
            self.assertEqual(result, target)
            with open(target, "rb") as f:
                self.assertEqual(f.read(), b"NVDA_ADDON_BINARY")

            req = mock_opener.return_value.open.call_args[0][0]
            self.assertEqual(req.full_url, "https://api.github.com/repos/owner/private-repo/releases/assets/987")
            self.assertEqual(req.get_header("Accept"), "application/octet-stream")
            self.assertEqual(req.get_header("Authorization"), "Bearer secret_tok")

    @patch("github.downloader._build_opener")
    def test_download_release_asset_preserves_existing_file_on_stream_failure(self, mock_opener):
        mock_response = MagicMock()
        mock_response.read.side_effect = [b"PARTIAL_BAD", OSError("connection reset")]
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "pkg.nvda-addon")
            with open(target, "wb") as f:
                f.write(b"ORIGINAL_GOOD_FILE")

            with self.assertRaises(AuthError) as ctx:
                downloadReleaseAsset("secret_tok", "owner/private-repo", 987, target)
            self.assertEqual(ctx.exception.code, "network")

            # Existing file must remain completely intact and no temp files left behind
            with open(target, "rb") as f:
                self.assertEqual(f.read(), b"ORIGINAL_GOOD_FILE")
            self.assertEqual(os.listdir(tmpdir), ["pkg.nvda-addon"])



    @patch("github.downloader._build_opener")
    def test_compute_release_asset_sha256_success(self, mock_opener):
        import hashlib
        mock_response = MagicMock()
        payload = b"NVDA_ADDON_HASH_CONTENT_12345"
        expected_hash = hashlib.sha256(payload).hexdigest()
        mock_response.read.side_effect = [payload, b""]
        mock_response.__enter__.return_value = mock_response
        mock_opener.return_value.open.return_value = mock_response

        computed = computeReleaseAssetSha256("tok123", "owner/repo", 555)
        self.assertEqual(computed, expected_hash)
        req = mock_opener.return_value.open.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.github.com/repos/owner/repo/releases/assets/555")
        self.assertEqual(req.get_header("Authorization"), "Bearer tok123")


if __name__ == "__main__":
    unittest.main()
