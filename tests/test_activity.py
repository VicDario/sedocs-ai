import copy
import itertools
import random
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from sedocs_ai import activity
from sedocs_ai.model import Issue
from sedocs_ai.usecase import DiagramError

PAGE = Path(__file__).resolve().parent.parent / "skills" / "sedocs-behavior" / "references" / "activity-diagram.md"


def linear() -> dict:
    """A simple diagram without lanes: a decision with a retry loop."""
    return yaml.safe_load("""
id: register
type: activity
nodes:
  - {id: s, kind: initial}
  - {id: reg, kind: action, text: Register the pet}
  - {id: ok, kind: decision, text: "Is the chip readable?"}
  - {id: book, kind: action, text: Book the first visit}
  - {id: e, kind: final}
flows:
  - {from: s, to: reg}
  - {from: reg, to: ok}
  - {from: ok, to: book, guard: readable}
  - {from: ok, to: reg, guard: unreadable}
  - {from: book, to: e}
""")


def lanes() -> dict:
    """A harder diagram: three lanes, decisions with loops, a fork and join, a merge and two ends."""
    return yaml.safe_load("""
id: visit
type: activity
lanes:
  - {id: desk, actor: receptionist}
  - {id: vet, actor: veterinarian}
  - {id: billing, name: Billing desk}
nodes:
  - {id: start, kind: initial, lane: desk}
  - {id: book, kind: action, text: Book the appointment, lane: desk}
  - {id: slot, kind: decision, text: "Is the slot free?", lane: desk}
  - {id: confirm, kind: action, text: Confirm with the pet owner, lane: desk}
  - {id: split, kind: fork, lane: desk}
  - {id: remind, kind: action, text: "Send a reminder & print <card>", lane: desk}
  - {id: prepare, kind: action, text: Prepare the exam room, lane: vet}
  - {id: sync, kind: join, lane: vet}
  - {id: exam, kind: action, text: Examine the pet, lane: vet}
  - {id: treat, kind: decision, text: "Treatment needed?", lane: vet}
  - {id: give, kind: action, text: Treat the pet, lane: vet}
  - {id: after, kind: merge, lane: vet}
  - {id: invoice, kind: action, text: Issue the invoice, lane: billing}
  - {id: done, kind: final, lane: billing}
  - {id: cancelled, kind: flow_final, lane: desk}
flows:
  - {from: start, to: book}
  - {from: book, to: slot}
  - {from: slot, to: confirm, guard: slot free}
  - {from: slot, to: book, guard: slot taken}
  - {from: slot, to: cancelled, guard: owner cancels}
  - {from: confirm, to: split}
  - {from: split, to: remind}
  - {from: split, to: prepare}
  - {from: remind, to: sync}
  - {from: prepare, to: sync}
  - {from: sync, to: exam}
  - {from: exam, to: treat}
  - {from: treat, to: give, guard: needed}
  - {from: treat, to: after, guard: not needed}
  - {from: give, to: after}
  - {from: after, to: invoice}
  - {from: invoice, to: done}
""")


def page_example() -> dict:
    block = re.search(r"```yaml\n(.*?)```", PAGE.read_text(encoding="utf-8"), re.S)
    assert block, "the reference page has no yaml example"
    return yaml.safe_load(block.group(1))


def find(entry: dict, section: str, key: str, value: str) -> dict:
    return next(item for item in entry[section] if item[key] == value)


def problems(entry, project, level: str | None = None) -> set[tuple[str, str]]:
    return {(i.level, i.code) for i in activity.check(entry, project) if level in (None, i.level)}


def messages(entry, project, code: str) -> list[str]:
    return [i.message for i in activity.check(entry, project) if i.code == code]


# ----------------------------------------------------------------------- valid entries
@pytest.mark.parametrize("make", [linear, lanes, page_example])
def test_valid_entries_have_no_issue(example_project, make):
    assert activity.check(make(), example_project) == []


def test_check_returns_issues_of_the_model(example_project):
    entry = linear()
    entry["nodes"].append({"id": "lost", "kind": "action", "text": "Lost"})
    issues = activity.check(entry, example_project)
    assert issues and all(isinstance(issue, Issue) for issue in issues)


# ----------------------------------------------------------------------- errors, one per rule
def test_error_no_node(example_project):
    entry = {"id": "empty", "type": "activity", "nodes": [], "flows": []}
    assert ("error", "activity-no-nodes") in problems(entry, example_project)
    assert ("error", "activity-no-nodes") in problems({"id": "empty"}, example_project)


def test_error_duplicate_node_id(example_project):
    entry = linear()
    entry["nodes"].append({"id": "reg", "kind": "action", "text": "Again"})
    assert messages(entry, example_project, "duplicate-id") == ["diagram 'register': node id 'reg' is used more than once"]


def test_error_unknown_kind(example_project):
    entry = linear()
    find(entry, "nodes", "id", "reg")["kind"] = "step"
    found = messages(entry, example_project, "activity-unknown-kind")
    assert len(found) == 1 and "'reg'" in found[0] and "'step'" in found[0]


def test_error_flow_end_is_not_a_node(example_project):
    entry = linear()
    entry["flows"].append({"from": "book", "to": "nowhere"})
    found = messages(entry, example_project, "activity-unknown-node")
    assert len(found) == 1 and "'nowhere'" in found[0]


@pytest.mark.parametrize("extra", [[], [{"id": "s2", "kind": "initial"}]])
def test_error_not_exactly_one_initial(example_project, extra):
    entry = linear()
    if extra:
        entry["nodes"] += extra
        entry["flows"].append({"from": "s2", "to": "reg"})
    else:
        entry["nodes"] = [n for n in entry["nodes"] if n["id"] != "s"]
        entry["flows"] = [f for f in entry["flows"] if f["from"] != "s"]
    found = messages(entry, example_project, "activity-initial-count")
    assert len(found) == 1 and "exactly one" in found[0]


def test_error_no_final(example_project):
    entry = linear()
    find(entry, "nodes", "id", "e")["kind"] = "flow_final"
    assert ("error", "activity-no-final") in problems(entry, example_project)


def test_error_node_not_reachable_from_initial(example_project):
    entry = linear()
    entry["nodes"] += [{"id": "island", "kind": "action", "text": "Island"}]
    entry["flows"].append({"from": "island", "to": "e"})
    found = messages(entry, example_project, "activity-unreachable")
    assert len(found) == 1 and "'island'" in found[0]


def test_error_node_without_outgoing_flow(example_project):
    entry = linear()
    entry["nodes"].append({"id": "stuck", "kind": "action", "text": "Stuck"})
    entry["flows"].append({"from": "ok", "to": "stuck", "guard": "odd"})
    found = messages(entry, example_project, "activity-dead-end")
    assert len(found) == 1 and "'stuck'" in found[0]


def test_error_flow_into_initial(example_project):
    entry = linear()
    entry["flows"].append({"from": "book", "to": "s"})
    assert len(messages(entry, example_project, "activity-flow-into-initial")) == 1


@pytest.mark.parametrize("kind", ["final", "flow_final"])
def test_error_flow_out_of_a_final_node(example_project, kind):
    entry = linear()
    find(entry, "nodes", "id", "e")["kind"] = kind
    entry["nodes"].append({"id": "end2", "kind": "final"})
    entry["flows"] += [{"from": "e", "to": "end2"}]
    assert len(messages(entry, example_project, "activity-flow-out-of-final")) == 1


def test_error_decision_with_fewer_than_two_outgoing_flows(example_project):
    entry = linear()
    entry["flows"] = [f for f in entry["flows"] if f["to"] != "reg" or f["from"] != "ok"]
    found = messages(entry, example_project, "activity-decision-branches")
    assert len(found) == 1 and "'ok'" in found[0]


def test_error_decision_flow_without_guard(example_project):
    entry = linear()
    entry["flows"][3].pop("guard")
    found = messages(entry, example_project, "activity-decision-guard")
    assert len(found) == 1 and "ok -> reg" in found[0]


@pytest.mark.parametrize("kind", ["merge", "join"])
def test_error_merge_or_join_shape(example_project, kind):
    entry = linear()
    entry["nodes"].append({"id": "m", "kind": kind})
    entry["flows"] += [{"from": "ok", "to": "m", "guard": "other"}, {"from": "m", "to": "e"}]
    found = messages(entry, example_project, "activity-merge-shape")
    assert len(found) == 1 and f"{kind} 'm'" in found[0]


def test_error_merge_with_two_outgoing_flows(example_project):
    entry = lanes()
    entry["flows"].append({"from": "after", "to": "done"})
    assert len(messages(entry, example_project, "activity-merge-shape")) == 1


def test_error_fork_shape(example_project):
    entry = lanes()
    entry["flows"] = [f for f in entry["flows"] if f != {"from": "split", "to": "prepare"}]
    entry["flows"].append({"from": "prepare", "to": "sync"})
    found = messages(entry, example_project, "activity-fork-shape")
    assert len(found) == 1 and "fork 'split'" in found[0]


@pytest.mark.parametrize("node, kind", [("reg", "action"), ("s", "initial")])
def test_error_action_or_initial_with_two_outgoing_flows(example_project, node, kind):
    entry = linear()
    entry["flows"].append({"from": node, "to": "book"})
    found = messages(entry, example_project, "activity-too-many-outgoing")
    assert len(found) == 1 and kind in found[0] and "decision" in found[0] and "fork" in found[0]


def test_error_unknown_lane(example_project):
    entry = lanes()
    find(entry, "nodes", "id", "book")["lane"] = "kennel"
    found = messages(entry, example_project, "activity-unknown-lane")
    assert len(found) == 1 and "'kennel'" in found[0]


def test_error_lane_required_when_lanes_exist(example_project):
    entry = lanes()
    find(entry, "nodes", "id", "book").pop("lane")
    found = messages(entry, example_project, "missing-field")
    assert len(found) == 1 and "'book'" in found[0] and "lane" in found[0]


def test_error_lane_forbidden_without_lanes(example_project):
    entry = linear()
    find(entry, "nodes", "id", "reg")["lane"] = "desk"
    found = messages(entry, example_project, "activity-lane-forbidden")
    assert len(found) == 1 and "'reg'" in found[0]


def test_error_action_needs_text(example_project):
    entry = linear()
    find(entry, "nodes", "id", "reg").pop("text")
    found = messages(entry, example_project, "missing-field")
    assert len(found) == 1 and "action 'reg'" in found[0]


def test_error_unknown_actor_and_duplicate_lane(example_project):
    entry = lanes()
    entry["lanes"][0]["actor"] = "ghost"
    entry["lanes"].append({"id": "vet", "name": "Again"})
    assert len(messages(entry, example_project, "unknown-actor")) == 1
    assert len(messages(entry, example_project, "duplicate-id")) == 1


def test_error_lane_without_name_or_actor(example_project):
    entry = lanes()
    entry["lanes"][2] = {"id": "billing"}
    assert len(messages(entry, example_project, "missing-field")) == 1


def test_error_unknown_use_case(example_project):
    entry = linear()
    entry["use_case"] = "UC-9.99"
    found = messages(entry, example_project, "unknown-use-case")
    assert len(found) == 1 and "UC-9.99" in found[0]
    entry["use_case"] = "UC-1.01"
    assert problems(entry, example_project) == set()


@pytest.mark.parametrize("where", ["entry", "lane", "node", "flow"])
def test_error_unknown_key_at_every_level(example_project, where):
    entry = lanes()
    target = {"entry": entry, "lane": entry["lanes"][0], "node": entry["nodes"][0], "flow": entry["flows"][0]}[where]
    target["colour"] = "red"
    found = messages(entry, example_project, "unknown-key")
    assert len(found) == 1 and "'colour'" in found[0]


def test_error_type_must_be_activity(example_project):
    entry = linear()
    entry["type"] = "state"
    assert ("error", "invalid-value") in problems(entry, example_project)


def test_every_message_names_the_diagram(example_project):
    entry = lanes()
    entry["nodes"][0]["kind"] = "oops"
    entry["flows"].append({"from": "x", "to": "y"})
    entry["colour"] = 1
    for issue in activity.check(entry, example_project):
        assert issue.message.startswith("diagram 'visit': "), issue
    assert activity.check({"nodes": []}, example_project)[0].message.startswith("diagram '?': ")


# ----------------------------------------------------------------------- warnings, one per rule
def test_warning_guard_on_a_flow_that_does_not_leave_a_decision(example_project):
    entry = linear()
    entry["flows"][0]["guard"] = "always"
    assert problems(entry, example_project) == {("warning", "activity-stray-guard")}


def test_warning_same_guard_twice_on_one_decision(example_project):
    entry = linear()
    entry["flows"][3]["guard"] = "readable"
    assert problems(entry, example_project) == {("warning", "activity-duplicate-guard")}


def test_warning_lane_without_node(example_project):
    entry = lanes()
    entry["lanes"].append({"id": "lab", "name": "Laboratory"})
    found = [i for i in activity.check(entry, example_project)]
    assert [(i.level, i.code) for i in found] == [("warning", "activity-empty-lane")]
    assert "'lab'" in found[0].message
    svg, _warnings = activity.render(entry, example_project)      # a warning does not stop the drawing
    assert "Laboratory" in svg


# ----------------------------------------------------------------------- robustness
def garbage_entries():
    return [None, 0, "text", [], [1, 2], {}, {"id": None}, {"id": [1], "nodes": "x", "flows": 3, "lanes": {}},
            {"id": "g", "nodes": [None, 1, "a", [], {"id": [1], "kind": {}}, {"id": "a", "kind": ["x"], "text": []}],
             "flows": [None, {"from": [], "to": {}}, {"from": "a"}, {"to": "a", "guard": [1]}], "lanes": [None, {"id": 3}]},
            {"id": "g", "nodes": [{"id": 1, "kind": "initial"}, {"id": "1", "kind": "final"}], "flows": [{"from": 1, "to": "1"}]},
            {"id": "g", "use_case": [], "title": {}, "type": 7, "lanes": [{"id": "a", "actor": []}], "nodes": None, "flows": None},
            {"id": True, "nodes": [{"id": True, "kind": "initial"}], "flows": [{"from": True, "to": True}]}]


@pytest.mark.parametrize("entry", garbage_entries())
def test_check_never_raises_on_garbage(example_project, entry):
    assert all(isinstance(issue, Issue) for issue in activity.check(entry, example_project))


def test_check_never_raises_on_random_corruption(example_project):
    rng = random.Random(20240611)
    junk = [None, 0, -1, 2.5, "", "x", True, [], [None], {}, {"a": 1}, ["a", {"b": []}]]
    for _ in range(400):
        entry = copy.deepcopy(rng.choice([linear(), lanes()]))
        for _ in range(rng.randint(1, 4)):
            node = entry
            while isinstance(node, (dict, list)) and node:
                keys = list(node) if isinstance(node, dict) else list(range(len(node)))
                key = rng.choice(keys)
                if rng.random() < 0.35 or not isinstance(node[key], (dict, list)) or not node[key]:
                    node[key] = rng.choice(junk)
                    break
                node = node[key]
        assert all(isinstance(i, Issue) for i in activity.check(entry, example_project))
        try:
            activity.render(entry, example_project)
        except DiagramError:
            pass


def test_render_raises_with_the_first_error_of_check(example_project):
    entry = linear()
    entry["flows"].append({"from": "book", "to": "nowhere"})
    first = next(i for i in activity.check(entry, example_project) if i.level == "error")
    with pytest.raises(DiagramError) as caught:
        activity.render(entry, example_project)
    assert str(caught.value) == first.message
    with pytest.raises(DiagramError):
        activity.build_layout({"id": "x"}, example_project)
    with pytest.raises(DiagramError):
        activity.render(None, example_project)


# ----------------------------------------------------------------------- drawing
def texts_of(svg: str) -> list[str]:
    root = ET.fromstring(svg)
    return [" ".join(" ".join(node.itertext()).split()) for node in root.iter("{http://www.w3.org/2000/svg}text")]


@pytest.mark.parametrize("make", [linear, lanes, page_example])
def test_rendering_is_deterministic_and_well_formed(example_project, make):
    first, warnings = activity.render(make(), example_project)
    assert first == activity.render(make(), example_project)[0]
    assert warnings == []
    assert ET.fromstring(first).tag.endswith("svg")


@pytest.mark.parametrize("make", [linear, lanes])
def test_every_text_and_guard_is_drawn_and_escaped(example_project, make):
    entry = make()
    svg, _ = activity.render(entry, example_project)
    drawn = texts_of(svg)
    for node in entry["nodes"]:
        if node.get("text"):
            assert node["text"] in drawn, node["text"]
    for flow in entry["flows"]:
        if flow.get("guard"):
            assert f"[{flow['guard']}]" in drawn, flow["guard"]
    for lane in entry.get("lanes", []):
        assert lane.get("name", "").strip() in drawn or "actor" in lane
    if make is lanes:
        assert "&amp; print" in svg and "&lt;card&gt;" in svg and "<card>" not in svg and "& print" not in svg


def test_lane_names_come_from_actors_and_run_left_to_right(example_project):
    layout = activity.build_layout(lanes(), example_project)
    assert [lane["name"] for lane in layout["lanes"]] == ["Receptionist", "Veterinarian", "Billing desk"]
    xs = [(lane["x0"], lane["x1"]) for lane in layout["lanes"]]
    assert xs[0][0] == 0 and xs[-1][1] == layout["width"]
    assert all(a[1] == b[0] for a, b in zip(xs, xs[1:]))
    drawn = texts_of(activity.render(lanes(), example_project)[0])
    assert {"Receptionist", "Veterinarian", "Billing desk"} <= set(drawn)


def test_title_is_not_drawn_and_diagrams_without_lanes_have_no_header(example_project):
    entry = linear()
    entry["title"] = "Registration of a pet"
    svg, _ = activity.render(entry, example_project)
    assert "Registration of a pet" not in svg
    layout = activity.build_layout(entry, example_project)
    assert layout["lanes"] == [] and layout["header_h"] == 0


def test_decision_without_text_and_every_kind_render(example_project):
    entry = lanes()
    find(entry, "nodes", "id", "slot").pop("text")
    layout = activity.build_layout(entry, example_project)
    assert "question" not in next(n for n in layout["nodes"] if n["id"] == "slot")
    assert {n["kind"] for n in layout["nodes"]} == set(activity.KINDS)
    svg, _ = activity.render(entry, example_project)
    assert "Is the slot free?" not in svg and "Treatment needed?" in svg


def test_colours_are_only_white_and_the_stroke(example_project):
    svg, _ = activity.render(lanes(), example_project)
    assert set(re.findall(r'(?:fill|stroke)="([^"]+)"', svg)) <= {"white", "#333", "none"}


def test_text_sizes_stay_between_15_and_20_pixels(example_project):
    svg, _ = activity.render(lanes(), example_project)
    sizes = {float(size) for size in re.findall(r'<text [^>]*font-size="([\d.]+)"', svg)}
    assert sizes and all(15 <= size <= 20 for size in sizes)


# ----------------------------------------------------------------------- geometry
def box(node):
    return node["x0"], node["y0"], node["x1"], node["y1"]


def overlap(a, b, pad=0.0):
    return a[0] < b[2] + pad and a[2] > b[0] - pad and a[1] < b[3] + pad and a[3] > b[1] - pad


def segments(flow):
    return list(zip(flow["points"], flow["points"][1:]))


def seg_box(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def assert_clean_geometry(layout):
    nodes = {n["id"]: n for n in layout["nodes"]}
    for a, b in itertools.combinations(layout["nodes"], 2):
        assert not overlap(box(a), box(b)), (a["id"], b["id"])
    for node in layout["nodes"]:
        assert 0 <= node["x0"] and node["x1"] <= layout["width"] and 0 <= node["y0"] and node["y1"] <= layout["height"]
    for flow in layout["flows"]:
        name = f"{flow['from']} -> {flow['to']}"
        assert len(flow["points"]) >= 2
        for a, b in segments(flow):
            assert a[0] == b[0] or a[1] == b[1], f"{name} has a slanted segment"
        a, b = segments(flow)[-1]
        assert abs(b[0] - a[0]) + abs(b[1] - a[1]) >= 14, f"{name} ends in a segment shorter than its arrowhead"
        for a, b in segments(flow):
            for node in layout["nodes"]:
                if node["id"] not in (flow["from"], flow["to"]):
                    assert not overlap(seg_box(a, b), box(node), pad=-1), f"{name} goes through {node['id']}"
        start, end = flow["points"][0], flow["points"][-1]
        for point, node in ((start, nodes[flow["from"]]), (end, nodes[flow["to"]])):
            x0, y0, x1, y1 = box(node)
            assert x0 - 0.5 <= point[0] <= x1 + 0.5 and y0 - 0.5 <= point[1] <= y1 + 0.5, f"{name} misses {node['id']}"
    rects = []
    for node in layout["nodes"]:
        if "question" in node:
            rects.append((f"question of {node['id']}", box(node["question"]), node["id"]))
    for flow in layout["flows"]:
        if flow["label"]:
            rects.append((flow["label"]["text"], box(flow["label"]), None))
    for name, rect, own in rects:
        assert 0 <= rect[0] and rect[2] <= layout["width"] and 0 <= rect[1] and rect[3] <= layout["height"], name
        for node in layout["nodes"]:
            if node["id"] != own:
                assert not overlap(rect, box(node)), f"{name} covers {node['id']}"
        for flow in layout["flows"]:
            for a, b in segments(flow):
                assert not overlap(rect, seg_box(a, b)), f"{name} covers the line {flow['from']} -> {flow['to']}"
        for lane in layout["lanes"]:
            assert not overlap(rect, (lane["x0"] - 1, 0, lane["x0"] + 1, layout["height"])) or lane["x0"] == 0, name
    for (n1, r1, _), (n2, r2, _) in itertools.combinations(rects, 2):
        assert not overlap(r1, r2), f"{n1} overlaps {n2}"
    for lane in layout["lanes"]:
        for node in layout["nodes"]:
            if node["lane"] == lane["id"]:
                assert lane["x0"] <= node["x0"] and node["x1"] <= lane["x1"], f"{node['id']} leaves lane {lane['id']}"


@pytest.mark.parametrize("make", [linear, lanes, page_example])
def test_layout_geometry_is_clean(example_project, make):
    layout = activity.build_layout(make(), example_project)
    assert layout["warnings"] == []
    assert_clean_geometry(layout)


def test_flow_runs_top_to_bottom_and_loops_are_flagged(example_project):
    layout = activity.build_layout(lanes(), example_project)
    nodes = {n["id"]: n for n in layout["nodes"]}
    loops = [f for f in layout["flows"] if f["loop"]]
    assert [(f["from"], f["to"]) for f in loops] == [("slot", "book")]
    for flow in layout["flows"]:
        if not flow["loop"]:
            assert nodes[flow["to"]]["y"] > nodes[flow["from"]]["y"], flow
    loop = loops[0]
    assert loop["points"][0][1] > loop["points"][-1][1]          # it goes back up
    outermost = [p[0] for p in loop["points"][1:-1]]
    assert all(x < nodes["book"]["x0"] or x > nodes["book"]["x1"] for x in outermost)


def test_loop_in_a_diagram_without_lanes_passes_beside_the_nodes(example_project):
    layout = activity.build_layout(linear(), example_project)
    nodes = {n["id"]: n for n in layout["nodes"]}
    loop = next(f for f in layout["flows"] if f["loop"])
    assert (loop["from"], loop["to"]) == ("ok", "reg")
    channel = loop["points"][1][0]
    assert channel > max(n["x1"] for n in nodes.values()) or channel < min(n["x0"] for n in nodes.values())


def test_every_flow_ends_in_a_filled_arrowhead(example_project):
    svg, _ = activity.render(linear(), example_project)
    arrowheads = [p for p in re.findall(r'<polygon points="([^"]+)" fill="#333"', svg)]
    assert len(arrowheads) == len(linear()["flows"])


def test_guard_sits_next_to_the_start_of_its_flow(example_project):
    layout = activity.build_layout(lanes(), example_project)
    for flow in layout["flows"]:
        if flow["guard"]:
            label, (sx, sy) = flow["label"], flow["points"][0]
            centre = ((label["x0"] + label["x1"]) / 2, (label["y0"] + label["y1"]) / 2)
            assert abs(centre[0] - sx) < 150 and abs(centre[1] - sy) < 80, flow["guard"]


def test_two_branches_of_a_decision_do_not_share_a_column(example_project):
    layout = activity.build_layout(lanes(), example_project)
    nodes = {n["id"]: n for n in layout["nodes"]}
    assert nodes["cancelled"]["x"] != nodes["confirm"]["x"]
    assert nodes["remind"]["lane"] == nodes["split"]["lane"] == "desk" and nodes["prepare"]["lane"] == "vet"


def test_bars_stay_inside_their_lane_and_cover_their_branches(example_project):
    layout = activity.build_layout(lanes(), example_project)
    nodes = {n["id"]: n for n in layout["nodes"]}
    for name in ("split", "sync"):
        bar = nodes[name]
        assert bar["h"] < bar["w"] and bar["w"] >= 90
    assert nodes["split"]["x0"] <= nodes["remind"]["x"] <= nodes["split"]["x1"]


def test_long_text_wraps_inside_its_box(example_project):
    entry = linear()
    find(entry, "nodes", "id", "reg")["text"] = "Register the pet together with the full contact details of every owner"
    layout = activity.build_layout(entry, example_project)
    node = next(n for n in layout["nodes"] if n["id"] == "reg")
    assert len(node["lines"]) >= 3 and node["w"] <= 300
    assert_clean_geometry(layout)


def test_a_flow_that_skips_a_row_goes_around_the_node_in_between(example_project):
    entry = yaml.safe_load("""
id: skip
type: activity
nodes:
  - {id: s, kind: initial}
  - {id: a, kind: decision, text: "Urgent?"}
  - {id: b, kind: action, text: Triage the patient}
  - {id: c, kind: action, text: Treat the patient}
  - {id: e, kind: final}
flows:
  - {from: s, to: a}
  - {from: a, to: b, guard: no}
  - {from: a, to: c, guard: yes}
  - {from: b, to: c}
  - {from: c, to: e}
""")
    layout = activity.build_layout(entry, example_project)
    assert layout["warnings"] == []
    assert_clean_geometry(layout)
    skipping = next(f for f in layout["flows"] if (f["from"], f["to"]) == ("a", "c"))
    assert len(skipping["points"]) > 2


def test_self_loop_and_parallel_branches_with_a_merge_render(example_project):
    entry = yaml.safe_load("""
id: retry
type: activity
nodes:
  - {id: s, kind: initial}
  - {id: poll, kind: decision, text: "Result ready?"}
  - {id: e, kind: final}
flows:
  - {from: s, to: poll}
  - {from: poll, to: poll, guard: not yet}
  - {from: poll, to: e, guard: ready}
""")
    svg, warnings = activity.render(entry, example_project)
    assert ET.fromstring(svg) is not None and "[not yet]" in svg and warnings == []


def test_width_stays_under_a_page_when_the_content_allows(example_project):
    assert activity.build_layout(lanes(), example_project)["width"] <= 1300
    assert activity.build_layout(linear(), example_project)["width"] <= 1300


def test_the_reference_example_renders_to_png(example_project, tmp_path):
    from sedocs_ai.raster import RenderToolMissing, png_size, svg_to_png
    svg, _ = activity.render(page_example(), example_project)
    path = tmp_path / "activity.svg"
    path.write_text(svg, encoding="utf-8")
    try:
        png = svg_to_png(path, tmp_path / "activity.png", width=600)
    except RenderToolMissing:
        pytest.skip("no SVG converter installed")
    assert png_size(png)[0] == 600


# ----------------------------------------------------------------------- merge and decision inputs
def on_diamond(point, node) -> bool:
    half = (node["x1"] - node["x0"]) / 2
    return abs(abs(point[0] - node["x"]) + abs(point[1] - node["y"]) - half) < 0.6


@pytest.mark.parametrize("make", [lanes, page_example])
def test_every_flow_into_a_merge_ends_on_the_diamond_and_not_on_another_line(example_project, make):
    layout = activity.build_layout(make(), example_project)
    nodes = {n["id"]: n for n in layout["nodes"]}
    merges = [n for n in layout["nodes"] if n["kind"] == "merge"]
    assert merges
    for merge in merges:
        incoming = [f for f in layout["flows"] if f["to"] == merge["id"]]
        assert len(incoming) >= 2
        for flow in incoming:
            assert on_diamond(flow["points"][-1], merge), f"{flow['from']} -> {merge['id']} misses the outline"
        ends = [f["points"][-1] for f in incoming]
        assert len({(round(x), round(y)) for x, y in ends}) == len(incoming), "two flows share a vertex"
        for a, b in itertools.combinations(incoming, 2):
            sa, sb = segments(a)[-1], segments(b)[-1]
            assert not overlap(seg_box(*sa), seg_box(*sb), pad=0.5), f"{a['from']} and {b['from']} share a last segment"
        assert nodes[merge["id"]]["kind"] == "merge"


def test_a_loop_into_a_decision_ends_on_the_decision(example_project):
    entry = yaml.safe_load("""
id: again
type: activity
nodes:
  - {id: s, kind: initial}
  - {id: ask, kind: decision, text: "Answered?"}
  - {id: act, kind: action, text: Ask again}
  - {id: e, kind: final}
flows:
  - {from: s, to: ask}
  - {from: ask, to: act, guard: no}
  - {from: ask, to: e, guard: yes}
  - {from: act, to: ask}
""")
    layout = activity.build_layout(entry, example_project)
    ask = next(n for n in layout["nodes"] if n["id"] == "ask")
    loop = next(f for f in layout["flows"] if f["loop"])
    assert on_diamond(loop["points"][-1], ask)
    assert_clean_geometry(layout)
