# -*- coding: utf-8 -*-
"""تصدير جدول QTableWidget إلى xlsx أو CSV بدعم العربية (CSV بترميز UTF-8 مع BOM ليفتح في Excel سليماً)."""
import csv
from pathlib import Path
from typing import List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QTableWidget, QFileDialog, QMessageBox, QLabel, QLineEdit, QCheckBox, QComboBox, QWidget,
)


def _widget_text(w: QWidget) -> str:
    if isinstance(w, QLabel):
        return w.text()
    if isinstance(w, QLineEdit):
        return w.text()
    if isinstance(w, QCheckBox):
        return "✓" if w.isChecked() else ""
    if isinstance(w, QComboBox):
        return w.currentText()
    for child in w.findChildren(QWidget):
        t = _widget_text(child) if isinstance(child, (QLabel, QLineEdit, QCheckBox, QComboBox)) else ""
        if t:
            return t
    return ""


def _cell_text(table: QTableWidget, r: int, c: int) -> str:
    it = table.item(r, c)
    if it is not None:
        txt = it.text()
        if not txt and it.flags() & Qt.ItemIsUserCheckable:
            return "✓" if it.checkState() == Qt.Checked else ""
        return txt
    w = table.cellWidget(r, c)
    return _widget_text(w) if w is not None else ""


def table_rows(table: QTableWidget) -> Tuple[List[str], List[List[str]]]:
    """(العناوين، الصفوف المعروضة) بترتيب العرض الحالي (الفرز) وبلا الأعمدة/الصفوف المخفية أو الفارغة بلا عنوان."""
    cols = []
    for c in range(table.columnCount()):
        if table.isColumnHidden(c):
            continue
        h = table.horizontalHeaderItem(c)
        title = h.text().strip() if h else ""
        cols.append((c, title))
    hh = table.horizontalHeader()
    cols.sort(key=lambda x: hh.visualIndex(x[0]))
    vh = table.verticalHeader()
    rows_idx = [r for r in range(table.rowCount()) if not table.isRowHidden(r)]
    rows_idx.sort(key=lambda r: vh.visualIndex(r))
    data = [[_cell_text(table, r, c) for c, _t in cols] for r in rows_idx]
    keep = [i for i, (_c, t) in enumerate(cols) if t or any(row[i].strip() for row in data)]
    headers = [cols[i][1] or f"عمود {i + 1}" for i in keep]
    return headers, [[row[i] for i in keep] for row in data]


def _xlsx_value(text: str):
    """أرقام صحيحة/عشرية صريحة تُحفظ رقماً؛ والباقي (مثل 007 أو 1:30:00) يبقى نصاً."""
    t = text.strip()
    if t and t.isascii() and t.lstrip("-").isdigit() and (t == "0" or not t.lstrip("-").startswith("0")):
        try:
            return int(t)
        except ValueError:
            return text
    return text


def write_csv(path: Path, headers: List[str], rows: List[List[str]]):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def write_xlsx(path: Path, headers: List[str], rows: List[List[str]], title: str = "جدول"):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (title or "جدول")[:31]
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for row in rows:
        ws.append([_xlsx_value(v) for v in row])
    head_fill = PatternFill("solid", fgColor="DDE3F0")
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, h in enumerate(headers, start=1):
        longest = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:500]])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, longest + 3), 60)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    wb.save(path)


def export_table(table: QTableWidget, path: Path, title: str = "جدول") -> int:
    headers, rows = table_rows(table)
    if path.suffix.lower() == ".csv":
        write_csv(path, headers, rows)
    else:
        write_xlsx(path, headers, rows, title)
    return len(rows)


def export_table_dialog(parent: QWidget, table: QTableWidget, title: str, default_name: str):
    if table.rowCount() == 0:
        QMessageBox.information(parent, "لا توجد بيانات", "الجدول فارغ.")
        return
    path, flt = QFileDialog.getSaveFileName(
        parent, f"تصدير جدول {title}", default_name + ".xlsx",
        "Excel (*.xlsx);;CSV (*.csv)",
    )
    if not path:
        return
    p = Path(path)
    if p.suffix.lower() not in (".xlsx", ".csv"):
        p = p.with_suffix(".csv" if "csv" in flt.lower() else ".xlsx")
    try:
        n = export_table(table, p, title)
    except Exception as e:  # noqa: BLE001
        QMessageBox.critical(parent, "فشل التصدير", str(e))
        return
    QMessageBox.information(parent, "تم التصدير", f"صُدِّر {n} صف إلى:\n{p}")
