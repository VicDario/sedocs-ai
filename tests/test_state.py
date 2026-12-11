"""State machine diagrams: the checks of the entry, the layout geometry and the SVG."""
import copy
import itertools
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from sedocs_ai.model import Project
from sedocs_ai.raster import RenderToolMissing, png_size, svg_to_png
from sedocs_ai.state import build_layout, check, render
from sedocs_ai.usecase import DiagramError

PAGE = Path(__file__).resolve().parent.parent / "skills" / "sedocs-behavior" / "references" / "state-diagram.md"


@pytest.fixture
def project():
    return Project({"project": {"name": "Harbor Vet Clinic", "language": "en"},
                    "use_cases": [{"id": "UC-1.01", "name": "Book appointment"}]})


def chain():
    return {
        "id": "visit", "type": "state",
        "states": [{"id": "waiting", "name": "Waiting"}, {"id": "seen", "name": "Seen by vet"},
                   {"id": "paid", "name": "Paid"}],
        "transitions": [
            {"from": "initial", "to": "waiting"},
            {"from": "waiting", "to": "seen", "event": "vet calls the pet"},
            {"from": "seen", "to": "paid", "event": "owner pays"},
            {"from": "paid", "to": "final"},
        ],
    }


def example_entry():
    text = PAGE.read_text(encoding="utf-8")
    block = re.search(r"## Example\s+```yaml\n(.*?)```", text, re.S)
    assert block, "the reference page must hold one yaml example under '## Example'"
    return yaml.safe_load(block.group(1))


def hard():
    """Six states, a branch, a way back, a self transition, entry/do/exit, an internal transition, two ways to final."""
    return {
        "id": "hard", "type": "state",
        "states": [
            {"id": "booked", "name": "Booked", "entry": "reserve slot", "do": "remind the owner",
             "exit": "release reminder", "internal": [{"event": "owner edits notes", "action": "store notes"}]},
            {"id": "arrived", "name": "Arrived"},
            {"id": "examining", "name": "Examining", "do": "record findings"},
            {"id": "lab", "name": "Waiting for lab"},
            {"id": "done", "name": "Done"},
            {"id": "missed", "name": "Missed"},
        ],
        "transitions": [
            {"from": "initial", "to": "booked"},
            {"from": "booked", "to": "booked", "event": "owner reschedules", "action": "move slot"},
            {"from": "booked", "to": "arrived", "event": "pet arrives"},
            {"from": "booked", "to": "missed", "event": "day ends", "guard": "pet absent"},
            {"from": "arrived", "to": "examining", "event": "vet calls the pet"},
            {"from": "examining", "to": "lab", "event": "vet orders tests"},
            {"from": "lab", "to": "examining", "event": "results arrive"},
            {"from": "lab", "to": "arrived", "event": "owner asks to wait outside", "guard": "queue is long"},
            {"from": "examining", "to": "done", "event": "vet closes the visit", "action": "issue invoice"},
            {"from": "done", "to": "final"},
            {"from": "missed", "to": "final"},
        ],
    }


def codes(issues, level=None):
    return [i.code for i in issues if level in (None, i.level)]


# ------------------------------------------------------------------ check
def test_a_valid_entry_has_no_issue(project):
    assert check(chain(), project) == []
    assert check(hard(), project) == []


def test_the_example_of_the_reference_page_is_clean_and_renders(project):
    entry = example_entry()
    assert check(entry, project) == []
    svg, warnings = render(entry, project)
    ET.fromstring(svg)
    assert warnings == []
    for state in entry["states"]:
        assert state["name"] in svg


def test_unknown_keys_are_errors_at_every_level(project):
    e = chain()
    e["colour"] = "red"
    e["states"][0]["icon"] = "x"
    e["transitions"][1]["priority"] = 1
    e["states"][0]["internal"] = [{"event": "tick", "speed": 3}]
    issues = check(e, project)
    assert codes(issues).count("unknown-key") == 4
    text = " ".join(i.message for i in issues)
    for key in ("colour", "icon", "priority", "speed"):
        assert f"'{key}'" in text


def test_missing_ids_and_ends_are_missing_fields(project):
    e = chain()
    del e["id"]
    e["states"].append({"name": "No id"})
    e["transitions"].append({"to": "paid", "event": "x"})
    e["transitions"].append({"from": "paid", "event": "y"})
    issues = check(e, project)
    assert codes(issues).count("missing-field") == 4          # id, state id, transition from, transition to


def test_unknown_use_case_is_an_error_and_a_known_one_is_not(project):
    e = chain()
    e["use_case"] = "UC-9.99"
    assert codes(check(e, project)) == ["unknown-use-case"]
    e["use_case"] = "UC-1.01"
    assert check(e, project) == []


def test_no_state_is_an_error(project):
    assert "state-no-states" in codes(check({"id": "d", "type": "state", "states": [], "transitions": []}, project), "error")


def test_duplicate_state_ids(project):
    e = chain()
    e["states"].append({"id": "paid"})
    assert codes(check(e, project), "error") == ["duplicate-id"]


@pytest.mark.parametrize("reserved", ["initial", "final"])
def test_reserved_ids_cannot_name_a_state(project, reserved):
    e = chain()
    e["states"].append({"id": reserved})
    assert "state-reserved-id" in codes(check(e, project), "error")


def test_transition_ends_must_be_states_or_reserved(project):
    e = chain()
    e["transitions"].append({"from": "paid", "to": "refunded", "event": "owner complains"})
    issues = check(e, project)
    assert "state-unknown-endpoint" in codes(issues, "error")
    assert "refunded" in " ".join(i.message for i in issues)


def test_exactly_one_transition_leaves_initial(project):
    none = chain()
    none["transitions"] = [t for t in none["transitions"] if t["from"] != "initial"]
    assert "state-initial-count" in codes(check(none, project), "error")
    two = chain()
    two["transitions"].append({"from": "initial", "to": "seen"})
    assert "state-initial-count" in codes(check(two, project), "error")


def test_nothing_enters_initial_and_nothing_leaves_final(project):
    e = chain()
    e["transitions"].append({"from": "paid", "to": "initial", "event": "again"})
    assert "state-into-initial" in codes(check(e, project), "error")
    e = chain()
    e["transitions"].append({"from": "final", "to": "waiting", "event": "again"})
    assert "state-out-of-final" in codes(check(e, project), "error")


@pytest.mark.parametrize("key,value", [("event", "starts"), ("guard", "always")])
def test_the_transition_from_initial_has_no_event_or_guard(project, key, value):
    e = chain()
    e["transitions"][0][key] = value
    assert "state-initial-label" in codes(check(e, project), "error")


def test_unreachable_state_is_an_error(project):
    e = chain()
    e["states"].append({"id": "lost", "name": "Lost"})
    e["transitions"].append({"from": "lost", "to": "paid", "event": "found"})
    issues = check(e, project)
    assert codes(issues, "error") == ["state-unreachable"]
    assert "lost" in issues[0].message


def test_same_event_and_guard_out_of_one_state_is_ambiguous(project):
    e = chain()
    e["transitions"].append({"from": "seen", "to": "waiting", "event": "owner pays"})
    assert "state-ambiguous-transition" in codes(check(e, project), "error")
    e["transitions"][-1]["guard"] = "pays by card"          # a guard tells them apart
    assert "state-ambiguous-transition" not in codes(check(e, project))


def test_transition_without_event_or_guard_between_states_is_a_warning(project):
    e = chain()
    del e["transitions"][1]["event"]
    issues = check(e, project)
    assert codes(issues) == ["state-unlabeled-transition"] and issues[0].level == "warning"


def test_state_without_outgoing_transition_is_a_warning(project):
    e = chain()
    e["transitions"] = e["transitions"][:3]
    issues = check(e, project)
    assert "state-no-outgoing" in codes(issues, "warning")
    assert "final" in next(i.message for i in issues if i.code == "state-no-outgoing")


def test_no_transition_to_final_is_a_warning(project):
    e = chain()
    e["transitions"] = e["transitions"][:3]
    e["transitions"].append({"from": "paid", "to": "waiting", "event": "owner returns"})
    issues = check(e, project)
    assert codes(issues) == ["state-no-final"] and issues[0].level == "warning"


def test_messages_name_the_diagram(project):
    e = chain()
    e["states"].append({"id": "paid"})
    e["colour"] = 1
    assert all(i.message.startswith("diagram 'visit':") for i in check(e, project))


GARBAGE = [
    None, 7, "state", [], [None], {},
    {"id": ["x"], "type": 3, "states": "none", "transitions": 5},
    {"id": "d", "type": "state", "states": None, "transitions": None},
    {"id": "d", "type": "state", "states": [None, 3, "x", [], {"id": None}, {"id": {"a": 1}, "name": []}],
     "transitions": [None, 1, {"from": None, "to": []}, {"from": {}, "to": "x", "event": [1], "guard": {}}]},
    {"id": "d", "type": "state", "states": [{"id": "a", "internal": "oops", "entry": ["x"], "do": {"a": 1}}],
     "transitions": [{"from": "initial", "to": "a"}, {"from": "a", "to": "a", "event": None}]},
    {"id": "d", "type": "state", "states": [{"id": "a", "internal": [None, 1, {"event": []}, {"guard": 3}]}],
     "transitions": [{"from": "initial", "to": "a"}], "use_case": ["x"], "title": {"a": 1}},
    {"id": 5, "type": "state", "states": [{"id": 1}, {"id": 1}], "transitions": [{"from": 1, "to": 1}]},
]


@pytest.mark.parametrize("entry", GARBAGE)
def test_check_never_raises_and_flags_garbage(project, entry):
    issues = check(entry, project)
    assert isinstance(issues, list)
    assert issues                                       # none of these entries is valid
    with pytest.raises(DiagramError):
        render(entry, project)


# ------------------------------------------------------------------ render
def test_render_raises_with_the_first_error_message(project):
    e = chain()
    e["transitions"][1]["to"] = "nowhere"
    first = next(i for i in check(e, project) if i.level == "error")
    with pytest.raises(DiagramError) as caught:
        render(e, project)
    assert str(caught.value) == first.message


def test_build_layout_refuses_an_invalid_entry(project):
    with pytest.raises(DiagramError):
        build_layout({"id": "d", "type": "state"}, project)


def test_same_entry_same_svg(project):
    assert render(hard(), project) == render(hard(), project)
    assert render(chain(), project)[0] == render(copy.deepcopy(chain()), project)[0]


def test_names_labels_and_compartments_appear_escaped(project):
    e = hard()
    e["states"][1]["name"] = "Arrived & <waiting>"
    svg, _ = render(e, project)
    ET.fromstring(svg)
    assert "Arrived &amp; &lt;waiting&gt;" in svg
    assert "<waiting>" not in svg
    for state in hard()["states"][2:]:
        assert state["name"] in svg
    for text in ("entry / reserve slot", "do / remind the owner", "exit / release reminder",
                 "owner edits notes / store notes", "do / record findings"):
        assert text in svg
    for event in ("pet arrives", "owner reschedules", "vet orders tests", "results arrive"):
        assert event in svg


def test_a_transition_label_is_event_guard_action(project):
    svg, _ = render(hard(), project)
    assert "day ends [pet absent]" in svg
    assert "vet closes the visit" in svg and "/ issue invoice" in svg      # a long label breaks between its parts
    assert "owner reschedules / move slot" in svg
    assert "[pet absent] /" not in svg                      # parts that are absent leave no separators


def test_the_transition_from_initial_carries_no_label(project):
    layout = build_layout(chain(), project)
    first = next(t for t in layout["transitions"] if t["from"] == "initial")
    assert first["label"] is None


def test_keywords_are_not_translated_but_other_words_come_from_the_entry():
    project = Project({"project": {"name": "Clinica", "language": "es"}})
    e = chain()
    e["states"][0].update({"name": "En espera", "entry": "avisar al dueno"})
    svg, _ = render(e, project)
    assert "entry / avisar al dueno" in svg and "En espera" in svg


def test_a_state_grows_with_its_content(project):
    layout = build_layout(hard(), project)
    boxes = {s["id"]: s for s in layout["states"]}
    assert boxes["booked"]["h"] > boxes["arrived"]["h"] + 3 * 18
    assert boxes["booked"]["compartment"], "entry, do, exit and internal lines sit under the name"
    assert boxes["arrived"]["compartment"] == []


def test_svg_is_drawn_with_the_shared_primitives(project):
    svg, _ = render(hard(), project)
    assert svg.count('stroke-dasharray') == 0
    assert svg.count("<circle") >= 1 + 2 * 2                # one initial, two finals (circle in a ring)
    assert "#" not in re.sub(r"#333", "", svg)              # no colours but the shared stroke


# ------------------------------------------------------------------ geometry
def _rect(box, pad=0.0):
    return (box["x"] - pad, box["y"] - pad, box["x"] + box["w"] + pad, box["y"] + box["h"] + pad)


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _segments(points):
    return list(zip(points, points[1:]))


def _segment_hits_rect(p, q, rect, shrink=1.0):
    """Axis-parallel segments only: True when the segment enters the rectangle, shrunk by `shrink` px."""
    x0, y0, x1, y1 = rect[0] + shrink, rect[1] + shrink, rect[2] - shrink, rect[3] - shrink
    if x0 >= x1 or y0 >= y1:
        return False
    lo_x, hi_x = sorted((p[0], q[0]))
    lo_y, hi_y = sorted((p[1], q[1]))
    return lo_x < x1 and hi_x > x0 and lo_y < y1 and hi_y > y0


def _node_rects(layout):
    rects = {s["node"]: _rect(s) for s in layout["states"]}
    for ps in layout["pseudostates"]:
        rects[ps["node"]] = (ps["cx"] - ps["r"], ps["cy"] - ps["r"], ps["cx"] + ps["r"], ps["cy"] + ps["r"])
    return rects


FIXTURES = {"chain": chain, "hard": hard, "example": example_entry}


@pytest.mark.parametrize("name", FIXTURES)
def test_layout_has_no_overlaps_and_nothing_outside_the_canvas(project, name):
    layout = build_layout(FIXTURES[name](), project)
    states = layout["states"]
    for a, b in itertools.combinations(states, 2):
        assert not _overlap(_rect(a, 4), _rect(b, 4)), (a["id"], b["id"])
    rects = _node_rects(layout)
    for key, r in rects.items():
        assert r[0] >= 0 and r[1] >= 0 and r[2] <= layout["width"] and r[3] <= layout["height"], key
    labels = [(t, t["label_box"]) for t in layout["transitions"] if t["label_box"]]
    for t, box in labels:
        r = _rect(box)
        assert r[0] >= 0 and r[1] >= 0 and r[2] <= layout["width"] and r[3] <= layout["height"], t["label"]
        for key, node in rects.items():
            assert not _overlap(r, node), (t["label"], key)
    for (ta, a), (tb, b) in itertools.combinations(labels, 2):
        assert not _overlap(_rect(a, 2), _rect(b, 2)), (ta["label"], tb["label"])
    for t in layout["transitions"]:
        for x, y in t["points"]:
            assert 0 <= x <= layout["width"] and 0 <= y <= layout["height"]


@pytest.mark.parametrize("name", FIXTURES)
def test_a_transition_never_crosses_another_state_or_a_label(project, name):
    layout = build_layout(FIXTURES[name](), project)
    rects = _node_rects(layout)
    for t in layout["transitions"]:
        assert len(t["points"]) >= 2
        for p, q in _segments(t["points"]):
            assert p[0] == q[0] or p[1] == q[1], "segments are horizontal or vertical"
            for key, rect in rects.items():
                if key in (t["source"], t["target"]):
                    continue
                assert not _segment_hits_rect(p, q, rect), (t["from"], t["to"], key)
    for t in layout["transitions"]:
        for other in layout["transitions"]:
            if other["label_box"] is None:
                continue
            for p, q in _segments(t["points"]):
                assert not _segment_hits_rect(p, q, _rect(other["label_box"]), shrink=0.5), (t["from"], t["to"], other["label"])


@pytest.mark.parametrize("name", FIXTURES)
def test_transitions_start_and_end_on_their_shapes(project, name):
    layout = build_layout(FIXTURES[name](), project)
    rects = _node_rects(layout)
    for t in layout["transitions"]:
        for point, key in ((t["points"][0], t["source"]), (t["points"][-1], t["target"])):
            x0, y0, x1, y1 = rects[key]
            on_edge = (x0 - 1 <= point[0] <= x1 + 1 and y0 - 1 <= point[1] <= y1 + 1)
            assert on_edge, (t["from"], t["to"], key, point)


@pytest.mark.parametrize("name", FIXTURES)
def test_layers_run_top_to_bottom_and_render_reports_no_layout_warning(project, name):
    entry = FIXTURES[name]()
    layout = build_layout(entry, project)
    first = next(t for t in layout["transitions"] if t["from"] == "initial")
    start = next(p for p in layout["pseudostates"] if p["node"] == first["source"])
    assert all(s["y"] > start["cy"] for s in layout["states"])
    assert render(entry, project)[1] == []


def test_a_chain_of_three_is_one_column(project):
    layout = build_layout(chain(), project)
    centres = {s["id"]: s["x"] + s["w"] / 2 for s in layout["states"]}
    assert max(centres.values()) - min(centres.values()) < 1
    ys = [s["y"] for s in layout["states"]]
    assert ys == sorted(ys)
    assert layout["width"] <= 600


def test_the_way_back_goes_around_the_states(project):
    layout = build_layout(hard(), project)
    back = next(t for t in layout["transitions"] if (t["from"], t["to"]) == ("lab", "examining"))
    boxes = {s["id"]: s for s in layout["states"]}
    assert boxes["lab"]["y"] > boxes["examining"]["y"]      # it really goes back up
    assert len(back["points"]) >= 3


def test_a_self_transition_is_a_loop_beside_its_state(project):
    layout = build_layout(hard(), project)
    loop = next(t for t in layout["transitions"] if t["from"] == t["to"] == "booked")
    booked = next(s for s in layout["states"] if s["id"] == "booked")
    xs = [p[0] for p in loop["points"]]
    assert max(xs) > booked["x"] + booked["w"] and abs(loop["points"][0][0] - (booked["x"] + booked["w"])) < 1
    assert loop["points"][0][0] == loop["points"][-1][0]
    assert booked["y"] <= min(p[1] for p in loop["points"]) and max(p[1] for p in loop["points"]) <= booked["y"] + booked["h"]
    assert loop["label_box"]["x"] >= max(xs)


def test_every_state_that_reaches_final_gets_its_own_final_node(project):
    layout = build_layout(hard(), project)
    finals = [p for p in layout["pseudostates"] if p["kind"] == "final"]
    assert len(finals) == 2
    assert len({p["node"] for p in layout["pseudostates"]}) == len(layout["pseudostates"])


def test_the_example_stays_within_the_page_width(project):
    assert build_layout(example_entry(), project)["width"] <= 1300


# ------------------------------------------------------------------ raster
def test_the_svg_converts_to_png(project, tmp_path):
    svg, _ = render(hard(), project)
    (tmp_path / "state.svg").write_text(svg, encoding="utf-8")
    try:
        png = svg_to_png(tmp_path / "state.svg", tmp_path / "state.png", width=800)
    except RenderToolMissing:
        pytest.skip("no SVG converter installed")
    assert png_size(png)[0] == 800
