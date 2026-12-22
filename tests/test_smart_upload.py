# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for smart file/folder upload skipping unchanged files via Git blob SHA-1."""

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from github.file_ops import (
    UploadConfirmDialog,
    UploadFolderConfirmDialog,
    computeGitBlobSha,
    getBranchTreeShas,
)


class _FakeResp:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return io.BytesIO(self._data).read(n)


class TestSmartUploadHelpers(unittest.TestCase):
    def test_compute_git_blob_sha_matches_git_vector(self):
        # Standard git hash-object vector: printf "hello\n" | git hash-object --stdin
        self.assertEqual(
            computeGitBlobSha(b"hello\n"),
            "ce013625030ba8dba906f756967f9e9ca394464a",
        )

    def test_get_branch_tree_shas_parses_blobs_and_handles_truncated(self):
        opener = MagicMock()
        opener.open.return_value = _FakeResp({
            "truncated": False,
            "tree": [
                {"path": "addon", "type": "tree", "sha": "aaa"},
                {"path": "addon/a.py", "type": "blob", "sha": "111"},
                {"path": "addon/b.py", "type": "blob", "sha": "222"},
            ],
        })
        with patch("github.file_ops._build_opener", return_value=opener):
            shas = getBranchTreeShas("tok", "me/demo", branch="main")
        self.assertEqual(shas, {"addon/a.py": "111", "addon/b.py": "222"})

        opener.open.return_value = _FakeResp({"truncated": True, "tree": []})
        with patch("github.file_ops._build_opener", return_value=opener):
            self.assertIsNone(getBranchTreeShas("tok", "me/demo", branch="main"))

        opener.open.side_effect = urllib.error.HTTPError("https://api.github.com", 409, "Empty", {}, None)
        with patch("github.file_ops._build_opener", return_value=opener):
            self.assertEqual(getBranchTreeShas("tok", "me/demo", branch="main"), {})


class TestSmartUploadDialogs(unittest.TestCase):
    def test_upload_files_skips_unchanged_and_uploads_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p_same = os.path.join(tmp, "same.txt")
            p_changed = os.path.join(tmp, "changed.txt")
            with open(p_same, "wb") as f:
                f.write(b"identical")
            with open(p_changed, "wb") as f:
                f.write(b"new content")

            same_sha = computeGitBlobSha(b"identical")
            service = MagicMock()
            service.getFileSha.side_effect = lambda repo, path, **kw: same_sha if path.endswith("same.txt") else "oldsha"

            dlg = UploadConfirmDialog(
                None,
                filename="same.txt",
                repo_name="me/demo",
                current_dir="docs",
                file_count=2,
                local_paths=[p_same, p_changed],
                service=service,
                branch="main",
            )
            dlg._uploadWorker("Update docs")

            self.assertEqual(dlg.uploaded_count, 1)
            self.assertEqual(dlg.skipped_count, 1)
            service.createOrUpdateFile.assert_called_once()
            self.assertEqual(service.createOrUpdateFile.call_args[0][1], "docs/changed.txt")

    def test_upload_folder_uses_single_tree_call_and_skips_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "unchanged.py")
            p2 = os.path.join(tmp, "modified.py")
            p3 = os.path.join(tmp, "brand_new.py")
            with open(p1, "wb") as f:
                f.write(b"v1")
            with open(p2, "wb") as f:
                f.write(b"v2-updated")
            with open(p3, "wb") as f:
                f.write(b"v3-new")

            service = MagicMock()
            service.getBranchTreeShas.return_value = {
                "addon/unchanged.py": computeGitBlobSha(b"v1"),
                "addon/modified.py": computeGitBlobSha(b"v2-old"),
            }

            dlg = UploadFolderConfirmDialog(
                None,
                folder_name="addon",
                file_count=3,
                repo_name="me/demo",
                current_dir="",
                files_to_upload=[
                    (p1, "unchanged.py"),
                    (p2, "modified.py"),
                    (p3, "brand_new.py"),
                ],
                service=service,
                branch="main",
            )
            dlg._uploadWorker("Upload addon", "addon")

            service.getBranchTreeShas.assert_called_once()
            service.getFileSha.assert_not_called()
            self.assertEqual(dlg.uploaded_count, 2)
            self.assertEqual(dlg.skipped_count, 1)
            uploaded_paths = [c[0][1] for c in service.createOrUpdateFile.call_args_list]
            self.assertEqual(uploaded_paths, ["addon/modified.py", "addon/brand_new.py"])


if __name__ == "__main__":
    unittest.main()
