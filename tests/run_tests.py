# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Test runner for NVDA GitHub Addon.

Runs:
1. Syntax compilation check across all .py files.
2. Unittest test suite.
"""

import os
import py_compile
import sys
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "globalPlugins")


def check_syntax():
    import tempfile
    print("Checking Python syntax across project...")
    errors = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        cfile = os.path.join(tmpdir, "check.pyc")
        for root, dirs, files in os.walk(GLOBAL_PLUGINS_DIR):
            if "__pycache__" in dirs:
                dirs.remove("__pycache__")
            for f in files:
                if f.endswith(".py"):
                    path = os.path.join(root, f)
                    try:
                        py_compile.compile(path, cfile=cfile, doraise=True)
                        print(f"  OK: {os.path.relpath(path, ROOT_DIR)}")
                    except py_compile.PyCompileError as e:
                        print(f"  SYNTAX ERROR in {path}: {e}")
                        errors += 1
    return errors == 0


def run_unit_tests():
    print("\nRunning unit tests...")
    import nvda_mocks
    nvda_mocks.install_mocks()
    loader = unittest.TestLoader()
    suite = loader.discover(os.path.dirname(__file__), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return result.wasSuccessful()


def check_translations():
    print("\nChecking translation MO files with gettext...")
    import gettext
    from check_i18n import check_language
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale"))
    for lang in ("tr", "en", "es"):
        code_strings, entries, missing = check_language(lang)
        if missing:
            print(f"  ERROR: {lang} has {len(missing)} missing translation strings: {missing}")
            return False
        mo = os.path.join(base, lang, "LC_MESSAGES", "nvda.mo")
        if not os.path.exists(mo):
            print(f"  ERROR: Missing {mo}")
            return False
        try:
            with open(mo, "rb") as f:
                t = gettext.GNUTranslations(f)
            if not t._catalog or t._charset != "UTF-8":
                print(f"  ERROR: {lang} MO file invalid charset: {t._charset}")
                return False
            print(f"  OK: {lang} MO valid ({len(t._catalog)} entries, 0 missing, charset={t._charset})")
        except Exception as e:
            print(f"  ERROR loading {mo}: {e}")
            return False
    return True


if __name__ == "__main__":
    syntax_ok = check_syntax()
    if not syntax_ok:
        print("\nSyntax check FAILED!")
        sys.exit(1)

    trans_ok = check_translations()
    if not trans_ok:
        print("\nTranslations check FAILED!")
        sys.exit(1)

    tests_ok = run_unit_tests()
    if not tests_ok:
        print("\nUnit tests FAILED!")
        sys.exit(1)

    print("\nAll tests PASSED successfully!")
    sys.exit(0)

