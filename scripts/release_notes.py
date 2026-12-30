#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يطبع ملاحظات إصدار من CHANGELOG.md: القسم الذي عنوانه «## v<VERSION> ...» حتى القسم التالي.

    python scripts/release_notes.py 0.13-301226
"""
import re
import sys
from pathlib import Path


def extract(changelog: str, version: str) -> str:
    lines = changelog.splitlines()
    head = re.compile(r"^##\s+v?" + re.escape(version) + r"(\s|$)")
    start = next((i for i, line in enumerate(lines) if head.match(line)), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start + 1:end]).strip()


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: release_notes.py <version>", file=sys.stderr)
        return 2
    version = sys.argv[1].lstrip("v")
    path = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    notes = extract(text, version)
    print(notes or f"إصدار {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
