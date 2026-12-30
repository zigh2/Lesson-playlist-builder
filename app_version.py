# -*- coding: utf-8 -*-
"""
رقم الإصدار: مصدره الوحيد ملف VERSION في جذر المشروع.
يُقرأ من مجلد الشيفرة عند التشغيل من المصدر، ومن مجلد الحزمة المؤقت (sys._MEIPASS) في النسخة التنفيذية (.exe).
"""
import sys
from pathlib import Path

FALLBACK_VERSION = "0.0-unknown"


def _candidate_dirs():
    frozen_dir = getattr(sys, "_MEIPASS", None)
    if frozen_dir:
        yield Path(frozen_dir)
    yield Path(__file__).resolve().parent


def read_version() -> str:
    for d in _candidate_dirs():
        try:
            text = (d / "VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            return text
    return FALLBACK_VERSION
