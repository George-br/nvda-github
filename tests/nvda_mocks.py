# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Mock NVDA and wx modules for testing outside of NVDA environment."""

import gettext
import os
import sys
from unittest.mock import MagicMock

_current_translation = None


def set_mock_language(lang="tr"):
    global _current_translation
    locale_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale"))
    try:
        t = gettext.translation("nvda", localedir=locale_dir, languages=[lang])
        _current_translation = t.gettext
    except Exception:
        _current_translation = lambda s: s
    return _current_translation


def install_mocks():
    # Builtin translation function _
    import builtins
    if not hasattr(builtins, "_"):
        builtins._ = lambda s: _current_translation(s) if _current_translation else s

    # Mock wx with real classes for bases
    if "wx" not in sys.modules:
        class DummyTreeItemId:
            def IsOk(self):
                return False

        class DummyClass:
            def __init__(self, *args, **kwargs):
                self._destroyed = False
                self._enabled = True
                self._title = kwargs.get("title", "")
                self._name = kwargs.get("name", "")
                self._label = kwargs.get("label", "")
                if not self._label:
                    for a in args:
                        if isinstance(a, str):
                            self._label = a
                            break
                self._choices = kwargs.get("choices", [])
                self._items = list(self._choices)
                self._count = len(self._items)
                self._value = kwargs.get("value", "")
                self._range = kwargs.get("range", 100)
                self._list_rows = []
                self._first_selected = -1

            def __bool__(self):
                return not getattr(self, "_destroyed", False)

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                if not getattr(self, "_destroyed", False):
                    self.Destroy()
                return False

            def GetTitle(self):
                return self._title

            def GetLabel(self):
                return self._label

            def SetLabel(self, label):
                self._label = label

            def GetName(self):
                return self._name

            def SetName(self, name):
                self._name = name

            def GetChoices(self):
                return self._choices

            def Bind(self, *args, **kwargs):
                pass

            def SetSizer(self, *args, **kwargs):
                pass

            def Layout(self):
                pass

            def Destroy(self):
                if getattr(self, "_destroyed", False):
                    raise RuntimeError("Window already destroyed")
                self._destroyed = True

            def Add(self, *args, **kwargs):
                return 0

            def AddStretchSpacer(self, *args, **kwargs):
                return 0

            def SetMinSize(self, *args, **kwargs):
                pass

            def CentreOnScreen(self, *args, **kwargs):
                pass

            def CentreOnParent(self, *args, **kwargs):
                pass

            def SetFocus(self, *args, **kwargs):
                if getattr(self, "_enabled", True):
                    DummyClass._focused_win = self

            def Close(self, *args, **kwargs):
                pass

            def SetDefault(self, *args, **kwargs):
                self._is_default = True

            def SetId(self, id, *args, **kwargs):
                self._id = id

            def GetId(self):
                return getattr(self, "_id", -1)

            def GetValue(self):
                return self._value

            def ChangeValue(self, val):
                self._value = val

            def SelectAll(self):
                pass

            def EndModal(self, code=0, *args, **kwargs):
                self._modal_ended = True
                self._modal_result = code

            def IsModal(self):
                return getattr(self, "_is_modal", True)

            def GetPath(self):
                return getattr(self, "_path", "")

            def ShowModal(self):
                return getattr(self, "_modal_return", 5100)

            def PopupMenu(self, menu, *args, **kwargs):
                self._last_popup_menu = menu

            def Freeze(self):
                pass

            def Thaw(self):
                pass

            def IsShown(self):
                return True

            def IsActive(self):
                return True

            def IsIconized(self):
                return False

            def Show(self, *args, **kwargs):
                self._shown = True

            def Hide(self, *args, **kwargs):
                self._shown = False

            def SetRange(self, r, *args, **kwargs):
                self._range = r

            def GetRange(self):
                return getattr(self, "_range", 100)

            def Iconize(self, *args, **kwargs):
                pass

            def Raise(self):
                pass

            def Disable(self):
                self._enabled = False

            def IsEnabled(self):
                return getattr(self, "_enabled", True)

            FindFocus = staticmethod(lambda: getattr(DummyClass, "_focused_win", None))

            def GetSelection(self):
                if hasattr(self, "_is_tree") and self._is_tree:
                    return getattr(self, "_tree_selection", DummyTreeItemId())
                return getattr(self, "_selection", 0)

            def SetSelection(self, sel, *args, **kwargs):
                self._selection = sel

            def DeleteAllItems(self):
                self._list_rows = []
                self._first_selected = -1

            def InsertItem(self, idx, text="", *args, **kwargs):
                row = {0: text}
                if idx >= len(self._list_rows):
                    self._list_rows.append(row)
                    return len(self._list_rows) - 1
                self._list_rows.insert(idx, row)
                return idx

            def SetItem(self, idx, col, text="", *args, **kwargs):
                if 0 <= idx < len(self._list_rows):
                    self._list_rows[idx][col] = text

            def GetItemCount(self):
                return len(self._list_rows)

            def GetFirstSelected(self):
                return getattr(self, "_first_selected", -1)

            def GetFocusedItem(self):
                return getattr(self, "_focused_item", -1)

            def SetItemState(self, *args, **kwargs):
                pass

            def EnsureVisible(self, *args, **kwargs):
                pass

            def GetItemRect(self, *args, **kwargs):
                return DummyClass()

            def InsertColumn(self, *args, **kwargs):
                pass

            def Select(self, idx, on=1, *args, **kwargs):
                self._first_selected = idx if on else -1

            def Focus(self, idx, *args, **kwargs):
                self._focused_item = idx

            def IsChecked(self):
                return bool(getattr(self, "_checked", True))

            def SetValue(self, val, *args, **kwargs):
                self._value = val
                self._checked = val

            def Clear(self, *args, **kwargs):
                self._items = []
                self._count = 0
                self._selection = -1
                self._value = ""

            def Append(self, item, *args, **kwargs):
                if not hasattr(self, "_items"):
                    self._items = []
                self._items.append(item)
                self._count = len(self._items)

            def GetCount(self):
                return getattr(self, "_count", 0)

            def GetString(self, idx=0):
                items = getattr(self, "_items", [])
                if 0 <= idx < len(items):
                    return items[idx]
                return ""

            def GetStringSelection(self):
                items = getattr(self, "_items", [])
                sel = getattr(self, "_selection", -1)
                if 0 <= sel < len(items):
                    return items[sel]
                return ""

            def SetStringSelection(self, s):
                items = getattr(self, "_items", [])
                if s in items:
                    self._selection = items.index(s)
                    return True
                return False

            def Enable(self, enabled=True, *args, **kwargs):
                self._enabled = bool(enabled)

            def SetAcceleratorTable(self, *args, **kwargs):
                pass

            def AssignImageList(self, *args, **kwargs):
                pass

            def SetItemLabel(self, label, *args, **kwargs):
                self._label = label

            def AddRoot(self, *args, **kwargs):
                return 1

            def DeleteChildren(self, *args, **kwargs):
                pass

            def SetSize(self, *args, **kwargs):
                pass

            def SetTitle(self, title, *args, **kwargs):
                self._title = title

            def SetYesNoLabels(self, *args, **kwargs):
                pass

            def SetOKLabel(self, *args, **kwargs):
                pass

            def Wrap(self, *args, **kwargs):
                pass

            def GetClientSize(self):
                return DummyClass()

            def GetWidth(self):
                return 800

            def GetPosition(self):
                return DummyClass()

            def GetSize(self):
                return DummyClass()

            def GetHeight(self):
                return 30

        class DummyMenuItem(DummyClass):
            def __init__(self, item_id=-1, label=""):
                super().__init__()
                self._id = item_id
                self._label = label

            def GetItemLabel(self):
                return self._label

            def GetItemLabelText(self):
                return self._label.split("\t")[0]

            def GetId(self):
                return self._id

            def Enable(self, enabled=True):
                pass

        class DummyMenu(DummyClass):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.items = []

            def Append(self, item_id, label, *args, **kwargs):
                item = DummyMenuItem(item_id, label)
                self.items.append(item)
                return item

            def AppendSeparator(self):
                pass

            def AppendSubMenu(self, menu, label):
                pass

        class DummyTreeCtrl(DummyClass):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._is_tree = True

        class DummyArtProvider(DummyClass):
            GetBitmap = staticmethod(lambda *args, **kwargs: DummyClass())

        class WxMock:
            ID_ANY = -1
            ID_OK = 5100
            ID_CANCEL = 5101
            ID_YES = 5103
            ID_NO = 5104
            YES_NO = 1
            NO_DEFAULT = 2
            ICON_QUESTION = 4
            ICON_ERROR = 8
            ICON_WARNING = 64
            ICON_INFORMATION = 16
            OK = 32
            DEFAULT_DIALOG_STYLE = 0
            RESIZE_BORDER = 0
            FD_SAVE = 1
            FD_OVERWRITE_PROMPT = 2
            FD_OPEN = 4
            FD_FILE_MUST_EXIST = 8
            VERTICAL = 1
            HORIZONTAL = 2
            ALL = 3
            EXPAND = 4
            LEFT = 5
            RIGHT = 6
            BOTTOM = 7
            TOP = 8
            ALIGN_RIGHT = 9
            ALIGN_CENTER_VERTICAL = 16
            TE_MULTILINE = 10
            TE_READONLY = 11
            TE_DONTWRAP = 64
            HSCROLL = 12
            RA_SPECIFY_ROWS = 1
            TheClipboard = MagicMock()
            TextDataObject = MagicMock()
            MessageBox = MagicMock(return_value=1)
            MessageDialog = DummyClass
            FileDialog = DummyClass
            Dialog = DummyClass
            Frame = DummyClass
            Panel = DummyClass
            Window = DummyClass
            Menu = DummyMenu
            MenuBar = DummyClass
            MenuItem = DummyMenuItem
            TreeCtrl = DummyTreeCtrl
            ListCtrl = DummyClass
            Gauge = DummyClass
            GA_HORIZONTAL = 4
            GA_SMOOTH = 32
            Button = DummyClass
            StaticText = DummyClass
            TextCtrl = DummyClass
            RadioBox = DummyClass
            CheckBox = DummyClass
            Choice = DummyClass
            BoxSizer = DummyClass
            StaticBoxSizer = DummyClass
            Point = DummyClass
            Size = DummyClass
            DefaultPosition = DummyClass()
            AcceleratorTable = staticmethod(lambda entries: DummyClass())
            ImageList = DummyClass
            ArtProvider = DummyArtProvider
            ART_FOLDER = "folder"
            ART_OTHER = "other"
            TR_HIDE_ROOT = 1
            TR_HAS_BUTTONS = 2
            TR_LINES_AT_ROOT = 4
            TR_SINGLE = 8
            LC_REPORT = 1
            LC_SINGLE_SEL = 2
            LIST_STATE_FOCUSED = 1
            EVT_TREE_SEL_CHANGED = 10
            EVT_KEY_DOWN = 11
            EVT_CHOICE = 12
            EVT_LIST_ITEM_ACTIVATED = 13
            EVT_LIST_ITEM_SELECTED = 17
            EVT_LIST_ITEM_DESELECTED = 18
            EVT_SET_FOCUS = 14
            EVT_TEXT = 15
            EVT_TEXT_ENTER = 16
            TE_PROCESS_ENTER = 32
            ACCEL_ALT = 1
            ACCEL_CTRL = 2
            ACCEL_SHIFT = 4
            ACCEL_NORMAL = 0
            EVT_MENU = 1
            EVT_BUTTON = 2
            EVT_CLOSE = 3
            EVT_CONTEXT_MENU = 4
            EVT_CHAR_HOOK = 5
            WXK_TAB = 9
            WXK_RETURN = 13
            WXK_ESCAPE = 27
            WXK_SPACE = 32
            WXK_DELETE = 127
            WXK_BACK = 8
            WXK_DOWN = 317
            WXK_UP = 315
            WXK_HOME = 313
            WXK_END = 312
            WXK_F2 = 341
            WXK_F5 = 344
            WXK_F10 = 349
            CallAfter = staticmethod(lambda func, *args, **kwargs: func(*args, **kwargs))
            CallLater = staticmethod(lambda ms, func, *args, **kwargs: None)
            NewIdRef = staticmethod(lambda: 1001)

        sys.modules["wx"] = WxMock()

    mock_modules = [
        "addonHandler",
        "globalPluginHandler",
        "globalVars",
        "gui",
        "ui",
        "scriptHandler",
        "logHandler",
    ]
    for mod in mock_modules:
        if mod not in sys.modules:
            mock = MagicMock()
            if mod == "addonHandler":
                def mock_init_translation():
                    frame = sys._getframe(1)
                    frame.f_globals["_"] = lambda s: _current_translation(s) if _current_translation else s
                mock.initTranslation = mock_init_translation
            elif mod == "scriptHandler":
                def dummy_script(*args, **kwargs):
                    def decorator(func):
                        return func
                    return decorator
                mock.script = dummy_script
            elif mod == "globalPluginHandler":
                class DummyGlobalPlugin:
                    def __init__(self, *args, **kwargs):
                        pass
                    def terminate(self):
                        pass
                mock.GlobalPlugin = DummyGlobalPlugin
            elif mod == "globalVars":
                mock.appArgs = MagicMock()
                mock.appArgs.secure = False
                mock.appArgs.configPath = ""
            sys.modules[mod] = mock
