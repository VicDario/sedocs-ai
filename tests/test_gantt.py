"""Gantt chart: geometry of bars, milestones and arrows, the time axis, the size limit and determinism.

The schedules are built by hand in the shape of the computed schedule (see planning.schedule), so these
tests read nothing but that contract.
"""
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pytest

from sedocs_ai import i18n
from sedocs_ai.gantt import render_gantt
from sedocs_ai.raster import RenderToolMissing, svg_to_png
from sedocs_ai.svg import drawn_width
from sedocs_ai.usecase import DiagramError

NS = {"s": "http://www.w3.org/2000/svg"}
TAG = "{http://www.w3.org/2000/svg}"


# ----------------------------------------------------------------------------- hand-built schedules
def working_days(start: date, end: date) -> int:
    return sum(1 for i in range((end - start).days + 1) if (start + timedelta(days=i)).weekday() < 5)


def task(code, name, start, end, *, parent=None, children=(), milestone=False, depends_on=(), tid=None):
    """One task in the shape of the schedule contract; the id is T plus the code unless given."""
    tid = tid or f"T{code}"
    return {"id": tid, "code": code, "name": name, "level": code.count(".") + 1, "parent": parent,
            "children": list(children), "summary": bool(children), "milestone": milestone,
            "start": start, "end": end, "duration": 0 if milestone else working_days(start, end),
            "depends_on": list(depends_on), "responsible": [], "accountable": None,
            "consulted": [], "informed": []}


def plan(tasks):
    return {"start": min(t["start"] for t in tasks), "end": max(t["end"] for t in tasks), "tasks": tasks, "team": []}


def two_weeks():
    d = date
    return plan([
        task("1", "Inception", d(2027, 1, 4), d(2027, 1, 8), children=["T1.1", "T1.2"]),
        task("1.1", "Interviews", d(2027, 1, 4), d(2027, 1, 6), parent="T1"),
        task("1.2", "Scope", d(2027, 1, 7), d(2027, 1, 8), parent="T1", depends_on=["T1.1"]),
        task("2", "Design", d(2027, 1, 11), d(2027, 1, 14), depends_on=["T1"]),
        task("3", "Go live", d(2027, 1, 14), d(2027, 1, 14), milestone=True, depends_on=["T2"]),
    ])


def three_months():
    """Three levels, summaries, a milestone and dependencies; starts on a Wednesday."""
    d = date
    return plan([
        task("1", "Inception", d(2027, 1, 6), d(2027, 2, 5), children=["T1.1", "T1.2"]),
        task("1.1", "Interviews", d(2027, 1, 6), d(2027, 1, 15), parent="T1"),
        task("1.2", "Analysis", d(2027, 1, 18), d(2027, 2, 5), parent="T1", children=["T1.2.1", "T1.2.2"],
             depends_on=["T1.1"]),
        task("1.2.1", "Process review", d(2027, 1, 18), d(2027, 1, 29), parent="T1.2"),
        task("1.2.2", "Gap report", d(2027, 2, 1), d(2027, 2, 5), parent="T1.2", depends_on=["T1.2.1"]),
        task("2", "Design", d(2027, 2, 8), d(2027, 2, 26), depends_on=["T1"]),
        task("3", "Build", d(2027, 3, 1), d(2027, 3, 19), children=["T3.1", "T3.2"], depends_on=["T2"]),
        task("3.1", "Backend", d(2027, 3, 1), d(2027, 3, 12), parent="T3"),
        task("3.2", "Frontend", d(2027, 3, 1), d(2027, 3, 19), parent="T3"),
        task("4", "Testing", d(2027, 3, 22), d(2027, 3, 31), depends_on=["T3"]),
        task("5", "Release", d(2027, 3, 31), d(2027, 3, 31), milestone=True, depends_on=["T4"]),
    ])


def months(count):
    """A plan of `count` months, one task per month, each depending on the one before."""
    tasks, previous = [], None
    for i in range(count):
        first = date(2027 + i // 12, i % 12 + 1, 1)
        start = first + timedelta(days=(7 - first.weekday()) % 7)           # first Monday of the month
        tasks.append(task(str(i + 1), f"Phase {i + 1}", start, start + timedelta(days=18),
                          depends_on=[previous] if previous else []))
        previous = f"T{i + 1}"
    return plan(tasks)


# ----------------------------------------------------------------------------- reading the SVG
def parse(svg):
    return ET.fromstring(svg)


def by_class(root, cls):
    return [e for e in root.iter() if e.get("class") == cls]


def bars(root):
    """task id -> (x, right, y_centre, height) of the leaf bar or the summary bar."""
    found = {}
    for e in by_class(root, "bar") + by_class(root, "summary"):
        x, w, y, h = (float(e.get(k)) for k in ("x", "width", "y", "height"))
        found[e.get("data-task")] = (x, x + w, y + h / 2, h)
    return found


def diamonds(root):
    found = {}
    for g in by_class(root, "milestone"):
        pts = [tuple(map(float, p.split(","))) for p in g.find("s:polygon", NS).get("points").split()]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        found[g.get("data-task")] = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (max(xs) - min(xs)) / 2)
    return found


def texts(root):
    """(content, x, y, bold) of every text element."""
    found = []
    for t in root.iter(TAG + "text"):
        content = "".join(s.text or "" for s in t.iter(TAG + "tspan"))
        found.append((content, float(t.get("x")), float(t.get("y")), t.get("font-weight") == "bold",
                      float(t.get("font-size"))))
    return found


def arrows(root):
    out = []
    for e in by_class(root, "dependency"):
        out.append((e.get("data-from"), e.get("data-to"),
                    [tuple(map(float, p.split(","))) for p in e.get("points").split()]))
    return out


def label_edge(root):
    """x of the line that separates the label column from the time axis."""
    return float(by_class(root, "axis-left")[0].get("x1"))


def width_of(root):
    return float(root.get("width"))


def per_day(root, schedule):
    """Pixels of one calendar day, read from a bar of the chart."""
    t = schedule["tasks"][1]
    x, right, _, _ = bars(root)[t["id"]]
    return (right - x) / ((t["end"] - t["start"]).days + 1)


# ----------------------------------------------------------------------------- rules
def test_empty_schedule_raises():
    with pytest.raises(DiagramError):
        render_gantt({"start": date(2027, 1, 4), "end": date(2027, 1, 4), "tasks": [], "team": []})


def test_returns_svg_and_warning_list():
    svg, warnings = render_gantt(two_weeks())
    assert isinstance(svg, str) and isinstance(warnings, list)
    assert parse(svg).tag == TAG + "svg"
    assert warnings == []


def test_bar_starts_on_its_start_day_and_ends_after_its_end_day():
    schedule = two_weeks()
    root = parse(render_gantt(schedule)[0])
    found = bars(root)
    ppd = per_day(root, schedule)
    origin = found["T1.1"][0]                                    # Monday 4 January
    for t in schedule["tasks"]:
        if t["milestone"]:
            continue
        x, right, _, _ = found[t["id"]]
        assert x == pytest.approx(origin + (t["start"] - date(2027, 1, 4)).days * ppd, abs=0.05)
        assert right == pytest.approx(origin + ((t["end"] - date(2027, 1, 4)).days + 1) * ppd, abs=0.05)


def test_a_weekend_is_part_of_the_scale():
    schedule = two_weeks()
    root = parse(render_gantt(schedule)[0])
    found = bars(root)
    ppd = per_day(root, schedule)
    assert found["T2"][0] - found["T1.2"][1] == pytest.approx(2 * ppd, abs=0.05)     # Fri 8 ends, Mon 11 starts: Saturday and Sunday between


def test_milestone_is_a_diamond_at_the_end_of_its_day():
    schedule = two_weeks()
    root = parse(render_gantt(schedule)[0])
    ppd = per_day(root, schedule)
    cx, cy, half = diamonds(root)["T3"]
    assert cx == pytest.approx(bars(root)["T2"][0] + 4 * ppd, abs=0.05)               # the end of Thursday 14 January
    assert cx == pytest.approx(bars(root)["T2"][1], abs=0.05)                         # where its predecessor ends
    assert cy > bars(root)["T2"][2]                                                    # on the row below Design
    assert half > 4
    assert "T3" not in bars(root)                                                      # not a bar


def test_milestone_is_filled_and_leaf_bar_is_lighter_than_summary_bar():
    root = parse(render_gantt(two_weeks())[0])
    leaf = [e for e in by_class(root, "bar") if e.get("data-task") == "T1.1"][0]
    summary = [e for e in by_class(root, "summary") if e.get("data-task") == "T1"][0]
    assert leaf.get("fill") != summary.get("fill")
    assert float(summary.get("height")) < float(leaf.get("height"))


def test_summary_bar_spans_its_subtasks_and_has_end_caps():
    root = parse(render_gantt(three_months())[0])
    found = bars(root)
    assert found["T1.2"][0] == pytest.approx(found["T1.2.1"][0], abs=0.05)
    assert found["T1.2"][1] == pytest.approx(found["T1.2.2"][1], abs=0.05)
    caps = [e for e in by_class(root, "cap") if e.get("data-task") == "T1.2"]
    assert len(caps) == 2
    xs = sorted(float(p.split(",")[0]) for c in caps for p in c.get("points").split())
    assert xs[0] == pytest.approx(found["T1.2"][0], abs=0.05) and xs[-1] == pytest.approx(found["T1.2"][1], abs=0.05)


def test_one_row_per_task_in_outline_order():
    schedule = three_months()
    root = parse(render_gantt(schedule)[0])
    edge = label_edge(root)
    labels = {c: (y, x, bold) for c, x, y, bold, _ in texts(root) if x < edge}
    ys = []
    for t in schedule["tasks"]:
        key = next(k for k in labels if k.startswith(t["code"] + " ") and t["name"] in k)
        ys.append(labels[key][0])
    assert ys == sorted(ys) and len(set(ys)) == len(ys)
    steps = {round(b - a, 1) for a, b in zip(ys, ys[1:])}
    assert len(steps) == 1                                                             # evenly spaced rows
    found, diamond = bars(root), diamonds(root)
    for t, y in zip(schedule["tasks"], ys):                                           # the mark is on its label's row
        mark = diamond[t["id"]][1] if t["milestone"] else found[t["id"]][2]
        assert abs(mark - y) < 10


def test_labels_are_indented_by_level_and_summaries_are_bold():
    schedule = three_months()
    root = parse(render_gantt(schedule)[0])
    edge = label_edge(root)
    labels = {c: (x, bold) for c, x, _, bold, _ in texts(root) if x < edge}
    def find(code):
        return next(v for k, v in labels.items() if k.startswith(code + " "))
    assert find("1")[0] < find("1.2")[0] < find("1.2.1")[0]
    assert find("1.2")[0] == find("1.1")[0]
    assert find("1")[1] and find("1.2")[1] and find("3")[1]
    assert not find("1.1")[1] and not find("1.2.1")[1] and not find("5")[1]


def test_labels_stay_in_their_column_and_do_not_touch_each_other():
    schedule = three_months()
    schedule["tasks"][1]["name"] = "Interviews with every department head, the steering committee and the clinic staff " * 2
    svg, warnings = render_gantt(schedule)
    root = parse(svg)
    edge = label_edge(root)
    rows = [(c, x, y, bold, size) for c, x, y, bold, size in texts(root) if x < edge]
    assert len(rows) == len(schedule["tasks"])
    for c, x, y, bold, size in rows:
        assert x + drawn_width(c, size) * (1.1 if bold else 1) <= edge
    found = bars(root)
    assert all(x >= edge for x, _, _, _ in found.values())
    assert len({round(y) for _, _, y, _, _ in rows}) == len(rows)                     # one text line per row
    assert any("…" in c for c, *_ in rows)                                            # the long name was cut
    assert any("Interviews" in w for w in warnings)


def test_dependency_arrows_leave_the_end_and_drop_onto_the_successor():
    schedule = three_months()
    root = parse(render_gantt(schedule)[0])
    found, diamond = bars(root), diamonds(root)
    written = [(d, t["id"]) for t in schedule["tasks"] for d in t["depends_on"]]
    drawn = arrows(root)
    assert sorted((a, b) for a, b, _ in drawn) == sorted(written)
    for pred, succ, pts in drawn:
        end_x = found[pred][1] if pred in found else diamond[pred][0] + diamond[pred][2]
        pred_y = found[pred][2] if pred in found else diamond[pred][1]
        assert pts[0] == pytest.approx((end_x, pred_y), abs=0.05)                        # leaves the end at mid height
        assert all(a[0] == b[0] or a[1] == b[1] for a, b in zip(pts, pts[1:]))
        start_x = found[succ][0] if succ in found else diamond[succ][0]
        if start_x < end_x:                                         # a successor written to start before its predecessor ends
            assert len(pts) == 6
            continue
        assert len(pts) == 3 and pts[1][1] == pts[0][1]                                  # along its own row, then down
        if succ in found:
            x, right, y, h = found[succ]
            assert x < pts[-1][0] <= x + (right - x) / 2 + 0.05                          # inside the successor's start
            assert pts[-1][1] < y - h / 2                                                # ends above its top edge
        else:
            cx, cy, half = diamond[succ]
            assert pts[-1][0] == pytest.approx(cx, abs=0.05) and pts[-1][1] < cy - half


def test_arrow_head_touches_the_top_edge_of_the_successor():
    root = parse(render_gantt(two_weeks())[0])
    found = bars(root)
    head = next(h for h in by_class(root, "arrow-head") if True)
    pts = [tuple(map(float, p.split(","))) for p in head.get("points").split()]
    tip = pts[0]
    tops = [y - h / 2 for _, _, y, h in found.values()]
    assert any(abs(tip[1] - top) < 0.05 for top in tops) or any(abs(tip[1] - (c[1] - c[2])) < 0.05 for c in diamonds(root).values())


def test_an_arrow_to_a_successor_that_starts_before_the_end_keeps_the_elbow():
    d = date
    schedule = plan([task("1", "Build", d(2027, 1, 4), d(2027, 1, 15)),
                     task("2", "Docs", d(2027, 1, 8), d(2027, 1, 20), depends_on=["T1"])])
    root = parse(render_gantt(schedule)[0])
    found = bars(root)
    (_, _, pts), = arrows(root)
    assert len(pts) == 6 and pts[0][0] == pytest.approx(found["T1"][1], abs=0.05)
    assert pts[-1][1] == pytest.approx(found["T2"][2], abs=0.05)                         # into its row from the left


def test_an_arrow_between_two_milestones_of_the_same_day_is_a_straight_drop():
    d = date
    schedule = plan([task("1", "Build", d(2027, 1, 4), d(2027, 1, 8)),
                     task("2", "Built", d(2027, 1, 8), d(2027, 1, 8), milestone=True, depends_on=["T1"]),
                     task("3", "Signed", d(2027, 1, 8), d(2027, 1, 8), milestone=True, depends_on=["T2"])])
    root = parse(render_gantt(schedule)[0])
    (cx, cy, half), (cx3, cy3, _) = diamonds(root)["T2"], diamonds(root)["T3"]
    pts = [points for start, end, points in arrows(root) if (start, end) == ("T2", "T3")][0]
    assert cx3 == pytest.approx(cx, abs=0.05)
    assert [x for x, _ in pts] == [pytest.approx(cx, abs=0.05)] * 2                      # one vertical stroke, inside the axis
    assert pts[0][1] == pytest.approx(cy + half, abs=0.05)                               # from the lower tip of the first
    assert pts[0][1] < pts[1][1] <= cy3 - half + 0.05                                    # to the upper tip of the second


def test_an_arrow_from_a_milestone_to_the_task_that_starts_right_after_it_drops_from_the_diamond():
    d = date
    schedule = plan([task("1", "Approved", d(2027, 1, 5), d(2027, 1, 5), milestone=True),
                     task("2", "Build", d(2027, 1, 6), d(2027, 1, 12), depends_on=["T1"])])
    root = parse(render_gantt(schedule)[0])
    cx, cy, half = diamonds(root)["T1"]
    x, _, y, height = bars(root)["T2"]
    (_, _, pts), = arrows(root)
    assert x == pytest.approx(cx, abs=0.05)                                              # the bar starts where the milestone is
    assert len(pts) == 2 and pts[0][0] == pts[1][0]                                      # one vertical stroke
    assert x <= pts[0][0] <= cx + half and cy <= pts[0][1] <= cy + half                  # from the lower edge of the diamond
    assert pts[0][1] < pts[1][1] <= y - height / 2 + 0.05                                # onto the top of the bar


def waterfall():
    d = date
    return plan([
        task("1", "Inception", d(2027, 1, 4), d(2027, 1, 21), children=["T1.1", "T1.2", "T1.3"]),
        task("1.1", "Interviews", d(2027, 1, 4), d(2027, 1, 8), parent="T1"),
        task("1.2", "Analysis", d(2027, 1, 11), d(2027, 1, 15), parent="T1"),
        task("1.3", "Scope", d(2027, 1, 18), d(2027, 1, 21), parent="T1"),
        task("2", "Design", d(2027, 1, 22), d(2027, 1, 29), depends_on=["T1"]),
        task("3", "Go live", d(2027, 1, 29), d(2027, 1, 29), milestone=True, depends_on=["T2"]),
    ])


def crosses(a, b, box):
    """True when the axis-parallel segment a-b enters the inside of the box (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    sx0, sx1 = sorted((a[0], b[0]))
    sy0, sy1 = sorted((a[1], b[1]))
    return sx1 > x0 and sx0 < x1 and sy1 > y0 and sy0 < y1


def test_no_arrow_crosses_the_bar_of_a_third_task():
    for schedule in (waterfall(), three_months(), two_weeks()):
        root = parse(render_gantt(schedule)[0])
        found, diamond = bars(root), diamonds(root)
        boxes = {k: (x, y - h / 2, r, y + h / 2) for k, (x, r, y, h) in found.items()}
        boxes.update({k: (cx - half, cy - half, cx + half, cy + half) for k, (cx, cy, half) in diamond.items()})
        for pred, succ, pts in arrows(root):
            for third, box in boxes.items():
                if third in (pred, succ):
                    continue
                assert not any(crosses(a, b, box) for a, b in zip(pts, pts[1:])), (pred, succ, third)


def test_waterfall_arrow_runs_along_the_summary_row_then_down_past_the_subtasks():
    root = parse(render_gantt(waterfall())[0])
    found = bars(root)
    (_, _, pts), = [a for a in arrows(root) if a[:2] == ("T1", "T2")]
    assert pts[0][1] == pytest.approx(found["T1"][2], abs=0.05)
    assert pts[1][0] > found["T1.3"][1] and pts[1][0] > found["T2"][0]                   # right of the last subtask


def test_arrows_never_enter_the_label_column():
    for schedule in (two_weeks(), three_months(), months(18)):
        root = parse(render_gantt(schedule)[0])
        edge = label_edge(root)
        for _, _, pts in arrows(root):
            assert all(x >= edge for x, _ in pts)


def test_arrow_head_is_drawn_for_each_dependency():
    root = parse(render_gantt(two_weeks())[0])
    heads = by_class(root, "arrow-head")
    assert len(heads) == len(arrows(root)) == 3


def test_a_dependency_on_a_task_that_is_not_in_the_chart_is_skipped():
    schedule = two_weeks()
    schedule["tasks"][2]["depends_on"] = ["T9"]
    root = parse(render_gantt(schedule)[0])
    assert len(arrows(root)) == 2


def test_two_week_plan_shows_days_under_the_month():
    root = parse(render_gantt(two_weeks())[0])
    content = [c for c, *_ in texts(root)]
    assert {str(n) for n in range(4, 15)} <= set(content)                              # 4 to 14 January
    assert any(c.startswith("January") and "2027" in c for c in content)


def test_three_month_plan_shows_weeks_not_days():
    schedule = three_months()
    root = parse(render_gantt(schedule)[0])
    edge = label_edge(root)
    axis = [c for c, x, *_ in texts(root) if x > edge]
    numbers = [c for c in axis if c.isdigit()]
    assert 12 <= len(numbers) <= 14                                                    # one per week, not per day
    assert any("January" in c for c in axis) and any("March" in c for c in axis)


def test_eighteen_month_plan_shows_years_over_months():
    root = parse(render_gantt(months(18))[0])
    axis = [c for c, *_ in texts(root)]
    assert "2027" in axis and "2028" in axis
    assert not any(c.isdigit() and len(c) <= 2 for c in axis)                          # no days, no weeks
    assert {"Jan", "Feb", "Dec"} <= set(axis) or {"January", "February", "December"} <= set(axis)


def test_axis_starts_and_ends_on_whole_units_that_contain_the_plan():
    schedule = three_months()                                                          # starts Wednesday 6 January
    root = parse(render_gantt(schedule)[0])
    ppd = per_day(root, schedule)
    found = bars(root)
    left = float(by_class(root, "axis-left")[0].get("x1"))
    right = float(by_class(root, "axis-right")[0].get("x1"))
    first = min(x for x, *_ in found.values())
    last = max(r for _, r, *_ in found.values())
    assert left == pytest.approx(first - 2 * ppd, abs=0.05)                            # back to Monday 4 January
    assert right >= last
    assert (right - last) / ppd < 7
    assert ((right - left) / ppd) % 7 == pytest.approx(0, abs=0.01)                    # whole weeks


def test_grid_lines_separate_the_units():
    schedule = two_weeks()
    root = parse(render_gantt(schedule)[0])
    ppd = per_day(root, schedule)
    xs = sorted(float(e.get("x1")) for e in by_class(root, "grid"))
    steps = {round(b - a, 1) for a, b in zip(xs, xs[1:])}
    assert round(ppd, 1) in steps                                                      # one line per day


def test_month_names_follow_the_language():
    schedule = three_months()
    en = {c for c, *_ in texts(parse(render_gantt(schedule, language="en")[0]))}
    es = {c for c, *_ in texts(parse(render_gantt(schedule, language="es")[0]))}
    assert any(c.startswith("January") for c in en) and not any("Enero" in c for c in en)
    assert any(c.startswith("Enero") for c in es) and any(c.startswith("Marzo") for c in es)
    assert not any("January" in c for c in es)
    yearly = {c for c, *_ in texts(parse(render_gantt(months(14), language="es")[0]))}
    assert "Ene" in yearly and "Dic" in yearly


def test_unsupported_language_is_refused():
    with pytest.raises(ValueError):
        render_gantt(two_weeks(), language="fr")


def test_locale_code_is_accepted():
    svg, _ = render_gantt(two_weeks(), language="es-CL")
    assert "Enero" in svg


def test_twelve_month_plan_fits_the_page_width():
    for count in (12, 13):
        svg, warnings = render_gantt(months(count))
        assert width_of(parse(svg)) <= 1300
        assert warnings == []


def test_three_month_plan_and_two_week_plan_fit_too():
    for schedule in (two_weeks(), three_months()):
        svg, warnings = render_gantt(schedule, title="Plan")
        assert width_of(parse(svg)) <= 1300 and warnings == []


def test_longer_plan_is_wider_and_says_so():
    svg, warnings = render_gantt(months(18))
    assert width_of(parse(svg)) > 1300
    assert len(warnings) == 1 and "1300" in warnings[0] and "wide" in warnings[0]


def test_every_bar_lies_inside_the_axis():
    for schedule in (two_weeks(), three_months(), months(18)):
        root = parse(render_gantt(schedule)[0])
        left = float(by_class(root, "axis-left")[0].get("x1"))
        right = float(by_class(root, "axis-right")[0].get("x1"))
        assert all(left <= x and r <= right for x, r, *_ in bars(root).values())
        assert right + 1 <= width_of(root)


def test_title_is_drawn_above_the_chart_and_optional():
    schedule = two_weeks()
    with_title = parse(render_gantt(schedule, title="Harbor Clinic plan")[0])
    without = parse(render_gantt(schedule)[0])
    title = next(t for t in texts(with_title) if t[0] == "Harbor Clinic plan")
    assert title[2] < min(y for c, _, y, _, _ in texts(with_title) if c != "Harbor Clinic plan")
    assert title[3]
    assert float(with_title.get("height")) > float(without.get("height"))
    assert not any(c == "Harbor Clinic plan" for c, *_ in texts(without))


def test_wide_title_widens_the_chart_and_warns():
    svg, warnings = render_gantt(two_weeks(), title="A very long title " * 12)
    assert width_of(parse(svg)) > 1300 and warnings


def test_same_schedule_gives_the_same_bytes():
    for schedule in (two_weeks(), three_months(), months(18)):
        assert render_gantt(schedule, "T", "en") == render_gantt(schedule, "T", "en")


def test_names_are_escaped():
    schedule = two_weeks()
    schedule["tasks"][1]["name"] = "Q&A <draft>"
    svg, _ = render_gantt(schedule)
    parse(svg)
    assert "Q&amp;A &lt;draft&gt;" in svg


def test_single_milestone_plan_draws():
    d = date(2027, 5, 12)
    svg, warnings = render_gantt(plan([task("1", "Kickoff", d, d, milestone=True)]))
    root = parse(svg)
    assert "T1" in diamonds(root) and warnings == []


def test_month_names_helper():
    assert i18n.month_names("en")[0] == "January" and i18n.month_names("es", short=True)[11] == "dic"
    assert len(i18n.month_names("en", short=True)) == 12 and all(len(m) == 3 for m in i18n.month_names("es", True))
    assert i18n.month_names("es-CL")[2] == "marzo"


def test_pictures_for_the_eye(tmp_path):
    """Rasterise three plans; the PNG files are what a person looks at."""
    for name, schedule in (("three", three_months()), ("eighteen", months(18)), ("two", two_weeks())):
        svg_path, png_path = tmp_path / f"{name}.svg", tmp_path / f"{name}.png"
        svg_path.write_text(render_gantt(schedule, title="Harbor Clinic plan")[0], encoding="utf-8")
        try:
            svg_to_png(svg_path, png_path)
        except RenderToolMissing:
            pytest.skip("no SVG rasteriser installed")
        assert png_path.stat().st_size > 1000


def test_label_column_grows_to_fit_the_longest_label():
    schedule = three_months()
    schedule["tasks"][1]["name"] = "Interviews with the clinic staff and the owners"
    svg, warnings = render_gantt(schedule)
    root = parse(svg)
    assert not any("…" in c for c, *_ in texts(root)) and warnings == []
    assert label_edge(root) < 440 + 24


def test_label_column_stops_growing_at_440_pixels():
    schedule = three_months()
    schedule["tasks"][1]["name"] = "Interviews " * 20
    root = parse(render_gantt(schedule)[0])
    assert label_edge(root) == pytest.approx(24 + 440, abs=0.05)


def test_twelve_month_plan_with_long_names_still_fits():
    schedule = months(13)
    for t in schedule["tasks"]:
        t["name"] = "Phase with a rather long descriptive name " * 3
    svg, warnings = render_gantt(schedule)
    assert width_of(parse(svg)) <= 1300
    assert [w for w in warnings if "wide" in w] == []


def test_month_lines_do_not_cross_the_week_labels():
    root = parse(render_gantt(three_months())[0])                 # the week of Monday 29 March holds 1 April
    edge = label_edge(root)
    labels = [(c, x, y) for c, x, y, *_ in texts(root) if x > edge and c.isdigit()]
    assert any(c == "29" for c, _, _ in labels)
    majors = [(float(e.get("x1")), float(e.get("y1")), float(e.get("y2"))) for e in by_class(root, "grid-major")]
    assert majors
    for c, x, y in labels:
        half = drawn_width(c, 14) / 2
        assert not any(x - half <= lx <= x + half and y1 <= y <= y2 for lx, y1, y2 in majors), c
    april = [lx for lx, _, _ in majors if lx > 0]
    week29 = next(x for c, x, _ in labels if c == "29")
    assert any(abs(lx - week29) < 35 for lx in april)                                    # the line is in that cell
    assert max(y2 for _, _, y2 in majors) > max(y for _, _, y in labels)                  # still drawn in the body
