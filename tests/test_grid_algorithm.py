"""خوارزمية التعبئة السريعة، منع تكرار السلسلة في اليوم، التثبيت، الترتيب العشوائي، اقتراح التعبئة."""
import datetime
import random

import grid_widget as gw
from grid_widget import SeriesGridWidget
from helpers import make_series


def new_grid(days=30):
    g = SeriesGridWidget(cols_per_day=16, slot_minutes=30)
    g.set_date_range(datetime.date(2026, 1, 1), datetime.date(2026, 1, 1) + datetime.timedelta(days=days - 1))
    return g


def brute_first(grid, widths):
    for col in range(0, grid.cols - max(widths) + 1):
        for row in range(0, grid.rows - len(widths) + 1):
            if grid._can_place(row, col, widths):
                return row, col
    return None


def assert_consistent(grid):
    seen = {}
    for p in grid.pieces:
        for cell in grid._footprint(p.start_row, p.col, p.row_widths):
            assert cell not in seen, f"تداخل عند {cell}"
            seen[cell] = id(p)
            assert 0 <= cell[0] < grid.rows and 0 <= cell[1] < grid.cols
    assert seen == grid.occupied


def test_first_fit_equals_brute_force(qapp):
    rnd = random.Random(7)
    for trial in range(25):
        g = new_grid(rnd.choice([10, 20, 31]))
        for k in range(rnd.randint(3, 25)):
            s = make_series(1000 + k, rnd.randint(1, 12), rnd=rnd)
            w = g._widths_for(s)
            expected = brute_first(g, w)
            got = gw._first_fit(gw._shape_of(tuple(w)), g._build_masks(), g.cols, g.rows)
            assert expected == got, (trial, k, expected, got, w)
            if expected:
                g._place(s, expected[0], expected[1], "#4C6EF5")
        assert_consistent(g)


def test_add_orders_by_material_count_desc(qapp):
    g = new_grid(60)
    small, big = make_series(1, durs=[1500] * 3), make_series(2, durs=[1500] * 9)
    placed, failed = g.add_series_list([small, big])
    assert not failed
    assert placed[0].series is big and (placed[0].start_row, placed[0].col) == (0, 0)


def test_same_series_never_twice_in_one_day(qapp):
    g = new_grid(30)
    s20, s10 = make_series(1, durs=[1500] * 20), make_series(2, durs=[1500] * 10)
    assert len(g.add_series_list([s20])[0]) == 1
    placed, failed = g.add_series_list([s20])         # لا يتسع بأيام غير متقاطعة (20+20 > 30)
    assert not placed and failed == [s20.display_name]
    assert len(g.add_series_list([s10])[0]) == 1
    assert len(g.add_series_list([s10])[0]) == 1
    ranges = sorted((p.start_row, p.start_row + p.n_cells) for p in g.pieces if p.series is s10)
    assert all(ranges[i][1] <= ranges[i + 1][0] for i in range(len(ranges) - 1))
    assert not g.conflict_series_names()


def test_manual_duplicate_is_allowed_but_flagged(qapp):
    g = new_grid(30)
    s = make_series(9, durs=[1500] * 10)
    assert g.place_series_at(s, 0, 0) is not None
    second = g.place_series_at(s, 5, 6)               # يتقاطع في الأيام 5..9
    assert second is not None
    assert g.conflict_series_names() == [s.display_name]
    messages = []
    g.duplicate_warning.connect(messages.append)
    g._warn_if_same_day(second)
    assert messages and "مكرّرة في نفس اليوم" in messages[0]


def test_random_respects_pins_and_is_atomic(qapp):
    rnd = random.Random(11)
    g = new_grid(59)
    series = [make_series(100 + i, rnd.randint(2, 14), rnd=rnd) for i in range(26)]
    placed, failed = g.add_series_list(series)
    assert not failed
    pins = rnd.sample(g.pieces, 6)
    g.set_pinned(pins, True)
    pos = {id(p): (p.start_row, p.col) for p in pins}
    for _ in range(10):
        before = sorted((str(p.series.folder), p.start_row, p.col) for p in g.pieces)
        failed = g.randomize_arrangement()
        if failed:
            assert before == sorted((str(p.series.folder), p.start_row, p.col) for p in g.pieces), "ليست ذرّية"
            continue
        assert_consistent(g)
        for p in pins:
            assert p in g.pieces and p.pinned and (p.start_row, p.col) == pos[id(p)]
        assert not g.conflict_series_names()


def test_undo_restores_pinned_state(qapp):
    g = new_grid(30)
    g.add_series_list([make_series(1, durs=[1500] * 5), make_series(2, durs=[1500] * 4)])
    g.set_pinned([g.pieces[0]], True)
    g.randomize_arrangement()
    g.undo_last()
    assert sum(p.pinned for p in g.pieces) == 1
    assert_consistent(g)


def test_fill_remaining_once_and_repeat(qapp):
    rnd = random.Random(7)
    g = new_grid(365)
    pool = [make_series(500 + i, rnd.randint(1, 60), rnd=rnd) for i in range(120)]
    n1, d1 = g.fill_remaining(pool, repeat=False)
    assert n1 == d1 > 0
    assert_consistent(g)
    n2, _ = g.fill_remaining(pool, repeat=True)
    assert n2 > 0 and not g.conflict_series_names()
    assert_consistent(g)
    masks = g._build_masks()
    rows_by = SeriesGridWidget._rows_by_series(g.pieces)
    for s in pool:                                    # بعد التكرار لا يتسع شيء آخر
        shape = gw._shape_of(tuple(g._widths_for(s)))
        used = rows_by.get(str(s.folder), 0)
        bad = gw._smear_down(used, shape.n) if used else 0
        assert gw._first_fit(shape, masks, g.cols, g.rows, bad) is None
