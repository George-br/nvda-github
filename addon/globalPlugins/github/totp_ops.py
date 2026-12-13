# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""GitHub 2FA (TOTP - RFC 6238) kimlik doğrulayıcı mantığı ve erişilebilir arayüzü."""

import base64
import hashlib
import hmac
import re
import struct
import time
from urllib.parse import parse_qs, urlparse
import webbrowser

import addonHandler
import ui
import wx

addonHandler.initTranslation()

GITHUB_2FA_SETTINGS_URL = "https://github.com/settings/security"
_BASE32_RE = re.compile(r"^[A-Z2-7]+$")


def parseTotpSecret(raw_input):
    """Kullanıcıdan gelen Base32 kurulum anahtarını veya otpauth:// URI'sini doğrular."""
    if not isinstance(raw_input, str):
        raise ValueError("Invalid TOTP secret")
    text = raw_input.strip()
    if not text:
        raise ValueError("Empty TOTP secret")

    if "://" in text:
        parsed = urlparse(text)
        if parsed.scheme.lower() != "otpauth" or parsed.netloc.lower() != "totp":
            raise ValueError("Unsupported URI scheme")
        params = parse_qs(parsed.query)
        secrets_list = params.get("secret")
        if not secrets_list or not secrets_list[0].strip():
            raise ValueError("Missing secret parameter")
        text = secrets_list[0].strip()

    cleaned = re.sub(r"[\s\-]+", "", text).upper().rstrip("=")
    if len(cleaned) < 16 or not _BASE32_RE.fullmatch(cleaned):
        raise ValueError("Invalid Base32 TOTP secret")

    # Base32 çözme doğrulaması (RFC 4648)
    pad = (-len(cleaned)) % 8
    try:
        key_bytes = base64.b32decode(cleaned + ("=" * pad), casefold=True)
    except Exception as exc:
        raise ValueError("Invalid Base32 TOTP secret") from exc
    if len(key_bytes) < 10:
        raise ValueError("TOTP secret too short")
    return cleaned


def generateTotp(secret, now=None, period=30, digits=6):
    """RFC 6238 (SHA-1) uyumlu 6 haneli TOTP kodunu ve kalan saniyeyi üretir."""
    normalized = parseTotpSecret(secret)
    pad = (-len(normalized)) % 8
    key = base64.b32decode(normalized + ("=" * pad), casefold=True)

    timestamp = time.time() if now is None else float(now)
    if timestamp < 0:
        raise ValueError("Invalid timestamp")

    step = int(timestamp) // period
    remaining = period - (int(timestamp) % period)
    counter_bytes = struct.pack(">Q", step)
    digest = hmac.new(key, counter_bytes, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    code = str(binary % (10 ** digits)).zfill(digits)
    return code, remaining


def copyTextToClipboard(text):
    """Metni güvenli biçimde panoya kopyalar."""
    try:
        import api
        if api.copyToClip(text):
            return True
    except Exception:
        pass
    try:
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(text))
                return True
            finally:
                wx.TheClipboard.Close()
    except Exception:
        pass
    return False


class _FocusableReadOnlyTextCtrl(wx.TextCtrl):
    """Salt okunur metin kutusunun Tab / Shift+Tab dolaşımında her zaman odaklanabilmesini sağlar."""

    def AcceptsFocus(self):
        return True

    def AcceptsFocusFromKeyboard(self):
        return True


class AuthenticatorDialog(wx.Dialog):
    """GitHub 2FA kimlik doğrulayıcı penceresi."""

    def __init__(self, parent, service, clock=None):
        super().__init__(
            parent,
            title=_("Authenticator"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.service = service
        self._clock = clock if clock is not None else time.time
        self._isConfigured = False
        self._lastCode = None
        self._closing = False
        self._timer = None

        self._rootSizer = wx.BoxSizer(wx.VERTICAL)

        # --- Kurulum (Tanımlı Değil) Paneli ---
        self._setupPanel = wx.Panel(self)
        setupSizer = wx.BoxSizer(wx.VERTICAL)

        self._setupInfoLabel = wx.StaticText(
            self._setupPanel,
            label=_(
                "No two-factor authentication key is configured yet.\n"
                "Open GitHub security settings in your browser, start setting up an Authenticator app, "
                "click 'setup key', and paste the key below."
            ),
        )
        setupSizer.Add(self._setupInfoLabel, 0, wx.ALL | wx.EXPAND, 8)

        self._openBrowserButton = wx.Button(
            self._setupPanel,
            label=_("&Open GitHub 2FA settings in browser"),
        )
        self._openBrowserButton.Bind(wx.EVT_BUTTON, self._onOpenGitHubSettings)
        setupSizer.Add(self._openBrowserButton, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self._secretLabel = wx.StaticText(
            self._setupPanel,
            label=_("&Setup key or otpauth link:"),
        )
        setupSizer.Add(self._secretLabel, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        self._secretInput = wx.TextCtrl(self._setupPanel)
        self._secretInput.SetName(_("Setup key or otpauth link"))
        setupSizer.Add(self._secretInput, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)

        setupButtons = wx.BoxSizer(wx.HORIZONTAL)
        self._saveButton = wx.Button(self._setupPanel, label=_("&Save"))
        self._saveButton.Bind(wx.EVT_BUTTON, self._onSaveSecret)
        self._setupCloseButton = wx.Button(self._setupPanel, id=wx.ID_CANCEL, label=_("&Close"))
        self._setupCloseButton.Bind(wx.EVT_BUTTON, self._onClose)
        setupButtons.Add(self._saveButton, 0, wx.RIGHT, 8)
        setupButtons.Add(self._setupCloseButton, 0)
        setupSizer.Add(setupButtons, 0, wx.ALL | wx.ALIGN_RIGHT, 8)

        self._setupPanel.SetSizer(setupSizer)
        self._rootSizer.Add(self._setupPanel, 1, wx.EXPAND)

        # --- Aktif Kod Paneli (İstenen Sıra: Kod -> Süre -> Kopyala -> Otomatik Panoya Gönder -> Kapat) ---
        self._codePanel = wx.Panel(self)
        codeSizer = wx.BoxSizer(wx.VERTICAL)

        self._codeLabel = wx.StaticText(self._codePanel, label=_("Verification code:"))
        codeSizer.Add(self._codeLabel, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        codeStyle = wx.TE_READONLY | wx.TE_MULTILINE | getattr(wx, "TE_NO_VSCROLL", 0)
        self._codeDisplay = _FocusableReadOnlyTextCtrl(
            self._codePanel,
            style=codeStyle,
            size=(-1, 30),
        )
        self._codeDisplay.SetName(_("Verification code"))
        codeSizer.Add(self._codeDisplay, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)

        self._remainingLabel = wx.StaticText(self._codePanel, label="")
        codeSizer.Add(self._remainingLabel, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self._copyButton = wx.Button(self._codePanel, label=_("C&opy"))
        self._copyButton.Bind(wx.EVT_BUTTON, self._onCopyCode)
        codeSizer.Add(self._copyButton, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self._autoCopyCheckbox = wx.CheckBox(
            self._codePanel,
            label=_("Auto-&send code to clipboard when refreshed"),
        )
        self._autoCopyCheckbox.SetValue(False)
        codeSizer.Add(self._autoCopyCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        codeBottomRow = wx.BoxSizer(wx.HORIZONTAL)
        self._removeKeyButton = wx.Button(self._codePanel, label=_("&Remove key…"))
        self._removeKeyButton.Bind(wx.EVT_BUTTON, self._onRemoveKey)
        self._closeButton = wx.Button(self._codePanel, id=wx.ID_CANCEL, label=_("&Close"))
        self._closeButton.Bind(wx.EVT_BUTTON, self._onClose)
        codeBottomRow.Add(self._removeKeyButton, 0, wx.RIGHT, 8)
        codeBottomRow.Add(self._closeButton, 0)
        codeSizer.Add(codeBottomRow, 0, wx.ALL | wx.ALIGN_RIGHT, 8)

        self._codePanel.SetSizer(codeSizer)
        self._rootSizer.Add(self._codePanel, 1, wx.EXPAND)

        self.SetSizer(self._rootSizer)
        self.SetMinSize((440, 260))

        self.Bind(wx.EVT_CLOSE, self._onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

        self._applyMode(configured=self.service.hasTotpSecret())
        self.CentreOnParent()

    def _applyMode(self, configured):
        self._isConfigured = bool(configured)
        self._setupPanel.Show(not self._isConfigured)
        self._codePanel.Show(self._isConfigured)
        self.Layout()
        if self._isConfigured:
            self._lastCode = None
            self._refreshCode(initial=True)
            self._startTimer()
            self._codeDisplay.SetFocus()
        else:
            self._stopTimer()
            self._lastCode = None
            self._codeDisplay.SetValue("")
            self._remainingLabel.SetLabel("")
            self._openBrowserButton.SetFocus()

    def _startTimer(self):
        self._stopTimer()
        if hasattr(wx, "Timer"):
            self._timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._onTimer, self._timer)
            self._timer.Start(1000)

    def _stopTimer(self):
        if self._timer is not None:
            try:
                self._timer.Stop()
            except Exception:
                pass
            self._timer = None

    def _onTimer(self, event):
        if not self._closing and self._isConfigured:
            self._refreshCode(initial=False)

    def _refreshCode(self, initial=False):
        try:
            code, remaining = self.service.getTotpCode(now=self._clock())
        except Exception:
            self._stopTimer()
            self._applyMode(configured=False)
            ui.message(_("The saved authenticator key could not be read. Please configure it again."))
            return

        previous = self._lastCode
        self._lastCode = code
        if initial or code != previous or self._codeDisplay.GetValue() != code:
            self._codeDisplay.SetValue(code)
        self._remainingLabel.SetLabel(_("Time remaining: %d seconds") % remaining)

        if not initial and previous is not None and code != previous:
            if self._autoCopyCheckbox.GetValue():
                if copyTextToClipboard(code):
                    ui.message(_("New verification code copied to clipboard."))

    def _onOpenGitHubSettings(self, event):
        try:
            webbrowser.open(GITHUB_2FA_SETTINGS_URL)
            ui.message(_("GitHub 2FA settings opened in your browser."))
        except Exception:
            ui.message(_("Could not open the browser."))

    def _onSaveSecret(self, event):
        raw = self._secretInput.GetValue()
        try:
            self.service.saveTotpSecret(raw)
        except ValueError:
            wx.MessageBox(
                _("Please enter a valid Base32 setup key or otpauth link."),
                _("Authenticator"),
                wx.OK | wx.ICON_ERROR,
                parent=self,
            )
            self._secretInput.SetFocus()
            return
        except Exception:
            wx.MessageBox(
                _("The authenticator key could not be saved securely."),
                _("Authenticator"),
                wx.OK | wx.ICON_ERROR,
                parent=self,
            )
            return

        self._secretInput.SetValue("")
        self._applyMode(configured=True)
        ui.message(_("Authenticator configured. Verification code is ready."))

    def _onCopyCode(self, event):
        code = self._codeDisplay.GetValue()
        if not code:
            return
        if copyTextToClipboard(code):
            ui.message(_("Verification code copied to clipboard."))
        else:
            ui.message(_("Could not copy verification code to clipboard."))

    def _onRemoveKey(self, event):
        answer = wx.MessageBox(
            _("Remove the saved authenticator key from this computer?"),
            _("Authenticator"),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
            parent=self,
        )
        if answer != wx.YES:
            return
        try:
            self.service.deleteTotpSecret()
        except Exception:
            wx.MessageBox(
                _("The authenticator key could not be removed."),
                _("Authenticator"),
                wx.OK | wx.ICON_ERROR,
                parent=self,
            )
            return
        self._applyMode(configured=False)
        ui.message(_("Authenticator key removed."))

    def _onCharHook(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE and not event.HasAnyModifiers():
            self._onClose(event)
            return
        event.Skip()

    def _onClose(self, event):
        if self._closing:
            return
        self._closing = True
        self._stopTimer()
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()
