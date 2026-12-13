"""Work breakdown structure diagram: layout geometry, box styles, size warning and determinism."""
import datetime
import xml.etree.ElementTree as ET

import pytest

from sedocs_ai.raster import RenderToolMissing, svg_to_png
from sedocs_ai.usecase import DiagramError
from sedocs_ai.wbs import render_wbs

NS = {"s": "http://www.w3.org/2000/svg"}
DAY = datetime.date(2027, 1, 4)


def task(code, name, parent=None, children=(), milestone=False):
    """One task of the schedule of S4, with the keys the contract lists."""
    return {"id": "T" + code, "code": code, "name": name, "level": code.count(".") + 1,
            "parent": None if parent is None else "T" + parent, "children": ["T" + c for c in children],
            "summary": bool(children), "milestone": milestone, "start": DAY, "end": DAY,
            "duration": 0 if milestone else 1, "depends_on": [], "responsible": [], "accountable": None,
            "consulted": [], "informed": []}


def schedule(tasks):
    return {"start": DAY, "end": DAY, "tasks": tasks, "team": []}


def small():
    return schedule([
        task("1", "Inception", children=["1.1", "1.2"]),
        task("1.1", "Interviews", parent="1"),
        task("1.2", "Kick-off", parent="1", milestone=True),
        task("2", "Design"),
    ])


def four_levels():
    return schedule([
        task("1", "Inception", children=["1.1", "1.2"]),
        task("1.1", "Requirements", parent="1", children=["1.1.1", "1.1.2"]),
        task("1.1.1", "Interviews", parent="1.1"),
        task("1.1.2", "Analysis of the answers", parent="1.1", children=["1.1.2.1", "1.1.2.2"]),
        task("1.1.2.1", "Draft", parent="1.1.2"),
        task("1.1.2.2", "Review", parent="1.1.2"),
        task("1.2", "Approval", parent="1", milestone=True),
        task("2", "Design", children=["2.1"]),
        task("2.1", "Architecture", parent="2"),
        task("3", "Build", children=["3.1", "3.2", "3.3"]),
        task("3.1", "Backend with a rather long task name that has to wrap", parent="3"),
        task("3.2", "Frontend", parent="3", children=["3.2.1"]),
        task("3.2.1", "Screens", parent="3.2", children=["3.2.1.1"]),
        task("3.2.1.1", "Login", parent="3.2.1"),
        task("3.3", "Integration", parent="3"),
        task("4", "Testing"),
    ])


def branches(count):
    names = ["Inception", "Design", "Build", "Testing", "Training", "Rollout", "Support", "Closure",
             "Audit", "Handover", "Review"]
    tasks = []
    for i in range(count):
        n = str(i + 1)
        tasks.append(task(n, names[i], children=[n + ".1"]))
        tasks.append(task(n + ".1", names[i] + " work", parent=n))
    return schedule(tasks)


def parse(svg):
    root = ET.fromstring(svg)
    boxes = {}
    for g in root.iter("{%s}g" % NS["s"]):
        kind = g.get("class")
        if kind not in ("root", "summary", "leaf", "milestone"):
            continue
        rect = g.find("s:rect", NS)
        texts = [t.text or "" for t in g.iter("{%s}tspan" % NS["s"])]
        boxes[g.get("id")] = {"kind": kind, "x": float(rect.get("x")), "y": float(rect.get("y")),
                              "w": float(rect.get("width")), "h": float(rect.get("height")),
                              "fill": rect.get("fill"), "rx": float(rect.get("rx", 0)), "texts": texts,
                              "diamonds": len(g.findall("s:polygon", NS))}
    segments = []
    for line in root.iter("{%s}polyline" % NS["s"]):
        pts = [tuple(float(v) for v in p.split(",")) for p in line.get("points").split()]
        segments += list(zip(pts, pts[1:]))
    return root, boxes, segments


def overlap(a, b):
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def crosses(seg, box, inset=1.0):
    (x0, y0), (x1, y1) = seg
    lo_x, hi_x, lo_y, hi_y = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    return (lo_x < box["x"] + box["w"] - inset and hi_x > box["x"] + inset
            and lo_y < box["y"] + box["h"] - inset and hi_y > box["y"] + inset)


def width_of(root):
    return float(root.get("width"))


def test_root_box_holds_the_title_and_sits_above_every_task():
    _, boxes, _ = parse(render_wbs(small(), "Harbor Clinic")[0])
    root = boxes["root"]
    assert root["kind"] == "root" and " ".join(root["texts"]) == "Harbor Clinic"
    assert all(root["y"] + root["h"] <= b["y"] for k, b in boxes.items() if k != "root")


def test_without_a_title_the_root_box_is_still_drawn():
    _, boxes, _ = parse(render_wbs(small())[0])
    assert "root" in boxes


def test_level_one_tasks_stand_in_one_row_in_outline_order():
    _, boxes, _ = parse(render_wbs(four_levels(), "P")[0])
    row = [boxes[i] for i in ("T1", "T2", "T3", "T4")]
    assert len({b["y"] for b in row}) == 1
    assert [b["x"] for b in row] == sorted(b["x"] for b in row)
    assert len({b["x"] for b in row}) == 4


def test_deeper_tasks_hang_below_their_parent_in_a_column_indented_per_level():
    _, boxes, _ = parse(render_wbs(four_levels(), "P")[0])
    chain = [boxes[i] for i in ("T1", "T1.1", "T1.1.2", "T1.1.2.1")]
    for upper, lower in zip(chain, chain[1:]):
        assert lower["x"] > upper["x"]                      # indented
        assert lower["y"] >= upper["y"] + upper["h"]        # below
    steps = [lower["x"] - upper["x"] for upper, lower in zip(chain, chain[1:])]
    assert min(steps) > 0
    # siblings of one parent share the x and stand one under the other, in order
    kids = [boxes[i] for i in ("T3.1", "T3.2", "T3.3")]
    assert len({k["x"] for k in kids}) == 1
    assert [k["y"] for k in kids] == sorted(k["y"] for k in kids)
    # the next level 1 task does not start inside the column of the previous one
    assert boxes["T2"]["x"] >= boxes["T1"]["x"] + boxes["T1"]["w"]


def test_every_box_shows_the_code_and_the_name():
    plan = four_levels()
    _, boxes, _ = parse(render_wbs(plan, "P")[0])
    for t in plan["tasks"]:
        texts = boxes[t["id"]]["texts"]
        assert texts[0] == t["code"]
        assert " ".join(texts[1:]) == t["name"]


def test_a_long_name_wraps_inside_its_box():
    svg = render_wbs(four_levels(), "P")[0]
    _, boxes, _ = parse(svg)
    box = boxes["T3.1"]
    assert len(box["texts"]) > 2                            # code plus several name lines
    from sedocs_ai.svg import drawn_width
    assert all(drawn_width(line, 16) < box["w"] for line in box["texts"][1:])
    assert " ".join(box["texts"][1:]) == "Backend with a rather long task name that has to wrap"


def test_a_single_word_longer_than_the_box_is_broken_not_drawn_outside():
    plan = schedule([task("1", "Internationalisation" * 3)])
    _, boxes, _ = parse(render_wbs(plan, "P")[0])
    from sedocs_ai.svg import drawn_width
    box = boxes["T1"]
    assert all(drawn_width(line, 16) < box["w"] for line in box["texts"][1:])
    assert "".join(box["texts"][1:]) == "Internationalisation" * 3


def test_no_two_boxes_overlap_and_boxes_stay_inside_the_canvas():
    for plan in (small(), four_levels(), branches(8), branches(11)):
        svg, _ = render_wbs(plan, "A fairly long project name for the root box of the diagram")
        root, boxes, _ = parse(svg)
        items = list(boxes.values())
        for i, a in enumerate(items):
            assert a["x"] >= 0 and a["x"] + a["w"] <= width_of(root)
            assert a["y"] >= 0 and a["y"] + a["h"] <= float(root.get("height"))
            for b in items[i + 1:]:
                assert not overlap(a, b)


def test_no_connector_segment_crosses_a_box():
    for plan in (small(), four_levels(), branches(8)):
        _, boxes, segments = parse(render_wbs(plan, "P")[0])
        assert segments
        for seg in segments:
            for box in boxes.values():
                assert not crosses(seg, box), (seg, box)


def test_every_task_is_joined_to_its_parent_or_the_root():
    plan = four_levels()
    _, boxes, segments = parse(render_wbs(plan, "P")[0])
    for t in plan["tasks"]:
        box = boxes[t["id"]]
        touching = [s for s in segments
                    if any(abs(px - box["x"]) < 0.01 and box["y"] < py < box["y"] + box["h"] for px, py in s)
                    or any(abs(py - box["y"]) < 0.01 and box["x"] <= px <= box["x"] + box["w"] for px, py in s)]
        assert touching, t["id"]
    for seg in segments:
        (x0, y0), (x1, y1) = seg
        assert x0 == x1 or y0 == y1                          # right angles only


def test_summary_leaf_and_milestone_boxes_are_told_apart():
    _, boxes, _ = parse(render_wbs(small(), "P")[0])
    summary, leaf, milestone = boxes["T1"], boxes["T1.1"], boxes["T1.2"]
    assert (summary["kind"], leaf["kind"], milestone["kind"]) == ("summary", "leaf", "milestone")
    assert summary["fill"] != leaf["fill"]
    assert milestone["diamonds"] == 1 and leaf["diamonds"] == 0 and summary["diamonds"] == 0
    assert milestone["rx"] != leaf["rx"]


def test_eight_branches_fit_in_1300_px_without_a_warning():
    svg, warnings = render_wbs(branches(8), "P")
    assert width_of(ET.fromstring(svg)) <= 1300
    assert warnings == []


def test_four_levels_with_eight_branches_still_fit():
    tasks = []
    for i in range(8):
        n = str(i + 1)
        tasks += [task(n, "Phase " + n, children=[n + ".1"]),
                  task(n + ".1", "Package", parent=n, children=[n + ".1.1"]),
                  task(n + ".1.1", "Activity", parent=n + ".1", children=[n + ".1.1.1"]),
                  task(n + ".1.1.1", "Step", parent=n + ".1.1")]
    svg, warnings = render_wbs(schedule(tasks), "P")
    assert width_of(ET.fromstring(svg)) <= 1300 and warnings == []


def test_more_than_eight_branches_widen_the_diagram_and_warn():
    svg, warnings = render_wbs(branches(11), "P")
    assert width_of(ET.fromstring(svg)) > 1300
    assert len(warnings) == 1 and "11" in warnings[0] and "1300" in warnings[0]


def test_the_same_schedule_gives_the_same_bytes():
    assert render_wbs(four_levels(), "P") == render_wbs(four_levels(), "P")


def test_an_empty_schedule_raises_diagram_error():
    with pytest.raises(DiagramError):
        render_wbs(schedule([]), "P")
    with pytest.raises(DiagramError):
        render_wbs({"start": None, "end": None, "tasks": [], "team": []})


def test_names_are_escaped():
    plan = schedule([task("1", "R&D <alpha>")])
    svg, _ = render_wbs(plan, "A & B")
    _, boxes, _ = parse(svg)
    assert boxes["T1"]["texts"][1] == "R&D <alpha>" and boxes["root"]["texts"] == ["A & B"]


def test_the_diagram_rasterises(tmp_path):
    for name, plan in (("four", four_levels()), ("eight", branches(8))):
        svg_path = tmp_path / f"{name}.svg"
        svg_path.write_text(render_wbs(plan, "Harbor Clinic")[0], encoding="utf-8")
        try:
            svg_to_png(svg_path, tmp_path / f"{name}.png")
        except RenderToolMissing:
            pytest.skip("no rasteriser available")
        assert (tmp_path / f"{name}.png").stat().st_size > 0
