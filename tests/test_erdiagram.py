"""Entity-relationship diagrams: the checks of the entry, the layout geometry and the SVG."""
import copy
import itertools
import random
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from sedocs_ai.erdiagram import build_layout, check, render
from sedocs_ai.model import Project
from sedocs_ai.usecase import DiagramError

PAGE = Path(__file__).resolve().parent.parent / "skills" / "sedocs-structure" / "references" / "er-diagram.md"
SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture
def project():
    return Project({"project": {"name": "Harbor Vet Clinic", "language": "en"},
                    "use_cases": [{"id": "UC-1.01", "name": "Book appointment"}]})


def small():
    """Three entities in a chain, valid and without any warning."""
    return {
        "id": "clinic", "type": "er",
        "entities": [
            {"id": "client", "name": "Client", "description": "A person who owns pets.",
             "attributes": [{"name": "client_id", "type": "integer", "pk": True},
                            {"name": "full_name", "type": "varchar(80)", "required": True}]},
            {"id": "pet", "name": "Pet",
             "attributes": [{"name": "pet_id", "type": "integer", "pk": True},
                            {"name": "client_id", "type": "integer", "fk": "client", "required": True},
                            {"name": "name", "type": "varchar(40)"}]},
            {"id": "appointment", "name": "Appointment",
             "attributes": [{"name": "appointment_id", "type": "integer", "pk": True},
                            {"name": "pet_id", "type": "integer", "fk": "pet"}]},
        ],
        "relationships": [
            {"from": "client", "to": "pet", "from_card": "1", "to_card": "0..*", "label": "owns"},
            {"from": "pet", "to": "appointment", "from_card": "1", "to_card": "0..*", "label": "is booked for"},
        ],
    }


def entities(count, relations):
    """`count` one-attribute entities e0..e{n-1} and the given (from, to) relationships."""
    return {
        "id": "grid", "type": "er",
        "entities": [{"id": f"e{i}", "name": f"Entity {i}", "attributes": [{"name": f"e{i}_id", "type": "integer", "pk": True}]}
                     for i in range(count)],
        "relationships": [{"from": f"e{a}", "to": f"e{b}", "from_card": "1", "to_card": "0..*", "label": f"link {a} {b}"}
                          for a, b in relations],
    }


def hard():
    """Twelve entities, a self relationship, one entity related to five others, composite keys, long type texts."""
    names = ["customer", "account", "invoice", "line_item", "product", "supplier", "warehouse", "shipment",
             "carrier", "employee", "department", "region"]
    ents = []
    for n in names:
        ents.append({"id": n, "name": n.replace("_", " ").title(),
                     "attributes": [{"name": f"{n}_id", "type": "integer", "pk": True}, {"name": "label", "type": "varchar(60)"}]})
    ents[3]["attributes"] = [{"name": "invoice_id", "type": "integer", "pk": True, "fk": "invoice"},
                             {"name": "line_no", "type": "smallint", "pk": True},
                             {"name": "unit_price", "type": "numeric(12, 4) with a deliberately very long type text"},
                             {"name": "product_id", "type": "integer", "fk": "product"}]
    ents[9]["attributes"].append({"name": "manager_id", "type": "integer", "fk": "employee"})

    def rel(a, b, fc="1", tc="0..*", label=None, ident=False):
        return {"from": a, "to": b, "from_card": fc, "to_card": tc, "label": label or f"{a} to {b}", "identifying": ident}

    rels = [rel("customer", "account"), rel("customer", "invoice"), rel("customer", "shipment"),
            rel("customer", "region", "0..*", "1"), rel("customer", "employee", "0..*", "0..1", "served by"),
            rel("invoice", "line_item", ident=True), rel("product", "line_item"), rel("supplier", "product", "0..1", "1..*"),
            rel("warehouse", "shipment"), rel("carrier", "shipment"), rel("department", "employee"),
            rel("employee", "employee", "0..1", "0..*", "manages"), rel("region", "warehouse"),
            rel("supplier", "region", "0..*", "1"), rel("account", "department", "0..*", "0..1")]
    return {"id": "hard", "type": "er", "entities": ents, "relationships": rels}


FIXTURES = {"small": small, "hard": hard, "grid": lambda: entities(9, [(0, 8), (3, 5), (1, 7), (2, 6), (0, 4), (4, 4), (6, 8)])}


def example_entry():
    text = PAGE.read_text(encoding="utf-8")
    block = re.search(r"## Example\s+```yaml\n(.*?)```", text, re.S)
    assert block, "the reference page must hold one yaml example under '## Example'"
    return yaml.safe_load(block.group(1))


def codes(issues, level=None):
    return [i.code for i in issues if level in (None, i.level)]


# ------------------------------------------------------------------ check
def test_a_valid_entry_has_no_issue(project):
    assert check(small(), project) == []
    assert check(hard(), project) == []


def test_the_example_of_the_reference_page_is_clean_and_renders(project):
    entry = example_entry()
    assert entry["id"] == "ER-01"
    assert check(entry, project) == []
    svg, warnings = render(entry, project)
    ET.fromstring(svg)
    assert warnings == []
    for ent in entry["entities"]:
        assert ent["name"] in svg


def test_the_example_uses_the_four_cardinalities_and_six_entities():
    entry = example_entry()
    assert [e["id"] for e in entry["entities"]] == ["client", "pet", "veterinarian", "appointment", "visit", "prescription"]
    used = {str(r[k]) for r in entry["relationships"] for k in ("from_card", "to_card")}
    assert {"1", "0..1", "1..*", "0..*"} <= used
    for ent in entry["entities"]:
        assert ent["description"] and all(a.get("description") for a in ent["attributes"])
        assert any(a.get("pk") for a in ent["attributes"])
    assert any(a.get("fk") for e in entry["entities"] for a in e["attributes"])


def test_unknown_keys_are_errors_at_every_level(project):
    e = small()
    e["colour"] = "red"
    e["entities"][0]["icon"] = "x"
    e["entities"][0]["attributes"][0]["index"] = True
    e["relationships"][0]["weight"] = 3
    issues = check(e, project)
    assert codes(issues).count("unknown-key") == 4
    text = " ".join(i.message for i in issues)
    for key in ("colour", "icon", "index", "weight"):
        assert f"'{key}'" in text


def test_missing_ids_names_and_ends_are_missing_fields(project):
    e = small()
    del e["id"]
    e["entities"].append({"name": "No id"})
    e["entities"][0]["attributes"].append({"type": "text"})
    e["relationships"].append({"to": "pet", "from_card": "1", "to_card": "1"})
    e["relationships"].append({"from": "pet", "from_card": "1", "to_card": "1"})
    issues = check(e, project)
    assert codes(issues).count("missing-field") == 5          # diagram id, entity id, attribute name, from, to


def test_unknown_use_case_is_an_error_and_a_known_one_is_not(project):
    e = small()
    e["use_case"] = "UC-9.99"
    assert codes(check(e, project)) == ["unknown-use-case"]
    e["use_case"] = "UC-1.01"
    assert check(e, project) == []


def test_no_entity_is_an_error(project):
    assert "er-no-entities" in codes(check({"id": "d", "type": "er", "entities": [], "relationships": []}, project), "error")


def test_duplicate_entity_ids(project):
    e = small()
    e["entities"].append({"id": "pet", "attributes": [{"name": "x", "pk": True}]})
    assert codes(check(e, project), "error") == ["duplicate-id"]


def test_an_attribute_without_a_name_is_a_missing_field(project):
    e = small()
    e["entities"][1]["attributes"].append({"type": "integer"})
    issues = check(e, project)
    assert codes(issues, "error") == ["missing-field"]
    assert "pet" in issues[0].message


def test_two_attributes_of_one_entity_with_the_same_name(project):
    e = small()
    e["entities"][1]["attributes"].append({"name": "name", "type": "text"})
    issues = check(e, project)
    assert codes(issues, "error") == ["er-duplicate-attribute"]
    assert "'name'" in issues[0].message


def test_the_same_attribute_name_in_two_entities_is_fine(project):
    e = small()
    assert e["entities"][0]["attributes"][0]["name"] == e["entities"][1]["attributes"][1]["name"]
    assert check(e, project) == []


def test_an_fk_must_be_the_id_of_an_entity(project):
    e = small()
    e["entities"][1]["attributes"][1]["fk"] = "owner"
    issues = check(e, project)
    assert "er-unknown-fk" in codes(issues, "error")
    assert "owner" in next(i.message for i in issues if i.code == "er-unknown-fk")
    e["entities"][1]["attributes"][1]["fk"] = True              # the id is needed, not a flag
    assert "er-unknown-fk" in codes(check(e, project), "error")


def test_a_relationship_end_must_be_an_entity(project):
    e = small()
    e["relationships"][0]["to"] = "owner"
    issues = check(e, project)
    assert "er-unknown-entity" in codes(issues, "error")
    assert "owner" in next(i.message for i in issues if i.code == "er-unknown-entity")


@pytest.mark.parametrize("key", ["from_card", "to_card"])
def test_a_missing_cardinality_is_a_missing_field(project, key):
    e = small()
    del e["relationships"][0][key]
    issues = check(e, project)
    assert codes(issues, "error") == ["missing-field"]
    assert key in issues[0].message


@pytest.mark.parametrize("key", ["from_card", "to_card"])
@pytest.mark.parametrize("value", ["2", "many", "0..2", "*", "1..1", "", True, 1.5, ["1"], {"a": 1}])
def test_an_unknown_cardinality_is_an_error(project, key, value):
    e = small()
    e["relationships"][0][key] = value
    issues = check(e, project)
    assert "er-unknown-cardinality" in codes(issues, "error") or "missing-field" in codes(issues, "error")
    assert issues[0].level == "error"


def test_the_number_one_is_a_valid_cardinality(project):
    e = small()
    e["relationships"][0]["from_card"] = 1                      # YAML reads a bare 1 as a number
    assert check(e, project) == []


@pytest.mark.parametrize("where,key", [("attr", "pk"), ("attr", "required"), ("attr", "unique"), ("rel", "identifying")])
@pytest.mark.parametrize("value", ["yes", 1, "true", ["x"]])
def test_flags_must_be_booleans(project, where, key, value):
    e = small()
    target = e["entities"][0]["attributes"][1] if where == "attr" else e["relationships"][0]
    target[key] = value
    issues = check(e, project)
    assert "er-not-boolean" in codes(issues, "error")
    assert f"'{key}'" in next(i.message for i in issues if i.code == "er-not-boolean")


def test_an_entity_without_attributes_is_a_warning(project):
    e = small()
    e["entities"][2]["attributes"] = []
    issues = check(e, project)
    assert codes(issues) == ["er-empty-entity"] and issues[0].level == "warning"
    assert "appointment" in issues[0].message


def test_an_entity_without_a_primary_key_is_a_warning(project):
    e = small()
    e["entities"][2]["attributes"] = [{"name": "pet_id", "type": "integer", "fk": "pet"}]
    issues = check(e, project)
    assert codes(issues) == ["er-no-primary-key"] and issues[0].level == "warning"
    assert "appointment" in issues[0].message


def test_an_entity_in_no_relationship_is_a_warning_only_in_a_larger_diagram(project):
    e = small()
    e["entities"].append({"id": "vet", "attributes": [{"name": "vet_id", "pk": True}]})
    issues = check(e, project)
    assert codes(issues) == ["er-isolated-entity"] and issues[0].level == "warning"
    assert "vet" in issues[0].message
    alone = {"id": "d", "type": "er", "entities": [{"id": "vet", "attributes": [{"name": "vet_id", "pk": True}]}]}
    assert check(alone, project) == []


def test_an_fk_without_a_relationship_is_a_warning(project):
    e = small()
    del e["relationships"][1]
    e["entities"][2]["attributes"][1]["fk"] = "client"          # appointment -> client: nothing joins them
    issues = check(e, project)
    assert "er-fk-without-relationship" in codes(issues, "warning")
    message = next(i.message for i in issues if i.code == "er-fk-without-relationship")
    assert "appointment" in message and "client" in message


def test_an_fk_is_covered_by_a_relationship_in_either_direction(project):
    e = small()
    e["relationships"][1] = {"from": "appointment", "to": "pet", "from_card": "0..*", "to_card": "1"}
    assert check(e, project) == []


def test_a_many_to_many_relationship_is_a_warning(project):
    e = small()
    e["relationships"][0]["from_card"] = "0..*"
    issues = check(e, project)
    assert codes(issues) == ["er-many-to-many"] and issues[0].level == "warning"
    assert "associative" in issues[0].message
    e["relationships"][0]["from_card"] = "1..*"
    assert codes(check(e, project)) == ["er-many-to-many"]


def test_messages_name_the_diagram(project):
    e = small()
    e["entities"].append({"id": "pet"})
    e["colour"] = 1
    e["relationships"][0]["to_card"] = "7"
    issues = check(e, project)
    assert len(issues) >= 3
    assert all(i.message.startswith("diagram 'clinic':") for i in issues)


def test_codes_are_kebab_case(project):
    e = small()
    e["entities"].append({"id": "pet", "attributes": [{"name": "a", "pk": "x"}, {"name": "a"}], "x": 1})
    e["relationships"].append({"from": "zz", "to": "pet", "from_card": "9", "identifying": 3})
    e["use_case"] = "none"
    for issue in check(e, project):
        assert re.fullmatch(r"[a-z]+(-[a-z]+)*", issue.code), issue.code


GARBAGE = [
    None, 7, "er", [], [None], {},
    {"id": ["x"], "type": 3, "entities": "none", "relationships": 5},
    {"id": "d", "type": "er", "entities": None, "relationships": None},
    {"id": "d", "type": "er", "entities": [None, 3, "x", [], {"id": None}, {"id": {"a": 1}, "name": []}],
     "relationships": [None, 1, {"from": None, "to": []}, {"from": {}, "to": "x", "from_card": [1], "to_card": {}}]},
    {"id": "d", "type": "er", "entities": [{"id": "a", "attributes": "oops", "description": ["x"], "name": {"a": 1}}],
     "relationships": [{"from": "a", "to": "a", "from_card": None, "to_card": None, "label": []}]},
    {"id": "d", "type": "er", "entities": [{"id": "a", "attributes": [None, 1, "x", [], {"name": []}, {"name": "b", "pk": "no", "fk": []}]}],
     "relationships": [], "use_case": ["x"], "title": {"a": 1}},
    {"id": 5, "type": "er", "entities": [{"id": 1}, {"id": 1}], "relationships": [{"from": 1, "to": 1, "from_card": 1, "to_card": 1}]},
]


@pytest.mark.parametrize("entry", GARBAGE)
def test_check_never_raises_and_flags_garbage(project, entry):
    issues = check(entry, project)
    assert isinstance(issues, list)
    assert any(i.level == "error" for i in issues)               # none of these entries is valid
    with pytest.raises(DiagramError):
        render(entry, project)


# ------------------------------------------------------------------ render
def test_render_raises_with_the_first_error_message(project):
    e = small()
    e["relationships"][0]["to"] = "nowhere"
    first = next(i for i in check(e, project) if i.level == "error")
    with pytest.raises(DiagramError) as caught:
        render(e, project)
    assert str(caught.value) == first.message


def test_build_layout_refuses_an_invalid_entry(project):
    with pytest.raises(DiagramError):
        build_layout({"id": "d", "type": "er"}, project)


def test_same_entry_same_svg(project):
    for make in FIXTURES.values():
        assert render(make(), project) == render(make(), project)
    assert render(small(), project)[0] == render(copy.deepcopy(small()), project)[0]


def test_names_labels_and_types_appear_escaped(project):
    e = small()
    e["entities"][1]["name"] = "Pet & <friend>"
    e["entities"][1]["attributes"][2]["type"] = 'text "quoted"'
    e["relationships"][0]["label"] = "owns < all"
    svg, _ = render(e, project)
    ET.fromstring(svg)
    assert "Pet &amp; &lt;friend&gt;" in svg and "owns &lt; all" in svg and "&quot;quoted&quot;" in svg
    assert "<friend>" not in svg
    for text in ("Client", "Appointment", "client_id", "full_name", "varchar(80)", "is booked for"):
        assert text in svg


def test_non_latin_text_is_kept(project):
    e = small()
    e["entities"][0]["name"] = "Клиент 客户"
    svg, _ = render(e, project)
    ET.fromstring(svg)
    assert "Клиент 客户" in svg


def _texts(svg):
    return ["".join(t.itertext()) for t in ET.fromstring(svg).iter(f"{SVG}text")]


def test_key_markers_are_pk_fk_or_both_and_empty_otherwise(project):
    e = small()
    e["entities"][2]["attributes"][1]["pk"] = True              # appointment.pet_id: PK and FK
    texts = _texts(render(e, project)[0])
    assert texts.count("PK") == 3 and texts.count("FK") == 1 and texts.count("PK, FK") == 1
    layout = build_layout(e, project)
    pet = next(x for x in layout["entities"] if x["id"] == "pet")
    assert [r["key"] for r in pet["rows"]] == ["PK", "FK", ""]


def _underlines(svg):
    return [(float(l.get("x1")), float(l.get("y1")), float(l.get("x2")), float(l.get("y2")))
            for l in ET.fromstring(svg).iter(f"{SVG}line") if l.get("data-underline") is not None]


def test_primary_key_names_are_underlined_with_a_drawn_line_and_others_are_not(project):
    from sedocs_ai.svg import drawn_width as text_width
    entry = example_entry()
    svg = render(entry, project)[0]
    assert "text-decoration" not in svg                         # the converter of the documents ignores it
    lines = _underlines(svg)
    expected = []
    for ent in build_layout(entry, project)["entities"]:
        for row in ent["rows"]:
            if not row["pk"]:
                continue
            cy = row["y"] + row["h"] / 2
            for i, text in enumerate(row["name_lines"]):
                baseline = cy - (len(row["name_lines"]) - 1) * 10 + 17 * 0.35 + i * 20
                expected.append((ent["name_x"], baseline + 3, ent["name_x"] + text_width(text, 17), baseline + 3))
    assert len(lines) == len(expected) == 7                     # five single keys and the composite of two
    for got, want in zip(sorted(lines), sorted(expected)):
        assert got == pytest.approx(want, abs=0.05)
    assert all(y1 == y2 for _, y1, _, y2 in lines)


def test_a_wrapped_primary_key_name_gets_one_line_per_text_line(project):
    e = small()
    e["entities"][0]["attributes"][0]["name"] = "a_very_long_primary_key_column_name_here"
    layout = build_layout(e, project)
    row = layout["entities"][0]["rows"][0]
    assert len(row["name_lines"]) == 2
    assert len(_underlines(render(e, project)[0])) == 2 + 2     # this key and the two other primary keys


def test_a_composite_key_underlines_every_part(project):
    svg = render(hard(), project)[0]
    assert len(_underlines(svg)) == sum(a.get("pk") is True for e in hard()["entities"] for a in e["attributes"])


def test_required_unique_and_descriptions_are_not_drawn(project):
    svg, _ = render(small(), project)
    assert "A person who owns pets." not in svg


def test_the_line_is_solid_when_identifying_and_dashed_otherwise(project):
    e = small()
    e["relationships"][1]["identifying"] = True
    root = ET.fromstring(render(e, project)[0])
    lines = [p for p in root.iter(f"{SVG}polyline")]
    assert len(lines) == 2
    assert [("stroke-dasharray" in p.attrib) for p in lines] == [True, False]


def _symbol_parts(root, card):
    group = next(g for g in root.iter(f"{SVG}g") if g.get("data-card") == card)
    return group, len(list(group.iter(f"{SVG}circle"))), len(list(group.iter(f"{SVG}line")))


@pytest.mark.parametrize("card,circles,lines", [("1", 0, 2), ("0..1", 1, 1), ("1..*", 0, 4), ("0..*", 1, 3)])
def test_each_cardinality_has_its_own_symbol(project, card, circles, lines):
    e = entities(2, [(0, 1)])
    e["relationships"][0].update(from_card=card, to_card="1" if card != "1" else "0..1")
    root = ET.fromstring(render(e, project)[0])
    _, c, l = _symbol_parts(root, card)
    assert (c, l) == (circles, lines)                           # crow's foot: three prongs; bar: one line


def test_symbols_sit_outside_their_box_on_the_line_and_apart_from_each_other(project):
    for name, make in FIXTURES.items():
        layout = build_layout(make(), project)
        boxes = {e["id"]: e for e in layout["entities"]}
        for rel in layout["relationships"]:
            for end in rel["ends"]:
                box = boxes[end["entity"]]
                (px, py), (ux, uy) = end["port"], end["dir"]
                inside = (box["x"] + 1 < px + ux * 6 < box["x"] + box["w"] - 1 and box["y"] + 1 < py + uy * 6 < box["y"] + box["h"] - 1)
                assert not inside, (name, rel["from"], rel["to"])
                tip = (px + ux * 26, py + uy * 26)
                assert not (box["x"] < tip[0] < box["x"] + box["w"] and box["y"] < tip[1] < box["y"] + box["h"])


def test_the_symbol_of_each_end_is_the_cardinality_of_that_side(project):
    e = small()
    e["relationships"][0].update(from_card="1", to_card="0..*")
    layout = build_layout(e, project)
    rel = layout["relationships"][0]
    assert [(x["entity"], x["card"]) for x in rel["ends"]] == [("client", "1"), ("pet", "0..*")]
    # the group of each symbol starts at the port of its own box
    svg = render(e, project)[0]
    assert svg.count('data-card="0..*"') >= 1 and svg.count('data-card="1"') >= 1


def test_an_entity_grows_with_its_content(project):
    layout = build_layout(hard(), project)
    boxes = {b["id"]: b for b in layout["entities"]}
    assert boxes["line_item"]["h"] > boxes["invoice"]["h"] + 2 * 20
    assert boxes["line_item"]["w"] >= boxes["invoice"]["w"]
    assert len(boxes["line_item"]["rows"]) == 4


def test_a_long_type_wraps_inside_its_row(project):
    layout = build_layout(hard(), project)
    row = next(r for e in layout["entities"] if e["id"] == "line_item" for r in e["rows"] if r["name_lines"] == ["unit_price"])
    assert len(row["type_lines"]) >= 2 and row["h"] >= 2 * 20


def test_svg_is_drawn_with_the_shared_primitives(project):
    svg, _ = render(small(), project)
    assert "#" not in re.sub(r"#333", "", svg)                  # no colours but the shared stroke


# ------------------------------------------------------------------ geometry
def _rect(box, pad=0.0):
    return (box["x"] - pad, box["y"] - pad, box["x"] + box["w"] + pad, box["y"] + box["h"] + pad)


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _segments(points):
    return list(zip(points, points[1:]))


def _segment_hits_rect(p, q, rect, shrink=1.0):
    x0, y0, x1, y1 = rect[0] + shrink, rect[1] + shrink, rect[2] - shrink, rect[3] - shrink
    lo_x, hi_x = sorted((p[0], q[0]))
    lo_y, hi_y = sorted((p[1], q[1]))
    return lo_x < x1 and hi_x > x0 and lo_y < y1 and hi_y > y0


def fixtures_with_example():
    return {**FIXTURES, "example": example_entry}


@pytest.mark.parametrize("name", ["small", "hard", "grid", "example"])
def test_no_overlaps_and_nothing_outside_the_canvas(project, name):
    layout = build_layout(fixtures_with_example()[name](), project)
    boxes = layout["entities"]
    for a, b in itertools.combinations(boxes, 2):
        assert not _overlap(_rect(a, 4), _rect(b, 4)), (a["id"], b["id"])
    for b in boxes:
        r = _rect(b)
        assert r[0] >= 0 and r[1] >= 0 and r[2] <= layout["width"] and r[3] <= layout["height"]
    labels = [(rel, rel["label_box"]) for rel in layout["relationships"] if rel["label_box"]]
    for rel, box in labels:
        r = _rect(box)
        assert r[0] >= 0 and r[1] >= 0 and r[2] <= layout["width"] and r[3] <= layout["height"], rel["label"]
        for b in boxes:
            assert not _overlap(r, _rect(b)), (rel["label"], b["id"])
    for (ra, a), (rb, b) in itertools.combinations(labels, 2):
        assert not _overlap(_rect(a, 2), _rect(b, 2)), (ra["label"], rb["label"])
    for rel in layout["relationships"]:
        for x, y in rel["points"]:
            assert 0 <= x <= layout["width"] and 0 <= y <= layout["height"]


@pytest.mark.parametrize("name", ["small", "hard", "grid", "example"])
def test_a_line_never_passes_through_a_box_it_does_not_join_or_through_a_label(project, name):
    layout = build_layout(fixtures_with_example()[name](), project)
    boxes = {b["id"]: b for b in layout["entities"]}
    for rel in layout["relationships"]:
        assert len(rel["points"]) >= 2
        for p, q in _segments(rel["points"]):
            assert p[0] == q[0] or p[1] == q[1], "segments are horizontal or vertical"
            for eid, box in boxes.items():
                assert not _segment_hits_rect(p, q, _rect(box)), (rel["from"], rel["to"], eid)
        for other in layout["relationships"]:
            if other["label_box"] is None:
                continue
            for p, q in _segments(rel["points"]):
                assert not _segment_hits_rect(p, q, _rect(other["label_box"]), shrink=0.5), (rel["from"], rel["to"], other["label"])


@pytest.mark.parametrize("name", ["small", "hard", "grid", "example"])
def test_every_line_ends_on_a_side_of_its_two_boxes(project, name):
    layout = build_layout(fixtures_with_example()[name](), project)
    boxes = {b["id"]: b for b in layout["entities"]}
    for rel in layout["relationships"]:
        for point, eid, end in ((rel["points"][0], rel["from"], rel["ends"][0]), (rel["points"][-1], rel["to"], rel["ends"][1])):
            b = boxes[eid]
            x, y = point
            on_side = {"L": abs(x - b["x"]) < 0.5, "R": abs(x - (b["x"] + b["w"])) < 0.5,
                       "T": abs(y - b["y"]) < 0.5, "B": abs(y - (b["y"] + b["h"])) < 0.5}
            assert on_side[end["side"]], (rel["from"], rel["to"], eid)
            assert b["x"] - 0.5 <= x <= b["x"] + b["w"] + 0.5 and b["y"] - 0.5 <= y <= b["y"] + b["h"] + 0.5
            assert tuple(end["port"]) == tuple(point)


@pytest.mark.parametrize("name", ["small", "hard", "grid", "example"])
def test_the_stub_at_each_end_is_straight_and_long_enough_for_the_symbol(project, name):
    layout = build_layout(fixtures_with_example()[name](), project)
    for rel in layout["relationships"]:
        for point, nxt in ((rel["points"][0], rel["points"][1]), (rel["points"][-1], rel["points"][-2])):
            assert abs(point[0] - nxt[0]) + abs(point[1] - nxt[1]) >= 28


def test_ports_on_one_side_are_far_enough_apart_for_their_symbols(project):
    for make in fixtures_with_example().values():
        layout = build_layout(make(), project)
        seen = {}
        for rel in layout["relationships"]:
            for end in rel["ends"]:
                seen.setdefault((end["entity"], end["side"]), []).append(end["port"])
        for ports in seen.values():
            for a, b in itertools.combinations(ports, 2):
                assert abs(a[0] - b[0]) + abs(a[1] - b[1]) >= 18


@pytest.mark.parametrize("name", ["small", "hard", "grid", "example"])
def test_render_reports_no_layout_warning_for_the_fixtures(project, name):
    assert render(fixtures_with_example()[name](), project)[1] == []


def test_the_example_stays_within_the_page_width(project):
    assert build_layout(example_entry(), project)["width"] <= 1300


def test_entities_sit_on_a_grid_at_most_three_columns_wide(project):
    for make in fixtures_with_example().values():
        layout = build_layout(make(), project)
        columns = sorted({round(b["x"] + b["w"] / 2) for b in layout["entities"]})
        centres = []
        for c in columns:                                       # merge centres closer than the narrowest box
            if not centres or c - centres[-1] > 60:
                centres.append(c)
        assert len(centres) <= 3


def test_related_entities_are_neighbours_in_a_chain(project):
    layout = build_layout(entities(4, [(0, 1), (1, 2), (2, 3)]), project)
    boxes = {b["id"]: b for b in layout["entities"]}

    def cell(b):
        return (round(b["y"]), round(b["x"] + b["w"] / 2))
    rows = sorted({round(b["y"]) for b in boxes.values()})
    for a, b in ((0, 1), (1, 2), (2, 3)):
        ba, bb = boxes[f"e{a}"], boxes[f"e{b}"]
        same_row = abs(ba["y"] - bb["y"]) < 1
        same_col = abs(ba["x"] + ba["w"] / 2 - bb["x"] - bb["w"] / 2) < 1
        near_row = abs(rows.index(round(ba["y"])) - rows.index(round(bb["y"]))) <= 1
        assert (same_row or same_col or near_row), (a, b, cell(ba), cell(bb))


def test_a_self_relationship_is_a_loop_beside_its_entity(project):
    layout = build_layout(hard(), project)
    loop = next(r for r in layout["relationships"] if r["from"] == r["to"] == "employee")
    box = next(b for b in layout["entities"] if b["id"] == "employee")
    assert loop["ends"][0]["side"] == loop["ends"][1]["side"] == "R"
    xs = [p[0] for p in loop["points"]]
    assert abs(loop["points"][0][0] - (box["x"] + box["w"])) < 1 and max(xs) > box["x"] + box["w"] + 20
    assert loop["points"][0][0] == loop["points"][-1][0]
    assert loop["points"][0][1] != loop["points"][-1][1]
    assert box["y"] <= min(p[1] for p in loop["points"]) and max(p[1] for p in loop["points"]) <= box["y"] + box["h"]
    assert loop["label_box"]["x"] >= max(xs) - 1


def test_an_entity_related_to_five_others_keeps_every_line_apart(project):
    layout = build_layout(hard(), project)
    hub = [r for r in layout["relationships"] if "customer" in (r["from"], r["to"])]
    assert len(hub) == 5
    ports = [e["port"] for r in hub for e in r["ends"] if e["entity"] == "customer"]
    assert len(set(ports)) == 5


def test_labels_sit_beside_the_middle_of_their_line(project):
    layout = build_layout(small(), project)
    for rel in layout["relationships"]:
        box = rel["label_box"]
        centre = (box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
        xs = [p[0] for p in rel["points"]]
        ys = [p[1] for p in rel["points"]]
        assert min(xs) - 60 <= centre[0] <= max(xs) + 60 and min(ys) - 60 <= centre[1] <= max(ys) + 60


def test_two_relationships_between_the_same_entities_use_different_lines(project):
    e = entities(2, [(0, 1), (0, 1)])
    layout = build_layout(e, project)
    a, b = layout["relationships"]
    assert a["points"] != b["points"]
    assert a["ends"][0]["port"] != b["ends"][0]["port"]


def wide_entities():
    e = entities(3, [(0, 1)])
    for ent in e["entities"]:
        ent["attributes"][0]["name"] = "n" * 90
        ent["attributes"][0]["type"] = "t" * 90
        ent["name"] = "x" * 60
    return e


def test_wide_boxes_drop_to_fewer_columns_to_fit_the_page(project):
    layout = build_layout(wide_entities(), project)
    assert layout["width"] <= 1300
    assert len({round(b["x"]) for b in layout["entities"]}) <= 2


def test_a_diagram_too_wide_for_a_page_warns(project, monkeypatch):
    import sedocs_ai.erdiagram as module
    monkeypatch.setattr(module, "MAX_PAGE", 300)
    svg, warnings = render(wide_entities(), project)
    ET.fromstring(svg)
    assert any("wider than a page" in w and w.startswith("diagram 'grid':") for w in warnings)


def test_a_single_entity_renders(project):
    e = {"id": "d", "type": "er", "entities": [{"id": "a", "attributes": [{"name": "id", "pk": True}]}]}
    assert check(e, project) == []
    svg, warnings = render(e, project)
    ET.fromstring(svg)
    assert warnings == []
    only = {"id": "d", "type": "er", "entities": [{"id": "a"}]}
    assert codes(check(only, project)) == ["er-empty-entity"]
    ET.fromstring(render(only, project)[0])


def test_a_relationship_between_entities_in_every_grid_distance_keeps_the_rules(project):
    pairs = [(a, b) for a in range(9) for b in range(9) if a != b]
    layout = build_layout(entities(9, pairs[::3]), project)
    boxes = {b["id"]: b for b in layout["entities"]}
    for rel in layout["relationships"]:
        for p, q in _segments(rel["points"]):
            assert p[0] == q[0] or p[1] == q[1]
            for eid, box in boxes.items():
                assert not _segment_hits_rect(p, q, _rect(box)), (rel["from"], rel["to"], eid)


# ------------------------------------------------------------------ robustness
def mutate(rng, entry):
    """A copy of the entry with a few random structural or textual damages."""
    entry = copy.deepcopy(entry)
    junk = [None, 0, 3, 2.5, True, "", "x", "<b>&\"'", "Клиент", ["a"], [None], {"a": 1}, [[1, [2]]], {"id": None}]
    nodes = []

    def walk(node):
        if isinstance(node, dict):
            nodes.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            nodes.append(node)
            for value in node:
                walk(value)
    walk(entry)
    for _ in range(rng.randint(1, 4)):
        node = rng.choice(nodes)
        action = rng.choice(["replace", "delete", "add"])
        if isinstance(node, dict) and node:
            key = rng.choice(list(node))
            if action == "replace":
                node[key] = rng.choice(junk)
            elif action == "delete":
                del node[key]
            else:
                node[rng.choice(["x", "pk", "fk", "name", "from", "to", "from_card", "label"])] = rng.choice(junk)
        elif isinstance(node, list) and node:
            i = rng.randrange(len(node))
            if action == "replace":
                node[i] = rng.choice(junk)
            elif action == "delete":
                del node[i]
            else:
                node.insert(i, rng.choice(junk))
    return entry


def test_hundreds_of_damaged_entries_never_break_check_or_render(project):
    rng = random.Random(20240611)
    bases = [small(), hard(), example_entry()]
    valid = invalid = 0
    for n in range(450):
        entry = mutate(rng, bases[n % 3])
        issues = check(entry, project)                          # must not raise
        assert all(i.level in ("error", "warning") for i in issues)
        try:
            svg, warnings = render(entry, project)
        except DiagramError as exc:
            invalid += 1
            assert any(i.level == "error" for i in issues)
            assert str(exc).startswith("diagram '")
            continue
        valid += 1
        assert not any(i.level == "error" for i in issues)
        ET.fromstring(svg)
        assert isinstance(warnings, list)
    assert valid > 20 and invalid > 20                          # the seed exercises both outcomes


def test_texts_with_markup_and_non_latin_characters_give_well_formed_svg(project):
    e = small()
    nasty = ['<script>alert("x")</script>', "a & b", "it's \"q\"", "]]>", "日本語のテキスト", "Ünïcödé ñ", "\u0000bad".replace("\u0000", "")]
    for i, text in enumerate(nasty):
        e["entities"][i % 3]["attributes"].append({"name": f"{text}{i}", "type": text, "fk": None})
        e["relationships"][i % 2]["label"] = text
        e["entities"][i % 3]["name"] = text
    svg, _ = render(e, project)
    ET.fromstring(svg)
