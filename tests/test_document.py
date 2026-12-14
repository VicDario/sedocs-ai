import re
import shutil
from pathlib import Path

import docx
import pytest
import yaml
from docx.oxml.ns import qn

from sedocs_ai.docinfo import inspect_docx
from sedocs_ai.document import BuildError, build_document

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "harbor-clinic"
HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))


def body_text(path) -> list[str]:
    doc = docx.Document(str(path))
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in doc.element.body.iter(qn("w:p"))]


def write_spec(tmp_path, spec: dict, name="doc.yaml") -> Path:
    shutil.copy(EXAMPLE / "project.yaml", tmp_path / "project.yaml")
    path = tmp_path / name
    path.write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def base_spec() -> dict:
    return {
        "document": {"title": "Requirements Specification", "date": "2026-03-02", "version": "0.3",
                     "responsible": [{"name": "Jane Doe", "role": "Business analyst"}, "John Roe"]},
        "model": "project.yaml",
        "sources": [{"id": "cockburn", "type": "book", "authors": ["Cockburn, Alistair"], "year": 2001,
                     "title": "Writing effective use cases", "publisher": "Addison-Wesley"}],
        "sections": [
            {"heading": "Scope", "content": ["Plain text with **bold**, *italic* and a citation {cite:cockburn}.",
                                             {"requirements_table": "functional"}]},
            {"heading": "Details", "sections": [{"heading": "Use cases", "content": [
                {"use_case_table": {"module": "M1", "title": "Scheduling use cases"}}, {"use_case_card": "UC-1.01"}]}]},
            {"heading": "References", "content": [{"references": True}]},
        ],
    }


def test_cover_is_generic_and_states_responsible_and_date(tmp_path):
    report = build_document(write_spec(tmp_path, base_spec()), tmp_path / "out.docx")
    lines = body_text(report.output)
    assert "Requirements Specification" in lines
    assert "Appointment Booking System" in lines            # project name comes from the model
    assert "Harbor Vet Clinic" in lines                     # and so does the organisation
    assert "Responsible: Jane Doe (Business analyst), John Roe" in lines
    assert "Date: 2026-03-02" in lines and "Version: 0.3" in lines
    assert not any(line.startswith("Status:") for line in lines)   # optional fields stay out when empty
    props = docx.Document(str(report.output)).core_properties
    assert props.author == "Jane Doe, John Roe" and props.title == "Requirements Specification"


def test_cover_requires_title_responsible_and_date(tmp_path):
    spec = base_spec()
    spec["document"] = {"title": "Only a title"}
    with pytest.raises(BuildError, match="document.responsible, document.date"):
        build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")


def test_structure_captions_and_citations(tmp_path):
    report = build_document(write_spec(tmp_path, base_spec()), tmp_path / "out.docx")
    info = inspect_docx(report.output)
    assert info["headings"] == [(1, "1. Scope"), (1, "2. Details"), (2, "2.1 Use cases"), (1, "3. References")]
    assert [(c["label"], c["number"], c["position"]) for c in info["captions"]] == [
        ("Table", 1, "above"), ("Table", 2, "above"), ("Table", 3, "above")]
    assert info["captions"][2]["text"] == "Table 3. Use case UC-1.01: Book appointment."
    assert info["cited"] == ["cockburn"] == info["sources"] and info["problems"] == []
    assert (report.tables, report.figures, report.cited, report.warnings) == (3, 0, ["cockburn"], [])
    lines = body_text(report.output)
    assert "Plain text with bold, italic and a citation (Cockburn, 2001)." in lines
    assert "Cockburn, A. (2001). Writing effective use cases. Addison-Wesley." in lines
    assert "1. The receptionist searches for the pet by name or by client." in lines


def test_profile_controls_language_caption_position_and_source_line(tmp_path):
    spec = base_spec()
    spec["document"]["language"] = "es"
    spec["document"]["date"] = __import__("datetime").date(2026, 3, 2)
    spec["profile"] = {"captions": {"position": "below", "source_line": True}, "headings": {"numbered": False},
                       "citations": {"word_fields": False}}
    report = build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    lines = body_text(report.output)
    assert "Responsable: Jane Doe (Business analyst), John Roe" in lines and "Fecha: 2 de marzo de 2026" in lines
    assert "Fuente: elaboración propia (2026)." in lines
    info = inspect_docx(report.output)
    assert info["headings"][0] == (1, "Scope")
    assert {c["position"] for c in info["captions"]} == {"below"} and info["captions"][0]["label"] == "Tabla"
    assert info["cited"] == []          # plain-text citations, no Word fields


def test_template_placeholders_and_content_marker(tmp_path):
    template = docx.Document()
    template.add_paragraph("ACME Corp internal template")
    template.add_paragraph("{{title}} for {{project}}")
    split = template.add_paragraph()
    split.add_run("Owner: {{respon")
    split.add_run("sible}} on {{date}}")
    template.add_paragraph("{{content}}")
    template.add_paragraph("Closing page of the template")
    template.sections[0].footer.paragraphs[0].text = "{{title}} v{{version}}"
    template.save(str(tmp_path / "template.docx"))
    spec = base_spec()
    spec["profile"] = {"template": "template.docx"}
    report = build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    lines = [line for line in body_text(report.output) if line]
    assert lines[:3] == ["ACME Corp internal template", "Requirements Specification for Appointment Booking System",
                         "Owner: Jane Doe (Business analyst), John Roe on 2026-03-02"]
    assert lines[3] == "1. Scope" and lines[-1] == "Closing page of the template"
    assert not any("{{" in line for line in lines)
    assert "Responsible: Jane Doe (Business analyst), John Roe" not in lines   # no built-in cover over a template
    footer = docx.Document(str(report.output)).sections[0].footer.paragraphs[0].text
    assert footer == "Requirements Specification v0.3"


@pytest.mark.parametrize("change, message", [
    (lambda s: s["sections"][0]["content"].append("See {cite:nobody}."), "unknown source"),
    (lambda s: s["sections"][0]["content"].append({"chart": {}}), "unknown block 'chart'"),
    (lambda s: s["sections"][0]["content"].append({"use_case_card": "UC-9.99"}), "is not defined in the model"),
    (lambda s: s["sections"].append({"content": ["no heading"]}), "needs a 'heading'"),
    (lambda s: s.pop("sections"), "has no 'sections'"),
    (lambda s: s["sections"][0]["content"].append({"table": {"title": "T", "columns": ["A", "B"], "rows": [["1"]]}}),
     "1 cells for 2 columns"),
    (lambda s: s.__setitem__("profile", {"colours": {}}), "unknown profile setting 'colours'"),
])
def test_mistakes_in_the_spec_are_reported_clearly(tmp_path, change, message):
    spec = base_spec()
    change(spec)
    with pytest.raises(BuildError, match=re.escape(message)):
        build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")


def test_model_blocks_need_a_model_and_uncited_sources_are_flagged(tmp_path):
    spec = base_spec()
    spec.pop("model")
    spec["document"]["project"] = "Standalone"
    with pytest.raises(BuildError, match="needs a project model"):
        build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    spec = base_spec()
    spec["sources"].append({"id": "unused", "organization": "Somebody", "title": "Never cited", "year": 2020})
    report = build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    assert report.warnings == ["sources never cited: unused"]
    assert not any("Never cited" in line for line in body_text(report.output))


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_example_document_builds_end_to_end(tmp_path):
    report = build_document(EXAMPLE / "document.yaml", tmp_path / "example.docx")
    info = inspect_docx(report.output)
    assert (report.tables, report.figures, report.warnings) == (14, 8, [])
    assert info["problems"] == [] and info["cited"] == ["cockburn", "omguml"]
    assert [c["label"] for c in info["captions"]].count("Figure") == 8
    assert (tmp_path / ".sedocs" / "example-figure1.svg").is_file()


def test_use_case_cards_pass_their_source_option_to_every_card(tmp_path):
    spec = base_spec()
    spec["profile"] = {"captions": {"source_line": True}}
    spec["sections"] = [{"heading": "Cards", "content": [{"use_case_cards": {"module": "M2", "source": False}}]}]
    silenced = build_document(write_spec(tmp_path, spec), tmp_path / "off.docx")
    assert silenced.tables == 3
    assert not any(line.startswith("Source:") for line in body_text(silenced.output))
    spec["sections"][0]["content"] = [{"use_case_cards": {"module": "M2", "source": "Source: workshop notes."}}]
    custom = build_document(write_spec(tmp_path, spec), tmp_path / "custom.docx")
    assert body_text(custom.output).count("Source: workshop notes.") == 3
    spec["sections"][0]["content"] = [{"use_case_cards": {"module": "M2", "title": "One title for all"}}]
    with pytest.raises(BuildError, match="use_case_cards: unknown option"):
        build_document(write_spec(tmp_path, spec), tmp_path / "bad.docx")


def test_a_single_responsible_person_can_be_given_as_text(tmp_path):
    spec = base_spec()
    spec["document"]["responsible"] = "Jane Doe"
    report = build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    assert "Responsible: Jane Doe" in body_text(report.output)


@pytest.mark.parametrize("change, message", [
    (lambda s: s["sources"].append(dict(s["sources"][0])), "source id 'cockburn' is used more than once"),
    (lambda s: s["sources"].append({**s["sources"][0], "id": "cock-burn"}), "same Word tag"),
    (lambda s: s["sections"][0]["content"].append({"requirements_table": {"kind": "functional", "tittle": "x"}}),
     "requirements_table: unknown option(s) tittle"),
    (lambda s: s["sections"][0]["content"].append({"figure": {"title": "C", "diagram": {"type": "context", "module": "M1"}}}),
     "unknown diagram option(s) module"),
    (lambda s: s["sections"][0]["content"].append({"table": {"title": "T", "columns": ["A"], "rows": [["1"]], "widths": ["wide"]}}),
     "section 'Scope', block 'table'"),
    (lambda s: s["sections"][1]["sections"][0].__setitem__(
        "sections", [{"heading": "L3", "sections": [{"heading": "L4", "content": ["too deep"]}]}]), "up to three levels"),
    (lambda s: s.__setitem__("profile", {"captions": "above"}), "profile.captions must be a mapping"),
    (lambda s: s.__setitem__("profile", {"paragraph": {"align": "centre"}}), "paragraph.align must be"),
])
def test_more_mistakes_are_reported_instead_of_ignored(tmp_path, change, message):
    spec = base_spec()
    change(spec)
    with pytest.raises(BuildError, match=re.escape(message)):
        build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")


def test_a_model_with_errors_stops_the_build(tmp_path):
    path = write_spec(tmp_path, base_spec())
    model = tmp_path / "project.yaml"
    model.write_text(model.read_text(encoding="utf-8").replace("actors: [veterinarian]", "actors: [nobody]"), encoding="utf-8")
    with pytest.raises(BuildError, match="the project model has 5 error"):
        build_document(path, tmp_path / "out.docx")


def test_hand_written_blocks_and_table_spacing(tmp_path):
    spec = base_spec()
    spec["sections"] = [{"heading": "Blocks", "content": [
        {"bullets": ["first point", "second point"]}, {"numbered": ["step one", "step two"]},
        {"table": {"title": "Sizes", "columns": ["Item", "Size"], "rows": [["A", "1\n2"]], "center": [1]}},
        {"page_break": False}, {"actors_table": "Actors"}, {"business_rules_table": {"title": "Rules"}},
        {"requirements_table": "non_functional"}, {"traceability_table": True}]}]
    report = build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    lines = body_text(report.output)
    assert "first point" in lines and "2. step two" in lines
    info = inspect_docx(report.output)
    assert [c["text"] for c in info["captions"]] == ["Table 1. Sizes.", "Table 2. Actors.", "Table 3. Rules.",
                                                      "Table 4. Requirements.", "Table 5. Requirement traceability."]
    document = docx.Document(str(report.output))
    assert not any(run.contains_page_break for paragraph in document.paragraphs for run in paragraph.runs)
    body = list(document.element.body)
    first_table = next(i for i, element in enumerate(body) if element.tag == qn("w:tbl"))
    caption = docx.text.paragraph.Paragraph(body[first_table - 1], document)
    after = docx.text.paragraph.Paragraph(body[first_table + 1], document)
    assert caption.paragraph_format.space_after.pt == 4          # the caption keeps its own spacing
    assert after.text == "" and after.paragraph_format.space_after.pt == 0   # a small spacer follows the table


# ---------------------------------------------------------------------- input that cannot be used (issue 41)
def hand_table(**keys) -> dict:
    return {"table": {"title": "Hours", "columns": ["Day", "Hours"], "rows": [["Monday", "8"]], **keys}}


def build_error(tmp_path, change) -> str:
    spec = base_spec()
    change(spec)
    with pytest.raises(BuildError) as raised:
        build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    return str(raised.value)


@pytest.mark.parametrize("make, reason", [
    (lambda path: path.mkdir(), "Is a directory"),
    (lambda path: path.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00"), "it is not a text file"),
])
def test_a_spec_that_cannot_be_read_stops_the_build(tmp_path, make, reason):
    make(tmp_path / "doc.yaml")
    with pytest.raises(BuildError) as raised:
        build_document(tmp_path / "doc.yaml", tmp_path / "out.docx")
    assert str(raised.value) == f"cannot read {tmp_path / 'doc.yaml'}: {reason}"
    assert not (tmp_path / "out.docx").exists()


def test_a_top_level_key_of_a_spec_that_is_not_text_is_named(tmp_path):
    path = write_spec(tmp_path, base_spec())
    path.write_text(path.read_text(encoding="utf-8") + "1: 2\n", encoding="utf-8")
    with pytest.raises(BuildError, match=re.escape("unknown top-level key(s) 1")):
        build_document(path, tmp_path / "out.docx")


@pytest.mark.parametrize("content, message", [
    (b"\x89PNG\r\n\x1a\n\xff\xfe\x00", "cannot read {path}: it is not a text file"),
    (b"fonts: [unclosed\n", "{path} is not valid YAML"),
])
def test_a_profile_file_that_cannot_be_read_stops_the_build(tmp_path, content, message):
    (tmp_path / "house.yaml").write_bytes(content)
    said = build_error(tmp_path, lambda s: s.__setitem__("profile", "house.yaml"))
    assert said.startswith(message.format(path=tmp_path / "house.yaml"))
    assert not (tmp_path / "out.docx").exists()


@pytest.mark.parametrize("widths", [[0, 0], [-1, 2], [1], [1, 2, 3], {"a": 1}, [float("inf"), 1], [float("nan"), 1],
                                    ["a", "b"], [True, 1], "wide"])
def test_table_widths_are_one_positive_number_per_column(tmp_path, widths):
    said = build_error(tmp_path, lambda s: s["sections"][0]["content"].append(hand_table(widths=widths)))
    assert said == "section 'Scope', block 'table': 'widths' is one positive number per column"
    assert not (tmp_path / "out.docx").exists()


def test_table_widths_still_share_the_width_of_the_page(tmp_path):
    spec = base_spec()
    spec["sections"] = [{"heading": "Scope", "content": [hand_table(widths=[1, 3]), hand_table(widths=[2.5, 2.5])]}]
    spec.pop("sources")
    document = docx.Document(str(build_document(write_spec(tmp_path, spec), tmp_path / "out.docx").output))
    first, second = ([int(col.get(qn("w:w"))) for col in table._tbl.tblGrid.iter(qn("w:gridCol"))] for table in document.tables)
    assert first[1] == pytest.approx(3 * first[0], abs=3) and second[0] == pytest.approx(second[1], abs=1)
    assert sum(first) == sum(second)


@pytest.mark.parametrize("change, where", [
    (lambda s: s["document"].__setitem__("title", "Requirements\x0cSpecification"), "document.title"),
    (lambda s: s["sections"][0].__setitem__("heading", "Scope\x01"), "sections[0].heading"),
    (lambda s: s["sections"][0]["content"].append("first page\x0csecond page"), "sections[0].content[2]"),
    (lambda s: s["sections"][0]["content"].append(hand_table(rows=[["Monday", "8\x00"]])), "sections[0].content[2].table.rows[0][1]"),
    (lambda s: s["sources"][0].__setitem__("title", "Writing\x0beffective use cases"), "sources[0].title"),
    (lambda s: s.__setitem__("profile", {"cover": {"organization": "Harbor\x1fClinic"}}), "profile.cover.organization"),
])
def test_a_character_a_document_cannot_hold_is_named_with_its_place(tmp_path, change, where):
    said = build_error(tmp_path, change)
    code = re.search(r"U\+[0-9A-F]{4}", said).group()
    assert said == f"{tmp_path / 'doc.yaml'}: the text at {where} holds {code}, a character a document cannot hold; remove it"
    assert not (tmp_path / "out.docx").exists()


def test_a_lone_surrogate_is_refused_like_a_control_character(tmp_path):
    path = write_spec(tmp_path, base_spec())
    path.write_text(path.read_text(encoding="utf-8").replace("title: Requirements Specification", 'title: "Requirements \\ud800"'),
                    encoding="utf-8")
    with pytest.raises(BuildError, match=re.escape("the text at document.title holds U+D800, a character a document cannot hold")):
        build_document(path, tmp_path / "out.docx")


def test_a_character_a_profile_file_cannot_hold_names_that_file(tmp_path):
    (tmp_path / "house.yaml").write_text('cover:\n  organization: "Harbor\\fClinic"\n', encoding="utf-8")
    said = build_error(tmp_path, lambda s: s.__setitem__("profile", "house.yaml"))
    assert said == (f"{tmp_path / 'house.yaml'}: the text at cover.organization holds U+000C, "
                    "a character a document cannot hold; remove it")


def test_tabs_and_line_breaks_in_the_text_are_kept(tmp_path):
    spec = base_spec()
    spec["sections"][0]["content"].append("one\ttwo")
    spec["sections"][0]["content"].append(hand_table(rows=[["Monday\nmorning", "4"]]))
    report = build_document(write_spec(tmp_path, spec), tmp_path / "out.docx")
    document = docx.Document(str(report.output))
    assert any(p.text == "one\ttwo" for p in document.paragraphs)
    assert [t for t in document.tables if t.cell(0, 0).text == "Day"][0].cell(1, 0).text == "Monday\nmorning"


def test_a_date_that_does_not_exist_is_reported_as_invalid_yaml(tmp_path):
    path = write_spec(tmp_path, base_spec())
    path.write_text(path.read_text(encoding="utf-8").replace("date: '2026-03-02'", "date: 2026-02-30"), encoding="utf-8")
    assert "date: 2026-02-30" in path.read_text(encoding="utf-8")
    with pytest.raises(BuildError) as raised:
        build_document(path, tmp_path / "out.docx")
    assert str(raised.value).startswith(f"{path} is not valid YAML: a value cannot be read")
    (tmp_path / "house.yaml").write_text("cover: {organization: 2026-02-30}\n", encoding="utf-8")
    assert build_error(tmp_path, lambda s: s.__setitem__("profile", "house.yaml")).startswith(
        f"{tmp_path / 'house.yaml'} is not valid YAML: a value cannot be read")
