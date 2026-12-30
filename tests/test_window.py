"""جدول السلاسل (أعمدة مدد الحجز)، التثبيت في المشروع المحفوظ، والمعاينة (البداية/النهاية والشريطان)."""
import datetime
import json

import pytest
from PySide6.QtWidgets import QMessageBox

import main as M
from helpers import make_series
from library_scanner import FasilType, IntroIndex
from models import FasilConfig, OverrideSnapshot
from pathlib import Path
from playlist_builder import DailyScheduleBuilder


@pytest.fixture()
def window(qapp, monkeypatch):
    for name in ("information", "warning", "question", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Yes))
    w = M.MainWindow()
    yield w
    w.close()


def _row(table, number):
    return next(r for r in range(table.rowCount()) if table.item(r, 1).text() == number)


def test_series_table_has_bucket_columns(window):
    pool = [make_series(1, durs=[1200, 1700, 1900, 2400, 3300, 3600, 3700, 5400, 5500, 9000, 9500, 12000]),
            make_series(2, durs=[1500] * 5)]
    window.series_pool = pool
    window.rebuild_series_table()
    t = window.series_table
    headers = [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())]
    assert headers[8:14] == ["0:30", "1:00", "1:30", "2:00", "2:30", "أخرى"]
    assert "أطول مدة" in headers
    r1, r2 = _row(t, "001"), _row(t, "002")
    assert [t.item(r1, c).text() for c in range(8, 14)] == ["2", "4", "2", "1", "1", "2"]
    assert [t.item(r2, c).text() for c in range(8, 14)] == ["5", "0", "0", "0", "0", "0"]


def test_bucket_counts_ignore_unknown_durations():
    s = make_series(3, durs=[1500, 1500])
    s.materials[1].duration_seconds = None
    assert M._reservation_bucket_counts(s, [1, 1], 1800.0) == [1, 0, 0, 0, 0, 0]


def test_project_roundtrip_keeps_pin(window):
    pool = [make_series(1, durs=[1500] * 4), make_series(2, durs=[1500] * 3)]
    window.series_pool = pool
    window.rebuild_series_table()
    window.grid.add_series_list(pool)
    window.grid.set_pinned([window.grid.pieces[0]], True)
    data = json.loads(json.dumps(window._collect_full_project_dict(), ensure_ascii=False))
    assert data["grid8"]["pieces"][0]["pinned"] is True
    window.grid.clear_all()
    assert not window._apply_project_dict(data)
    assert sum(p.pinned for p in window.grid.pieces) == 1


def test_preview_has_times_and_strips(window):
    pool = [make_series(1, durs=[1200, 1700, 2400]), make_series(2, durs=[1500] * 2)]
    window.series_pool = pool
    window.grid.add_series_list(pool)
    fasil = FasilType("فواصل", Path("/f"), [(Path(f"/f/{i}.mp3"), 60.0 + 17 * i) for i in range(60)])
    builder = DailyScheduleBuilder(window.grid.snapshot_for_build(), OverrideSnapshot(), None, IntroIndex(),
                                   [FasilConfig(fasil, 100.0, 100.0)], 0.1, 1.0, True)
    start = window.grid.start_date
    results = builder.build_range(start, start + datetime.timedelta(days=1))
    window.current_daily_results = results
    window.current_daily_builder = builder
    window.preview_day_combo.blockSignals(True)
    for day in sorted(results):
        window.preview_day_combo.addItem(day.isoformat(), day)
    window.preview_day_combo.blockSignals(False)
    window.preview_day_combo.setCurrentIndex(0)
    window.show_selected_preview_day()
    table = window.preview_table
    assert table.columnCount() == 5 and table.rowCount() > 3
    assert table.item(0, 3).text() == "08:00:00"
    for r in range(table.rowCount() - 1):         # نهاية كل ملف = بداية التالي
        assert table.item(r, 4).text() == table.item(r + 1, 3).text()
    assert len(window.preview_strip.rows) == table.rowCount()
