# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for repository categories (My, Forked, Starred) in tree view."""

import os
import sys
import unittest
from unittest.mock import MagicMock

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from github.accounts import AccountService
from github.auth import DeviceFlow, STARRED_URL, Transport
from github.dialogs import GitHubDialog


class _FakeTreeItem:
    def __init__(self, label, image=None):
        self.label = label
        self.image = image
        self.data = None
        self.children = []
        self.expanded = False

    def IsOk(self):
        return True


class _FakeTreeCtrl:
    def __init__(self):
        self._root = None
        self._selection = None

    def AddRoot(self, label):
        self._root = _FakeTreeItem(label)
        return self._root

    def AppendItem(self, parent, label, image=None):
        item = _FakeTreeItem(label, image=image)
        parent.children.append(item)
        return item

    def SetItemData(self, item, data):
        item.data = data

    def GetItemData(self, item):
        return item.data

    def DeleteChildren(self, item):
        item.children.clear()
        if self._selection not in self._all_items():
            self._selection = None

    def _all_items(self):
        result = []
        def walk(node):
            if node is None:
                return
            result.append(node)
            for child in node.children:
                walk(child)
        walk(self._root)
        return result

    def SelectItem(self, item):
        self._selection = item

    def GetSelection(self):
        return self._selection if self._selection is not None else _InvalidTreeItem()

    def SetFocusedItem(self, item):
        pass

    def EnsureVisible(self, item):
        pass

    def Expand(self, item):
        item.expanded = True

    def Collapse(self, item):
        item.expanded = False

    def IsExpanded(self, item):
        return item.expanded

    def Freeze(self):
        pass

    def Thaw(self):
        pass


class _InvalidTreeItem:
    def IsOk(self):
        return False


class TestStarredAndForkedRepositoriesAPI(unittest.TestCase):
    def test_repositories_preserves_fork_flag(self):
        def transport(url, token=None, query=None):
            return [
                {"id": 1, "full_name": "user/own-repo", "fork": False, "private": False},
                {"id": 2, "full_name": "user/forked-repo", "fork": True, "private": False},
            ]

        flow = DeviceFlow(transport=transport)
        repos = flow.repositories({"access_token": "tok"}, cancel=None)
        by_id = {r["id"]: r for r in repos}
        self.assertFalse(by_id[1]["fork"])
        self.assertTrue(by_id[2]["fork"])

    def test_starred_repositories_fetches_user_starred_endpoint(self):
        calls = []

        def transport(url, token=None, query=None):
            calls.append((url, token, query))
            return [
                {
                    "id": 99,
                    "full_name": "nvaccess/nvda",
                    "fork": False,
                    "private": False,
                    "description": "Screen reader",
                    "default_branch": "master",
                }
            ]

        flow = DeviceFlow(transport=transport)
        starred = flow.starredRepositories({"access_token": "tok"}, cancel=None)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], STARRED_URL)
        self.assertEqual(len(starred), 1)
        self.assertEqual(starred[0]["id"], 99)
        self.assertEqual(starred[0]["full_name"], "nvaccess/nvda")
        self.assertTrue(starred[0]["starred"])

    def test_account_service_load_repositories_includes_starred(self):
        flow = MagicMock()
        flow.repositories.return_value = [{"id": 1, "full_name": "me/app", "fork": False}]
        flow.starredRepositories.return_value = [{"id": 2, "full_name": "other/lib", "starred": True}]

        settings = MagicMock()
        settings.getAccount.return_value = {
            "username": "me",
            "credentialId": "cred1",
            "authType": "oauth_device",
        }
        vault = MagicMock()
        vault.read.return_value = {"access_token": "tok", "refresh_token": "ref", "expiresAt": 9999999999}

        service = AccountService(settings=settings, vault=vault, flow=flow)
        result = service.loadRepositories(cancel=None)
        self.assertEqual(len(result["repositories"]), 1)
        self.assertEqual(len(result["starredRepositories"]), 1)
        self.assertEqual(result["starredRepositories"][0]["full_name"], "other/lib")



    def test_transport_allows_starred_url_and_list_response(self):
        import io
        import json

        payload = json.dumps([
            {"id": 42, "full_name": "nvaccess/nvda", "fork": False, "private": False}
        ]).encode("utf-8")

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return io.BytesIO(payload).read(n)

        transport = Transport()
        transport._opener = MagicMock()
        transport._opener.open.return_value = _FakeResp()
        rows = transport(STARRED_URL, token="tok", query={"per_page": 100, "page": 1})
        self.assertIsInstance(rows, list)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["full_name"], "nvaccess/nvda")


class TestRepositoryTreeCategories(unittest.TestCase):
    def _make_dialog_stub(self):
        dlg = GitHubDialog.__new__(GitHubDialog)
        dlg._repositories = _FakeTreeCtrl()
        dlg._root = dlg._repositories.AddRoot("Repositories")
        dlg._folderImage = 0
        dlg._repositoryRows = []
        dlg._starredRows = []
        dlg._populatingRepositories = False
        dlg._closing = False
        dlg._busy = False
        dlg._hasRepositoryData = True
        dlg._setStatus = MagicMock()
        dlg._onRepositorySelected = MagicMock()
        return dlg

    def test_populate_tree_groups_own_forked_and_starred_categories(self):
        dlg = self._make_dialog_stub()
        own_and_forked = [
            {"id": 1, "full_name": "me/my-addon", "fork": False},
            {"id": 2, "full_name": "me/forked-addon", "fork": True},
        ]
        starred = [
            {"id": 3, "full_name": "nvaccess/nvda", "fork": False, "starred": True},
        ]
        dlg._showRepositories(own_and_forked, starredRepositories=starred)

        categories = dlg._root.children
        self.assertEqual(len(categories), 3)
        self.assertEqual([c.label for c in categories[0].children], ["me/my-addon"])
        self.assertEqual([c.label for c in categories[1].children], ["me/forked-addon"])
        self.assertEqual([c.label for c in categories[2].children], ["nvaccess/nvda"])

        # Category nodes have None data; selecting one returns None from _selectedRepository
        self.assertIsNone(categories[0].data)
        dlg._repositories.SelectItem(categories[0])
        self.assertIsNone(dlg._selectedRepository())

        # Selecting a starred repo returns that starred repo dict
        dlg._repositories.SelectItem(categories[2].children[0])
        selected = dlg._selectedRepository()
        self.assertIsNotNone(selected)
        self.assertEqual(selected["full_name"], "nvaccess/nvda")

    def test_search_filter_expands_matching_categories(self):
        dlg = self._make_dialog_stub()
        own_and_forked = [
            {"id": 1, "full_name": "me/alpha", "fork": False},
            {"id": 2, "full_name": "me/beta-fork", "fork": True},
        ]
        starred = [
            {"id": 3, "full_name": "other/beta-star", "fork": False, "starred": True},
        ]
        dlg._repositoryRows = own_and_forked
        dlg._starredRows = starred
        dlg._populateTree(
            [own_and_forked[1]],
            starredRepositories=[starred[0]],
            query="beta",
        )
        categories = dlg._root.children
        self.assertEqual(len(categories[0].children), 0)
        self.assertFalse(categories[0].expanded)
        self.assertEqual(len(categories[1].children), 1)
        self.assertTrue(categories[1].expanded)
        self.assertEqual(len(categories[2].children), 1)
        self.assertTrue(categories[2].expanded)


if __name__ == "__main__":
    unittest.main()
