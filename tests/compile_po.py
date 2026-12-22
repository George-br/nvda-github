# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Simple .po to .mo compiler for NVDA addon localization."""

import os
import struct


def unescape(s):
    # Properly decode C-style escape sequences
    out = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "\\" and i + 1 < n:
            c = s[i + 1]
            if c == "n":
                out.append("\n")
                i += 2
            elif c == "t":
                out.append("\t")
                i += 2
            elif c == "r":
                out.append("\r")
                i += 2
            elif c == '"':
                out.append('"')
                i += 2
            elif c == "\\":
                out.append("\\")
                i += 2
            else:
                out.append("\\" + c)
                i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def parse_po_entries(po_path):
    with open(po_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    entries = {}
    current_msgid = None
    current_msgstr = None
    state = None

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith('msgid "'):
            if current_msgid is not None and current_msgstr is not None:
                key = unescape(current_msgid)
                if key in entries:
                    raise ValueError(f"Duplicate msgid in {po_path}: {key!r}")
                entries[key] = unescape(current_msgstr)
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

    if current_msgid is not None and current_msgstr is not None:
        key = unescape(current_msgid)
        if key in entries:
            raise ValueError(f"Duplicate msgid in {po_path}: {key!r}")
        entries[key] = unescape(current_msgstr)

    return entries


def compile_po_to_mo(po_path, mo_path):
    entries = parse_po_entries(po_path)

    # Prepare keys and translations
    keys = sorted(entries.keys())
    # Ensure header (empty msgid) is first
    if "" in keys:
        keys.remove("")
        keys.insert(0, "")

    orig_table = []
    trans_table = []
    orig_strings = b""
    trans_strings = b""

    for k in keys:
        k_bytes = k.encode("utf-8") + b"\x00"
        v_bytes = entries[k].encode("utf-8") + b"\x00"

        orig_table.append((len(k.encode("utf-8")), len(orig_strings)))
        orig_strings += k_bytes

        trans_table.append((len(entries[k].encode("utf-8")), len(trans_strings)))
        trans_strings += v_bytes

    count = len(keys)
    header_size = 7 * 4
    orig_table_offset = header_size
    trans_table_offset = orig_table_offset + count * 8
    strings_offset = trans_table_offset + count * 8

    # Adjust offsets
    orig_table_final = [(l, offset + strings_offset) for l, offset in orig_table]
    trans_table_final = [(l, offset + strings_offset + len(orig_strings)) for l, offset in trans_table]

    output = bytearray()
    # Magic
    output.extend(struct.pack("Iiiiiii", 0x950412DE, 0, count, orig_table_offset, trans_table_offset, 0, 0))

    for length, offset in orig_table_final:
        output.extend(struct.pack("ii", length, offset))

    for length, offset in trans_table_final:
        output.extend(struct.pack("ii", length, offset))

    output.extend(orig_strings)
    output.extend(trans_strings)

    os.makedirs(os.path.dirname(mo_path), exist_ok=True)
    with open(mo_path, "wb") as f:
        f.write(output)
    print(f"Compiled {po_path} -> {mo_path} ({count} messages)")


if __name__ == "__main__":
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon", "locale"))
    for lang in ("tr", "en", "es"):
        po = os.path.join(base, lang, "LC_MESSAGES", "nvda.po")
        mo = os.path.join(base, lang, "LC_MESSAGES", "nvda.mo")
        if os.path.exists(po):
            compile_po_to_mo(po, mo)
