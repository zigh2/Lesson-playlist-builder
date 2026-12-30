# -*- mode: python ; coding: utf-8 -*-
"""
بناء نسخة تنفيذية واحدة (onefile) وصغيرة لمنظّم قوائم التشغيل الصوتية.

    pyinstaller --noconfirm --clean lesson_playlist_builder.spec

اسم الناتج من المتغير LPB_EXE_NAME (مثال: LessonPlaylistBuilder-v0.11-301226)؛ وإلا LessonPlaylistBuilder.
أسباب صغر الحجم:
  1) نستعمل PySide6-Essentials (QtCore/QtGui/QtWidgets فقط) بدل PySide6 الكاملة.
  2) نستبعد وحدات Qt غير المستعملة، ونحذف من الحزمة مكتبات ضخمة لا يحتاجها التطبيق
     (opengl32sw ~20MB، d3dcompiler، Qt6Pdf، Qt6Quick/Qml، Qt6Svg...) وملفات الترجمة.
  3) بلا UPX عمداً: ضغطه لمكتبات Qt يعطّلها أحياناً ويرفع إنذارات مضادات الفيروسات الكاذبة.
"""
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH)  # noqa: F821  (يعرّفه PyInstaller)
EXE_NAME = os.environ.get("LPB_EXE_NAME", "LessonPlaylistBuilder")

# mutagen يستورد وحدات الصيغ (mp3/flac/...) داخل الدوال فلا يراها PyInstaller تلقائياً
hiddenimports = collect_submodules("mutagen")

excludes = [
    # مكتبة بايثون القياسية غير المستعملة
    "tkinter", "unittest", "pydoc", "doctest", "lib2to3", "pip", "setuptools", "distutils",
    # وحدات Qt غير المستعملة (التطبيق يستعمل QtCore وQtGui وQtWidgets فقط)
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSvg", "PySide6.QtSvgWidgets",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtDBus", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtPrintSupport",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization",
]

a = Analysis(  # noqa: F821
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "VERSION"), ".")],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# ملفات ثنائية/بيانات ضخمة لا يحتاجها التطبيق (تُطابَق بالاسم دون لاحقة ولا بادئة lib)
_DROP_BINARY_PREFIXES = (
    "opengl32sw", "d3dcompiler", "qt6pdf", "qt6quick", "qt6qml", "qt6virtualkeyboard",
    "qt6svg", "qt6network", "qt6opengl", "qt6test",
    "qpdf", "qsvg", "qtiff", "qwebp", "qicns", "qtga", "qwbmp", "qsvgicon",
)


def _keep_binary(entry) -> bool:
    name = Path(entry[0]).name.lower()
    if name.startswith("lib"):
        name = name[3:]
    return not name.startswith(_DROP_BINARY_PREFIXES)


def _keep_data(entry) -> bool:
    dest = entry[0].replace("\\", "/").lower()
    return "/translations/" not in dest and not dest.endswith(".qm")


a.binaries = [b for b in a.binaries if _keep_binary(b)]
a.datas = [d for d in a.datas if _keep_data(d)]

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,          # نافذة رسومية بلا شاشة سوداء
    disable_windowed_traceback=False,
)
