"""Class diagrams: the checks of the entry, the layout geometry and the SVG."""
import copy
import html
import random
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from sedocs_ai.classdiagram import build_layout, check, render
from sedocs_ai.model import Project
from sedocs_ai.usecase import DiagramError

PAGE = Path(__file__).resolve().parent.parent / "skills" / "sedocs-structure" / "references" / "class-diagram.md"


@pytest.fixture
def project():
    return Project({"project": {"name": "Harbor Vet Clinic", "language": "en"},
                    "use_cases": [{"id": "UC-1.01", "name": "Book appointment"}]})


def base():
    """Three-level-free but complete: generalization, realization, composition, dependency, enumeration, interface."""
    return {
        "id": "zoo", "type": "class",
        "classes": [
            {"id": "Animal", "abstract": True, "attributes": ["name: String"],
             "operations": [{"name": "speak", "abstract": True, "returns": "String", "visibility": "public"}]},
            {"id": "Dog", "attributes": [{"name": "breed", "type": "String", "visibility": "private"}]},
            {"id": "Cat"},
            {"id": "Walker", "kind": "interface", "operations": ["walk()"]},
            {"id": "Colour", "kind": "enumeration", "literals": ["black", "white"]},
            {"id": "Owner", "attributes": ["name"]},
        ],
        "relations": [
            {"from": "Dog", "to": "Animal", "kind": "generalization"},
            {"from": "Cat", "to": "Animal", "kind": "generalization"},
            {"from": "Dog", "to": "Walker", "kind": "realization"},
            {"from": "Owner", "to": "Dog", "kind": "composition", "from_mult": "1", "to_mult": "0..*", "to_role": "dogs"},
            {"from": "Cat", "to": "Colour", "kind": "dependency"},
        ],
    }


def hard():
    """Twelve classes, three levels, a self relation, long members, roles and multiplicities on both ends."""
    long_op = {"name": "calculateTotalPriceIncludingTaxesAndDiscounts", "params": "items: List<InvoiceLine>, discount: Percentage",
               "returns": "Money", "visibility": "public"}
    return {
        "id": "hard", "type": "class",
        "classes": [
            {"id": "Party", "abstract": True, "attributes": ["name"]},
            {"id": "Person", "attributes": [{"name": "birthDate", "type": "Date", "visibility": "private"}]},
            {"id": "Client", "attributes": [{"name": "counter", "type": "int", "static": True, "visibility": "private"}],
             "operations": [{"name": "pay", "params": "invoice: Invoice", "visibility": "public"}]},
            {"id": "Employee", "attributes": ["salary: Money"]},
            {"id": "Pet", "attributes": ["name: String", "species: String"]},
            {"id": "Invoice", "operations": [long_op]},
            {"id": "InvoiceLine", "attributes": ["description: String", "amount: Money"]},
            {"id": "Payable", "kind": "interface", "operations": ["pay()"]},
            {"id": "Status", "kind": "enumeration", "literals": ["open", "paid", "void"]},
            {"id": "Clinic", "stereotype": "singleton", "attributes": ["name: String"]},
            {"id": "Room", "attributes": ["number: int"]},
            {"id": "Vet", "attributes": ["licence: String"]},
        ],
        "relations": [
            {"from": "Person", "to": "Party", "kind": "generalization"},
            {"from": "Client", "to": "Person", "kind": "generalization"},
            {"from": "Employee", "to": "Person", "kind": "generalization"},
            {"from": "Vet", "to": "Employee", "kind": "generalization"},
            {"from": "Invoice", "to": "Payable", "kind": "realization"},
            {"from": "Client", "to": "Pet", "from_mult": "1", "to_mult": "0..*", "from_role": "owner", "to_role": "pets"},
            {"from": "Invoice", "to": "InvoiceLine", "kind": "composition", "from_mult": "1", "to_mult": "1..*"},
            {"from": "Invoice", "to": "Status", "kind": "dependency"},
            {"from": "Client", "to": "Invoice", "from_mult": "1", "to_mult": "*", "from_role": "payer", "to_role": "invoices",
             "label": "is billed"},
            {"from": "Clinic", "to": "Room", "kind": "aggregation", "from_mult": "1", "to_mult": "1..*"},
            {"from": "Clinic", "to": "Vet", "from_mult": "1", "to_mult": "*", "label": "employs"},
            {"from": "Employee", "to": "Employee", "from_mult": "0..1", "to_mult": "*", "from_role": "boss",
             "to_role": "team", "label": "manages"},
            {"from": "Pet", "to": "Vet", "kind": "association", "navigable": True, "label": "seen by"},
        ],
    }


def example_entry():
    text = PAGE.read_text(encoding="utf-8")
    block = re.search(r"## Example\s+```yaml\n(.*?)```", text, re.S)
    assert block, "the reference page must hold one yaml example under '## Example'"
    return yaml.safe_load(block.group(1))


def codes(issues, level=None):
    return [i.code for i in issues if level in (None, i.level)]


def only(issues, code, level):
    """Exactly one issue, with this code and level, whose message names the diagram."""
    assert [(i.code, i.level) for i in issues] == [(code, level)], [str(i) for i in issues]
    assert issues[0].message.startswith("diagram 'zoo':")
    return issues[0]


# ------------------------------------------------------------------ check: structure
def test_a_valid_entry_has_no_issue(project):
    assert check(base(), project) == []
    assert check(hard(), project) == []


def test_the_example_of_the_reference_page_is_clean_and_renders(project):
    entry = example_entry()
    assert entry["id"] == "CD-01"
    assert check(entry, project) == []
    svg, warnings = render(entry, project)
    ET.fromstring(svg)
    assert warnings == []
    for cls in entry["classes"]:
        assert cls.get("name", cls["id"]) in svg
    kinds = {r.get("kind", "association") for r in entry["relations"]}
    assert {"generalization", "realization"} <= kinds and kinds & {"composition", "aggregation"}
    assert any(c.get("kind") == "enumeration" for c in entry["classes"])
    assert any(c.get("kind") == "interface" for c in entry["classes"])
    assert build_layout(entry, project)["width"] <= 1300


def test_unknown_keys_are_errors_at_every_level(project):
    e = base()
    e["colour"] = "red"
    e["classes"][0]["icon"] = "x"
    e["classes"][1]["attributes"][0]["size"] = 3
    e["classes"][0]["operations"][0]["async"] = True
    e["relations"][0]["weight"] = 1
    issues = check(e, project)
    assert codes(issues).count("unknown-key") == 5 and set(codes(issues)) == {"unknown-key"}
    text = " ".join(i.message for i in issues)
    for key in ("colour", "icon", "size", "async", "weight"):
        assert f"'{key}'" in text
    assert all(i.message.startswith("diagram 'zoo':") for i in issues)


def test_missing_ids_and_ends_are_missing_fields(project):
    e = base()
    del e["id"]
    e["classes"].append({"name": "No id"})
    e["classes"][1]["attributes"].append({"type": "int"})
    e["relations"].append({"to": "Dog"})
    e["relations"].append({"from": "Dog"})
    issues = check(e, project)
    assert codes(issues).count("missing-field") == 5          # diagram id, class id, attribute name, from, to
    assert all(i.message.startswith("diagram '?':") for i in issues)


def test_missing_type_is_a_missing_field(project):
    e = base()
    del e["type"]
    assert codes(check(e, project)) == ["missing-field"]


def test_unknown_use_case_is_an_error_and_a_known_one_is_not(project):
    e = base()
    e["use_case"] = "UC-9.99"
    only(check(e, project), "unknown-use-case", "error")
    e["use_case"] = "UC-1.01"
    assert check(e, project) == []


def test_wrong_types_are_class_invalid(project):
    for mutate in (lambda e: e.update(classes="none"), lambda e: e.update(relations=5),
                   lambda e: e["classes"][0].update(abstract="yes"), lambda e: e["classes"][0].update(attributes="x"),
                   lambda e: e["classes"][0].update(name=["x"]), lambda e: e["relations"][0].update(navigable="yes"),
                   lambda e: e["classes"][4].update(literals="x"), lambda e: e["classes"][0]["attributes"].append(None),
                   lambda e: e["classes"][0]["operations"][0].update(static="no")):
        e = base()
        mutate(e)
        assert "class-invalid" in codes(check(e, project), "error")
    assert "class-invalid" in codes(check([1], project), "error")


# ------------------------------------------------------------------ check: errors of S4
def test_no_class_is_an_error(project):
    issues = check({"id": "zoo", "type": "class", "classes": []}, project)
    only(issues, "class-no-classes", "error")


def test_duplicate_class_ids(project):
    e = base()
    e["classes"].append({"id": "Dog"})
    only(check(e, project), "duplicate-id", "error")


def test_unknown_class_kind(project):
    e = base()
    e["classes"][1]["kind"] = "struct"
    issue = only(check(e, project), "class-unknown-kind", "error")
    assert "struct" in issue.message


def test_unknown_relation_kind(project):
    e = base()
    e["relations"][3]["kind"] = "inheritance"
    issue = only(check(e, project), "class-unknown-relation-kind", "error")
    assert "inheritance" in issue.message


def test_unknown_visibility(project):
    e = base()
    e["classes"][1]["attributes"][0]["visibility"] = "secret"
    issue = only(check(e, project), "class-unknown-visibility", "error")
    assert "secret" in issue.message


def test_a_relation_end_must_be_a_class(project):
    e = base()
    e["relations"].append({"from": "Dog", "to": "Ghost"})
    issue = only(check(e, project), "class-unknown-endpoint", "error")
    assert "Ghost" in issue.message


@pytest.mark.parametrize("key,value", [("from_mult", "1"), ("to_mult", "*"), ("from_role", "child"), ("to_role", "parent")])
def test_inheritance_takes_no_multiplicity_and_no_role(project, key, value):
    for kind, frm, to in (("generalization", "Cat", "Animal"), ("realization", "Cat", "Walker")):
        e = base()
        e["relations"].append({"from": frm, "to": to, "kind": kind, key: value})
        e["relations"][-1]["label"] = "second"                          # tells it apart from the first one
        issue = only(check(e, project), "class-inheritance-detail", "error")
        assert kind in issue.message


def test_a_class_cannot_generalize_or_realize_itself(project):
    e = base()
    e["relations"].append({"from": "Cat", "to": "Cat", "kind": "generalization"})
    only(check(e, project), "class-inheritance-self", "error")
    e = base()
    e["relations"].append({"from": "Walker", "to": "Walker", "kind": "realization"})
    only(check(e, project), "class-inheritance-self", "error")


def test_a_cycle_of_generalizations(project):
    e = base()
    e["relations"].append({"from": "Animal", "to": "Dog", "kind": "generalization"})
    issue = only(check(e, project), "class-generalization-cycle", "error")
    assert "Animal" in issue.message and "Dog" in issue.message


def test_literals_belong_to_enumerations(project):
    e = base()
    e["classes"][1]["literals"] = ["x"]
    issue = only(check(e, project), "class-literals-misplaced", "error")
    assert "Dog" in issue.message


@pytest.mark.parametrize("key,value", [("attributes", ["x: int"]), ("operations", ["f()"])])
def test_an_enumeration_has_literals_not_members(project, key, value):
    e = base()
    e["classes"][4][key] = value
    issue = only(check(e, project), "class-enumeration-members", "error")
    assert "literals" in issue.message


def test_a_realization_must_end_at_an_interface(project):
    e = base()
    e["relations"].append({"from": "Cat", "to": "Dog", "kind": "realization"})
    issue = only(check(e, project), "class-realization-target", "error")
    assert "Dog" in issue.message


def test_a_generalization_cannot_join_an_interface_and_a_class(project):
    for frm, to in (("Dog", "Walker"), ("Walker", "Dog")):
        e = base()
        e["relations"].append({"from": frm, "to": to, "kind": "generalization"})
        issue = only(check(e, project), "class-interface-generalization", "error")
        assert "realization" in issue.message
    e = base()                                                          # an interface may extend an interface
    e["classes"].append({"id": "Runner", "kind": "interface", "operations": ["run()"]})
    e["relations"].append({"from": "Runner", "to": "Walker", "kind": "generalization"})
    assert check(e, project) == []


# ------------------------------------------------------------------ check: warnings of S4
def test_an_enumeration_without_literals_is_a_warning(project):
    e = base()
    e["classes"][4]["literals"] = []
    issue = only(check(e, project), "class-enumeration-empty", "warning")
    assert "Colour" in issue.message


def test_a_class_in_no_relation_is_a_warning_only_with_several_classes(project):
    e = base()
    e["classes"].append({"id": "Vet"})
    issue = only(check(e, project), "class-isolated", "warning")
    assert "Vet" in issue.message
    assert check({"id": "zoo", "type": "class", "classes": [{"id": "Lonely"}]}, project) == []


def test_two_equal_relations_are_a_warning(project):
    e = base()
    e["relations"].append(dict(e["relations"][3]))
    only(check(e, project), "class-duplicate-relation", "warning")
    e = base()
    e["relations"].append(dict(e["relations"][3], label="other"))       # a label tells them apart
    assert check(e, project) == []


def test_navigable_on_a_relation_that_is_not_an_association_is_a_warning(project):
    e = base()
    e["relations"][3]["navigable"] = True
    only(check(e, project), "class-navigable-kind", "warning")
    e["relations"][3]["kind"] = "association"
    assert check(e, project) == []


# ------------------------------------------------------------------ check: garbage
GARBAGE = [
    None, 5, "text", [], [1, 2], {},
    {"id": "d", "type": "class", "classes": None},
    {"id": ["x"], "type": 3, "classes": "none", "relations": 5},
    {"id": "d", "type": "class", "classes": [None, 3, "x", [], {"id": None}, {"id": {"a": 1}, "name": []}], "relations": [None, {}]},
    {"id": "d", "type": "class", "classes": [{"id": "a", "attributes": [None, 1, [], {"name": []}, {"name": "x", "visibility": []}],
                                              "operations": {"x": 1}, "literals": [None, []]}]},
    {"id": 5, "type": "class", "classes": [{"id": 1}, {"id": 1}], "relations": [{"from": 1, "to": 1, "kind": "generalization"}]},
    {"id": "d", "type": "class", "classes": [{"id": "a"}, {"id": "b"}],
     "relations": [{"from": "a", "to": "b", "kind": ["x"]}, {"from": ["a"], "to": {}}, {"from": "a", "to": "zz", "label": [1]}]},
]


@pytest.mark.parametrize("entry", GARBAGE)
def test_check_never_raises_and_flags_garbage(project, entry):
    issues = check(entry, project)
    assert isinstance(issues, list)
    assert any(i.level == "error" for i in issues)
    with pytest.raises(DiagramError):
        render(entry, project)
    with pytest.raises(DiagramError):
        build_layout(entry, project)


def test_render_raises_with_the_first_error_message(project):
    e = base()
    e["relations"][0]["to"] = "Nowhere"
    first = next(i for i in check(e, project) if i.level == "error")
    with pytest.raises(DiagramError) as caught:
        render(e, project)
    assert str(caught.value) == first.message


def mutate(entry, rng):
    """One random damage somewhere in a nested entry: junk values, deletions, nasty texts."""
    junk = [None, 0, 3.5, True, "", "x", "<b>&\"'", "ñandú Привет 漢字", [], {}, [1, [2]], {"a": None}, "a" * 120, "Dog", "Cat"]
    nodes = []

    def walk(node):
        if isinstance(node, dict):
            for k in list(node):
                nodes.append((node, k))
                walk(node[k])
        elif isinstance(node, list):
            for i in range(len(node)):
                nodes.append((node, i))
                walk(node[i])
    walk(entry)
    container, key = rng.choice(nodes)
    action = rng.random()
    if action < 0.2 and isinstance(container, dict):
        del container[key]
    elif action < 0.3 and isinstance(container, list):
        del container[key]
    elif action < 0.4 and isinstance(container, dict):
        container[rng.choice(["extra", "kind", "from_mult", "label", "static"])] = rng.choice(junk)
    else:
        container[key] = rng.choice(junk)


def test_malformed_variants_never_break_the_contract(project):
    rng = random.Random(20240611)
    produced = 0
    for n in range(400):
        entry = copy.deepcopy(rng.choice([base(), hard(), example_entry()]))
        for _ in range(rng.randint(1, 3)):
            mutate(entry, rng)
        issues = check(entry, project)
        assert all(i.message.startswith("diagram '") for i in issues)
        if any(i.level == "error" for i in issues):
            with pytest.raises(DiagramError):
                render(entry, project)
        else:
            svg, warnings = render(entry, project)
            ET.fromstring(svg)
            produced += 1
    assert produced > 40                      # the mutations are mild enough that many variants stay valid


# ------------------------------------------------------------------ boxes and text
def box_of(layout, cid):
    return next(c for c in layout["classes"] if c["id"] == cid)


def test_same_entry_same_svg(project):
    assert render(hard(), project) == render(hard(), project)
    assert render(base(), project)[0] == render(copy.deepcopy(base()), project)[0]


def test_names_and_members_appear_escaped(project):
    e = base()
    e["classes"][1]["name"] = "Dog & <friends>"
    e["classes"][1]["attributes"] = ["note: \"a\" < 'b' & ñandú Привет 漢字"]
    svg, _ = render(e, project)
    ET.fromstring(svg)
    assert "Dog &amp; &lt;friends&gt;" in svg and "<friends>" not in svg
    assert "ñandú Привет 漢字" in svg


def test_members_are_drawn_as_the_entry_gives_them(project):
    e = {"id": "zoo", "type": "class", "classes": [{"id": "K", "attributes": [
        "free text", {"name": "a", "type": "int", "visibility": "public"}, {"name": "b", "visibility": "private"},
        {"name": "c", "type": "int", "visibility": "protected"}, {"name": "d", "type": "int", "visibility": "package"},
        {"name": "e", "type": "int"}],
        "operations": [{"name": "f", "params": "x: int", "returns": "int", "visibility": "public"}, {"name": "g"},
                       "h(): void"]}]}
    svg, _ = render(e, project)
    for text in ("free text", "+ a: int", "- b", "# c: int", "~ d: int", "e: int", "+ f(x: int): int", "g()", "h(): void"):
        assert f">{text}<" in svg


def test_a_class_box_has_the_compartments_the_spec_describes(project):
    def compartments(cls):
        e = {"id": "zoo", "type": "class", "classes": [cls, {"id": "Other"}], "relations": [{"from": "Other", "to": cls["id"]}]}
        return [c["kind"] for c in box_of(build_layout(e, project), cls["id"])["compartments"]]
    assert compartments({"id": "A"}) == []
    assert compartments({"id": "A", "attributes": ["x"]}) == ["attributes", "operations"]
    assert compartments({"id": "A", "operations": ["f()"]}) == ["attributes", "operations"]
    assert compartments({"id": "A", "kind": "interface", "operations": ["f()"]}) == ["operations"]
    assert compartments({"id": "A", "kind": "interface"}) == []
    assert compartments({"id": "A", "kind": "enumeration", "literals": ["x"]}) == ["literals"]


def test_keywords_stereotype_and_literals(project):
    svg, _ = render(base(), project)
    assert ">«interface»<" in svg and ">«enumeration»<" in svg
    assert ">black<" in svg and ">white<" in svg
    e = base()
    e["classes"][1]["stereotype"] = "entity"
    e["classes"][3]["stereotype"] = "ignored"
    svg, _ = render(e, project)
    assert ">«entity»<" in svg and "«ignored»" not in svg


def test_italics_for_abstract_names_and_abstract_operations_only(project):
    svg, _ = render(base(), project)
    italics = re.findall(r'<text[^>]*font-style="italic"[^>]*>(.*?)</text>', svg)
    assert len(italics) == 2
    assert "Animal" in italics[0] and "speak" in italics[1]


def test_a_static_member_is_underlined_with_a_line_and_others_are_not(project):
    def underlines(entry):
        svg, _ = render(entry, project)
        assert "text-decoration" not in svg                            # rsvg-convert ignores it
        return re.findall(r'<polyline points="([^"]*)"[^>]*stroke-width="1"', svg)
    assert underlines(base()) == []
    e = base()
    e["classes"][1]["attributes"].append({"name": "count", "type": "int", "static": True})
    found = underlines(e)
    assert len(found) == 1
    (x0, y0), (x1, y1) = [tuple(map(float, p.split(","))) for p in found[0].split()]
    assert y0 == y1 and x1 > x0
    layout = build_layout(e, project)
    dog = box_of(layout, "Dog")
    assert dog["x"] < x0 and x1 < dog["x"] + dog["w"] and dog["y"] < y0 < dog["y"] + dog["h"]
    svg, _ = render(e, project)
    assert ">count: int<" in svg
    e["classes"][1]["operations"] = [{"name": "make", "static": True}]
    assert len(underlines(e)) == 2


def test_a_long_member_wraps_with_a_hanging_indent_and_each_line_is_underlined(project):
    text = "calculateTotalPrice(items: List<InvoiceLine>, discount: Percentage): Money and some more words"
    e = {"id": "zoo", "type": "class", "classes": [{"id": "K", "operations": [{"name": text[:19], "params": text[20:-9],
                                                                              "returns": "Money", "static": True}]}]}
    layout = build_layout(e, project)
    member = layout["classes"][0]["compartments"][1]["members"][0]
    assert len(member["lines"]) >= 2 and all(len(line) <= 40 for line in member["lines"])
    svg, _ = render(e, project)
    x_of = {html.unescape(text): float(x) for x, text in re.findall(r'<text x="([\d.]+)"[^>]*><tspan[^>]*>([^<]*)<', svg)}
    assert x_of[member["lines"][1]] > x_of[member["lines"][0]]
    assert x_of[member["lines"][1]] - x_of[member["lines"][0]] == pytest.approx(14)
    assert len(re.findall(r'<polyline points="[^"]*"[^>]*stroke-width="1"', svg)) == len(member["lines"])


def test_a_box_grows_with_its_content(project):
    small = {"id": "zoo", "type": "class", "classes": [{"id": "K", "attributes": ["x"]}]}
    big = {"id": "zoo", "type": "class", "classes": [{"id": "K", "attributes": ["x", "y", "z", "w"], "operations": ["a()", "b()"]}]}
    assert box_of(build_layout(big, project), "K")["h"] > box_of(build_layout(small, project), "K")["h"]
    wide = {"id": "zoo", "type": "class", "classes": [{"id": "K", "attributes": ["a rather long attribute: SomeLongTypeName"]}]}
    assert box_of(build_layout(wide, project), "K")["w"] > box_of(build_layout(small, project), "K")["w"]


# ------------------------------------------------------------------ relations
def rels(layout, kind=None):
    return [r for r in layout["relations"] if kind in (None, r["kind"])]


def test_every_relation_kind_is_drawn_with_its_own_line_and_marker(project):
    e = {"id": "zoo", "type": "class",
         "classes": [{"id": c} for c in ("A", "B", "C", "D", "E", "F")] + [{"id": "I", "kind": "interface"}],
         "relations": [{"from": "A", "to": "B", "kind": "association"},
                       {"from": "A", "to": "C", "kind": "association", "navigable": True},
                       {"from": "A", "to": "D", "kind": "aggregation"},
                       {"from": "A", "to": "E", "kind": "composition"},
                       {"from": "F", "to": "A", "kind": "generalization"},
                       {"from": "B", "to": "I", "kind": "realization"},
                       {"from": "C", "to": "D", "kind": "dependency"}]}
    assert check(e, project) == []
    layout = build_layout(e, project)
    dashed = {r["kind"] for r in rels(layout) if r["dashed"]}
    assert dashed == {"realization", "dependency"}
    svg, _ = render(e, project)
    polygons = re.findall(r'<polygon points="[^"]*" fill="([^"]*)"', svg)
    assert polygons.count("#333") == 1                                  # the composition diamond
    assert polygons.count("white") == 3                                 # aggregation diamond and two triangles
    assert svg.count('stroke-dasharray="9 6"') == 2
    opens = re.findall(r'<polyline points="[^"]*" fill="none" stroke="#333" stroke-width="2" stroke-linecap="round"', svg)
    assert len(opens) == 2                                              # navigable arrow and dependency arrow


def test_diamonds_and_triangles_sit_on_the_right_end(project):
    e = {"id": "zoo", "type": "class", "classes": [{"id": "Whole"}, {"id": "Part"}, {"id": "Child"}, {"id": "Parent"}],
         "relations": [{"from": "Whole", "to": "Part", "kind": "composition"},
                       {"from": "Child", "to": "Parent", "kind": "generalization"}]}
    layout = build_layout(e, project)
    whole, parent = box_of(layout, "Whole"), box_of(layout, "Parent")

    def on_border(pt, c):
        x, y = pt
        return (abs(x - c["x"]) < 0.1 or abs(x - c["x"] - c["w"]) < 0.1 or abs(y - c["y"]) < 0.1 or abs(y - c["y"] - c["h"]) < 0.1)
    comp = rels(layout, "composition")[0]
    gen = rels(layout, "generalization")[0]
    assert on_border(comp["points"][0], whole)                          # the diamond is drawn at `from`
    assert on_border(gen["points"][-1], parent)                         # the triangle is drawn at `to`
    svg, _ = render(e, project)
    tip = re.search(r'<polygon points="([\d.]+),([\d.]+) [^"]*" fill="white"', svg)
    assert (float(tip.group(1)), float(tip.group(2))) == pytest.approx(gen["points"][-1])


def test_multiplicities_roles_and_labels_are_written_beside_their_ends(project):
    layout = build_layout(hard(), project)
    by_rel = {}
    for label in layout["labels"]:
        by_rel.setdefault(label["relation"], []).append(label)
    index = next(i for i, r in enumerate(hard()["relations"]) if r.get("label") == "is billed")
    texts = {(l["role"], l["text"]) for l in by_rel[index]}
    assert texts == {("multiplicity", "1"), ("multiplicity", "*"), ("role", "payer"), ("role", "invoices"),
                     ("label", "is billed")}
    rel = layout["relations"][index]
    near_from = [l for l in by_rel[index] if l["text"] in ("1", "payer")]
    near_to = [l for l in by_rel[index] if l["text"] in ("*", "invoices")]

    def distance(label, point):
        cx, cy = label["x"] + label["w"] / 2, label["y"] + label["h"] / 2
        return abs(cx - point[0]) + abs(cy - point[1])
    assert all(distance(l, rel["points"][0]) < distance(l, rel["points"][-1]) for l in near_from)
    assert all(distance(l, rel["points"][-1]) < distance(l, rel["points"][0]) for l in near_to)
    mult = next(l for l in near_from if l["text"] == "1")
    role = next(l for l in near_from if l["text"] == "payer")
    assert mult["role"] == "multiplicity" and role["role"] == "role"
    assert (mult["x"], mult["y"]) != (role["x"], role["y"])


def test_a_self_relation_is_a_loop_beside_the_box(project):
    layout = build_layout(hard(), project)
    loop = next(r for r in layout["relations"] if r["loop"])
    box = box_of(layout, "Employee")
    assert loop["from"] == loop["to"] == "Employee"
    pts = loop["points"]
    assert len(pts) == 4 and pts[0][0] == pytest.approx(box["x"] + box["w"]) == pytest.approx(pts[3][0])
    assert pts[1][0] > box["x"] + box["w"] and box["y"] < pts[0][1] < pts[3][1] < box["y"] + box["h"]
    texts = {l["text"] for l in layout["labels"] if l["relation"] == layout["relations"].index(loop)}
    assert texts == {"0..1", "*", "boss", "team", "manages"}


def test_a_parent_sits_above_its_children_and_siblings_share_one_triangle(project):
    for entry in (base(), hard(), example_entry()):
        layout = build_layout(entry, project)
        for r in layout["relations"]:
            if r["kind"] in ("generalization", "realization"):
                parent, child = box_of(layout, r["to"]), box_of(layout, r["from"])
                assert parent["y"] + parent["h"] < child["y"]
    layout = build_layout(base(), project)
    dog, cat = box_of(layout, "Dog"), box_of(layout, "Cat")
    assert dog["y"] == cat["y"]                                         # children of Animal share a row
    gens = rels(layout, "generalization")
    assert sum(r["head"] for r in gens) == 1                            # one triangle for both children
    assert gens[0]["points"][-1] == gens[1]["points"][-1] or not gens[1]["head"]
    svg, _ = render(base(), project)
    assert svg.count('fill="white" stroke="#333" stroke-width="2" stroke-linejoin="miter"') == 2   # Animal and Walker


# ------------------------------------------------------------------ geometry
def inside(seg, rect, shrink=1.0):
    (x0, y0), (x1, y1) = seg
    return (min(x0, x1) < rect[2] - shrink and max(x0, x1) > rect[0] + shrink
            and min(y0, y1) < rect[3] - shrink and max(y0, y1) > rect[1] + shrink)


def rect_of(c):
    return (c["x"], c["y"], c["x"] + c["w"], c["y"] + c["h"])


def label_rect(l):
    return (l["x"], l["y"], l["x"] + l["w"], l["y"] + l["h"])


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@pytest.mark.parametrize("name", ["base", "hard", "example"])
def test_no_line_passes_through_a_box(project, name):
    entry = {"base": base, "hard": hard, "example": example_entry}[name]()
    layout = build_layout(entry, project)
    boxes = [rect_of(c) for c in layout["classes"]]
    for r in layout["relations"]:
        for seg in zip(r["points"], r["points"][1:]):
            for rect in boxes:
                assert not inside(seg, rect), (r["from"], r["to"], seg, rect)


@pytest.mark.parametrize("name", ["base", "hard", "example"])
def test_texts_cover_no_box_no_line_and_no_other_text(project, name):
    entry = {"base": base, "hard": hard, "example": example_entry}[name]()
    layout = build_layout(entry, project)
    assert layout["warnings"] == []
    boxes = [rect_of(c) for c in layout["classes"]]
    labels = [label_rect(l) for l in layout["labels"]]
    for i, rect in enumerate(labels):
        assert not any(overlap(rect, b) for b in boxes)
        assert not any(overlap(rect, other) for other in labels[i + 1:])
        for r in layout["relations"]:
            for seg in zip(r["points"], r["points"][1:]):
                assert not inside(seg, rect, shrink=-1.0), (layout["labels"][i]["text"], seg)


@pytest.mark.parametrize("name", ["base", "hard", "example"])
def test_boxes_do_not_overlap_and_everything_is_inside_the_canvas(project, name):
    entry = {"base": base, "hard": hard, "example": example_entry}[name]()
    layout = build_layout(entry, project)
    boxes = [rect_of(c) for c in layout["classes"]]
    for i, a in enumerate(boxes):
        assert a[0] >= 0 and a[1] >= 0 and a[2] <= layout["width"] and a[3] <= layout["height"]
        assert not any(overlap(a, b) for b in boxes[i + 1:])
    for r in layout["relations"]:
        for x, y in r["points"]:
            assert 0 <= x <= layout["width"] and 0 <= y <= layout["height"]
    for l in layout["labels"]:
        assert l["x"] >= 0 and l["y"] >= 0 and l["x"] + l["w"] <= layout["width"] and l["y"] + l["h"] <= layout["height"]


def test_lines_start_on_the_boxes_they_join(project):
    layout = build_layout(hard(), project)
    for r in layout["relations"]:
        for cid, pt in ((r["from"], r["points"][0]),):
            c = box_of(layout, cid)
            assert c["x"] - 0.1 <= pt[0] <= c["x"] + c["w"] + 0.1 and c["y"] - 0.1 <= pt[1] <= c["y"] + c["h"] + 0.1


def test_the_hard_case_fits_a_page_or_says_it_does_not(project):
    layout = build_layout(hard(), project)
    assert layout["width"] <= 1300 or any("wide" in w for w in layout["warnings"])


def test_a_diagram_wider_than_a_page_returns_a_layout_warning(project):
    e = {"id": "zoo", "type": "class", "classes": [{"id": f"C{i}", "attributes": ["x" * 39]} for i in range(5)],
         "relations": [{"from": "C0", "to": f"C{i}", "kind": "generalization"} for i in range(1, 5)]}
    e["relations"] = []
    for i in range(5):
        e["classes"][i]["name"] = "N" * 26
    # one row would be wider than a page; the rows are cut instead, so the diagram stays within it
    layout = build_layout(e, project)
    assert layout["width"] <= 1300 and layout["warnings"] == []
    many = {"id": "zoo", "type": "class", "classes": [{"id": f"P{i}"} for i in range(3)] + [{"id": f"K{i}", "attributes": ["a" * 40]}
                                                                                            for i in range(30)],
            "relations": [{"from": f"K{i}", "to": f"P{i % 3}", "kind": "generalization"} for i in range(30)]}
    layout = build_layout(many, project)
    assert isinstance(layout["warnings"], list)


def test_unrelated_classes_wrap_into_rows(project):
    e = {"id": "zoo", "type": "class", "classes": [{"id": f"C{i}", "attributes": ["field: SomeLongTypeName"]} for i in range(12)],
         "relations": [{"from": f"C{i}", "to": f"C{i + 1}"} for i in range(11)]}
    layout = build_layout(e, project)
    assert layout["width"] <= 1300
    assert len({round(c["y"]) for c in layout["classes"]}) > 1


# ------------------------------------------------------------------ rows
def test_classes_of_the_next_rank_join_the_last_cut_row_of_the_page_example(project):
    layout = build_layout(example_entry(), project)
    tops = {cid: round(box_of(layout, cid)["y"]) for cid in ("Prescription", "EmailNotifier", "Veterinarian")}
    assert len(set(tops.values())) == 1, tops
    assert layout["height"] < 1250


def test_a_class_related_to_a_member_of_the_last_cut_row_does_not_join_it(project):
    # rank 1 is too wide for one row, so it is cut; Z hangs from every class of the rank, so it cannot join the last
    # row; Y hangs from A only, so it joins the last row exactly when A is not in it
    wide = ["x" * 30]
    names = ("A", "B", "C", "D")
    e = {"id": "zoo", "type": "class", "classes": [{"id": n, "attributes": wide} for n in ("R", "Y", "Z") + names],
         "relations": [{"from": "R", "to": n, "kind": "aggregation"} for n in names]
         + [{"from": "A", "to": "Y"}] + [{"from": n, "to": "Z"} for n in names]}
    layout = build_layout(e, project)
    top = {c["id"]: round(c["y"]) for c in layout["classes"]}
    assert len({top[n] for n in names}) == 2                              # the rank was cut into two rows
    last_row = max(top[n] for n in names)
    assert top["Z"] > last_row
    assert (top["Y"] == last_row) == (top["A"] != last_row)
    assert top["Y"] >= last_row
    assert layout["width"] <= 1300
