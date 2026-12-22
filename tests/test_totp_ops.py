# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Unit tests for TOTP Authenticator (RFC 6238), storage, and dialog behavior."""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
sys.path.insert(0, os.path.join(ADDON_ROOT, "globalPlugins"))
sys.path.insert(0, os.path.dirname(__file__))

import nvda_mocks
nvda_mocks.install_mocks()

from github.accounts import AccountService
from github.settings import SettingsStore
from github.totp_ops import (
    AuthenticatorDialog,
    GITHUB_2FA_SETTINGS_URL,
    generateTotp,
    parseTotpSecret,
)


class _MemoryVault:
    def __init__(self):
        self.items = {}

    def write(self, reference, bundle):
        self.items[reference] = dict(bundle)

    def read(self, reference):
        item = self.items.get(reference)
        return dict(item) if item is not None else None

    def delete(self, reference):
        self.items.pop(reference, None)


class TestTotpCryptoAndParsing(unittest.TestCase):
    def test_rfc6238_sha1_vectors(self):
        # Standard RFC 6238 SHA-1 test seed "12345678901234567890" in Base32
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        code59, rem59 = generateTotp(secret, now=59)
        self.assertEqual(code59, "287082")
        self.assertEqual(rem59, 1)

        code_next, rem_next = generateTotp(secret, now=60)
        self.assertEqual(len(code_next), 6)
        self.assertTrue(code_next.isdigit())
        self.assertNotEqual(code_next, code59)
        self.assertEqual(rem_next, 30)

        code_vec2, _ = generateTotp(secret, now=1111111109)
        self.assertEqual(code_vec2, "081804")

    def test_parse_totp_secret_accepts_base32_and_otpauth_uri(self):
        self.assertEqual(parseTotpSecret("jbsw y3dp-ehpk 3pxp"), "JBSWY3DPEHPK3PXP")
        uri = "otpauth://totp/GitHub:mehmet?secret=jbswy3dpehpk3pxp&issuer=GitHub"
        self.assertEqual(parseTotpSecret(uri), "JBSWY3DPEHPK3PXP")

    def test_parse_totp_secret_rejects_invalid_inputs(self):
        for bad in ("", "   ", "12345", "NOT_VALID_BASE32!!!", "https://github.com/settings", "otpauth://totp/GitHub:u"):
            with self.assertRaises(ValueError):
                parseTotpSecret(bad)


class TestTotpSecureStorage(unittest.TestCase):
    def test_totp_secret_stored_in_vault_never_in_settings_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            settings = SettingsStore(tmpdir)
            vault = _MemoryVault()
            service = AccountService(settings=settings, vault=vault, flow=MagicMock())

            self.assertFalse(service.hasTotpSecret())
            service.saveTotpSecret("jbsw y3dp ehpk 3pxp")
            self.assertTrue(service.hasTotpSecret())

            raw_json = settings.path.read_text(encoding="utf-8")
            self.assertNotIn("JBSWY3DPEHPK3PXP", raw_json)
            data = json.loads(raw_json)
            self.assertIn("totpCredentialId", data)
            ref = data["totpCredentialId"]
            self.assertIn(ref, vault.items)
            self.assertEqual(vault.items[ref]["totp_secret"], "JBSWY3DPEHPK3PXP")

            code, remaining = service.getTotpCode(now=60)
            self.assertEqual(len(code), 6)
            self.assertEqual(remaining, 30)

            service.deleteTotpSecret()
            self.assertFalse(service.hasTotpSecret())
            self.assertNotIn(ref, vault.items)


class TestAuthenticatorDialogBehavior(unittest.TestCase):
    def _make_service(self, tmpdir):
        settings = SettingsStore(tmpdir)
        vault = _MemoryVault()
        return AccountService(settings=settings, vault=vault, flow=MagicMock())

    def test_setup_mode_when_unconfigured_and_save_transitions_to_code_mode(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            service = self._make_service(tmpdir)
            dlg = AuthenticatorDialog(None, service, clock=lambda: 60.0)
            try:
                self.assertFalse(dlg._isConfigured)
                self.assertEqual(GITHUB_2FA_SETTINGS_URL, "https://github.com/settings/security")
                # Default auto-copy must be unchecked
                self.assertFalse(dlg._autoCopyCheckbox.GetValue())
                # Save valid secret
                dlg._secretInput.SetValue("JBSWY3DPEHPK3PXP")
                dlg._onSaveSecret(None)
                self.assertTrue(dlg._isConfigured)
                self.assertTrue(service.hasTotpSecret())
                self.assertEqual(len(dlg._codeDisplay.GetValue()), 6)
            finally:
                dlg._stopTimer()

    def test_auto_copy_on_refresh_only_when_checked(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            service = self._make_service(tmpdir)
            service.saveTotpSecret("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ")

            now_box = [59.0]
            with patch("github.totp_ops.copyTextToClipboard", return_value=True) as mock_copy, \
                 patch("github.totp_ops.ui.message") as mock_msg:
                dlg = AuthenticatorDialog(None, service, clock=lambda: now_box[0])
                try:
                    self.assertTrue(dlg._isConfigured)
                    self.assertFalse(dlg._autoCopyCheckbox.GetValue())
                    self.assertEqual(dlg._codeDisplay.GetValue(), "287082")
                    mock_copy.assert_not_called()

                    # Advance across 30s boundary while unchecked -> no auto copy
                    now_box[0] = 60.0
                    dlg._refreshCode()
                    self.assertNotEqual(dlg._codeDisplay.GetValue(), "287082")
                    mock_copy.assert_not_called()

                    # Enable auto copy and advance to next 30s window -> auto copy triggers
                    dlg._autoCopyCheckbox.SetValue(True)
                    now_box[0] = 90.0
                    dlg._refreshCode()
                    expected_code, _ = generateTotp("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", now=90)
                    self.assertEqual(dlg._codeDisplay.GetValue(), expected_code)
                    mock_copy.assert_called_once_with(expected_code)
                    mock_msg.assert_called()
                finally:
                    dlg._stopTimer()



    def test_code_display_accepts_keyboard_focus_for_tab_navigation(self):
        service = MagicMock()
        service.hasTotpSecret.return_value = True
        service.getTotpCode.return_value = ("040983", 20)

        dlg = AuthenticatorDialog(None, service, clock=lambda: 1000.0)
        try:
            self.assertTrue(dlg._codeDisplay.AcceptsFocus())
            self.assertTrue(dlg._codeDisplay.AcceptsFocusFromKeyboard())
            self.assertEqual(dlg._codeDisplay.GetValue(), "040983")
        finally:
            dlg._stopTimer()


if __name__ == "__main__":
    unittest.main()
