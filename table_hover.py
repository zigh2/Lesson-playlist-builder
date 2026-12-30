# -*- coding: utf-8 -*-
"""تظليل السطر والعمود تحت الفأرة في جداول QTableWidget: خفيف داخل الخلايا وواضح على الرؤوس."""
from typing import List

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QWidget

BODY_COLOR = QColor(76, 110, 245, 34)
HEADER_COLOR = QColor(76, 110, 245, 110)


class _Overlay(QWidget):
    """طبقة شفافة فوق الجدول أو رأسه، لا تلتقط الفأرة."""

    def __init__(self, parent: QWidget, hover: "TableHover", kind: str):
        super().__init__(parent)
        self.hover, self.kind = hover, kind
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(parent.rect())
        parent.installEventFilter(self)
        self.show()
        self.raise_()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.ChildAdded):
            self.setGeometry(self.parentWidget().rect())
            self.raise_()
        return False

    def paintEvent(self, _event):
        t = self.hover.table
        r, c = self.hover.row, self.hover.col
        p = QPainter(self)
        if self.kind == "body":
            if 0 <= r < t.rowCount() and not t.isRowHidden(r):
                p.fillRect(QRect(0, t.rowViewportPosition(r), self.width(), t.rowHeight(r)), BODY_COLOR)
            if 0 <= c < t.columnCount() and not t.isColumnHidden(c):
                p.fillRect(QRect(t.columnViewportPosition(c), 0, t.columnWidth(c), self.height()), BODY_COLOR)
        elif self.kind == "hheader":
            if 0 <= c < t.columnCount() and not t.isColumnHidden(c):
                h = t.horizontalHeader()
                p.fillRect(QRect(h.sectionViewportPosition(c), 0, h.sectionSize(c), self.height()), HEADER_COLOR)
        elif self.kind == "vheader":
            if 0 <= r < t.rowCount() and not t.isRowHidden(r):
                h = t.verticalHeader()
                p.fillRect(QRect(0, h.sectionViewportPosition(r), self.width(), h.sectionSize(r)), HEADER_COLOR)


class TableHover(QObject):
    """يتتبّع موضع المؤشر بمؤقت خفيف (يعمل حتى فوق عناصر الخلايا) ويظلّل السطر والعمود."""

    _instances: List["TableHover"] = []
    _timer = None

    def __init__(self, table: QTableView):
        super().__init__(table)
        self.table = table
        self.row = -1
        self.col = -1
        self.overlays = [
            _Overlay(table.viewport(), self, "body"),
            _Overlay(table.horizontalHeader().viewport(), self, "hheader"),
            _Overlay(table.verticalHeader().viewport(), self, "vheader"),
        ]
        TableHover._instances.append(self)
        if TableHover._timer is None:
            TableHover._timer = QTimer()
            TableHover._timer.setInterval(50)
            TableHover._timer.timeout.connect(TableHover._tick_all)
            TableHover._timer.start()
        table.destroyed.connect(lambda *_: self._forget())

    def _forget(self):
        if self in TableHover._instances:
            TableHover._instances.remove(self)

    @staticmethod
    def _tick_all():
        for inst in list(TableHover._instances):
            try:
                inst._tick()
            except RuntimeError:
                inst._forget()

    def _tick(self):
        t = self.table
        if not t.isVisible():
            return
        gp = QCursor.pos()
        r = c = -1
        vp = t.viewport()
        pos = vp.mapFromGlobal(gp)
        if vp.rect().contains(pos):
            r, c = t.rowAt(pos.y()), t.columnAt(pos.x())
        else:
            hh, vh = t.horizontalHeader(), t.verticalHeader()
            hp = hh.viewport().mapFromGlobal(gp)
            vp2 = vh.viewport().mapFromGlobal(gp)
            if hh.viewport().rect().contains(hp):
                c = hh.logicalIndexAt(hp.x())
            elif vh.isVisible() and vh.viewport().rect().contains(vp2):
                r = vh.logicalIndexAt(vp2.y())
        if (r, c) != (self.row, self.col) or self._scrolled():
            self.row, self.col = r, c
            for o in self.overlays:
                o.update()

    def _scrolled(self) -> bool:
        key = (self.table.verticalScrollBar().value(), self.table.horizontalScrollBar().value())
        if key != getattr(self, "_scroll_key", None):
            self._scroll_key = key
            return True
        return False


def install_table_hover(table: QTableView):
    if not getattr(table, "_cross_hover", None):
        table._cross_hover = TableHover(table)
        table.setMouseTracking(True)


def install_on_all(root: QWidget):
    for t in root.findChildren(QAbstractItemView):
        if isinstance(t, QTableView) and not isinstance(t, QHeaderView):
            install_table_hover(t)
