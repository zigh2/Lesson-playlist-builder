import re
from pathlib import Path

from app_version import read_version

ROOT = Path(__file__).resolve().parent.parent


def test_version_file_format_and_changelog():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d+\.\d+(\.\d+)?(-\d{6})?", version), version
    assert read_version() == version
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(r"^##\s+v?" + re.escape(version) + r"(\s|$)", changelog, re.M)


def test_release_notes_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("release_notes", ROOT / "scripts" / "release_notes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = "# سجل\n\n## v1.2 — 2026-01-01\n- أ\n- ب\n\n## v1.1\n- ج\n"
    assert mod.extract(text, "1.2") == "- أ\n- ب"
    assert mod.extract(text, "9.9") == ""
