#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
فحص نظافة المستودع (يعمل في CI قبل الاختبارات):
  - VERSION بصيغة صحيحة ويطابق ما يقرؤه التطبيق، وله قسم في CHANGELOG.md.
  - لا مفاتيح/أسرار مرفوعة (keystore وpem وenv...) ولا ملفات ضخمة.
  - كل workflow له permissions صريحة، وكل job (غير المستدعي لـ workflow آخر) له timeout-minutes.
  - تحذيرات فقط (لا تفشل): غياب LICENSE أو dependabot.yml.
يخرج برمز 1 عند أي خطأ.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".ruff_cache", ".pytest_cache", "venv", ".venv"}
FORBIDDEN_SUFFIXES = {".keystore", ".jks", ".pem", ".p12", ".pfx", ".key"}
FORBIDDEN_NAMES = {".env", "id_rsa", "id_ed25519"}
MAX_FILE_MB = 5

errors: list = []
warnings: list = []


def walk():
    for p in ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        if p.is_file():
            yield p


def check_version():
    vfile = ROOT / "VERSION"
    if not vfile.exists():
        errors.append("ملف VERSION غير موجود")
        return
    version = vfile.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+(\.\d+)?(-\d{6})?", version):
        errors.append(f"صيغة VERSION غير صحيحة: {version!r} (المتوقع مثل 0.11-301226)")
        return
    sys.path.insert(0, str(ROOT))
    from app_version import read_version
    if read_version() != version:
        errors.append(f"التطبيق يقرأ إصداراً مختلفاً عن VERSION: {read_version()!r} != {version!r}")
    changelog = ROOT / "CHANGELOG.md"
    if not changelog.exists():
        errors.append("CHANGELOG.md غير موجود")
    elif not re.search(r"^##\s+v?" + re.escape(version) + r"(\s|$)", changelog.read_text(encoding="utf-8"), re.M):
        errors.append(f"لا قسم لإصدار {version} في CHANGELOG.md (عنوان مثل «## v{version} — التاريخ»)")


def check_files():
    for p in walk():
        rel = p.relative_to(ROOT).as_posix()
        if p.suffix.lower() in FORBIDDEN_SUFFIXES or p.name in FORBIDDEN_NAMES:
            errors.append(f"ملف حساس لا يجوز رفعه: {rel}")
        if p.stat().st_size > MAX_FILE_MB * 1024 * 1024 and not rel.startswith("incoming/"):
            errors.append(f"ملف أكبر من {MAX_FILE_MB}MB: {rel}")


def check_workflows():
    try:
        import yaml
    except ImportError:
        warnings.append("PyYAML غير مثبّت: تخطّي فحص workflows")
        return
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):
        data = yaml.safe_load(wf.read_text(encoding="utf-8")) or {}
        if "permissions" not in data:
            errors.append(f"{wf.name}: بلا permissions صريحة على مستوى الملف")
        for name, job in (data.get("jobs") or {}).items():
            if "uses" in job:           # job يستدعي workflow آخر: لا يدعم timeout-minutes
                continue
            if "timeout-minutes" not in job:
                errors.append(f"{wf.name}: الـ job «{name}» بلا timeout-minutes")


def check_optional():
    if not (ROOT / "LICENSE").exists():
        warnings.append("لا يوجد LICENSE (اختيار الرخصة قرارك)")
    if not (ROOT / ".github" / "dependabot.yml").exists():
        warnings.append("لا يوجد .github/dependabot.yml")


def main() -> int:
    check_version()
    check_files()
    check_workflows()
    check_optional()
    for w in warnings:
        print(f"::warning::{w}")
    for e in errors:
        print(f"::error::{e}")
    print(f"hygiene: {len(errors)} خطأ، {len(warnings)} تحذير")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
