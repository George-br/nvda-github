# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Check all translatable strings in Python code and synchronize PO files."""

import ast
import glob
import os
import re


def find_strings_in_code():
    code_strings = set()
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "globalPlugins", "github"))
    for py_file in glob.glob(os.path.join(base, "*.py")):
        with open(py_file, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=py_file)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_":
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    code_strings.add(node.args[0].value)
    return code_strings


def read_po_entries(po_path):
    entries = {}
    current_msgid = None
    current_msgstr = None
    state = None
    with open(po_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith('msgid "'):
                if current_msgid is not None:
                    entries[current_msgid] = current_msgstr
                current_msgid = line[7:-1]
                current_msgstr = ""
                state = "msgid"
            elif line.startswith('msgstr "'):
                current_msgstr = line[8:-1]
                state = "msgstr"
            elif line.startswith('"') and line.endswith('"'):
                content = line[1:-1]
                if state == "msgid":
                    current_msgid += content
                elif state == "msgstr":
                    current_msgstr += content
    if current_msgid is not None:
        entries[current_msgid] = current_msgstr

    unescaped = {}
    for k, v in entries.items():
        uk = k.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")
        uv = v.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")
        unescaped[uk] = uv
    return unescaped


def check_language(lang):
    code_strings = find_strings_in_code()
    po_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale", lang, "LC_MESSAGES", "nvda.po"))
    entries = read_po_entries(po_path)

    missing = []
    for s in sorted(code_strings):
        if s not in entries:
            missing.append(s)
    return code_strings, entries, missing


def verify_placeholders(entries):
    """Verifies format specifier consistency between msgid and msgstr."""
    fmt_pattern = re.compile(r"%[0-9.-]*[sdifoxX]")
    mismatches = []
    for mid, mstr in entries.items():
        if not mid or not mstr:
            continue
        id_pct = fmt_pattern.findall(mid)
        str_pct = fmt_pattern.findall(mstr)
        if len(id_pct) != len(str_pct):
            mismatches.append((mid, mstr, id_pct, str_pct))
    return mismatches


if __name__ == "__main__":
    results = {}
    for lang in ("tr", "en", "es"):
        code_strings, entries, missing = check_language(lang)
        results[lang] = entries
        print(f"\nLanguage [{lang}]: Total in code={len(code_strings)}, Total in PO={len(entries)}, Missing from PO={len(missing)}")
        for m in missing:
            print(f"  Missing: {repr(m)}")

        fmt_errs = verify_placeholders(entries)
        if fmt_errs:
            print(f"  Format placeholder mismatches in {lang}: {len(fmt_errs)}")
            for item in fmt_errs:
                print(f"    {item[0]!r} -> {item[1]!r} (expected {item[2]}, found {item[3]})")
        else:
            print(f"  Format placeholders: OK")

    tr_keys = set(results["tr"].keys())
    en_keys = set(results["en"].keys())

    tr_only = tr_keys - en_keys
    en_only = en_keys - tr_keys

    print(f"\nKey differences:")
    print(f"  In TR but not EN: {len(tr_only)}")
    for k in tr_only:
        print(f"    {repr(k)}")
    print(f"  In EN but not TR: {len(en_only)}")
    for k in en_only:
        print(f"    {repr(k)}")

    for lang in ("tr", "en", "es"):
        empty_lang = [k for k, v in results[lang].items() if not v and k]
        print(f"\nEmpty translations in {lang.upper()}: {len(empty_lang)}")
        for k in empty_lang:
            print(f"    {repr(k)}")
