# -*- coding: utf-8 -*-
"""
لوحة الترتيب التفاعلية (Block Puzzle) لترتيب السلاسل على شبكة أيام × فقرات زمنية.

- كل عمود = فقرة زمنية ثابتة (نصف ساعة مثلاً) تتكرر يومياً، وعرضه ثابت =
  (عرض النافذة - عرض عمود تسميات الأيام) ÷ عدد الأعمدة، يتجاوب تلقائياً مع
  تغيير حجم النافذة.
- كل سطر = يوم واحد؛ عدد الأسطر = المدى بين تاريخ البداية وتاريخ النهاية.
- كل سلسلة شكل: ارتفاعه بعدد المواد، وعرض كل مادة يُحسب من مدتها (+ مدة بادئة
  السلسلة إن وُجدت) بعدد الفترات. يمكن سحبها لأي مكان فارغ يتسع لبصمتها.
- التكبير/التصغير بدولاب الفأرة يُغيّر ارتفاع المربعات فقط (لا العرض).
- رأس ثابت أعلى الشبكة يعرض بداية ونهاية كل عمود (مثال: 8:00 / 8:30).
- تسميات الأيام (اسم اليوم + التاريخ) تظهر يمين كل سطر.
- التراجع (Ctrl+Z) يشمل: النقل، الإضافة، الحذف، المسح الكامل، والترتيب العشوائي.
- أي تغيير في الأبعاد (مدة الفقرة/عدد الأعمدة/عدد الأيام/بادئات السلاسل) يمر عبر
  relayout() الذي يحاول إبقاء كل قطعة بمكانها، وينقلها لأقرب مكان فارغ إن لزم، ولا يحذف
  قطعة إلا إن استحال وضعها إطلاقاً (ويمكن معاينة ذلك مسبقاً بـ dry_run).
"""
import math
import random
import time
from functools import lru_cache
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QEvent
from PySide6.QtGui import QBrush, QColor, QPen, QFont, QPainter, QFontMetricsF, QKeySequence, QPixmap, QCursor
from PySide6.QtWidgets import (
    QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsItem,
    QWidget, QVBoxLayout, QSizePolicy, QMenu,
)

from library_scanner import SeriesInfo
from models import GridSnapshot, PieceSnap, OverrideSnapshot

DAY_LABEL_WIDTH = 190
HEADER_HEIGHT = 40
DEFAULT_CELL_HEIGHT = 34
MIN_CELL_HEIGHT = 10
MAX_CELL_HEIGHT = 110
MIN_CELL_WIDTH = 26
MAX_UNDO = 50

ARABIC_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]

PALETTE = [
    "#4C6EF5", "#12B886", "#F59F00", "#E8590C", "#E64980", "#7048E8",
    "#1098AD", "#82C91E", "#F03E3E", "#845EF7", "#0CA678", "#FAB005",
    "#3B5BDB", "#0B7285", "#D9480F", "#A61E4D",
]

BG_LINE_COLOR = QColor("#33343a")
DAY_TEXT_COLOR = QColor("#d8d9dc")
HEADER_TEXT_COLOR_1 = QColor("#e6e7ea")
HEADER_TEXT_COLOR_2 = QColor("#8a8b91")
SEP_COLOR = QColor("#55565c")
STRIPE_COLOR = QColor(255, 255, 255, 8)


def set_canvas_theme(mode: str):
    """يضبط ألوان خطوط وأرقام اللوحتين بحسب الوضع (فاتح/داكن)؛ تُعاد الرسم بـ apply_theme()."""
    global BG_LINE_COLOR, DAY_TEXT_COLOR, HEADER_TEXT_COLOR_1, HEADER_TEXT_COLOR_2, SEP_COLOR, STRIPE_COLOR
    if mode == "light":
        BG_LINE_COLOR = QColor("#dde0e6")
        DAY_TEXT_COLOR = QColor("#3a3e47")
        HEADER_TEXT_COLOR_1 = QColor("#1c1e23")
        HEADER_TEXT_COLOR_2 = QColor("#7b808b")
        SEP_COLOR = QColor("#b9bdc6")
        STRIPE_COLOR = QColor(0, 0, 0, 10)
    else:
        BG_LINE_COLOR = QColor("#33343a")
        DAY_TEXT_COLOR = QColor("#d8d9dc")
        HEADER_TEXT_COLOR_1 = QColor("#e6e7ea")
        HEADER_TEXT_COLOR_2 = QColor("#8a8b91")
        SEP_COLOR = QColor("#55565c")
        STRIPE_COLOR = QColor(255, 255, 255, 8)

_UNSET = object()


def _fmt_hm(total_minutes: int) -> str:
    total_minutes = total_minutes % (24 * 60)
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


# ---------------------------------------------------------------------------
# اسم السلسلة داخل القطعة: نص أفقي يلتف على المواد (السطر الأول على أول مادة، ثم الثانية...)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=8192)
def _wrap_lines(name: str, widths: Tuple[int, ...], px: int) -> Tuple[str, ...]:
    """يقسم الاسم إلى أسطر؛ السطر i يتسع لعرض widths[i] بكسل. الفائض في آخر سطر يُختصر بـ …"""
    n = len(widths)
    if n == 0 or not name:
        return ()
    f = QFont()
    f.setPixelSize(px)
    fm = QFontMetricsF(f)
    queue = name.split()
    lines: List[str] = []
    while queue and len(lines) < n:
        avail = max(widths[len(lines)], 1)
        cur = ""
        while queue:
            cand = queue[0] if not cur else cur + " " + queue[0]
            if fm.horizontalAdvance(cand) <= avail:
                cur = cand
                queue.pop(0)
            else:
                break
        if not cur:  # كلمة وحدها أعرض من السطر: تُقصّ
            word = queue.pop(0)
            k = len(word)
            while k > 1 and fm.horizontalAdvance(word[:k]) > avail:
                k -= 1
            cur = word[:k]
            if word[k:]:
                queue.insert(0, word[k:])
        lines.append(cur)
    if queue and lines:
        merged = lines[-1] + " " + " ".join(queue)
        lines[-1] = fm.elidedText(merged, Qt.ElideRight, max(widths[len(lines) - 1], 1))
    return tuple(lines)


_NAME_SHADOW = QColor(0, 0, 0, 150)
_NAME_PAD = 4


def name_pixel_size(cw: float, ch: float) -> int:
    """حجم الخط بالبكسل: يتناسب مع ارتفاع الصف (فيكبر ويصغر مع Ctrl+عجلة الفأرة)."""
    return int(round(max(0.0, min(ch * 0.42, cw * 0.30, 40.0))))


def draw_series_name(painter: QPainter, name: str, row_widths: List[int], max_w: int,
                     cw: float, ch: float, backdrop: bool = False):
    """يرسم اسم السلسلة أفقياً داخل صفوف القطعة (محاذاة لليمين، السطر i داخل الصف i)."""
    px = name_pixel_size(cw, ch)
    if px < 7 or not row_widths:
        return
    widths = tuple(int(rw * cw - 2 * _NAME_PAD) for rw in row_widths)
    lines = _wrap_lines(name, widths, px)
    if not lines:
        return
    painter.save()
    f = QFont()
    f.setPixelSize(px)
    painter.setFont(f)
    painter.setLayoutDirection(Qt.RightToLeft)
    flags = int(Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter | Qt.TextSingleLine)
    fm = QFontMetricsF(f)
    for i, line in enumerate(lines):
        row_w = row_widths[i]
        x0 = (max_w - row_w) * cw
        rect = QRectF(x0 + _NAME_PAD, i * ch + 1, row_w * cw - 2 * _NAME_PAD, ch - 2)
        if backdrop:  # قطعة مثبّتة (خلفية مخطّطة): شريط داكن خلف النص ليبقى مقروءاً
            tw = min(fm.horizontalAdvance(line) + 8, rect.width() + 2)
            th = min(fm.height() + 2, ch - 2)
            pill = QRectF(rect.right() - tw + 2, rect.center().y() - th / 2, tw, th)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 175))
            painter.drawRoundedRect(pill, 3, 3)
        painter.setPen(_NAME_SHADOW)
        painter.drawText(rect.translated(1, 1), flags, line)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, flags, line)
    painter.restore()


def cells_for_duration(duration_seconds: Optional[float], slot_seconds: float) -> int:
    """عدد الفترات (نصف الساعة أو أي مدة فقرة أخرى) اللازمة لاستيعاب مدة معينة، بحد أدنى فترة واحدة."""
    if not duration_seconds or duration_seconds <= 0 or slot_seconds <= 0:
        return 1
    return max(1, math.ceil(duration_seconds / slot_seconds - 1e-9))


def series_row_widths(series: SeriesInfo, slot_seconds: float, intro_seconds: float = 0.0) -> List[int]:
    """
    عرض كل مادة على حدة بالفترات، بنفس ترتيب مواد السلسلة. تُضاف مدة بادئة السلسلة
    (إن وُجدت) إلى مدة كل مادة قبل الحساب، لأن البادئة تُبثّ قبل المادة ضمن نفس الحجز.
    """
    if not series.materials:
        return [1]
    return [
        cells_for_duration((m.duration_seconds + intro_seconds) if m.duration_seconds else None, slot_seconds)
        for m in series.materials
    ]


# ---------------------------------------------------------------------------
# خوارزمية الإيجاد السريع لأول مكان مناسب (First-Fit) بالأقنعة البتّية
# ---------------------------------------------------------------------------
# كل عمود في اللوحة يُمثَّل بعدد صحيح (bitmask) تدل بتّته رقم r على أن السطر r مشغول.
# أي سلسلة بعروض موادها (widths) لها "قناع" لكل إزاحة أفقية k: المواد التي عرضها > k.
# السطور الممنوع البدء منها = OR لإزاحات قناع العمود، تُحسب بحيلة "التمدّد" (smear)
# في عدد خطوات لوغاريتمي بدل المرور على كل خلية؛ فيصبح البحث في ميكروثواني.

def _smear_down(x: int, length: int) -> int:
    """OR لكل (x >> t) حيث t في [0, length) بعدد خطوات لوغاريتمي."""
    result = x
    covered = 1
    while covered < length:
        step = min(covered, length - covered)
        result |= result >> step
        covered += step
    return result


class _Shape:
    """بصمة سلسلة: n = عدد المواد (الأسطر)، max_w = أقصى عرض، runs[k] = مقاطع متصلة من المواد عرضها > k."""
    __slots__ = ("n", "max_w", "runs", "ints")

    def __init__(self, widths: Tuple[int, ...]):
        self.n = len(widths)
        self.max_w = max(widths) if widths else 1
        self.runs: List[List[Tuple[int, int]]] = []
        self.ints: List[int] = []
        for k in range(self.max_w):
            runs: List[Tuple[int, int]] = []
            mask = 0
            start = None
            for i, w in enumerate(widths):
                if w > k:
                    mask |= 1 << i
                    if start is None:
                        start = i
                elif start is not None:
                    runs.append((start, i - start))
                    start = None
            if start is not None:
                runs.append((start, self.n - start))
            self.runs.append(runs)
            self.ints.append(mask)


@lru_cache(maxsize=2048)
def _shape_of(widths: Tuple[int, ...]) -> _Shape:
    return _Shape(widths)


def _first_fit(shape: _Shape, masks: List[int], cols: int, rows: int,
               bad_starts: int = 0, start_col: int = 0) -> Optional[Tuple[int, int]]:
    """
    أول مكان يتسع للبصمة: عموداً عموداً من اليمين (العمود 0)، وضمن كل عمود من السطر الأول
    فنازلاً. يعيد (سطر، عمود) أو None. bad_starts = أسطر ممنوع البدء منها (مثلاً منعاً لتكرار
    السلسلة في نفس اليوم).
    """
    n, max_w = shape.n, shape.max_w
    if n > rows or max_w > cols:
        return None
    limit = (1 << (rows - n + 1)) - 1
    for c in range(max(0, start_col), cols - max_w + 1):
        bad = bad_starts
        for k, runs in enumerate(shape.runs):
            occ = masks[c + k]
            if occ:
                for s_, length in runs:
                    bad |= _smear_down(occ, length) >> s_
        free = ~bad & limit
        if free:
            return (free & -free).bit_length() - 1, c
    return None


def _apply_shape(shape: _Shape, masks: List[int], row: int, col: int) -> None:
    for k, m in enumerate(shape.ints):
        masks[col + k] |= m << row


def _row_mask(n: int, row: int) -> int:
    return ((1 << n) - 1) << row


# ---------------------------------------------------------------------------
# مظهر التثبيت: تهشير بخطوط مائلة بلون معاكس لقطعة السلسلة
# ---------------------------------------------------------------------------
_HATCH_CACHE: Dict[int, QBrush] = {}


def _contrast_color(base: QColor) -> QColor:
    lum = 0.299 * base.red() + 0.587 * base.green() + 0.114 * base.blue()
    return QColor(15, 15, 18, 235) if lum > 150 else QColor(255, 255, 255, 235)


def _hatch_brush(color: QColor) -> QBrush:
    key = color.rgba()
    brush = _HATCH_CACHE.get(key)
    if brush is None:
        pm = QPixmap(10, 10)
        pm.fill(Qt.transparent)
        pt = QPainter(pm)
        pt.setRenderHint(QPainter.Antialiasing, True)
        pt.setPen(QPen(color, 2.4))
        pt.drawLine(-2, 12, 12, -2)
        pt.drawLine(-3, 3, 3, -3)
        pt.drawLine(7, 13, 13, 7)
        pt.end()
        brush = QBrush(pm)
        _HATCH_CACHE[key] = brush
    return brush


# ---------------------------------------------------------------------------
class SeriesPieceItem(QGraphicsObject):
    """
    قطعة تمثّل سلسلة كاملة: طولها (عدد الصفوف) بعدد المواد، وعرض كل صف على حدة
    يُحسب من مدة تلك المادة (+ بادئتها) بعدد الفترات. كل الصفوف تشترك بنفس عمود
    البداية، وتمتد الصفوف الأطول أكثر نحو الفترات التالية (شكل متدرّج شبيه بالسلّم).
    """

    def __init__(self, series: SeriesInfo, grid: "SeriesGridWidget", color: str):
        super().__init__()
        self.series = series
        self.grid = grid
        self.row_widths = grid._widths_for(series)
        self.color = QColor(color)
        self.start_row = 0
        self.col = 0
        self.pinned = False      # مثبّتة: تُستثنى من الترتيب العشوائي
        self.dup_hl = False      # تظليل مؤقت لنسخ سلسلة مكرّرة عند المرور فوق إحداها
        self.conflict = False    # مكرّرة في نفس اليوم مع قطعة أخرى لنفس السلسلة (ترتيب يدوي)
        self._press_offset = QPointF(0, 0)

        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(5)
        self.setCursor(Qt.OpenHandCursor)

    @property
    def n_cells(self) -> int:
        return max(len(self.row_widths), 1)

    @property
    def width_cells(self) -> int:
        """أقصى عرض بين كل صفوف القطعة (لأغراض حجز المساحة/المربع المحيط)."""
        return max(self.row_widths) if self.row_widths else 1

    def recompute_row_widths(self):
        self.row_widths = self.grid._widths_for(self.series)

    # -- الأبعاد والرسم --------------------------------------------------
    def boundingRect(self) -> QRectF:
        cw = self.grid.cell_width
        ch = self.grid.cell_height
        return QRectF(0, 0, cw * self.width_cells, ch * self.n_cells)

    def paint(self, painter: QPainter, option, widget=None):
        cw = self.grid.cell_width
        ch = self.grid.cell_height
        max_w = self.width_cells
        full_w = cw * max_w

        painter.setRenderHint(QPainter.Antialiasing, True)
        base = self.color
        for i in range(self.n_cells):
            row_w = self.row_widths[i] if i < len(self.row_widths) else 1
            x0 = (max_w - row_w) * cw
            rect = QRectF(x0 + 1, i * ch + 1, row_w * cw - 2, ch - 2)
            painter.setPen(QPen(QColor(0, 0, 0, 90), 1))
            painter.setBrush(QBrush(base))
            painter.drawRoundedRect(rect, 3, 3)
            if self.pinned:
                contrast = _contrast_color(base)
                painter.setPen(Qt.NoPen)
                painter.setBrush(_hatch_brush(contrast))
                painter.drawRoundedRect(rect, 3, 3)
                painter.setPen(QPen(contrast, 1.6, Qt.DashLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 3, 3)
            if self.dup_hl:
                painter.setPen(QPen(QColor("#fff200"), 3))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 3, 3)

        if self.conflict:
            painter.setPen(QPen(QColor("#ff2d2d"), 3))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(QRectF(1.5, 1.5, full_w - 3, ch * self.n_cells - 3), 4, 4)
            if ch >= 14:
                badge_font = QFont()
                badge_font.setPointSizeF(max(9.0, min(13.0, ch * 0.42)))
                badge_font.setBold(True)
                painter.setFont(badge_font)
                painter.setPen(QPen(QColor("#ff2d2d")))
                painter.drawText(QRectF(3, 1, full_w - 6, ch), Qt.AlignVCenter | Qt.AlignRight, "⚠")

        if self.isSelected():
            painter.setPen(QPen(QColor("#ffffff"), 3))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(QRectF(0, 0, full_w, ch * self.n_cells), 4, 4)

        draw_series_name(painter, self.series.display_name, self.row_widths, max_w, cw, ch, backdrop=self.pinned)

    # -- الموضع ------------------------------------------------------------
    def snap_to(self, row: int, col: int):
        self.start_row = row
        self.col = col
        self.prepareGeometryChange()
        self.setPos(QPointF(self.grid._span_left_x(col, self.width_cells), row * self.grid.cell_height))

    def refresh_geometry(self):
        """يُستدعى عند تغيّر حجم الخلية (زوم/تحجيم النافذة) لإعادة رسم القطعة بمكانها الصحيح."""
        self.prepareGeometryChange()
        self.setPos(QPointF(
            self.grid._span_left_x(self.col, self.width_cells), self.start_row * self.grid.cell_height
        ))
        self.update()

    # -- التفاعل مع الفأرة ---------------------------------------------
    def mousePressEvent(self, event):
        self.setCursor(Qt.ClosedHandCursor)
        self.setZValue(10)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.setCursor(Qt.OpenHandCursor)
        self.setZValue(5)
        if event.button() != Qt.LeftButton:
            return
        ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
        self.grid.handle_piece_dropped(self, ctrl_held=ctrl_held)

    def mouseDoubleClickEvent(self, event):
        """نقر مزدوج = تثبيت/إلغاء تثبيت هذه السلسلة."""
        if event.button() == Qt.LeftButton:
            self.grid.set_pinned([self], not self.pinned)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        """القائمة اليمنى. لإضافة خيارات مستقبلاً: grid.piece_menu_actions.append((نص, دالة(قطع)))."""
        if not self.isSelected():
            self.grid.main_view.scene().clearSelection()
            self.setSelected(True)
        targets = [p for p in self.grid.pieces if p.isSelected()] or [self]
        suffix = f"  ({len(targets)})" if len(targets) > 1 else ""
        all_pinned = all(p.pinned for p in targets)
        menu = QMenu()
        act_pin = menu.addAction(("📌 إلغاء التثبيت" if all_pinned else "📌 تثبيت") + suffix)
        menu.addSeparator()
        act_remove = menu.addAction("🗑 إزالة من اللوحة" + suffix)
        extra = []
        if self.grid.piece_menu_actions:
            menu.addSeparator()
            for text, fn in self.grid.piece_menu_actions:
                extra.append((menu.addAction(text), fn))
        chosen = menu.exec(event.screenPos())
        if chosen is None:
            return
        if chosen == act_pin:
            self.grid.set_pinned(targets, not all_pinned)
        elif chosen == act_remove:
            self.grid.push_undo()
            for p in targets:
                self.grid.remove_piece(p, record_undo=False)
        else:
            for action, fn in extra:
                if chosen == action:
                    fn(targets)


# ---------------------------------------------------------------------------
HOVER_STRONG = QColor(76, 110, 245, 205)     # تظليل واضح خارج الجدول (الرؤوس والتواريخ)
SELECT_STRONG = QColor(245, 159, 0, 235)
HOVER_LIGHT = QColor(255, 255, 255, 28)      # تظليل خفيف داخل الجدول
SELECT_LIGHT = QColor(245, 159, 0, 42)


class _TimeHeaderView(QGraphicsView):
    """رأس ثابت أعلى الشبكة يعرض بداية/نهاية كل عمود، بلا أي تمرير، ومتصل بصرياً بالجدول تماماً."""

    col_hovered = Signal(int)   # العمود تحت الفأرة (-1 = لا شيء)
    col_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setFixedHeight(HEADER_HEIGHT)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setViewportMargins(0, 0, 0, 0)
        self.setStyleSheet("border: none; margin: 0px; padding: 0px;")
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self._cols = 0
        self._cw = 1.0
        self._hover_col = -1
        self._sel_col = -1
        self._hl_items: list = []
        self._last_hover = -1

    def set_highlight(self, hover_col: int, sel_col: int):
        self._hover_col, self._sel_col = hover_col, sel_col
        self._draw_highlight()

    def _draw_highlight(self):
        scene = self.scene()
        for it in self._hl_items:
            try:
                scene.removeItem(it)
            except RuntimeError:
                pass
        self._hl_items = []
        for col, color in ((self._hover_col, HOVER_STRONG), (self._sel_col, SELECT_STRONG)):
            if 0 <= col < self._cols:
                x = (self._cols - 1 - col) * self._cw
                it = scene.addRect(x, 0, self._cw, HEADER_HEIGHT, QPen(Qt.NoPen), QBrush(color))
                it.setZValue(-1 if color is HOVER_STRONG else -0.5)
                self._hl_items.append(it)

    def _col_at(self, pos) -> int:
        x = self.mapToScene(pos).x()
        if 0 <= x < self._cols * self._cw:
            return self._cols - 1 - int(x // self._cw)
        return -1

    def mouseMoveEvent(self, event):
        c = self._col_at(event.position().toPoint())
        if c != self._last_hover:
            self._last_hover = c
            self.col_hovered.emit(c)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            c = self._col_at(event.position().toPoint())
            if c >= 0:
                self.col_clicked.emit(c)
        super().mousePressEvent(event)

    def leaveEvent(self, event):
        if self._last_hover != -1:
            self._last_hover = -1
            self.col_hovered.emit(-1)
        super().leaveEvent(event)

    def rebuild(self, cols: int, cell_width: float, slot_minutes: int, day_start_minutes: int):
        scene = self.scene()
        self._hl_items = []
        scene.clear()
        self._cols, self._cw = cols, cell_width
        grid_w = cols * cell_width
        total_w = grid_w + DAY_LABEL_WIDTH  # نفس عرض الشبكة الرئيسية تماماً (تحجز مساحة عمود التسميات)
        scene.setSceneRect(0, 0, total_w, HEADER_HEIGHT)
        for c in range(cols):
            x = (cols - 1 - c) * cell_width  # العمود 0 (أول فقرة) في أقصى اليمين
            start_m = day_start_minutes + c * slot_minutes
            end_m = start_m + slot_minutes

            t1_text = _fmt_hm(start_m)
            t1 = scene.addSimpleText(t1_text)
            t1.setBrush(QBrush(HEADER_TEXT_COLOR_1))
            f = t1.font(); f.setPointSizeF(8.5); t1.setFont(f)
            fm1 = QFontMetricsF(f)
            t1.setPos(x + (cell_width - fm1.horizontalAdvance(t1_text)) / 2, 1)

            t2_text = _fmt_hm(end_m)
            t2 = scene.addSimpleText(t2_text)
            t2.setBrush(QBrush(HEADER_TEXT_COLOR_2))
            f2 = t2.font(); f2.setPointSizeF(8.0); t2.setFont(f2)
            fm2 = QFontMetricsF(f2)
            t2.setPos(x + (cell_width - fm2.horizontalAdvance(t2_text)) / 2, 20)

            scene.addLine(x, 0, x, HEADER_HEIGHT, QPen(BG_LINE_COLOR))
        scene.addLine(grid_w, 0, grid_w, HEADER_HEIGHT, QPen(BG_LINE_COLOR))
        self.setFixedWidth(int(total_w) + 2)
        self._draw_highlight()


class _LineHoverMixin:
    """
    تظليل السطر/العمود تحت الفأرة (خفيف داخل الجدول، واضح على التاريخ والرأس)،
    وتحديد سطر أو عمود بالنقر على تاريخه/رأسه، ونشر معلومات للوحة الجانبية:
      hover_series_changed(اسم السلسلة تحت الفأرة) ، line_info_changed(عنوان, [سلاسل السطر/العمود المحدد]).
    تحتاج الأصناف المستخدمة إلى: header, main_view, cell_width, cell_height, _hl_dims(),
    _hl_series_at(row, col), _hl_entries(kind, idx), _hl_title(kind, idx).
    """

    def _hl_init(self):
        self._hv_row = -1
        self._hv_col = -1
        self._hv_in_label = False
        self._hv_in_head = False
        self._sel_line = None          # ("row" | "col", index)
        self._ov_items: dict = {}
        self._last_hover_name = None
        self._last_info = None
        self.header.col_hovered.connect(self._hl_on_header_hover)
        self.header.col_clicked.connect(self._hl_on_header_click)
        self.main_view.verticalScrollBar().valueChanged.connect(lambda *_: self.hl_refresh_from_cursor())

    # ---- المؤشر ----
    def _hl_on_series(self, series) -> int:
        """خطّاف: يُستدعى مع السلسلة تحت الفأرة (أو None) ويعيد عدد نسخها في اللوحة."""
        return 0

    def hl_refresh_from_cursor(self):
        mv = self.main_view
        vp = mv.viewport()
        pos = vp.mapFromGlobal(QCursor.pos())
        if vp.rect().contains(pos) and vp.underMouse():
            self.hl_mouse_moved(mv.mapToScene(pos))

    def hl_mouse_moved(self, scene_pos):
        rows, cols = self._hl_dims()
        cw, ch = self.cell_width, self.cell_height
        grid_w = cols * cw
        x, y = scene_pos.x(), scene_pos.y()
        r = int(y // ch) if 0 <= y < rows * ch else -1
        c = -1
        in_label = False
        if r >= 0:
            if 0 <= x < grid_w:
                c = cols - 1 - int(x // cw)
            elif grid_w <= x < grid_w + DAY_LABEL_WIDTH:
                in_label = True
            else:
                r = -1
        self._hl_set_hover(r, c, in_label, False)

    def hl_mouse_left(self):
        self._hl_set_hover(-1, -1, False, False)

    def hl_click_at(self, scene_pos):
        """نقر على عمود التواريخ يحدّد السطر (والنقر عليه ثانية يلغي التحديد)."""
        rows, cols = self._hl_dims()
        x, y = scene_pos.x(), scene_pos.y()
        if cols * self.cell_width <= x < cols * self.cell_width + DAY_LABEL_WIDTH and 0 <= y < rows * self.cell_height:
            self._hl_toggle_select("row", int(y // self.cell_height))

    def _hl_on_header_hover(self, col: int):
        if col >= 0:
            self._hl_set_hover(-1, col, False, True)
        elif self._hv_in_head:
            self._hl_set_hover(-1, -1, False, False)

    def _hl_on_header_click(self, col: int):
        self._hl_toggle_select("col", col)

    def _hl_toggle_select(self, kind: str, idx: int):
        self._sel_line = None if self._sel_line == (kind, idx) else (kind, idx)
        self._hl_apply()

    def clear_line_selection(self):
        self._sel_line = None
        self._hl_apply()

    def _hl_set_hover(self, r, c, in_label, in_head):
        state = (r, c, in_label, in_head)
        if state == (self._hv_row, self._hv_col, self._hv_in_label, self._hv_in_head):
            return
        self._hv_row, self._hv_col, self._hv_in_label, self._hv_in_head = state
        self._hl_apply()

    # ---- التطبيق ----
    def _hl_apply(self):
        self._hl_update_overlays()
        self.header.set_highlight(self._hv_col, self._sel_line[1] if self._sel_line and self._sel_line[0] == "col" else -1)
        name = ""
        ser = None
        if self._hv_row >= 0 and self._hv_col >= 0:
            ser = self._hl_series_at(self._hv_row, self._hv_col)
            name = ser.display_name if ser is not None else ""
        copies = self._hl_on_series(ser)
        if copies > 1:
            name += f"   — مكرّرة {copies} مرات"
        if name != self._last_hover_name:
            self._last_hover_name = name
            self.hover_series_changed.emit(name)
        self._hl_emit_info()

    def _hl_effective_line(self):
        if self._sel_line is not None:
            return self._sel_line
        if self._hv_in_label and self._hv_row >= 0:
            return ("row", self._hv_row)
        if self._hv_in_head and self._hv_col >= 0:
            return ("col", self._hv_col)
        return None

    def _hl_emit_info(self):
        line = self._hl_effective_line()
        if line is None:
            info = ("", [])
        else:
            info = (self._hl_title(*line), self._hl_entries(*line))
        if info != self._last_info:
            self._last_info = info
            self.line_info_changed.emit(info[0], info[1])

    def hl_refresh_info(self):
        """يُستدعى بعد أي تغيير في محتوى اللوحة لتحديث قائمة السلاسل الجانبية."""
        self._last_info = None
        if getattr(self, "_sel_line", None) is not None:
            rows, cols = self._hl_dims()
            kind, idx = self._sel_line
            if idx >= (rows if kind == "row" else cols):
                self._sel_line = None
        self._hl_emit_info()

    def _hl_update_overlays(self):
        if not hasattr(self, "_ov_items"):
            return
        scene = self.main_view.scene()
        rows, cols = self._hl_dims()
        cw, ch = self.cell_width, self.cell_height
        grid_w = cols * cw
        total_h = rows * ch

        def item(key, z, color, pen=None):
            it = self._ov_items.get(key)
            if it is None:
                it = scene.addRect(0, 0, 1, 1, pen or QPen(Qt.NoPen), QBrush(color))
                it.setZValue(z)
                it.setAcceptedMouseButtons(Qt.NoButton)
                self._ov_items[key] = it
            return it

        def show(key, z, color, rect, pen=None):
            it = item(key, z, color, pen)
            if rect is None:
                it.setVisible(False)
            else:
                it.setRect(*rect)
                it.setVisible(True)

        sel_pen = QPen(SELECT_STRONG, 2)
        hr, hc = self._hv_row, self._hv_col
        sk, si = self._sel_line if self._sel_line else (None, -1)
        show("h_row", 30, HOVER_LIGHT, (0, hr * ch, grid_w, ch) if 0 <= hr < rows and not self._hv_in_head else None)
        show("h_col", 30, HOVER_LIGHT, ((cols - 1 - hc) * cw, 0, cw, total_h) if 0 <= hc < cols and not self._hv_in_label else None)
        show("h_lab", -6, HOVER_STRONG, (grid_w, hr * ch, DAY_LABEL_WIDTH, ch) if 0 <= hr < rows and not self._hv_in_head else None)
        show("s_row", 29, SELECT_LIGHT, (0, si * ch, grid_w, ch) if sk == "row" and si < rows else None, sel_pen)
        show("s_col", 29, SELECT_LIGHT, ((cols - 1 - si) * cw, 0, cw, total_h) if sk == "col" and si < cols else None, sel_pen)
        show("s_lab", -5.5, SELECT_STRONG, (grid_w, si * ch, DAY_LABEL_WIDTH, ch) if sk == "row" and si < rows else None)


class _GridView(QGraphicsView):
    def __init__(self, owner: "SeriesGridWidget"):
        super().__init__()
        self.owner = owner
        self.setScene(QGraphicsScene(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setStyleSheet("border: none; margin: 0px; padding: 0px;")
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def mousePressEvent(self, event):
        self.setFocus(Qt.MouseFocusReason)
        if event.button() == Qt.LeftButton:
            self.owner.hl_click_at(self.mapToScene(event.position().toPoint()))
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self.owner.hl_mouse_moved(self.mapToScene(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.Leave:
            self.owner.hl_mouse_left()
        return super().viewportEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.owner._recompute_layout()

    def wheelEvent(self, event):
        """العجلة = تمرير عمودي؛ Ctrl + العجلة = تكبير/تصغير المواد (والخط معها)."""
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                self.owner.zoom(1.15 if delta > 0 else 1 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.owner.remove_selected_pieces(record_undo=True)
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.owner.clear_line_selection()
            event.accept()
            return
        if event.matches(QKeySequence.Undo):
            self.owner.undo_last()
            event.accept()
            return
        super().keyPressEvent(event)


# ---------------------------------------------------------------------------
class SeriesGridWidget(_LineHoverMixin, QWidget):
    order_changed = Signal()
    hover_series_changed = Signal(str)       # اسم السلسلة تحت الفأرة
    line_info_changed = Signal(str, list)    # (عنوان, سلاسل السطر/العمود المحدد)
    duplicate_warning = Signal(str)   # تحذير: سلسلة تكررت في نفس اليوم بترتيب يدوي

    def __init__(
        self,
        cols_per_day: int = 16,
        slot_minutes: int = 30,
        day_start_minutes: int = 8 * 60,
        parent=None,
    ):
        super().__init__(parent)
        self.cols = max(1, int(cols_per_day))
        self.slot_minutes = max(1, int(slot_minutes))
        self.day_start_minutes = int(day_start_minutes)
        self.cell_height = float(DEFAULT_CELL_HEIGHT)
        self.cell_width = 40.0
        self.rows = 30
        self.start_date: date = date.today().replace(day=1)
        self.intro_index = None  # IntroIndex | None : لحساب عرض المواد مع بادئاتها

        self.pieces: List[SeriesPieceItem] = []
        self.occupied: Dict[Tuple[int, int], int] = {}  # (row,col) -> id(piece)
        self.column_heights: List[int] = [0] * self.cols  # أعلى صف مشغول+1 لكل عمود (حد أدنى آمن للبحث)
        self._bg_items = []
        # كل عنصر: لقطة كاملة لمواضع القطع [(series, row, col, color_hex), ...]
        self._undo_stack: List[list] = []
        # إجراءات إضافية للقائمة اليمنى: [(نص، دالة تستقبل قائمة القطع المستهدفة)]
        self.piece_menu_actions: List[Tuple[str, object]] = []

        self.header = _TimeHeaderView()
        self.main_view = _GridView(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.main_view, stretch=1)

        self.order_changed.connect(self._refresh_conflicts)
        self._hl_init()
        self.order_changed.connect(self.hl_refresh_info)
        self._recompute_layout()

    # ---------------- حساب الأبعاد المتجاوبة ----------------
    def _available_cell_area_width(self) -> float:
        vp = self.main_view.viewport().width()
        return max(vp - DAY_LABEL_WIDTH, self.cols * MIN_CELL_WIDTH)

    def _col_x(self, col: int) -> float:
        """يعكس ترتيب الأعمدة أفقياً: العمود 0 (أول فقرة زمنية) يظهر في أقصى اليمين."""
        return (self.cols - 1 - col) * self.cell_width

    def _col_from_x(self, x: float) -> int:
        return self.cols - 1 - round(x / self.cell_width)

    def _span_left_x(self, col: int, width_cells: int) -> float:
        """الحافة اليسرى المرئية لقطعة تبدأ منطقياً عند العمود col وعرضها width_cells فترات."""
        return (self.cols - col - width_cells) * self.cell_width

    def _col_from_left_x(self, x: float, width_cells: int) -> int:
        return self.cols - width_cells - round(x / self.cell_width)

    def _recompute_layout(self):
        self.cell_width = max(self._available_cell_area_width() / self.cols, MIN_CELL_WIDTH)
        self.header.rebuild(self.cols, self.cell_width, self.slot_minutes, self.day_start_minutes)
        self._redraw_background()
        for p in self.pieces:
            p.refresh_geometry()

    def zoom(self, factor: float):
        new_h = self.cell_height * factor
        new_h = max(MIN_CELL_HEIGHT, min(MAX_CELL_HEIGHT, new_h))
        if abs(new_h - self.cell_height) < 0.4:
            return
        self.cell_height = new_h
        self._redraw_background()
        for p in self.pieces:
            p.refresh_geometry()
        self.hl_refresh_from_cursor()

    def apply_theme(self):
        """إعادة رسم الخلفية والترويسة بعد تغيير الوضع."""
        self._redraw_background()
        self.header.rebuild(self.cols, self.cell_width, self.slot_minutes, self.day_start_minutes)

    def _redraw_background(self):
        scene = self.main_view.scene()
        for item in self._bg_items:
            scene.removeItem(item)
        self._bg_items = []

        grid_w = self.cols * self.cell_width
        total_w = grid_w + DAY_LABEL_WIDTH
        total_h = self.rows * self.cell_height
        scene.setSceneRect(0, 0, total_w, max(total_h, 1))

        pen = QPen(BG_LINE_COLOR)
        for c in range(self.cols + 1):
            it = scene.addLine(c * self.cell_width, 0, c * self.cell_width, total_h, pen)
            it.setZValue(-10)
            self._bg_items.append(it)
        for r in range(self.rows + 1):
            it = scene.addLine(0, r * self.cell_height, grid_w, r * self.cell_height, pen)
            it.setZValue(-10)
            self._bg_items.append(it)

        sep = scene.addLine(grid_w, 0, grid_w, total_h, QPen(SEP_COLOR))
        sep.setZValue(-9)
        self._bg_items.append(sep)

        show_labels = self.cell_height >= 16
        for r in range(self.rows):
            d = self.start_date + timedelta(days=r)
            if show_labels:
                weekday = ARABIC_WEEKDAYS[d.weekday()]
                label = scene.addSimpleText(f"{weekday}   {d.isoformat()}")
                label.setBrush(QBrush(DAY_TEXT_COLOR))
                f = label.font(); f.setPointSizeF(max(7.0, min(9.5, self.cell_height * 0.3)))
                label.setFont(f)
                ty = r * self.cell_height + max(self.cell_height / 2 - 8, 2)
                label.setPos(grid_w + 10, ty)
                label.setZValue(-5)
                self._bg_items.append(label)
            if r % 2 == 1:
                band = scene.addRect(
                    0, r * self.cell_height, grid_w, self.cell_height,
                    QPen(Qt.NoPen), QBrush(STRIPE_COLOR),
                )
                band.setZValue(-11)
                self._bg_items.append(band)
        self._hl_update_overlays()

    # ---- واجهة _LineHoverMixin ----
    def _hl_dims(self):
        return self.rows, self.cols

    def _hl_on_series(self, series) -> int:
        key = str(series.folder) if series is not None else None
        group = [p for p in self.pieces if key is not None and str(p.series.folder) == key]
        want = len(group) > 1
        for p in self.pieces:
            flag = want and str(p.series.folder) == key
            if p.dup_hl != flag:
                p.dup_hl = flag
                p.update()
        return len(group)

    def _hl_pieces_by_id(self):
        return {id(p): p for p in self.pieces}

    def _hl_series_at(self, row: int, col: int):
        pid = self.occupied.get((row, col))
        piece = self._hl_pieces_by_id().get(pid) if pid else None
        return piece.series if piece else None

    def _hl_title(self, kind: str, idx: int) -> str:
        if kind == "row":
            d = self.start_date + timedelta(days=idx)
            return f"{ARABIC_WEEKDAYS[d.weekday()]} {d.isoformat()}"
        start = self.day_start_minutes + idx * self.slot_minutes
        return f"الفترة {_fmt_hm(start)} – {_fmt_hm(start + self.slot_minutes)}"

    def _hl_entries(self, kind: str, idx: int) -> List[str]:
        by_id = self._hl_pieces_by_id()
        out: List[str] = []
        if kind == "row":
            last = None
            for c in range(self.cols):
                pid = self.occupied.get((idx, c))
                if pid is None or pid == last:
                    last = pid
                    continue
                last = pid
                p = by_id.get(pid)
                if p:
                    out.append(f"{_fmt_hm(self.day_start_minutes + c * self.slot_minutes)} — {p.series.display_name}")
        else:
            seen = set()
            for r in range(self.rows):
                pid = self.occupied.get((r, idx))
                if pid is None or pid in seen:
                    continue
                seen.add(pid)
                p = by_id.get(pid)
                if p:
                    d = self.start_date + timedelta(days=r)
                    out.append(f"{d.strftime('%d-%m')} — {p.series.display_name}")
        return out

    # ---------------- حساب العرض (مع البادئة) ----------------
    def _intro_seconds(self, series: SeriesInfo, index=_UNSET) -> float:
        idx = self.intro_index if index is _UNSET else index
        if idx is None:
            return 0.0
        entry, _warn = idx.lookup(series.series_number, series.type_code)
        return float(entry[1]) if entry else 0.0

    def _widths_for(self, series: SeriesInfo, slot_minutes: Optional[int] = None, index=_UNSET) -> List[int]:
        slot = (slot_minutes or self.slot_minutes) * 60
        return series_row_widths(series, slot, self._intro_seconds(series, index))

    # ---------------- إعادة التخطيط الآمنة ----------------
    def relayout(
        self,
        slot_minutes: Optional[int] = None,
        cols: Optional[int] = None,
        rows: Optional[int] = None,
        intro_index=_UNSET,
        dry_run: bool = False,
    ) -> Tuple[List[str], List[str]]:
        """
        يطبّق (أو يحاكي عند dry_run=True) تغييراً في مدة الفقرة/عدد الأعمدة/عدد الأيام/
        فهرس البادئات. تبقى كل قطعة بمكانها إن اتسع، وإلا تُنقل لأقرب مكان فارغ، ولا تُحذف
        إلا إن استحال وضعها. يعيد (أسماء ما نُقل، أسماء ما سيُحذف/حُذف).
        """
        new_slot = max(1, int(slot_minutes)) if slot_minutes else self.slot_minutes
        new_cols = max(1, int(cols)) if cols else self.cols
        new_rows = max(1, int(rows)) if rows else self.rows

        occ: Dict[Tuple[int, int], int] = {}
        plan = []
        moved: List[str] = []
        lost: List[str] = []
        lost_ids = set()
        for p in sorted(self.pieces, key=lambda x: (x.start_row, x.col)):
            widths = self._widths_for(p.series, new_slot, intro_index)
            row, col = p.start_row, p.col
            if not self._can_place(row, col, widths, occ=occ, cols=new_cols, rows=new_rows):
                spot = self._scan_free_spot(widths, occ, new_cols, new_rows, prefer_col=col)
                if spot is None:
                    lost.append(p.series.display_name)
                    lost_ids.add(id(p))
                    continue
                row, col = spot
                moved.append(p.series.display_name)
            for cell in self._footprint(row, col, widths):
                occ[cell] = id(p)
            plan.append((p, widths, row, col))

        if dry_run:
            return moved, lost

        scene = self.main_view.scene()
        for p in list(self.pieces):
            if id(p) in lost_ids:
                self.pieces.remove(p)
                if p.scene() is scene:
                    scene.removeItem(p)
        self.slot_minutes, self.cols, self.rows = new_slot, new_cols, new_rows
        if intro_index is not _UNSET:
            self.intro_index = intro_index
        self.occupied = {}
        self.column_heights = [0] * self.cols
        for p, widths, row, col in plan:
            p.prepareGeometryChange()
            p.row_widths = widths
            p.start_row, p.col = row, col
            self._mark_occupied(p, row, col)
        self._undo_stack.clear()
        self._recompute_layout()
        self.order_changed.emit()
        return moved, lost

    def _scan_free_spot(self, widths, occ, cols, rows, prefer_col: int = 0) -> Optional[Tuple[int, int]]:
        n = len(widths)
        max_w = max(widths) if widths else 1
        if n > rows or max_w > cols:
            return None
        order = [prefer_col] + [c for c in range(cols) if c != prefer_col]
        for col in order:
            if col < 0 or col + max_w > cols:
                continue
            for row in range(0, rows - n + 1):
                if self._can_place(row, col, widths, occ=occ, cols=cols, rows=rows):
                    return row, col
        return None

    # ---------------- إعدادات خارجية (من تبويب الإعدادات) ----------------
    def set_cols_per_day(self, cols: int):
        return self.relayout(cols=cols)

    def set_slot_minutes(self, minutes: int):
        return self.relayout(slot_minutes=minutes)

    def set_intro_index(self, index):
        return self.relayout(intro_index=index)

    def set_day_start_minutes(self, minutes: int):
        self.day_start_minutes = int(minutes)
        self.header.rebuild(self.cols, self.cell_width, self.slot_minutes, self.day_start_minutes)

    def set_date_range(self, start: date, end: date):
        """يضبط مدى الأيام. إن كان end < start لا يُطبَّق شيء. يعيد (المنقول، المحذوف)."""
        if end < start:
            return [], []
        self.start_date = start
        new_rows = max(1, (end - start).days + 1)
        return self.relayout(rows=new_rows)

    def preview_date_range(self, start: date, end: date) -> Tuple[List[str], List[str]]:
        """محاكاة set_date_range دون تطبيق: يعيد (المنقول، المعرّض للحذف)."""
        if end < start:
            return [], []
        return self.relayout(rows=max(1, (end - start).days + 1), dry_run=True)

    # ---------------- التراجع ----------------
    def _snapshot_positions(self) -> list:
        return [(p.series, p.start_row, p.col, p.color.name(), p.pinned) for p in self.pieces]

    def push_undo(self):
        self._undo_stack.append(self._snapshot_positions())
        if len(self._undo_stack) > MAX_UNDO:
            self._undo_stack.pop(0)

    def _push_snapshot(self, snap: list):
        self._undo_stack.append(snap)
        if len(self._undo_stack) > MAX_UNDO:
            self._undo_stack.pop(0)

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def undo_last(self) -> bool:
        if not self._undo_stack:
            return False
        snap = self._undo_stack.pop()
        self._clear_pieces_silent()
        for series, row, col, color, pinned in snap:
            self._place(series, row, col, color, pinned=pinned)
        self.order_changed.emit()
        return True

    def clear_undo(self):
        self._undo_stack.clear()

    # ---------------- إدارة القطع ----------------
    def _series_color(self, series: SeriesInfo) -> Optional[str]:
        """لون سلسلة موجودة في اللوحة سلفاً (كل نسخ السلسلة تأخذ اللون نفسه)."""
        key = str(series.folder)
        for p in self.pieces:
            if str(p.series.folder) == key:
                return p.color.name()
        return None

    def _color_counts(self) -> Dict[str, int]:
        counts = {c.upper(): 0 for c in PALETTE}
        for p in self.pieces:
            name = p.color.name().upper()
            if name in counts:
                counts[name] += 1
        return counts

    @staticmethod
    def _pick_color(counts: Dict[str, int]) -> str:
        c = min(PALETTE, key=lambda x: counts[x.upper()])
        counts[c.upper()] += 1
        return c

    def _next_color(self) -> str:
        return self._pick_color(self._color_counts())

    def _place(self, series: SeriesInfo, row: int, col: int, color: Optional[str] = None,
               pinned: bool = False) -> Optional[SeriesPieceItem]:
        widths = self._widths_for(series)
        if not self._can_place(row, col, widths):
            return None
        piece = SeriesPieceItem(series, self, self._series_color(series) or color or self._next_color())
        piece.pinned = bool(pinned)
        piece.snap_to(row, col)
        self._mark_occupied(piece, row, col)
        self.main_view.scene().addItem(piece)
        self.pieces.append(piece)
        return piece

    # ---------------- القياسات المساعدة للتعبئة السريعة ----------------
    def _build_masks(self, occupied: Optional[Dict[Tuple[int, int], int]] = None) -> List[int]:
        occ = self.occupied if occupied is None else occupied
        masks = [0] * self.cols
        for (r, c) in occ:
            if 0 <= c < self.cols:
                masks[c] |= 1 << r
        return masks

    @staticmethod
    def _rows_by_series(pieces) -> Dict[str, int]:
        """لكل سلسلة: قناع بتّي بأسطر (أيام) القطع الموجودة لها."""
        out: Dict[str, int] = {}
        for p in pieces:
            key = str(p.series.folder)
            out[key] = out.get(key, 0) | _row_mask(p.n_cells, p.start_row)
        return out

    def _occupancy_of(self, pieces) -> Dict[Tuple[int, int], int]:
        occ: Dict[Tuple[int, int], int] = {}
        for p in pieces:
            for cell in self._footprint(p.start_row, p.col, p.row_widths):
                occ[cell] = id(p)
        return occ

    # ---------------- الإضافة (بأولوية التعبئة) ----------------
    def add_series_list(self, series_list, avoid_same_day: bool = True, sort: bool = True,
                        record_undo: bool = True) -> Tuple[List[SeriesPieceItem], List[str]]:
        """
        يضيف دفعة سلاسل بأولوية التعبئة:
          1) السلاسل ذات المواد الأكثر أولاً ثم الأقل فالأقل (فرز ثابت).
          2) لكل سلسلة: أول مكان يتسع لها يبدأ من العمود الأول (السطر الأول فنازلاً)
             ثم الثاني... وهكذا، فتُملأ الفراغات الصغيرة بين السلاسل أيضاً.
          3) لا تُضاف السلسلة إن كان في اللوحة قطعة لها تشغل أحد الأيام نفسها (avoid_same_day).
        يعيد (القطع المضافة، أسماء ما لم يجد مكاناً). الدفعة خطوة تراجع واحدة.
        """
        items = list(series_list)
        if sort:
            items.sort(key=lambda s: -len(s.materials))
        if not items:
            return [], []
        before = self._snapshot_positions()
        masks = self._build_masks()
        rows_by = self._rows_by_series(self.pieces) if avoid_same_day else {}
        counts = self._color_counts()
        placed: List[SeriesPieceItem] = []
        failed: List[str] = []
        for s in items:
            shape = _shape_of(tuple(self._widths_for(s)))
            key = str(s.folder)
            used = rows_by.get(key, 0)
            bad = _smear_down(used, shape.n) if used else 0
            spot = _first_fit(shape, masks, self.cols, self.rows, bad)
            piece = None
            if spot is not None:
                r, c = spot
                piece = self._place(s, r, c, self._pick_color(counts))
            if piece is None:
                failed.append(s.display_name)
                continue
            _apply_shape(shape, masks, r, c)
            if avoid_same_day:
                rows_by[key] = used | _row_mask(shape.n, r)
            placed.append(piece)
        if placed:
            if record_undo:
                self._push_snapshot(before)
            self.order_changed.emit()
        return placed, failed

    def add_series(self, series: SeriesInfo, record_undo: bool = True,
                   avoid_same_day: bool = True) -> Optional[SeriesPieceItem]:
        placed, _failed = self.add_series_list([series], avoid_same_day=avoid_same_day,
                                               sort=False, record_undo=record_undo)
        return placed[0] if placed else None

    def fill_remaining(self, series_list, repeat: bool) -> Tuple[int, int]:
        """
        اقتراح تعبئة الفراغات المتبقية من قائمة سلاسل (بنفس أولوية التعبئة).
        repeat=True: جولات متتالية تضيف نسخة جديدة من كل سلسلة (في أيام مختلفة لا تتقاطع مع نسخها)
                     حتى لا يتسع شيء.
        repeat=False: كل سلسلة مرة واحدة فقط، وتُتخطّى السلاسل الموجودة أصلاً في اللوحة.
        يعيد (عدد القطع المضافة، عدد السلاسل المختلفة المضافة). خطوة تراجع واحدة.
        """
        items = [s for s in series_list if s.materials]
        items.sort(key=lambda s: -len(s.materials))
        if not repeat:
            existing = {str(p.series.folder) for p in self.pieces}
            items = [s for s in items if str(s.folder) not in existing]
        if not items:
            return 0, 0
        before = self._snapshot_positions()
        masks = self._build_masks()
        rows_by = self._rows_by_series(self.pieces)
        counts = self._color_counts()
        active = [(s, _shape_of(tuple(self._widths_for(s))), str(s.folder)) for s in items]
        placed_total = 0
        used_keys = set()
        budget = self.rows * self.cols + 1     # كل إضافة تستهلك خلية على الأقل
        while active and budget > 0:
            next_active = []
            for s, shape, key in active:
                used = rows_by.get(key, 0)
                bad = _smear_down(used, shape.n) if used else 0
                spot = _first_fit(shape, masks, self.cols, self.rows, bad)
                if spot is None:
                    continue          # لن يتسع لاحقاً أيضاً (الفراغ لا يزداد)
                r, c = spot
                if self._place(s, r, c, self._pick_color(counts)) is None:
                    continue
                _apply_shape(shape, masks, r, c)
                rows_by[key] = used | _row_mask(shape.n, r)
                placed_total += 1
                used_keys.add(key)
                budget -= 1
                if repeat:
                    next_active.append((s, shape, key))
            active = next_active if repeat else []
        if placed_total:
            self._push_snapshot(before)
            self.order_changed.emit()
        return placed_total, len(used_keys)

    def free_cell_count(self) -> int:
        return self.rows * self.cols - len(self.occupied)

    def place_series_at(self, series: SeriesInfo, row: int, col: int,
                        color: Optional[str] = None, pinned: bool = False) -> Optional[SeriesPieceItem]:
        """يضع سلسلة عند موضع (سطر، عمود) محدد بالضبط دون أي بحث (لاستعادة ترتيب محفوظ مسبقاً)."""
        piece = self._place(series, row, col, color, pinned=pinned)
        if piece is not None:
            self.order_changed.emit()
        return piece

    def _find_free_spot(self, row_widths: List[int]) -> Optional[Tuple[int, int]]:
        return _first_fit(_shape_of(tuple(row_widths)), self._build_masks(), self.cols, self.rows)

    # ---------------- التثبيت ----------------
    def set_pinned(self, pieces, value: bool, record_undo: bool = True):
        targets = [p for p in pieces if p in self.pieces and p.pinned != value]
        if not targets:
            return
        if record_undo:
            self.push_undo()
        for p in targets:
            p.pinned = value
            p.update()
        self.order_changed.emit()

    def pinned_count(self) -> int:
        return sum(1 for p in self.pieces if p.pinned)

    # ---------------- تكرار السلسلة في نفس اليوم ----------------
    def _same_day_overlap_rows(self, piece: SeriesPieceItem) -> List[int]:
        key = str(piece.series.folder)
        mine = set(range(piece.start_row, piece.start_row + piece.n_cells))
        overlap = set()
        for q in self.pieces:
            if q is piece or str(q.series.folder) != key:
                continue
            overlap |= mine & set(range(q.start_row, q.start_row + q.n_cells))
        return sorted(overlap)

    def _refresh_conflicts(self):
        groups: Dict[str, List[SeriesPieceItem]] = {}
        for p in self.pieces:
            groups.setdefault(str(p.series.folder), []).append(p)
        flagged = set()
        for items in groups.values():
            if len(items) < 2:
                continue
            for p in items:
                if self._same_day_overlap_rows(p):
                    flagged.add(id(p))
        for p in self.pieces:
            want = id(p) in flagged
            if p.conflict != want:
                p.conflict = want
                p.update()

    def conflict_series_names(self) -> List[str]:
        names: List[str] = []
        for p in self.pieces:
            if p.conflict and p.series.display_name not in names:
                names.append(p.series.display_name)
        return names

    def _warn_if_same_day(self, piece: SeriesPieceItem):
        rows = self._same_day_overlap_rows(piece)
        if not rows:
            return
        dates = [(self.start_date + timedelta(days=r)).isoformat() for r in rows]
        shown = "، ".join(dates[:6]) + (" ..." if len(dates) > 6 else "")
        self.duplicate_warning.emit(
            f"⚠ السلسلة «{piece.series.display_name}» صارت مكرّرة في نفس اليوم ({len(rows)} يوم): {shown}\n\n"
            "هذا مسموح في الترتيب اليدوي، لكن مواد السلسلة ستُبثّ أكثر من مرة في اليوم نفسه. "
            "القطع المكرّرة محاطة بإطار أحمر في اللوحة."
        )

    def _find_free_row_in_column(self, col: int, row_widths: List[int], ignore=None) -> Optional[int]:
        """
        يعيد أعلى (أصغر) رقم سطر يمكن أن تبدأ منه قطعة بهذه الأعراض، بدءاً من هذا العمود.
        يستخدم مصفوفة ارتفاعات الأعمدة كحد أعلى مضمون الخلوّ، فلا يفحص خلية-خلية إلا
        ضمن النطاق غير المؤكد (التحقق النهائي عبر _can_place يضمن الصحة).
        """
        n_cells = len(row_widths)
        max_w = max(row_widths) if row_widths else 1
        if n_cells > self.rows or col + max_w > self.cols:
            return None

        relevant_heights = self.column_heights[col:col + max_w]
        safe_row = max(relevant_heights) if relevant_heights else 0
        scan_limit = min(safe_row, self.rows - n_cells + 1)

        for row in range(0, max(scan_limit, 0)):
            if self._can_place(row, col, row_widths, ignore=ignore):
                return row
        if safe_row + n_cells <= self.rows and self._can_place(safe_row, col, row_widths, ignore=ignore):
            return safe_row
        for row in range(max(scan_limit, 0), self.rows - n_cells + 1):
            if self._can_place(row, col, row_widths, ignore=ignore):
                return row
        return None

    def _footprint(self, row: int, col: int, row_widths: List[int]):
        """مولّد خلايا البصمة (وليس قائمة جاهزة)، ليتمكن _can_place من التوقف فور أول تصادم."""
        for i, rw in enumerate(row_widths):
            for w in range(rw):
                yield (row + i, col + w)

    def _can_place(self, row: int, col: int, row_widths: List[int], ignore=None,
                   occ=None, cols: Optional[int] = None, rows: Optional[int] = None) -> bool:
        if col < 0 or row < 0:
            return False
        occ = self.occupied if occ is None else occ
        cols = self.cols if cols is None else cols
        rows = self.rows if rows is None else rows
        n_cells = len(row_widths)
        max_w = max(row_widths) if row_widths else 1
        if col + max_w > cols or row + n_cells > rows:
            return False
        for cell in self._footprint(row, col, row_widths):
            o = occ.get(cell)
            if o is not None and o != ignore:
                return False
        return True

    def _mark_occupied(self, piece: SeriesPieceItem, row: int, col: int):
        for cell in self._footprint(row, col, piece.row_widths):
            self.occupied[cell] = id(piece)
            r, c = cell
            if 0 <= c < len(self.column_heights) and r + 1 > self.column_heights[c]:
                self.column_heights[c] = r + 1

    def _unmark_occupied(self, piece: SeriesPieceItem):
        touched_cols = set()
        for cell in self._footprint(piece.start_row, piece.col, piece.row_widths):
            if self.occupied.get(cell) == id(piece):
                del self.occupied[cell]
                touched_cols.add(cell[1])
        if touched_cols:
            new_heights = {c: 0 for c in touched_cols}
            for (r, c) in self.occupied.keys():
                if c in new_heights and r + 1 > new_heights[c]:
                    new_heights[c] = r + 1
            for c, h in new_heights.items():
                if 0 <= c < len(self.column_heights):
                    self.column_heights[c] = h

    def _clear_pieces_silent(self):
        """يمسح كل القطع دفعة واحدة (أسرع بكثير من إزالتها واحدة واحدة) دون إشارات ولا تراجع."""
        scene = self.main_view.scene()
        for p in self.pieces:
            if p.scene() is scene:
                scene.removeItem(p)
        self.pieces = []
        self.occupied = {}
        self.column_heights = [0] * self.cols

    def remove_piece(self, piece: SeriesPieceItem, record_undo: bool = False):
        if piece not in self.pieces:
            return
        if record_undo:
            self.push_undo()
        self._unmark_occupied(piece)
        self.pieces.remove(piece)
        scene = self.main_view.scene()
        if piece.scene() is scene:
            scene.removeItem(piece)
        self.order_changed.emit()

    def remove_selected_pieces(self, record_undo: bool = True):
        selected = [p for p in self.pieces if p.isSelected()]
        if not selected:
            return
        if record_undo:
            self.push_undo()
        for p in selected:
            self.remove_piece(p, record_undo=False)

    def clear_all(self, record_undo: bool = False):
        if record_undo and self.pieces:
            self.push_undo()
        self._clear_pieces_silent()
        self.order_changed.emit()

    def randomize_arrangement(self) -> List[str]:
        """
        يعيد ترتيب السلاسل غير المثبّتة عشوائياً: تُخلط ثم تُوضع واحدة واحدة في أول مكان يتسع لها
        (عموداً عموداً من الأول، فتُملأ الفراغات الصغيرة)، دون تكرار سلسلة في نفس اليوم.
        السلاسل المثبّتة تبقى بمكانها وتُعامَل كعوائق. العملية ذرّية: إن تعذّر وضع أي سلسلة يبقى
        الترتيب الحالي كما هو ويعاد أسماء ما لم يتسع. وعند النجاح يمكن التراجع (Ctrl+Z).
        """
        pinned = [p for p in self.pieces if p.pinned]
        movable = [p for p in self.pieces if not p.pinned]
        base_items = [(p.series, p.color.name()) for p in movable]
        base_masks = self._build_masks(self._occupancy_of(pinned))
        base_rows = self._rows_by_series(pinned)

        # كل محاولة سريعة جداً (أجزاء من الألف من الثانية)، فنجرّب عدة خلطات عشوائية
        # ونأخذ أول نجاح كامل؛ وإلا نُبقي الأقل إخفاقاً لعرض أسمائه.
        deadline = time.monotonic() + 1.5
        best_failed: Optional[List[str]] = None
        placements = []
        failed: List[str] = []
        for _attempt in range(60):
            items = list(base_items)
            random.shuffle(items)
            masks = list(base_masks)
            rows_by = dict(base_rows)
            placements = []
            failed = []
            for series, color in items:
                shape = _shape_of(tuple(self._widths_for(series)))
                key = str(series.folder)
                used = rows_by.get(key, 0)
                bad = _smear_down(used, shape.n) if used else 0
                spot = _first_fit(shape, masks, self.cols, self.rows, bad)
                if spot is None:
                    failed.append(series.display_name)
                    continue
                r, c = spot
                _apply_shape(shape, masks, r, c)
                rows_by[key] = used | _row_mask(shape.n, r)
                placements.append((series, r, c, color))
            if not failed:
                break
            if best_failed is None or len(failed) < len(best_failed):
                best_failed = failed
            if time.monotonic() > deadline:
                break
        else:
            failed = best_failed or failed
        if failed and best_failed is not None:
            failed = best_failed

        if failed:
            return failed

        self.push_undo()
        scene = self.main_view.scene()
        for p in movable:
            if p.scene() is scene:
                scene.removeItem(p)
        self.pieces = list(pinned)
        self.occupied = {}
        self.column_heights = [0] * self.cols
        for p in pinned:
            self._mark_occupied(p, p.start_row, p.col)
        for series, row, col, color in placements:
            self._place(series, row, col, color)
        self.order_changed.emit()
        return []

    def handle_piece_dropped(self, piece: SeriesPieceItem, ctrl_held: bool = False):
        raw_col = self._col_from_left_x(piece.pos().x(), piece.width_cells)
        col = max(0, min(self.cols - piece.width_cells, raw_col))

        if not ctrl_held and col != piece.col:
            new_row = self._find_free_row_in_column(col, piece.row_widths, ignore=id(piece))
            if new_row is None:
                piece.snap_to(piece.start_row, piece.col)
                return
            row = new_row
        else:
            raw_row = round(piece.pos().y() / self.cell_height)
            row = max(0, min(self.rows - piece.n_cells, raw_row))
            if not self._can_place(row, col, piece.row_widths, ignore=id(piece)):
                piece.snap_to(piece.start_row, piece.col)
                return

        if row == piece.start_row and col == piece.col:
            piece.snap_to(row, col)  # لا تغيير فعلي، فقط إعادة تثبيت بصرية
            return

        self.push_undo()
        self._unmark_occupied(piece)
        piece.snap_to(row, col)
        self._mark_occupied(piece, row, col)
        self.order_changed.emit()
        self._warn_if_same_day(piece)

    # ---------------- الاستعلام عن الترتيب الناتج ----------------
    def get_ordered_series(self) -> List[SeriesInfo]:
        """قائمة السلاسل بترتيب أول ظهور لها ضمن التسلسل اليومي."""
        seen = set()
        result = []
        for series, _mat in self.get_playback_sequence():
            key = str(series.folder)
            if key not in seen:
                seen.add(key)
                result.append(series)
        return result

    def get_playback_sequence(self):
        """يوماً بيوم (سطراً بسطر)، وضمن كل يوم عموداً بعمود: يعيد [(SeriesInfo, Material), ...]."""
        by_id = {id(p): p for p in self.pieces}
        seq = []
        for row in range(self.rows):
            for col in range(self.cols):
                pid = self.occupied.get((row, col))
                if pid is None:
                    continue
                piece = by_id.get(pid)
                if not piece or piece.col != col:
                    continue
                idx = row - piece.start_row
                if 0 <= idx < len(piece.series.materials):
                    seq.append((piece.series, piece.series.materials[idx]))
        return seq

    def snapshot_for_build(self) -> GridSnapshot:
        """لقطة ثابتة (بلا عناصر Qt) تُمرَّر لخيط البناء بأمان."""
        pieces = {
            id(p): PieceSnap(p.series, p.start_row, p.col, tuple(p.row_widths))
            for p in self.pieces
        }
        return GridSnapshot(
            start_date=self.start_date, rows=self.rows, cols=self.cols,
            slot_minutes=self.slot_minutes, day_start_minutes=self.day_start_minutes,
            occupied=dict(self.occupied), pieces=pieces,
        )


# ---------------------------------------------------------------------------
class _PreviewGridView(QGraphicsView):
    """عرض للقراءة فقط (بلا سحب) للوحة 24 ساعة: عجلة = تمرير، Ctrl+عجلة = تكبير/تصغير."""

    def __init__(self, owner: "Preview24hGridWidget"):
        super().__init__()
        self.owner = owner
        self.setScene(QGraphicsScene(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setInteractive(False)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setStyleSheet("border: none; margin: 0px; padding: 0px;")
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def mouseMoveEvent(self, event):
        self.owner.hl_mouse_moved(self.mapToScene(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.owner.hl_click_at(self.mapToScene(event.position().toPoint()))
        super().mousePressEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.Leave:
            self.owner.hl_mouse_left()
        return super().viewportEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.owner.clear_line_selection()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.owner._recompute_layout()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                self.owner.zoom(1.15 if delta > 0 else 1 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)


class _NameItem(QGraphicsItem):
    """اسم السلسلة (نص أفقي ملتف) فوق قطعة في لوحة 24 ساعة."""

    def __init__(self, name: str, row_widths: List[int], cw: float, ch: float, pinned: bool = False):
        super().__init__()
        self.name, self.row_widths, self.cw, self.ch = name, row_widths, cw, ch
        self.pinned = pinned
        self.max_w = max(row_widths)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.cw * self.max_w, self.ch * len(self.row_widths))

    def paint(self, painter, option, widget=None):
        draw_series_name(painter, self.name, self.row_widths, self.max_w, self.cw, self.ch, backdrop=self.pinned)


class Preview24hGridWidget(_LineHoverMixin, QWidget):
    """
    عرض للقراءة فقط (بلا سحب) يُظهر جدول 24 ساعة كاملاً، بتكرار نمط "ترتيب 8 ساعات"
    ليغطي اليوم الكامل، إضافة إلى ثلاثة بدائل تحلّ محل ما هو مجدول أصلاً في مواعيدها:
    بديل الفجر (يومي)، بديل المساء (يومي)، وبدائل الجمعة (عدة ملفات تُعامَل كمادة واحدة
    مجموع مددها هو ما يحدد عدد الفترات المحجوزة).
    """

    hover_series_changed = Signal(str)
    line_info_changed = Signal(str, list)

    def __init__(self, source_grid: "SeriesGridWidget", parent=None):
        super().__init__(parent)
        self.source = source_grid
        self.cell_height = float(DEFAULT_CELL_HEIGHT)
        self.cell_width = 40.0
        self._dirty = True

        self.morning_minutes = 6 * 60
        self.morning_file: Optional[object] = None  # Path | None
        self.morning_duration: float = 0.0

        self.evening_minutes = 20 * 60
        self.evening_file: Optional[object] = None
        self.evening_duration: float = 0.0

        self.friday_minutes = 12 * 60
        self.friday_files: List[Tuple[object, float]] = []  # [(Path, duration), ...]

        self.header = _TimeHeaderView()
        self.main_view = _PreviewGridView(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.main_view, stretch=1)

        self.source.order_changed.connect(self._request_refresh)
        self._hl_init()
        self._recompute_layout()

    def showEvent(self, event):
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def _request_refresh(self):
        """
        يُستدعى كلما تغيّرت لوحة "ترتيب 8 ساعات". إعادة رسم هذه اللوحة مكلفة، فنكتفي
        بوضع علامة "غير محدَّث" ونؤجل الرسم الفعلي حتى يصبح هذا التبويب مرئياً.
        """
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def snapshot(self) -> OverrideSnapshot:
        return OverrideSnapshot(
            morning_minutes=self.morning_minutes, morning_file=self.morning_file,
            morning_duration=self.morning_duration,
            evening_minutes=self.evening_minutes, evening_file=self.evening_file,
            evening_duration=self.evening_duration,
            friday_minutes=self.friday_minutes, friday_files=list(self.friday_files),
        )

    # ---------------- الأبعاد ----------------
    @property
    def cols(self) -> int:
        base = max(self.source.cols, 1)
        slot_minutes = max(self.source.slot_minutes, 1)
        total_cols = (24 * 60) // slot_minutes
        return max(total_cols, base)

    def _available_cell_area_width(self) -> float:
        vp = self.main_view.viewport().width()
        return max(vp - DAY_LABEL_WIDTH, self.cols * MIN_CELL_WIDTH)

    def _col_x(self, col: int) -> float:
        return (self.cols - 1 - col) * self.cell_width

    def _recompute_layout(self):
        self.cell_width = max(self._available_cell_area_width() / self.cols, MIN_CELL_WIDTH)
        self.refresh()

    def zoom(self, factor: float):
        new_h = self.cell_height * factor
        new_h = max(MIN_CELL_HEIGHT, min(MAX_CELL_HEIGHT, new_h))
        if abs(new_h - self.cell_height) < 0.4:
            return
        self.cell_height = new_h
        self.refresh()
        self.hl_refresh_from_cursor()

    # ---- واجهة _LineHoverMixin ----
    def _hl_dims(self):
        return self.source.rows, self.cols

    def _hl_cell(self, row: int, col: int):
        base = max(self.source.cols, 1)
        pid = self.source.occupied.get((row, col % base))
        if not pid:
            return None
        for p in self.source.pieces:
            if id(p) == pid:
                return p
        return None

    def _hl_series_at(self, row: int, col: int):
        p = self._hl_cell(row, col)
        return p.series if p else None

    def _hl_title(self, kind: str, idx: int) -> str:
        if kind == "row":
            d = self.source.start_date + timedelta(days=idx)
            return f"{ARABIC_WEEKDAYS[d.weekday()]} {d.isoformat()}"
        start = self.source.day_start_minutes + idx * self.source.slot_minutes
        return f"الفترة {_fmt_hm(start)} – {_fmt_hm(start + self.source.slot_minutes)}"

    def _hl_entries(self, kind: str, idx: int) -> List[str]:
        base = max(self.source.cols, 1)
        sm = max(self.source.slot_minutes, 1)
        out: List[str] = []
        if kind == "row":
            last = None
            for c in range(self.cols):
                p = self._hl_cell(idx, c)
                key = (id(p), c // base) if p else None
                if key is None or key == last:
                    last = key
                    continue
                last = key
                out.append(f"{_fmt_hm(self.source.day_start_minutes + c * sm)} — {p.series.display_name}")
        else:
            seen = set()
            for r in range(self.source.rows):
                p = self._hl_cell(r, idx)
                if not p or id(p) in seen:
                    continue
                seen.add(id(p))
                d = self.source.start_date + timedelta(days=r)
                out.append(f"{d.strftime('%d-%m')} — {p.series.display_name}")
        return out

    # ---------------- إعداد البدائل ----------------
    def set_morning(self, minutes: int, path, duration: float, refresh_now: bool = True):
        self.morning_minutes = int(minutes)
        self.morning_file = path
        self.morning_duration = duration or 0.0
        if refresh_now:
            self.refresh()

    def set_evening(self, minutes: int, path, duration: float, refresh_now: bool = True):
        self.evening_minutes = int(minutes)
        self.evening_file = path
        self.evening_duration = duration or 0.0
        if refresh_now:
            self.refresh()

    def set_friday(self, minutes: int, files: List[Tuple[object, float]], refresh_now: bool = True):
        self.friday_minutes = int(minutes)
        self.friday_files = list(files)
        if refresh_now:
            self.refresh()

    # ---------------- الرسم ----------------
    def _draw_override(self, scene, row: int, start_col: int, span: int, color_hex: str, label_text: str):
        start_col = max(0, min(self.cols - 1, start_col))
        span = max(1, min(span, self.cols - start_col))
        x0 = self._col_x(start_col + span - 1)
        width = span * self.cell_width
        y = row * self.cell_height
        rect = scene.addRect(
            x0 + 1, y + 1, width - 2, self.cell_height - 2,
            QPen(QColor("#ffffff"), 1, Qt.DashLine), QBrush(QColor(color_hex)),
        )
        rect.setZValue(5)
        if self.cell_height >= 14 and width >= 22:
            label = scene.addSimpleText(label_text)
            label.setBrush(QBrush(QColor("#111111")))
            f = label.font(); f.setPointSizeF(max(6.5, min(9.0, self.cell_height * 0.3)))
            label.setFont(f)
            fm = QFontMetricsF(f)
            label.setPos(x0 + (width - fm.horizontalAdvance(label_text)) / 2, y + 2)
            label.setZValue(6)

    def apply_theme(self):
        self.refresh()

    def refresh(self):
        scene = self.main_view.scene()
        self._ov_items = {}
        scene.clear()
        self._dirty = False

        cols = self.cols
        rows = self.source.rows
        grid_w = cols * self.cell_width
        total_w = grid_w + DAY_LABEL_WIDTH
        total_h = rows * self.cell_height
        scene.setSceneRect(0, 0, total_w, max(total_h, 1))

        self.header.rebuild(cols, self.cell_width, self.source.slot_minutes, self.source.day_start_minutes)

        pen = QPen(BG_LINE_COLOR)
        for c in range(cols + 1):
            it = scene.addLine(c * self.cell_width, 0, c * self.cell_width, total_h, pen)
            it.setZValue(-10)
        for r in range(rows + 1):
            it = scene.addLine(0, r * self.cell_height, grid_w, r * self.cell_height, pen)
            it.setZValue(-10)
        sep = scene.addLine(grid_w, 0, grid_w, total_h, QPen(SEP_COLOR))
        sep.setZValue(-9)

        show_labels = self.cell_height >= 16
        base_cols = max(self.source.cols, 1)
        slot_minutes = max(self.source.slot_minutes, 1)
        slot_secs = slot_minutes * 60
        by_id = {id(p): p for p in self.source.pieces}

        def col_of(minutes: int) -> int:
            rel = (minutes - self.source.day_start_minutes) % (24 * 60)
            return round(rel / slot_minutes) % cols

        def span_of(duration: float) -> int:
            return max(1, math.ceil(duration / slot_secs - 1e-9)) if duration else 1

        morning_col, morning_span = col_of(self.morning_minutes), span_of(self.morning_duration)
        evening_col, evening_span = col_of(self.evening_minutes), span_of(self.evening_duration)
        friday_start_col = col_of(self.friday_minutes)
        friday_total = sum(d for _p, d in self.friday_files if d)
        friday_span = span_of(friday_total)

        for row in range(rows):
            d = self.source.start_date + timedelta(days=row)
            is_friday = d.weekday() == 4

            for col in range(cols):
                logical_col = col % base_cols
                pid = self.source.occupied.get((row, logical_col))
                if not pid:
                    continue
                piece = by_id.get(pid)
                if not piece or piece.col != logical_col:
                    continue
                idx = row - piece.start_row
                if not (0 <= idx < len(piece.series.materials)):
                    continue
                w = piece.row_widths[idx] if idx < len(piece.row_widths) else 1
                w = max(1, min(w, cols - col))
                x = self._col_x(col + w - 1)
                rect = scene.addRect(
                    x + 1, row * self.cell_height + 1, w * self.cell_width - 2, self.cell_height - 2,
                    QPen(QColor(0, 0, 0, 90)), QBrush(piece.color),
                )
                rect.setZValue(1)
                if idx == 0:
                    widths = [max(1, min(rw, cols - col)) for rw in piece.row_widths]
                    name_item = _NameItem(piece.series.display_name, widths, self.cell_width, self.cell_height, piece.pinned)
                    name_item.setPos((cols - col - max(widths)) * self.cell_width, row * self.cell_height)
                    name_item.setZValue(2)
                    scene.addItem(name_item)

            if self.morning_file and self.morning_duration:
                self._draw_override(scene, row, morning_col, morning_span, "#F59F00", "صباح")
            if self.evening_file and self.evening_duration:
                self._draw_override(scene, row, evening_col, evening_span, "#7048E8", "مساء")
            if is_friday and friday_total:
                self._draw_override(scene, row, friday_start_col, friday_span, "#12B886", "الجمعة")

            if show_labels:
                weekday = ARABIC_WEEKDAYS[d.weekday()]
                label = scene.addSimpleText(f"{weekday}   {d.isoformat()}")
                label.setBrush(QBrush(DAY_TEXT_COLOR))
                f = label.font(); f.setPointSizeF(max(7.0, min(9.5, self.cell_height * 0.3)))
                label.setFont(f)
                ty = row * self.cell_height + max(self.cell_height / 2 - 8, 2)
                label.setPos(grid_w + 10, ty)
                label.setZValue(-5)

            if row % 2 == 1:
                band = scene.addRect(
                    0, row * self.cell_height, grid_w, self.cell_height,
                    QPen(Qt.NoPen), QBrush(STRIPE_COLOR),
                )
                band.setZValue(-11)
        self._hl_update_overlays()
        self.hl_refresh_info()
