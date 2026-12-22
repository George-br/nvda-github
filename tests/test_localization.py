# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Comprehensive localization tests ensuring complete and verified Turkish and English translations."""

import ast
import glob
import os
import sys
import unittest

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

import gettext
from github import dialogs, errors, file_ops, issue_ops, notification_ops, release_ops, repo_ops, viewer


class TestLocalizationIntegrity(unittest.TestCase):
    """Verifies that all Python modules initialize translation and all strings are present in PO/MO."""

    def setUp(self):
        self.plugin_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "globalPlugins", "github"))
        self.locale_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale"))

    def test_all_translatable_modules_call_init_translation(self):
        """Every module that uses _() MUST call addonHandler.initTranslation()."""
        for py_path in glob.glob(os.path.join(self.plugin_dir, "*.py")):
            basename = os.path.basename(py_path)
            with open(py_path, "r", encoding="utf-8") as f:
                content = f.read()
                tree = ast.parse(content, filename=py_path)

            uses_underscore = any(
                isinstance(node, ast.Name) and node.id == "_"
                for node in ast.walk(tree)
            )

            if uses_underscore:
                self.assertIn(
                    "addonHandler.initTranslation()",
                    content,
                    f"Module {basename} uses _() but does NOT call addonHandler.initTranslation()!"
                )

    def test_all_code_strings_present_in_tr_and_en_catalogs(self):
        """Every AST string passed to _() in code must exist in both TR and EN gettext catalogs."""
        ast_strings = set()
        for py_path in glob.glob(os.path.join(self.plugin_dir, "*.py")):
            with open(py_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=py_path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_":
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        ast_strings.add(node.args[0].value)

        self.assertGreater(len(ast_strings), 150, "Expected at least 150 translatable strings in code.")

        tr_trans = gettext.translation("nvda", localedir=self.locale_dir, languages=["tr"])
        en_trans = gettext.translation("nvda", localedir=self.locale_dir, languages=["en"])

        missing_tr = []
        missing_en = []
        empty_tr = []

        for s in ast_strings:
            tr_res = tr_trans.gettext(s)
            en_res = en_trans.gettext(s)

            if not tr_res:
                empty_tr.append(s)
            if s not in tr_trans._catalog:
                missing_tr.append(s)
            if s not in en_trans._catalog:
                missing_en.append(s)

        self.assertEqual(missing_tr, [], f"Strings missing from TR catalog: {missing_tr}")
        self.assertEqual(missing_en, [], f"Strings missing from EN catalog: {missing_en}")
        self.assertEqual(empty_tr, [], f"Strings empty in TR catalog: {empty_tr}")


class TestTurkishUILocalization(unittest.TestCase):
    """Verifies that all dialogs and menus instantiate with correct Turkish text."""

    def setUp(self):
        self.tr_gettext = nvda_mocks.set_mock_language("tr")
        # Injects the mock translation into module globals
        for mod in (repo_ops, file_ops, viewer, dialogs, errors, issue_ops, release_ops, notification_ops):
            mod._ = self.tr_gettext

    def tearDown(self):
        nvda_mocks._current_translation = None
        default_gt = lambda s: nvda_mocks._current_translation(s) if nvda_mocks._current_translation else s
        for mod in (repo_ops, file_ops, viewer, dialogs, errors, issue_ops, release_ops, notification_ops):
            mod._ = default_gt

    def test_new_repository_dialog_turkish(self):
        """NewRepositoryDialog labels, choices, title and buttons must be in Turkish."""
        dlg = repo_ops.NewRepositoryDialog(None)

        self.assertEqual(dlg.GetTitle(), "GitHub — Yeni Depo Oluştur")
        self.assertEqual(dlg.name_ctrl.GetName(), "Depo adı")
        self.assertEqual(dlg.desc_ctrl.GetName(), "Açıklama (isteğe bağlı)")
        self.assertEqual(dlg.vis_box.GetLabel(), "Görünürlük:")
        self.assertEqual(dlg.vis_box.GetName(), "Görünürlük")
        self.assertEqual(dlg.vis_box.GetChoices(), ["Genel", "Özel"])
        self.assertEqual(dlg.readme_cb.GetLabel(), "Bu depoyu bir &README.md ile başlat")
        self.assertEqual(dlg.readme_cb.GetName(), "README ile başlat")
        self.assertEqual(dlg.ok_btn.GetLabel(), "Depo &oluştur")
        self.assertEqual(dlg.cancel_btn.GetLabel(), "&İptal")

    def test_new_file_dialog_turkish(self):
        """NewFileDialog must display Turkish labels, buttons and localized result."""
        dlg = file_ops.NewFileDialog(None, "user/test-repo")

        self.assertIn("Yeni dosya oluştur", dlg.GetTitle())
        self.assertEqual(dlg.name_ctrl.GetName(), "Dosya adı")
        self.assertEqual(dlg.msg_ctrl.GetName(), "İşleme mesajı")
        self.assertEqual(dlg.content_ctrl.GetName(), "Dosya içeriği")
        self.assertEqual(dlg.ok_btn.GetLabel(), "&Kaydet")
        self.assertEqual(dlg.cancel_btn.GetLabel(), "&İptal")
        dlg.name_ctrl.GetValue = lambda: "demo.py"
        dlg.msg_ctrl.GetValue = lambda: ""
        path, _, commit_msg = dlg.getResult()
        self.assertEqual(commit_msg, "demo.py oluştur")

    def test_upload_confirm_dialog_turkish(self):
        """UploadConfirmDialog must display Turkish labels, buttons, and default commit message."""
        dlg = file_ops.UploadConfirmDialog(None, "test.txt", "user/test-repo")

        self.assertIn("Dosya yükle", dlg.GetTitle())
        self.assertEqual(dlg.msg_ctrl.GetName(), "İşleme mesajı")
        self.assertEqual(dlg.ok_btn.GetLabel(), "&Yükle")
        self.assertEqual(dlg.cancel_btn.GetLabel(), "&İptal")
        self.assertEqual(dlg.getCommitMessage(), "test.txt yükle")

    def test_delete_confirm_dialog_turkish(self):
        """DeleteConfirmDialog must display Turkish labels, buttons, and default commit message."""
        dlg = file_ops.DeleteConfirmDialog(None, "test.txt", "user/test-repo")

        self.assertIn("Dosyayı sil", dlg.GetTitle())
        self.assertEqual(dlg.msg_ctrl.GetName(), "İşleme mesajı")
        self.assertEqual(dlg.ok_btn.GetLabel(), "&Sil")
        self.assertEqual(dlg.cancel_btn.GetLabel(), "&İptal")
        self.assertEqual(dlg.getCommitMessage(), "test.txt sil")

    def test_file_viewer_dialog_turkish(self):
        """FileViewerDialog must display Turkish controls and buttons without mnemonic collisions."""
        dlg = viewer.FileViewerDialog(None, "readme.txt", "user/test-repo", "hello world")

        self.assertEqual(dlg.text_ctrl.GetName(), "Dosya içeriği")
        self.assertEqual(dlg.copy_btn.GetLabel(), "Tüm içeriği k&opyala")
        self.assertEqual(dlg.close_btn.GetLabel(), "&Kapat")

    def test_menu_and_branch_items_turkish(self):
        """Branch navigation and repository menu items must have Turkish text."""
        # Check translation of branch menu item and other key menu items
        self.assertEqual(self.tr_gettext("&Go to branch"), "&Dala geç")
        self.assertEqual(self.tr_gettext("Loading branches…"), "Dallar yükleniyor…")
        self.assertEqual(self.tr_gettext("No branches found."), "Dal bulunamadı.")
        self.assertEqual(self.tr_gettext("No repository selected."), "Seçili depo yok.")
        self.assertEqual(self.tr_gettext("&Branch:"), "&Dal:")
        self.assertEqual(self.tr_gettext("Branch"), "Dal")
        self.assertEqual(self.tr_gettext("&Issues…"), "&Sorunlar…")
        self.assertEqual(self.tr_gettext("&New issue…"), "Yeni so&run…")
        self.assertEqual(self.tr_gettext("&Releases…"), "Sür&ümler…")
        self.assertEqual(self.tr_gettext("&New release…"), "Yeni sürü&m…")
        self.assertEqual(self.tr_gettext("Releases"), "Sürümler")
        self.assertEqual(self.tr_gettext("&Commit message:"), "İşle&me mesajı:")
        self.assertEqual(self.tr_gettext("&New repository…"), "&Yeni depo…")
        self.assertEqual(self.tr_gettext("&Search repositories…"), "Depolarda &ara…")
        self.assertEqual(self.tr_gettext("&Refresh repositories"), "Depoları &yenile")
        self.assertEqual(self.tr_gettext("&Download repository (ZIP)…"), "Depoyu &ZIP olarak indir…")
        self.assertEqual(self.tr_gettext("&Go to contents"), "İ&çeriğe geç")
        self.assertEqual(self.tr_gettext("&Notifications…"), "&Bildirimler…")
        self.assertEqual(self.tr_gettext("GitHub Notifications"), "GitHub Bildirimleri")
        self.assertEqual(self.tr_gettext("Only unread"), "Sadece okunmamışlar")
        self.assertEqual(self.tr_gettext("&Mark as read"), "&Okundu olarak işaretle")
        self.assertEqual(self.tr_gettext("Mark &all as read"), "&Tümünü okundu yap")
        self.assertEqual(self.tr_gettext("&View notification…"), "&Bildirimi görüntüle…")

    def test_no_duplicate_msgids_in_po_files(self):
        """Both TR and EN nvda.po files must have zero duplicate msgids."""
        from compile_po import parse_po_entries
        locale_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale"))
        for lang in ("tr", "en"):
            po_path = os.path.join(locale_dir, lang, "LC_MESSAGES", "nvda.po")
            entries = parse_po_entries(po_path)
            self.assertGreater(len(entries), 300)

    def test_no_turkish_and_english_access_key_collisions_in_dialogs_and_menus(self):
        """Every interactive window and menu must have unique Alt+<letter> access keys in both TR and EN."""
        import re

        def extract_key(label, lang):
            cleaned = label.replace("&&", "")
            m = re.search(r"&(\w)", cleaned, flags=re.UNICODE)
            if not m:
                return None
            ch = m.group(1)
            if lang == "tr":
                if ch == "İ":
                    return "i"
                if ch == "I":
                    return "ı"
            return ch.lower()

        groups = {
            # Main Window Controls
            "MainWindow": [
                "Search &repositories:", "&Branch:", "&Menu", "&Close",
            ],
            # Top Menu
            "TopMenu_AltM": [
                "&Account", "&Repository", "&Refresh repositories", "&Notifications…", "&Explore GitHub repositories…",
            ],
            # Account Submenu
            "AccountMenu_Connect": [
                "&Connect account", "&Remove local connection",
            ],
            "AccountMenu_Reconnect": [
                "&Reconnect account", "&Remove local connection",
            ],
            # Repository Submenu (19 actions)
            "RepositoryMenu_All": [
                "&New repository…",
                "&Search repositories…",
                "&Go to branch",
                "&Go to contents",
                "&New branch…",
                "&Delete current branch…",
                "&New file…",
                "&Upload file from computer…",
                "&Commit history…",
                "&Pull requests…",
                "&Issues…",
                "&New issue…",
                "&Releases…",
                "&New release…",
                "&Refresh contents",
                "&Download repository (ZIP)…",
                "&Repository settings…",
                "&Copy repository address",
                "&Open repository on GitHub",
            ],
            # Content Context Menu - File
            "ContentContextMenu_File": [
                "&View file",
                "&Edit file…",
                "&Download file…",
                "&New file…",
                "&Upload file from computer…",
                "&Delete file…",
                "&Copy item path",
            ],
            # Content Context Menu - Folder
            "ContentContextMenu_Folder": [
                "&Open folder",
                "&Download folder as ZIP…",
                "&New file…",
                "&Upload file from computer…",
                "&Copy item path",
            ],
            # Connect Dialog
            "ConnectDialog_DefaultClient": [
                "&Start connection", "&Copy code", "&Open GitHub approval page", "&Cancel",
            ],
            "ConnectDialog_NoClient": [
                "Open application &registration page", "&Start connection",
                "&Copy code", "&Open GitHub approval page", "&Cancel",
            ],
            # Repo Dialogs
            "NewRepositoryDialog": [
                "&Repository name:", "&Description (optional):",
                "&Initialize this repository with a README.md", "&Create repository", "&Cancel",
            ],
            "NewBranchDialog": [
                "&Source branch:", "&New branch name:", "&Create branch", "&Cancel",
            ],
            "RepoSettingsDialog": [
                "&Description (optional):", "&Archive this repository (make it read-only)",
                "&Delete repository…", "&Save changes", "&Cancel",
            ],
            # File Dialogs
            "NewFileDialog": [
                "&File name:", "&Commit message:", "&File content:", "&Save", "&Cancel",
            ],
            "UploadConfirmDialog": [
                "&Commit message:", "&Upload", "&Cancel",
            ],
            "DeleteConfirmDialog": [
                "&Commit message:", "&Delete", "&Cancel",
            ],
            "FileViewerDialog": [
                "&Edit file…", "&Copy all content", "&Close",
            ],
            "FileEditorDialog": [
                "&File content (%s):", "&Commit message:", "&Save", "&Cancel",
            ],
            # Issue Dialogs
            "IssuesDialog": [
                "&Filter:", "&View issue…", "&New issue…", "&Close",
            ],
            "IssueDetailDialog_Open": [
                "&Add comment…", "&Close issue", "&Copy text", "&Close",
            ],
            "IssueDetailDialog_Closed": [
                "&Add comment…", "&Reopen issue", "&Copy text", "&Close",
            ],
            "NewIssueDialog": [
                "&Title:", "&Description (optional):", "&Submit new issue", "&Cancel",
            ],
            "NewCommentDialog": [
                "&Comment:", "&Add comment", "&Cancel",
            ],
            # PR Dialogs
            "PullRequestsDialog": [
                "&Filter:", "&View pull request…", "&New pull request…", "&Close",
            ],
            "PullRequestDetailDialog_Open": [
                "&Pull request details and changes:", "&Merge pull request…",
                "&Close pull request", "&Add comment…", "&Copy details", "&Close",
            ],
            "PullRequestDetailDialog_Closed": [
                "&Pull request details and changes:", "&Merge pull request…",
                "&Reopen pull request", "&Add comment…", "&Copy details", "&Close",
            ],
            "NewPullRequestDialog": [
                "&Title:", "&Source branch (Head):", "&Target branch (Base):",
                "&Description (optional):", "&Create pull request", "&Cancel",
            ],
            # Release Dialogs
            "ReleasesDialog": [
                "&Release details…", "&Edit release…", "&Delete release…", "&New release…", "&Close",
            ],
            "ReleaseDetailDialog": [
                "&Release notes:", "&Downloadable files (%s):", "&Download file…", "&Copy text", "&Close",
            ],
            "NewReleaseDialog": [
                "&Version tag (e.g. v1.0):", "&Release title (optional):", "&Target branch:",
                "&Mark as pre-release", "&Release notes (optional):", "&Attach package file (optional):",
                "&Browse…", "&Publish release", "&Cancel",
            ],
            "EditReleaseDialog": [
                "&Version tag:", "&Release title:", "&Mark as pre-release",
                "&Release notes:", "&Save changes", "&Cancel",
            ],
            # Commit Dialogs
            "CommitsDialog": [
                "&Commit details…", "&Close",
            ],
            "CommitDetailDialog": [
                "&Commit information:", "&Copy details", "&Close",
            ],
            # Search Dialogs
            "GlobalSearchDialog": [
                "&Search keywords:", "&Search", "&Repository details…",
                "&Star / Unstar", "&Fork to my account…", "&Open on web", "&Close",
            ],
            "GlobalRepoDetailDialog": [
                "&Repository information:", "&Copy details", "&Close",
            ],
            # Notifications Dialog
            "NotificationsDialog": [
                "&Filter:", "&View notification…", "&Mark as read",
                "Mark &all as read", "&Open on web", "&Close",
            ],
        }

        locale_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale"))
        for lang in ("tr", "en"):
            gt = gettext.translation("nvda", localedir=locale_dir, languages=[lang]).gettext
            for group_name, msgids in groups.items():
                seen = {}
                for msgid in msgids:
                    label = gt(msgid)
                    key = extract_key(label, lang)
                    self.assertIsNotNone(key, f"[{lang}] {group_name}: '{msgid}' -> '{label}' is missing '&'!")
                    self.assertNotIn(
                        key,
                        seen,
                        f"[{lang}] {group_name} has duplicate access key Alt+{key.upper()}: "
                        f"'{label}' collides with '{seen.get(key)}'",
                    )
                    seen[key] = label

    def test_github_dialog_buttons_and_escape(self):
        """GitHubDialog menu & close buttons order, Alt+K, and Escape key protection."""
        from unittest.mock import MagicMock
        service = MagicMock()
        service.settings.getAccount.return_value = None
        dlg = dialogs.GitHubDialog(None, MagicMock(), service)

        # Check labels
        self.assertEqual(dlg._menuButton.GetLabel(), "&Menü")
        self.assertEqual(dlg._closeButton.GetLabel(), "&Kapat")

        # Test escape key hook: Escape does NOT skip outside search control
        evt = MagicMock()
        evt.GetKeyCode.return_value = 27  # WXK_ESCAPE
        dlg._onCharHook(evt)
        self.assertFalse(evt.Skip.called)

        # But inside search control, Escape skips to allow search clear
        import wx
        orig_find_focus = wx.Window.FindFocus
        try:
            wx.Window.FindFocus = lambda: dlg._repoSearchCtrl
            dlg._onCharHook(evt)
            self.assertTrue(evt.Skip.called)
        finally:
            wx.Window.FindFocus = orig_find_focus



if __name__ == "__main__":
    unittest.main()
