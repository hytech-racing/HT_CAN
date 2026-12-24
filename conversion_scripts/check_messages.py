"""
Validate json_lib/messages.json before any code is generated.

Checks:
  - messages are listed in CAN arbitration priority order (highest priority first)
  - no two messages share a CAN ID or a name
  - no message uses an ID owned by a DBC in imported_dbcs/ (merge_dbcs.py would
    otherwise silently move it to a different ID)

Usage:
  python conversion_scripts/check_messages.py          # check, exit 1 on failure
  python conversion_scripts/check_messages.py --fix    # rewrite messages.json in priority order
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MESSAGES_PATH = ROOT / "json_lib" / "messages.json"
IMPORTED_DBC_DIR = ROOT / "imported_dbcs"


def frame_id(msg):
    return int(msg["id"], 0) if isinstance(msg["id"], str) else msg["id"]


def priority_key(msg):
    can_id = frame_id(msg)
    if msg.get("is_extended", False):
        return (can_id >> 18, 1, can_id & 0x3FFFF)
    return (can_id, 0, 0)


def describe(msg):
    kind = "extended" if msg.get("is_extended", False) else "standard"
    return f"{msg['name']} ({frame_id(msg):#x}, {kind})"


def check_order(messages):
    errors = []
    for prev, cur in zip(messages, messages[1:]):
        if priority_key(cur) < priority_key(prev):
            errors.append(f"out of order: {describe(cur)} is listed after {describe(prev)}")
    return errors


def check_duplicates(messages):
    errors = []
    seen_ids = {}
    seen_names = set()
    for msg in messages:
        key = (msg.get("is_extended", False), frame_id(msg))
        if key in seen_ids:
            errors.append(f"duplicate ID: {describe(msg)} and {seen_ids[key]}")
        else:
            seen_ids[key] = describe(msg)
        if msg["name"] in seen_names:
            errors.append(f"duplicate name: {msg['name']}")
        seen_names.add(msg["name"])
    return errors


def check_imported(messages):
    dbc_paths = sorted(IMPORTED_DBC_DIR.glob("*.dbc"))
    if not dbc_paths:
        return []
    import cantools  # only needed when there are imported DBCs

    owned = {}
    for path in dbc_paths:
        for msg in cantools.database.load_file(path, strict=True).messages:
            owned[(msg.is_extended_frame, msg.frame_id)] = f"{msg.name} in {path.name}"

    errors = []
    for msg in messages:
        key = (msg.get("is_extended", False), frame_id(msg))
        if key in owned:
            errors.append(f"ID owned by imported DBC: {describe(msg)} collides with {owned[key]}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fix", action="store_true", help="rewrite messages.json in priority order")
    args = parser.parse_args()

    messages = json.loads(MESSAGES_PATH.read_text())

    if args.fix:
        messages = sorted(messages, key=priority_key)  # stable: equal keys keep their order
        MESSAGES_PATH.write_text(json.dumps(messages, indent=2, ensure_ascii=True) + "\n")
        print(f"sorted {len(messages)} messages in {MESSAGES_PATH.relative_to(ROOT)}")

    errors = check_order(messages) + check_duplicates(messages) + check_imported(messages)
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if any(e.startswith("out of order") for e in errors):
        print("run `python conversion_scripts/check_messages.py --fix` to sort messages.json", file=sys.stderr)
    if errors:
        return 1

    print(f"messages.json OK: {len(messages)} messages, priority ordered, no duplicate or imported-DBC IDs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
