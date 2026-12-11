import copy
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from sedocs_ai.model import Issue
from sedocs_ai.sequence import MAX_WIDTH, build_layout, check, render
from sedocs_ai.usecase import DiagramError

PAGE = Path(__file__).resolve().parent.parent / "skills" / "sedocs-behavior" / "references" / "sequence-diagram.md"


def _msg(frm, to, text="do it", **extra):
    return {"from": frm, "to": to, "message": text, **extra}


def simple_entry() -> dict:
    """Three participants, four messages."""
    return {
        "id": "SEQ-simple", "type": "sequence", "use_case": "UC-1.01",
        "participants": [{"id": "owner", "actor": "pet_owner"}, {"id": "page", "name": "Booking page"},
                         {"id": "controller", "name": "Booking controller"}],
        "steps": [_msg("owner", "page", "choose vet and day"), _msg("page", "controller", "find free slots"),
                  _msg("controller", "page", "slots to show", kind="reply"),
                  _msg("page", "owner", "show slots", kind="reply")],
    }


def hard_entry() -> dict:
    """An actor and four objects, a self message, an async message, a create message, an alt with two
    operands holding a nested opt, and a loop."""
    return {
        "id": "SEQ-hard", "type": "sequence", "title": "Booking with receipt",
        "participants": [{"id": "owner", "actor": "pet_owner"}, {"id": "page", "name": "Booking page"},
                         {"id": "controller", "name": "Booking controller"}, {"id": "calendar", "name": "Clinic calendar"},
                         {"id": "receipt", "name": "Receipt"}],
        "steps": [
            _msg("owner", "page", "open the booking page"),
            _msg("page", "controller", "find slots"),
            _msg("controller", "controller", "keep the vet's slots"),
            _msg("controller", "controller", "kept slots", kind="reply"),
            _msg("controller", "calendar", "list slots"),
            _msg("calendar", "controller", "free slots", kind="reply"),
            _msg("controller", "page", "slots to show", kind="reply"),
            {"fragment": "alt", "operands": [
                {"guard": "owner picks a slot", "steps": [
                    _msg("owner", "page", "confirm slot"),
                    _msg("page", "controller", "book slot"),
                    {"fragment": "opt", "operands": [{"guard": "owner wants a receipt", "steps": [
                        _msg("controller", "receipt", "new receipt", kind="create"),
                        _msg("controller", "calendar", "tell the clinic", kind="async"),
                    ]}]},
                    _msg("controller", "page", "appointment booked", kind="reply"),
                ]},
                {"guard": "no slot suits the owner", "steps": [_msg("page", "owner", "suggest another day", kind="async")]},
            ]},
            {"fragment": "loop", "operands": [{"guard": "for each reminder", "steps": [
                _msg("controller", "calendar", "schedule reminder", kind="async")]}]},
            _msg("page", "owner", "booking finished", kind="reply"),
        ],
    }


FIXTURES = {"simple": simple_entry, "hard": hard_entry}


@pytest.fixture(params=sorted(FIXTURES))
def fixture_entry(request):
    return FIXTURES[request.param]()


def _codes(entry, project, level=None):
    return [i.code for i in check(entry, project) if level in (None, i.level)]


def _first(entry, project, code):
    return next(i for i in check(entry, project) if i.code == code)


def _entry_from_page() -> dict:
    block = re.search(r"```yaml\n(.*?)```", PAGE.read_text(encoding="utf-8"), re.S)
    assert block, "the reference page has no yaml example"
    return yaml.safe_load(block.group(1))


# ------------------------------------------------------------------------ check: valid entries
def test_valid_entries_have_no_issue(fixture_entry, example_project):
    assert check(fixture_entry, example_project) == []


def test_example_of_the_reference_page_passes_check_and_renders(example_project):
    entry = _entry_from_page()
    assert check(entry, example_project) == []
    svg, warnings = render(entry, example_project)
    ET.fromstring(svg)
    assert warnings == []
    assert {"owner", "page", "controller", "calendar"} <= {p["id"] for p in entry["participants"]}


# ------------------------------------------------------------------------ check: errors, one per rule
def test_unknown_key_is_an_error_naming_the_key(example_project):
    for where in ("top", "participant", "message", "fragment", "operand"):
        entry = hard_entry()
        if where == "top":
            entry["colour"] = "red"
        elif where == "participant":
            entry["participants"][0]["shape"] = "round"
        elif where == "message":
            entry["steps"][0]["style"] = "bold"
        elif where == "fragment":
            entry["steps"][7]["note"] = "x"
        else:
            entry["steps"][7]["operands"][0]["tip"] = "x"
        issue = _first(entry, example_project, "unknown-key")
        assert issue.level == "error"
        assert issue.message.startswith("diagram 'SEQ-hard':")
        assert any(k in issue.message for k in ("'colour'", "'shape'", "'style'", "'note'", "'tip'"))


def test_missing_id_and_missing_message_text_are_missing_field(example_project):
    entry = simple_entry()
    del entry["id"]
    entry["steps"][0].pop("message")
    issues = [i for i in check(entry, example_project) if i.code == "missing-field"]
    assert len(issues) == 2 and all(i.level == "error" for i in issues)


def test_reply_may_leave_the_message_out(example_project):
    entry = simple_entry()
    del entry["steps"][2]["message"]
    assert check(entry, example_project) == []


def test_duplicate_participant_id(example_project):
    entry = simple_entry()
    entry["participants"].append({"id": "page", "name": "Other"})
    assert "duplicate-id" in _codes(entry, example_project, "error")


def test_no_participant(example_project):
    for participants in ([], None):
        entry = {"id": "SEQ-x", "type": "sequence", "participants": participants, "steps": []}
        assert "sequence-no-participant" in _codes(entry, example_project, "error")


def test_unknown_participant_kind(example_project):
    entry = simple_entry()
    entry["participants"][1]["kind"] = "database"
    issue = _first(entry, example_project, "sequence-unknown-kind")
    assert issue.level == "error" and "'database'" in issue.message


def test_unknown_message_kind(example_project):
    entry = simple_entry()
    entry["steps"][0]["kind"] = "shout"
    issue = _first(entry, example_project, "sequence-unknown-kind")
    assert issue.level == "error" and "'shout'" in issue.message


def test_unknown_actor(example_project):
    entry = simple_entry()
    entry["participants"][0] = {"id": "owner", "actor": "ghost"}
    assert "sequence-unknown-actor" in _codes(entry, example_project, "error")


def test_message_end_that_is_not_a_participant(example_project):
    entry = simple_entry()
    entry["steps"][1]["to"] = "nobody"
    issue = _first(entry, example_project, "sequence-unknown-participant")
    assert issue.level == "error" and "'nobody'" in issue.message


def test_unknown_fragment(example_project):
    entry = hard_entry()
    entry["steps"][7]["fragment"] = "maybe"
    assert "sequence-unknown-fragment" in _codes(entry, example_project, "error")


def test_fragment_without_operand(example_project):
    entry = hard_entry()
    entry["steps"][8]["operands"] = []
    assert "sequence-no-operand" in _codes(entry, example_project, "error")


def test_operand_without_step(example_project):
    entry = hard_entry()
    entry["steps"][8]["operands"][0]["steps"] = []
    assert "sequence-empty-operand" in _codes(entry, example_project, "error")


@pytest.mark.parametrize("op", ["opt", "loop"])
def test_opt_and_loop_take_one_operand(op, example_project):
    entry = hard_entry()
    entry["steps"][8] = {"fragment": op, "operands": [
        {"guard": "a", "steps": [_msg("page", "owner", kind="reply")]},
        {"guard": "b", "steps": [_msg("page", "owner", kind="reply")]}]}
    assert "sequence-too-many-operands" in _codes(entry, example_project, "error")


def test_create_to_a_participant_that_already_took_part(example_project):
    entry = hard_entry()
    entry["steps"].insert(0, _msg("page", "receipt", "early"))
    issue = _first(entry, example_project, "sequence-create-late")
    assert issue.level == "error" and "'receipt'" in issue.message


def test_create_to_oneself(example_project):
    entry = hard_entry()
    entry["steps"][2] = _msg("controller", "controller", "make itself", kind="create")
    assert "sequence-create-self" in _codes(entry, example_project, "error")


def test_unknown_use_case(example_project):
    entry = simple_entry()
    entry["use_case"] = "UC-9.99"
    assert "unknown-use-case" in _codes(entry, example_project, "error")


def test_messages_start_with_the_diagram_id_and_say_what_to_change(example_project):
    entry = simple_entry()
    entry["steps"][1]["to"] = "nobody"
    entry["steps"].append({"fragment": "opt", "operands": []})
    for issue in check(entry, example_project):
        assert issue.message.startswith("diagram 'SEQ-simple':")
        assert re.search(r"\b(add|use|fix|remove|give|write|shorten)\b", issue.message)


# ------------------------------------------------------------------------ check: warnings
def test_alt_with_one_operand_warns(example_project):
    entry = hard_entry()
    entry["steps"][7]["operands"].pop()
    issue = _first(entry, example_project, "sequence-alt-single")
    assert issue.level == "warning" and "opt" in issue.message


def test_operand_without_guard_warns_except_in_par(example_project):
    entry = hard_entry()
    del entry["steps"][8]["operands"][0]["guard"]
    assert "sequence-missing-guard" in _codes(entry, example_project, "warning")
    entry["steps"][8]["fragment"] = "par"
    assert "sequence-missing-guard" not in _codes(entry, example_project)


def test_reply_with_no_call_warns(example_project):
    entry = simple_entry()
    entry["steps"] = [_msg("controller", "page", "slots", kind="reply")] + entry["steps"][:2]
    issue = _first(entry, example_project, "sequence-orphan-reply")
    assert issue.level == "warning"


def test_reply_in_each_branch_of_an_alt_is_not_orphan(example_project):
    entry = simple_entry()
    entry["steps"] = [_msg("owner", "page", "ask"), {"fragment": "alt", "operands": [
        {"guard": "yes", "steps": [_msg("page", "owner", "ok", kind="reply")]},
        {"guard": "no", "steps": [_msg("page", "owner", "refused", kind="reply")]}]}]
    assert "sequence-orphan-reply" not in _codes(entry, example_project)


def test_participant_in_no_message_warns(example_project):
    entry = simple_entry()
    entry["participants"].append({"id": "mailer", "name": "Mailer"})
    issue = _first(entry, example_project, "sequence-unused-participant")
    assert issue.level == "warning" and "'mailer'" in issue.message


# ------------------------------------------------------------------------ check never raises
GARBAGE = [
    None, 7, "text", [], [1, 2], {}, {"id": None}, {"id": ["a"], "participants": "x", "steps": 3},
    {"id": "g", "participants": [None, 3, {"id": None}, {"id": "a", "kind": [1]}, {"id": "b", "actor": 5, "name": {}}],
     "steps": [None, 5, [], {}, {"from": None, "to": ["x"], "message": {"a": 1}, "kind": 4},
               {"fragment": None}, {"fragment": ["alt"], "operands": "nope"},
               {"fragment": "alt", "operands": [None, {"steps": None}, {"guard": 5, "steps": [1]}]}]},
    {"id": "g", "participants": [{"id": "a"}, {"id": "b"}], "steps": [{"from": "a", "to": "b", "kind": "create"}] * 3},
    {"id": 5, "participants": None, "steps": None, "use_case": [1], "title": object()},
    {"id": "g", "participants": [{"id": "a"}], "steps": {"from": "a"}},
]


@pytest.mark.parametrize("entry", GARBAGE, ids=range(len(GARBAGE)))
def test_check_never_raises_and_returns_issues(entry, example_project):
    issues = check(entry, example_project)
    assert isinstance(issues, list) and all(isinstance(i, Issue) for i in issues)
    if not isinstance(entry, dict) or entry.get("participants") is None:
        assert any(i.level == "error" for i in issues)


# ------------------------------------------------------------------------ render
@pytest.mark.parametrize("entry", [None, {}, {"id": "x", "participants": [], "steps": []}])
def test_render_raises_diagram_error_on_an_invalid_entry(entry, example_project):
    with pytest.raises(DiagramError):
        render(entry, example_project)


def test_render_error_carries_the_first_error_message(example_project):
    entry = simple_entry()
    entry["steps"][1]["to"] = "nobody"
    with pytest.raises(DiagramError) as caught:
        render(entry, example_project)
    assert str(caught.value) == _first(entry, example_project, "sequence-unknown-participant").message


def test_same_entry_gives_the_same_svg_twice(fixture_entry, example_project):
    first = render(fixture_entry, example_project)
    second = render(copy.deepcopy(fixture_entry), example_project)
    assert first == second


def test_svg_is_well_formed_and_shows_participants_messages_and_guards(fixture_entry, example_project):
    svg, warnings = render(fixture_entry, example_project)
    ET.fromstring(svg)
    assert warnings == []
    assert "Pet owner" in svg and "Booking page" in svg
    texts = []

    def walk(steps):
        for step in steps:
            if "fragment" in step:
                for operand in step["operands"]:
                    texts.append(f"[{operand['guard']}]")
                    walk(operand["steps"])
            else:
                texts.append(step["message"])

    walk(fixture_entry["steps"])
    for text in texts:
        assert text in svg


def test_every_text_goes_through_escaping(example_project):
    entry = simple_entry()
    entry["participants"][1]["name"] = 'A&B <page> "q"'
    entry["steps"][0]["message"] = "say <go> & 'wait'"
    entry["steps"][1]["message"] = "x</text><script>"
    svg, _ = render(entry, example_project)
    ET.fromstring(svg)
    assert "<script>" not in svg and "<go>" not in svg and "<page>" not in svg
    assert "A&amp;B &lt;page&gt; &quot;q&quot;" in svg
    assert "say &lt;go&gt; &amp; 'wait'" in svg


def test_message_numbers_run_in_order_across_fragments(example_project):
    layout = build_layout(hard_entry(), example_project)
    assert [m["n"] for m in layout["messages"]] == list(range(1, 16))
    svg, _ = render(hard_entry(), example_project)
    for n in range(1, 16):
        assert f">{n}. " in svg


def test_reply_without_text_shows_only_its_number(example_project):
    entry = simple_entry()
    del entry["steps"][3]["message"]
    layout = build_layout(entry, example_project)
    assert layout["messages"][3]["label"]["lines"] == ["4."]


def test_message_kinds_are_drawn_with_their_line_and_arrowhead(example_project):
    svg, _ = render(hard_entry(), example_project)
    assert "<polygon" in svg                      # filled arrowhead of a sync message
    assert svg.count('stroke-dasharray="9 6"') >= 3   # lifelines, replies and the create message
    plain = simple_entry()
    plain["steps"] = [_msg("owner", "page", "ask", kind="async")]
    svg_async, _ = render(plain, example_project)
    assert "<polygon" not in svg_async            # an async message has an open arrowhead only


# ------------------------------------------------------------------------ geometry
def _layout(entry, project):
    return build_layout(entry, project)


def test_messages_go_strictly_downward_in_order(fixture_entry, example_project):
    messages = _layout(fixture_entry, example_project)["messages"]
    assert [m["n"] for m in messages] == list(range(1, len(messages) + 1))
    for before, after in zip(messages, messages[1:]):
        assert before["y"] < before["y2"] + 1e-9 or before["y"] == before["y2"]
        assert before["y2"] < after["y"]


def test_lifelines_are_ordered_left_to_right_with_room_between(fixture_entry, example_project):
    lifelines = _layout(fixture_entry, example_project)["lifelines"]
    assert [l["id"] for l in lifelines] == [p["id"] for p in fixture_entry["participants"]]
    for a, b in zip(lifelines, lifelines[1:]):
        assert b["x"] - a["x"] >= a["head"]["half_w"] + b["head"]["half_w"]


def test_label_fits_between_its_lifelines_or_is_wrapped(fixture_entry, example_project):
    layout = _layout(fixture_entry, example_project)
    x = {l["id"]: l["x"] for l in layout["lifelines"]}
    ordered = [l["x"] for l in layout["lifelines"]]
    for msg in layout["messages"]:
        lab = msg["label"]
        if msg["self"]:
            later = [v for v in ordered if v > x[msg["from"]]]
            limit = min(later) if later else layout["width"]
            assert lab["x0"] >= msg["loop_x"] and lab["x1"] <= limit, msg["n"]
        else:
            lo, hi = sorted((x[msg["from"]], x[msg["to"]]))
            assert (lab["x0"] >= lo and lab["x1"] <= hi) or len(lab["lines"]) > 1, msg["n"]


def test_labels_sit_above_their_line_and_below_the_previous_one(fixture_entry, example_project):
    messages = _layout(fixture_entry, example_project)["messages"]
    for before, msg in zip([None] + messages, messages):
        lab = msg["label"]
        if not msg["self"]:
            assert lab["y1"] < msg["y"]
        if before is not None:
            assert lab["y0"] > before["y2"]


def test_fragment_frame_encloses_its_messages_and_their_lifelines(example_project):
    layout = _layout(hard_entry(), example_project)
    by_n = {m["n"]: m for m in layout["messages"]}
    x = {l["id"]: l["x"] for l in layout["lifelines"]}
    assert [f["op"] for f in layout["fragments"]] == ["alt", "opt", "loop"]
    for frame in layout["fragments"]:
        assert frame["messages"]
        for n in frame["messages"]:
            msg = by_n[n]
            assert frame["y0"] < msg["label"]["y0"] and msg["y2"] < frame["y1"]
            assert frame["x0"] < msg["bbox"][0] and msg["bbox"][1] < frame["x1"]
            assert frame["x0"] < x[msg["from"]] < frame["x1"] and frame["x0"] < x[msg["to"]] < frame["x1"]
    assert layout["fragments"][0]["messages"] == [8, 9, 10, 11, 12, 13]
    assert layout["fragments"][1]["messages"] == [10, 11]
    assert layout["fragments"][2]["messages"] == [14]


def test_nested_frame_lies_inside_its_parent(example_project):
    layout = _layout(hard_entry(), example_project)
    inner = layout["fragments"][1]
    outer = layout["fragments"][inner["parent"]]
    assert outer["op"] == "alt" and inner["depth"] == outer["depth"] + 1
    assert outer["x0"] < inner["x0"] and inner["x1"] < outer["x1"]
    assert outer["y0"] < inner["tag"]["y0"] and inner["y1"] < outer["y1"]


def test_frames_of_different_fragments_do_not_overlap_vertically(example_project):
    frames = [f for f in _layout(hard_entry(), example_project)["fragments"] if f["parent"] is None]
    for a, b in zip(frames, frames[1:]):
        assert a["y1"] < b["y0"]


def test_operands_are_split_by_a_separator_inside_the_frame(example_project):
    alt = _layout(hard_entry(), example_project)["fragments"][0]
    first, second = alt["operands"]
    assert first["separator_y"] is None and second["separator_y"] is not None
    assert alt["y0"] < second["separator_y"] < alt["y1"]
    assert second["guard"] == "no slot suits the owner"


def test_head_of_a_created_participant_sits_at_the_height_of_its_create_message(example_project):
    layout = _layout(hard_entry(), example_project)
    create = next(m for m in layout["messages"] if m["kind"] == "create")
    receipt = next(l for l in layout["lifelines"] if l["id"] == "receipt")
    assert receipt["head"]["created"] and receipt["head"]["cy"] == create["y"]
    assert receipt["y0"] == receipt["head"]["bottom"] > create["y"]
    others = [l for l in layout["lifelines"] if l["id"] != "receipt"]
    assert all(not l["head"]["created"] and l["head"]["cy"] < create["y"] for l in others)
    edge = receipt["x"] - receipt["head"]["half_w"]
    assert abs(create["x_to"] - edge) < 1e-6          # the arrow ends at the side of the head box


def test_frames_do_not_cut_through_heads(example_project):
    layout = _layout(hard_entry(), example_project)
    for frame in layout["fragments"]:
        for life in layout["lifelines"]:
            head = life["head"]
            if head["bottom"] < frame["y0"] or head["top"] > frame["y1"]:
                continue
            left, right = head["x"] - head["half_w"], head["x"] + head["half_w"]
            for edge in (frame["x0"], frame["x1"]):
                assert not (left < edge < right), (frame["op"], life["id"])


def test_a_created_head_lies_inside_the_frame_that_holds_its_create_message(example_project):
    layout = _layout(hard_entry(), example_project)
    receipt = next(l for l in layout["lifelines"] if l["id"] == "receipt")
    opt = layout["fragments"][1]
    assert opt["x0"] < receipt["x"] - receipt["head"]["half_w"] and receipt["x"] + receipt["head"]["half_w"] < opt["x1"]
    assert opt["y0"] < receipt["head"]["top"] and receipt["head"]["bottom"] < opt["y1"]


def test_sync_message_opens_a_bar_closed_by_its_reply(example_project):
    layout = _layout(simple_entry(), example_project)
    by_n = {m["n"]: m for m in layout["messages"]}
    bars = {b["message"]: b for b in layout["bars"]}
    assert set(bars) == {1, 2}                         # replies and async messages open none
    assert bars[2]["id"] == "controller" == by_n[2]["to"]
    assert bars[2]["y0"] < by_n[2]["y"] < by_n[3]["y"] < bars[2]["y1"] < by_n[4]["y"]
    assert bars[1]["y0"] < by_n[1]["y"] and bars[1]["y1"] > by_n[4]["y"]


def test_open_bar_ends_with_its_list_of_steps(example_project):
    entry = simple_entry()
    entry["steps"] = [_msg("owner", "page", "first"), _msg("page", "controller", "second")]
    layout = _layout(entry, example_project)
    bar = next(b for b in layout["bars"] if b["message"] == 2)
    last = layout["messages"][-1]
    assert bar["y1"] > last["y"] and bar["y1"] < layout["height"]


def test_bar_inside_an_operand_ends_with_that_operand(example_project):
    layout = _layout(hard_entry(), example_project)
    bar = next(b for b in layout["bars"] if b["message"] == 9)       # "book slot", answered by message 12
    alt = layout["fragments"][0]
    assert bar["y1"] < alt["y1"] and bar["y1"] > next(m for m in layout["messages"] if m["n"] == 12)["y"]


def test_arrows_end_on_the_edge_of_the_bar_they_reach(example_project):
    layout = _layout(simple_entry(), example_project)
    by_n = {m["n"]: m for m in layout["messages"]}
    bar = next(b for b in layout["bars"] if b["message"] == 2)
    assert by_n[2]["x_to"] == bar["x0"]                  # the call lands on the near edge of the new bar
    assert by_n[3]["x_from"] == bar["x0"]                # the reply leaves from the same edge
    assert by_n[3]["x_to"] != next(l for l in layout["lifelines"] if l["id"] == "page")["x"]   # page is active at that height


def test_nested_bars_on_one_lifeline_are_shifted(example_project):
    layout = _layout(hard_entry(), example_project)
    controller_bars = sorted((b for b in layout["bars"] if b["id"] == "controller"), key=lambda b: b["y0"])
    depths = {b["message"]: b["depth"] for b in controller_bars}
    assert depths[3] == depths[2] + 1                    # the self message opens a bar inside the bar of "find slots"
    nested = next(b for b in controller_bars if b["message"] == 3)
    outer = next(b for b in controller_bars if b["message"] == 2)
    assert nested["x0"] > outer["x0"]


def test_self_message_is_a_loop_beside_its_lifeline(example_project):
    layout = _layout(hard_entry(), example_project)
    msg = next(m for m in layout["messages"] if m["self"])
    life = next(l for l in layout["lifelines"] if l["id"] == msg["from"])
    assert msg["loop_x"] > life["x"] and msg["y"] < msg["y2"]
    assert msg["x_from"] > life["x"] and msg["x_to"] > life["x"]


def test_diagram_fits_the_page_width_and_the_canvas_holds_everything(fixture_entry, example_project):
    layout = _layout(fixture_entry, example_project)
    assert layout["width"] <= MAX_WIDTH and layout["xmin"] >= 0
    for frame in layout["fragments"]:
        assert 0 <= frame["x0"] and frame["x1"] <= layout["width"] and frame["y1"] <= layout["height"]
    for life in layout["lifelines"]:
        assert 0 <= life["x"] - life["head"]["half_w"] and life["x"] + life["head"]["half_w"] <= layout["width"]


def test_long_labels_wrap_before_the_lifelines_spread_further(example_project):
    entry = simple_entry()
    long = "ask the clinic calendar for every free slot of the chosen veterinarian during the selected week"
    entry["participants"] += [{"id": f"p{i}", "name": f"Participant {i}"} for i in range(2)]
    entry["steps"] = [_msg("owner", "page", long), _msg("page", "p1", long), _msg("p1", "p0", long),
                      _msg("p0", "controller", long), _msg("controller", "page", long)]
    layout = _layout(entry, example_project)
    assert layout["width"] <= MAX_WIDTH
    assert all(len(m["label"]["lines"]) > 1 for m in layout["messages"])
    svg, warnings = render(entry, example_project)
    ET.fromstring(svg)
    assert warnings == []


def test_short_labels_stay_on_one_line(example_project):
    assert all(len(m["label"]["lines"]) == 1 for m in _layout(simple_entry(), example_project)["messages"])


def test_a_diagram_that_cannot_fit_reports_a_layout_warning(example_project):
    entry = {"id": "SEQ-wide", "type": "sequence",
             "participants": [{"id": f"p{i}", "name": f"Participant number {i}"} for i in range(12)],
             "steps": [_msg(f"p{i}", f"p{i + 1}", "go") for i in range(11)]}
    _, warnings = render(entry, example_project)
    assert warnings and "wide" in warnings[0] and warnings[0].startswith("diagram 'SEQ-wide':")


def test_participants_with_long_names_wrap_in_their_head(example_project):
    entry = simple_entry()
    entry["participants"][1]["name"] = "Online appointment booking page of the clinic"
    head = next(l for l in _layout(entry, example_project)["lifelines"] if l["id"] == "page")["head"]
    assert len(head["lines"]) > 1 and head["h"] > 46


def test_actor_name_comes_from_the_model(example_project):
    layout = _layout(simple_entry(), example_project)
    assert layout["lifelines"][0]["name"] == "Pet owner" and layout["lifelines"][0]["kind"] == "actor"


def test_label_of_a_long_message_avoids_the_lifelines_it_passes_over(example_project):
    entry = _entry_from_page()
    entry["steps"].append(_msg("controller", "owner", "send the confirmation email", kind="async"))
    layout = _layout(entry, example_project)
    msg = layout["messages"][-1]
    page = next(l for l in layout["lifelines"] if l["id"] == "page")
    assert not msg["label"]["x0"] < page["x"] < msg["label"]["x1"]
    lo, hi = sorted((msg["x_from"], msg["x_to"]))
    assert lo <= msg["label"]["x0"] and msg["label"]["x1"] <= hi


def test_long_label_over_several_lifelines_wraps_inside_the_page(example_project):
    entry = simple_entry()
    entry["participants"] += [{"id": f"p{i}", "name": f"Participant {i}"} for i in range(2)]
    entry["steps"] = [_msg("owner", "p1", "a long message " * 6), _msg("p1", "owner", "another long message " * 6, kind="reply")]
    layout = _layout(entry, example_project)
    assert layout["width"] <= MAX_WIDTH
    assert all(len(m["label"]["lines"]) > 1 for m in layout["messages"])
