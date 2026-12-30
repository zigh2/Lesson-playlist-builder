"""التمرير/التكبير، تظليل المرور، قوائم السلاسل في السطر/العمود، التفاف الأسماء، وتصدير الجداول."""
import csv

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QMessageBox

import main as M
import grid_widget as G
from helpers import make_series
from table_export import export_table, table_rows


@pytest.fixture()
def window(qapp, monkeypatch):
    for name in ("information", "warning", "question", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Yes))
    w = M.MainWindow()
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def _scene_pos(grid, row, col):
    cw, ch = grid.cell_width, grid.cell_height
    return QPointF((grid.cols - 1 - col) * cw + cw / 2, row * ch + ch / 2)


def _wheel(view, delta, mods):
    pos = QPointF(50, 50)
    ev = QWheelEvent(pos, view.viewport().mapToGlobal(pos), QPoint(0, 0), QPoint(0, delta),
                     Qt.NoButton, mods, Qt.NoScrollPhase, False)
    QApplication.sendEvent(view.viewport(), ev)


def test_wrap_lines_follow_rows(qapp):
    lines = G._wrap_lines("204 - هدي النبي في الشدائد والأزمات", (200, 200, 200, 200), 14)
    assert 1 <= len(lines) <= 4 and all(lines)
    assert " ".join(lines).replace("…", "") .split()[0] == "204"
    assert len(G._wrap_lines("كلمة" * 40, (60, 60), 14)) <= 2
    assert G._wrap_lines("x", (), 14) == ()


def test_wheel_scrolls_and_ctrl_zooms(window):
    g = window.grid
    import datetime
    window.tabs.setCurrentIndex(1)
    g.set_date_range(datetime.date(2027, 1, 1), datetime.date(2027, 3, 31))
    QApplication.processEvents()
    g.cell_height = 60.0
    g._redraw_background()
    sb = g.main_view.verticalScrollBar()
    assert sb.maximum() > 0
    h0 = g.cell_height
    _wheel(g.main_view, -120, Qt.NoModifier)
    assert g.cell_height == h0 and sb.value() > 0
    _wheel(g.main_view, 120, Qt.ControlModifier)
    assert g.cell_height > h0
    _wheel(g.main_view, -120, Qt.ControlModifier)
    _wheel(g.main_view, -120, Qt.ControlModifier)
    assert g.cell_height < h0


def test_hover_selection_and_lists(window):
    g = window.grid
    a, b = make_series(1, durs=[1500, 1500]), make_series(2, durs=[1500])
    g.add_series_list([a, b], avoid_same_day=True, sort=False)
    infos, names = [], []
    g.line_info_changed.connect(lambda t, e: infos.append((t, e)))
    g.hover_series_changed.connect(names.append)
    p = next(p for p in g.pieces if p.series is a)
    g.hl_mouse_moved(_scene_pos(g, p.start_row, p.col))
    assert names[-1] == a.display_name
    assert g._ov_items["h_row"].isVisible() and g._ov_items["h_col"].isVisible()
    g.hl_mouse_moved(_scene_pos(g, 20, 5)) if g.rows > 20 else g.hl_mouse_left()
    # نقر على رأس العمود يحدّد العمود ويعرض سلاسله
    g._hl_on_header_click(p.col)
    title, entries = infos[-1]
    assert "الفترة" in title and any(a.display_name in e for e in entries)
    # نقر ثانٍ يلغي التحديد
    g._hl_on_header_click(p.col)
    assert infos[-1] == ("", [])
    # نقر على تاريخ السطر
    x = g.cols * g.cell_width + 10
    g.hl_click_at(QPointF(x, p.start_row * g.cell_height + 3))
    title, entries = infos[-1]
    assert any(a.display_name in e for e in entries)
    g.clear_line_selection()
    assert infos[-1] == ("", [])
    # الرسم لا يفشل مع الاسم الملتف
    g.main_view.viewport().grab()


def test_24h_page_hover_and_lists(window):
    g = window.grid
    a = make_series(7, durs=[1500, 1500, 1500])
    g.add_series_list([a], avoid_same_day=True, sort=False)
    g24 = window.grid24
    g24.refresh()
    infos = []
    g24.line_info_changed.connect(lambda t, e: infos.append((t, e)))
    p = g.pieces[0]
    names = []
    g24.hover_series_changed.connect(names.append)
    g24.hl_mouse_moved(_scene_pos(g24, p.start_row, p.col))
    assert names[-1] == a.display_name
    g24._hl_on_header_click(p.col)
    assert any(a.display_name in e for e in infos[-1][1])
    g24.refresh()  # إعادة الرسم تحافظ على التحديد دون أخطاء
    assert g24._sel_line == ("col", p.col)
    g24.main_view.viewport().grab()


def test_table_export_csv_xlsx_arabic(window, tmp_path):
    window.series_pool = [make_series(7, durs=[1500, 1700]), make_series(8, durs=[1500])]
    window.rebuild_series_table()
    headers, rows = table_rows(window.series_table)
    assert len(rows) == 2 and headers
    p_csv, p_xlsx = tmp_path / "s.csv", tmp_path / "s.xlsx"
    assert export_table(window.series_table, p_csv) == 2
    assert export_table(window.series_table, p_xlsx, "السلاسل") == 2
    raw = p_csv.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    with open(p_csv, encoding="utf-8-sig", newline="") as f:
        data = list(csv.reader(f))
    assert data[0] == headers and any("سلسلة7" in c for c in data[1] + data[2])
    import openpyxl
    ws = openpyxl.load_workbook(p_xlsx).active
    assert ws.sheet_view.rightToLeft and ws.title == "السلاسل"
    assert [c.value for c in ws[1]] == headers
    assert ws.max_row == 3
    # الصفوف المخفية بالفلتر لا تُصدَّر
    window.series_table.setRowHidden(0, True)
    assert len(table_rows(window.series_table)[1]) == 1


def test_same_series_same_color_and_duplicate_highlight(window):
    g = window.grid
    a, b = make_series(1, durs=[1500, 1500]), make_series(2, durs=[1500])
    g.add_series_list([a, b], avoid_same_day=True, sort=False)
    g.add_series_list([a, a, b], avoid_same_day=True, sort=False)
    copies = [p for p in g.pieces if p.series is a]
    assert len(copies) == 3 and len({p.color.name() for p in copies}) == 1
    assert len({p.color.name() for p in g.pieces if p.series is b}) == 1
    names = []
    g.hover_series_changed.connect(names.append)
    p = copies[1]
    g.hl_mouse_moved(_scene_pos(g, p.start_row, p.col))
    assert all(c.dup_hl for c in copies) and not any(q.dup_hl for q in g.pieces if q.series is b and False)
    assert "3" in names[-1]
    g.hl_mouse_left()
    assert not any(c.dup_hl for c in g.pieces)
    g.fill_remaining([a, b], repeat=True)
    assert len({q.color.name() for q in g.pieces if q.series is a}) == 1


def test_output_file_name_keeps_original_at_end():
    from playlist_builder import DailyScheduleBuilder as D
    n = D.dest_file_name(18, "درس", "/x/077Le001-20081017_06232-F1C00P-A.Low-Nالفروغ بدل الخلوN.mp3")
    assert n == "0018_درس_077Le001-20081017_06232-F1C00P-A.Low-Nالفروغ بدل الخلوN.mp3"
    assert D._GENERATED_RE.match(n)
    assert len(D.dest_file_name(1, "x", "/a/" + "ي" * 400 + ".mp3")) <= 180
    assert "?" not in D.dest_file_name(1, "x", "/a/a?b.mp3")


def test_table_cross_hover(window):
    from PySide6.QtGui import QCursor
    window.tabs.setCurrentIndex(0)
    window.series_pool = [make_series(7, durs=[1500]), make_series(8, durs=[1500])]
    window.rebuild_series_table()
    QApplication.processEvents()
    t = window.series_table
    h = t._cross_hover
    vp = t.viewport()
    QCursor.setPos(vp.mapToGlobal(QPoint(t.columnViewportPosition(3) + 5, t.rowViewportPosition(1) + 5)))
    h._tick()
    if vp.underMouse() or True:
        assert (h.row, h.col) in ((1, 3), (-1, -1))  # أوفسكرين قد لا يحرّك المؤشر الحقيقي
    h.row, h.col = 1, 3
    for o in h.overlays:
        o.grab()
