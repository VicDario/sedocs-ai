"""The deck builder: the spec, the cover, dividers, text slides, speaker notes and how text is fitted."""
from datetime import date

import pytest
import yaml
from pptx import Presentation
from pptx.util import Inches

from sedocs_ai.cli import main
from sedocs_ai.deck import build_deck
from sedocs_ai.document import BuildError

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
DECK = {"title": "Project Kickoff", "subtitle": "What we build and when", "responsible": [{"name": "Jane Doe", "role": "Business analyst"},
                                                                                        "John Roe"], "date": date(2027, 1, 4)}
SLIDES = [
    {"title": "Goals", "bullets": ["Book appointments online", {"Fewer calls": ["Reception answers faster", "Clients choose the time"]},
                                   "One **shared** calendar"], "notes": "Start with the reception story."},
    {"section": "Plan"},
    {"title": "Steps", "text": "Three steps lead to the *first* release.", "numbered": ["Agree the scope", "Build", "Train the staff"]},
]


def write_spec(tmp_path, slides=SLIDES, deck=DECK, **top):
    spec = {"deck": deck, "slides": slides, **top}
    path = tmp_path / "deck.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def build(tmp_path, slides=SLIDES, deck=DECK, **top):
    report = build_deck(write_spec(tmp_path, slides, deck, **top), tmp_path / "out.pptx")
    return report, Presentation(str(report.output))


def error(tmp_path, slides=SLIDES, deck=DECK, **top) -> str:
    with pytest.raises(BuildError) as raised:
        build_deck(write_spec(tmp_path, slides, deck, **top), tmp_path / "out.pptx")
    return str(raised.value)


def texts(slide) -> list[str]:
    """Every non-empty paragraph of a slide, shape by shape."""
    return [p.text for shape in slide.shapes if shape.has_text_frame for p in shape.text_frame.paragraphs if p.text.strip()]


def body(slide):
    return next(shape for shape in slide.placeholders if shape.placeholder_format.idx == 1)


def marker(paragraph) -> str:
    """How a paragraph is marked: 'bullet', 'number' or 'none'."""
    properties = paragraph._p.find(A + "pPr")
    if properties is not None and properties.find(A + "buAutoNum") is not None:
        return "number"
    if properties is not None and properties.find(A + "buChar") is not None:
        return "bullet"
    return "none"


def sizes(shape) -> set[float]:
    return {run.font.size.pt for p in shape.text_frame.paragraphs for run in p.runs}


# ---------------------------------------------------------------- the deck as a whole
def test_a_deck_is_written_with_its_cover_and_one_slide_per_entry(tmp_path):
    report, prs = build(tmp_path)
    assert (report.slides, report.figures, report.tables, report.warnings) == (4, 0, 0, [])
    assert len(prs.slides) == 4
    assert (prs.slide_width, prs.slide_height) == (Inches(13.333), Inches(7.5))
    assert prs.core_properties.title == "Project Kickoff" and prs.core_properties.author == "Jane Doe, John Roe"


def test_the_cover_shows_title_subtitle_people_and_date_and_nothing_else(tmp_path, example_data):
    (tmp_path / "project.yaml").write_text(yaml.safe_dump(example_data, sort_keys=False), encoding="utf-8")
    _, prs = build(tmp_path, model="project.yaml")
    cover = prs.slides[0]
    assert cover.shapes.title.text_frame.text == "Project Kickoff"
    assert texts(cover) == ["Project Kickoff", "What we build and when", "Appointment Booking System", "Harbor Vet Clinic",
                            "Jane Doe (Business analyst)", "John Roe", "January 4, 2027"]


def test_the_cover_follows_the_language_and_the_deck_can_name_project_and_organization(tmp_path):
    deck = {**DECK, "language": "es", "project": "Agenda", "organization": "Clínica Puerto"}
    _, prs = build(tmp_path, deck=deck)
    found = texts(prs.slides[0])
    assert found[2:4] == ["Agenda", "Clínica Puerto"] and found[-1] == "4 de enero de 2027"


def test_a_deck_titled_after_its_project_names_it_once(tmp_path):
    _, prs = build(tmp_path, deck={**DECK, "title": "Agenda", "project": "Agenda", "organization": "Harbor Vet Clinic"})
    assert texts(prs.slides[0])[:3] == ["Agenda", "What we build and when", "Harbor Vet Clinic"]


def test_the_default_output_is_a_pptx_in_out_next_to_the_spec(tmp_path):
    report = build_deck(write_spec(tmp_path))
    assert report.output == tmp_path / "out" / "deck.pptx" and report.output.is_file()


def test_a_four_by_three_deck_is_set_in_the_profile(tmp_path):
    _, prs = build(tmp_path, profile={"slides": {"size": "4:3"}})
    assert (prs.slide_width, prs.slide_height) == (Inches(10), Inches(7.5))
    for slide in prs.slides:                                # nothing is left outside the narrower slide
        assert all(shape.left >= 0 and shape.left + shape.width <= prs.slide_width for shape in slide.shapes)


def test_font_and_accent_colour_come_from_the_profile(tmp_path):
    _, prs = build(tmp_path, profile={"fonts": {"body": "Verdana"}, "colors": {"accent": "1D4ED8"}})
    title = prs.slides[1].shapes.title.text_frame.paragraphs[0].runs[0]
    assert title.font.name == "Verdana" and str(title.font.color.rgb) == "1D4ED8"
    assert {run.font.name for p in body(prs.slides[1]).text_frame.paragraphs for run in p.runs} == {"Verdana"}


# ---------------------------------------------------------------- slides
def test_a_divider_shows_only_its_section_title(tmp_path):
    _, prs = build(tmp_path)
    divider = prs.slides[2]
    assert divider.shapes.title.text_frame.text == "Plan"
    assert [t for t in texts(divider) if t != "Plan"] == []


def test_bullets_keep_their_levels_and_marks(tmp_path):
    _, prs = build(tmp_path)
    slide = prs.slides[1]
    assert slide.shapes.title.text_frame.text == "Goals"
    paragraphs = body(slide).text_frame.paragraphs
    assert [(p.text, p.level, marker(p)) for p in paragraphs] == [
        ("Book appointments online", 0, "bullet"), ("Fewer calls", 0, "bullet"), ("Reception answers faster", 1, "bullet"),
        ("Clients choose the time", 1, "bullet"), ("One shared calendar", 0, "bullet")]
    assert [(run.text, bool(run.font.bold)) for run in paragraphs[-1].runs] == [("One ", False), ("shared", True), (" calendar", False)]


def test_text_comes_before_a_numbered_list_and_has_no_mark(tmp_path):
    _, prs = build(tmp_path)
    paragraphs = body(prs.slides[3]).text_frame.paragraphs
    assert [(p.text, marker(p)) for p in paragraphs] == [
        ("Three steps lead to the first release.", "none"), ("Agree the scope", "number"), ("Build", "number"),
        ("Train the staff", "number")]
    assert [(run.text, bool(run.font.italic)) for run in paragraphs[0].runs][1] == ("first", True)


def test_speaker_notes_go_to_the_notes_page(tmp_path):
    _, prs = build(tmp_path)
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Start with the reception story."
    assert not prs.slides[3].has_notes_slide


def test_content_slides_carry_the_deck_title_and_their_number_in_the_footer(tmp_path):
    _, prs = build(tmp_path)
    for index, slide in enumerate(prs.slides):
        names = {shape.name for shape in slide.shapes}
        if index in (0, 2):                                 # the cover and a divider have no footer
            assert not names & {"Footer", "Slide number"}
            continue
        footer = next(shape for shape in slide.shapes if shape.name == "Footer")
        number = next(shape for shape in slide.shapes if shape.name == "Slide number")
        assert footer.text_frame.text == "Project Kickoff"
        assert [field.get("type") for field in number._element.iter(A + "fld")] == ["slidenum"]


# ---------------------------------------------------------------- fitting
def test_short_text_is_set_at_the_largest_size(tmp_path):
    _, prs = build(tmp_path)
    assert sizes(body(prs.slides[1])) == {20.0, 18.0}       # sub-items are one step smaller


def test_a_long_list_shrinks_but_not_below_the_smallest_size(tmp_path):
    items = [f"Point {n}: the clinic books, moves and cancels appointments without a phone call" for n in range(1, 15)]
    report, prs = build(tmp_path, slides=[{"title": "Many points", "bullets": items}])
    (size,) = sizes(body(prs.slides[1]))
    assert 14.0 <= size < 20.0 and report.warnings == []


def test_text_that_cannot_fit_is_kept_whole_and_reported(tmp_path):
    items = [f"Point {n}: the clinic books, moves and cancels appointments without a phone call, at any hour" for n in range(1, 31)]
    report, prs = build(tmp_path, slides=[{"title": "Too much", "bullets": items}])
    assert sizes(body(prs.slides[1])) == {14.0}
    assert len(body(prs.slides[1]).text_frame.paragraphs) == 30
    (warning,) = report.warnings
    assert warning.startswith("slide 2 'Too much': the text does not fit") and "shorten it or split the slide" in warning


def test_the_sizes_come_from_the_profile(tmp_path):
    _, prs = build(tmp_path, profile={"slides": {"font_size": 24, "min_font_size": 18}})
    assert sizes(body(prs.slides[1])) == {24.0, 22.0}


# ---------------------------------------------------------------- what stops the build
@pytest.mark.parametrize("change, message", [
    ({"deck": {"subtitle": "No title"}}, "the deck needs deck.title, deck.responsible, deck.date"),
    ({"deck": "Kickoff"}, "'deck' must be a mapping with the cover data"),
    ({"slides": []}, "the deck has no 'slides'"),
    ({"slides": "Goals"}, "'slides' must be a list of slides"),
    ({"extra": 1}, "unknown top-level key(s) extra"),
    ({"sections": [{"heading": "H"}]}, "has both 'sections' and 'slides': a spec is a document or a deck"),
    ({"profile": {"slides": {"size": "1:1"}}}, "slides.size must be '16:9' or '4:3'"),
    ({"profile": {"slides": {"font_size": 12, "min_font_size": 14}}}, "slides.min_font_size cannot be larger than slides.font_size"),
    ({"model": "missing.yaml"}, "missing.yaml"),
])
def test_a_spec_that_is_not_a_deck_stops_the_build(change, message, tmp_path):
    spec = {"deck": DECK, "slides": SLIDES, **change}
    path = tmp_path / "deck.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    with pytest.raises(BuildError) as raised:
        build_deck(path, tmp_path / "out.pptx")
    assert message in str(raised.value)


@pytest.mark.parametrize("slide, message", [
    ({"bullets": ["a"]}, "slide 2: a slide needs 'title', or 'section' for a divider"),
    ("Goals", "slide 2: a slide is a mapping, found 'Goals'"),
    ({"title": "T", "colour": "red"}, "slide 2 'T': unknown key(s) colour"),
    ({"section": "S", "bullets": ["a"]}, "slide 2 'S': a divider takes only 'section' and 'notes'"),
    ({"title": "T", "bullets": ["a"], "numbered": ["b"]}, "slide 2 'T': use 'bullets' or 'numbered', not both"),
    ({"title": "T", "bullets": "a"}, "slide 2 'T': 'bullets' must be a list"),
    ({"title": "T", "bullets": [{"a": ["b"], "c": ["d"]}]}, "slide 2 'T': a list item is text, or one text with the list of its sub-items"),
    ({"title": "T", "bullets": [{"a": "b"}]}, "slide 2 'T': a list item is text, or one text with the list of its sub-items"),
    ({"title": "T", "text": "See {cite:smith2020}."}, "slide 2 'T': citations are not supported in a deck"),
    ({"title": "T"}, "slide 2 'T': the slide has no content"),
])
def test_a_slide_that_cannot_be_built_is_named(slide, message, tmp_path):
    assert message in error(tmp_path, slides=[slide])


def test_a_model_with_errors_stops_the_build(tmp_path, example_data):
    example_data["use_cases"][0]["actors"] = ["nobody"]
    (tmp_path / "project.yaml").write_text(yaml.safe_dump(example_data, sort_keys=False), encoding="utf-8")
    assert "the project model has 1 error(s); run 'sedocs check' on it" in error(tmp_path, model="project.yaml")


def test_a_deck_is_not_written_as_a_word_file(tmp_path):
    with pytest.raises(BuildError) as raised:
        build_deck(write_spec(tmp_path), tmp_path / "out.docx")
    assert "a deck is written as a .pptx file" in str(raised.value)


# ---------------------------------------------------------------- the command line
def test_build_writes_a_deck_for_a_spec_with_slides(tmp_path, capsys):
    assert main(["build", str(write_spec(tmp_path)), "-o", str(tmp_path / "kickoff.pptx")]) == 0
    assert capsys.readouterr().out.strip() == f"wrote {tmp_path / 'kickoff.pptx'}: 4 slides, 0 figures, 0 tables"


def test_build_reports_what_does_not_fit_and_still_writes_the_deck(tmp_path, capsys):
    items = [f"Point {n}: the clinic books, moves and cancels appointments without a phone call, at any hour" for n in range(1, 31)]
    spec = write_spec(tmp_path, slides=[{"title": "Too much", "bullets": items}])
    assert main(["build", str(spec)]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].startswith("WARNING slide 2 'Too much': the text does not fit") and lines[-1].endswith("2 slides, 0 figures, 0 tables")


def test_build_of_a_deck_that_cannot_be_built_ends_with_one_error_line(tmp_path, capsys):
    assert main(["build", str(write_spec(tmp_path, slides=[{"title": "T"}]))]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.strip() == "error: slide 2 'T': the slide has no content: give it text, a list, a figure or a table"


def test_build_still_writes_a_document_for_a_spec_with_sections(tmp_path, capsys):
    spec = {"document": {"title": "Report", "responsible": "Jane Doe", "date": "2027-01-04", "project": "Agenda"},
            "sections": [{"heading": "Introduction", "content": ["One paragraph."]}]}
    path = tmp_path / "report.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    assert main(["build", str(path)]) == 0
    assert capsys.readouterr().out.strip() == f"wrote {tmp_path / 'out' / 'report.docx'}: 0 tables, 0 figures, 0 sources cited"


# ---------------------------------------------------------------- odd input found in review
@pytest.mark.parametrize("sizes, message", [
    ({"font_size": float("inf")}, "slides.font_size must be a size in points, 6 or more"),
    ({"font_size": float("nan")}, "slides.font_size must be a size in points, 6 or more"),
    ({"min_font_size": 2}, "slides.min_font_size must be a size in points, 6 or more"),
    ({"table_font_size": float("inf")}, "slides.table_font_size must be a size in points, 6 or more"),
    ({"min_table_font_size": 0}, "slides.min_table_font_size must be a size in points, 6 or more"),
])
def test_a_font_size_that_is_not_a_usable_size_stops_the_build(sizes, message, tmp_path):
    assert message in error(tmp_path, profile={"slides": sizes})


def test_a_top_level_key_that_is_not_text_is_named(tmp_path):
    assert "unknown top-level key(s) 1" in error(tmp_path, **{"1": 2}).replace("'", "")
    path = tmp_path / "numbered.yaml"
    path.write_text("deck: {title: T, responsible: A, date: 2027-01-04}\nslides: [{title: A, bullets: [x]}]\n1: 2\n", encoding="utf-8")
    with pytest.raises(BuildError) as raised:
        build_deck(path, tmp_path / "out.pptx")
    assert "unknown top-level key(s) 1" in str(raised.value)


def test_a_truth_value_is_not_a_title(tmp_path):
    assert "slide 2: a slide needs 'title', or 'section' for a divider" in error(tmp_path, slides=[{"title": True, "bullets": ["a"]}])


def test_a_spec_that_cannot_be_read_stops_the_build(tmp_path):
    (tmp_path / "folder.yaml").mkdir()
    (tmp_path / "binary.yaml").write_bytes(b"\x89PNG\xff\xfe slides")
    for name in ("folder.yaml", "binary.yaml"):
        with pytest.raises(BuildError) as raised:
            build_deck(tmp_path / name, tmp_path / "out.pptx")
        assert f"cannot read {tmp_path / name}" in str(raised.value)


def test_the_cover_of_a_deck_without_project_or_organization_shows_neither(tmp_path):
    _, prs = build(tmp_path)
    assert texts(prs.slides[0]) == ["Project Kickoff", "What we build and when", "Jane Doe (Business analyst)", "John Roe",
                                    "January 4, 2027"]


def test_a_word_longer_than_the_line_counts_for_the_lines_it_takes(tmp_path):
    report, _ = build(tmp_path, slides=[{"title": "Links", "bullets": ["w" * 300 for _ in range(10)]}])
    assert len(report.warnings) == 1 and "the text does not fit" in report.warnings[0]


def test_the_footer_and_the_slide_number_are_footer_placeholders(tmp_path):
    from pptx.enum.shapes import PP_PLACEHOLDER
    _, prs = build(tmp_path)
    kinds = {shape.name: shape.placeholder_format.type for shape in prs.slides[1].placeholders}
    assert kinds["Footer"] == PP_PLACEHOLDER.FOOTER and kinds["Slide number"] == PP_PLACEHOLDER.SLIDE_NUMBER


# ---------------------------------------------------------------------- shared with the document builder (issue 41)
def test_a_profile_file_that_is_not_text_stops_the_build_of_a_deck(tmp_path):
    (tmp_path / "house.yaml").write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00")
    assert error(tmp_path, profile="house.yaml") == f"cannot read {tmp_path / 'house.yaml'}: it is not a text file"


@pytest.mark.parametrize("slide, where", [
    ({"title": "Goals\x0c"}, "slides[0].title"),
    ({"title": "Goals", "bullets": ["Book\x01online"]}, "slides[0].bullets[0]"),
    ({"title": "Goals", "notes": "Start\x0bhere"}, "slides[0].notes"),
])
def test_a_character_a_deck_cannot_hold_is_named_with_its_place(tmp_path, slide, where):
    said = error(tmp_path, slides=[slide])
    assert said.startswith(f"{tmp_path / 'deck.yaml'}: the text at {where} holds U+00")
    assert said.endswith(", a character a document cannot hold; remove it")


def test_a_date_that_does_not_exist_in_a_deck_spec_is_reported_as_invalid_yaml(tmp_path):
    path = tmp_path / "deck.yaml"
    path.write_text("deck: {title: Kickoff, responsible: Jane Doe, date: 2027-02-30}\nslides:\n  - {title: Goals, bullets: [a]}\n",
                    encoding="utf-8")
    with pytest.raises(BuildError) as raised:
        build_deck(path, tmp_path / "out.pptx")
    assert str(raised.value).startswith(f"{path} is not valid YAML: a value cannot be read")


# ---------------------------------------------------------------- what a deck spec may hold (unit D)
TEXTUAL = "text, a number or a date"


@pytest.mark.parametrize("key, value, found", [
    ("title", [1, 2], "a list"), ("title", True, "true or false"), ("subtitle", {"a": 1}, "a mapping"),
    ("project", {"a": 1}, "a mapping"), ("organization", True, "true or false"), ("version", [1], "a list"),
    ("status", {"a": 1}, "a mapping"), ("date", [2027], "a list"), ("date", False, "true or false"),
])
def test_a_cover_field_of_a_deck_is_text_a_number_or_a_date(tmp_path, key, value, found):
    assert error(tmp_path, deck={**DECK, key: value}) == f"deck.{key} must be {TEXTUAL}, found {found}"
    assert not (tmp_path / "out.pptx").exists()


@pytest.mark.parametrize("people, where, found", [
    ([{"name": ["Jane"]}], "deck.responsible[0].name", "a list"),
    ([{"name": "Jane", "role": {"a": 1}}], "deck.responsible[0].role", "a mapping"),
    (["Jane", None], "deck.responsible[1]", "nothing"),
])
def test_the_people_on_the_cover_of_a_deck_are_text(tmp_path, people, where, found):
    said = error(tmp_path, deck={**DECK, "responsible": people})
    assert said.startswith(f"{where} must be ") and said.endswith(f", found {found}")


def test_an_empty_optional_field_of_the_cover_of_a_deck_stays_absent(tmp_path):
    _, prs = build(tmp_path, deck={**DECK, "organization": None, "subtitle": None, "version": None, "date": "31/12/2027"})
    shown = texts(prs.slides[0])
    assert "31/12/2027" in shown and not any("None" in line for line in shown)


def test_a_long_title_of_a_deck_is_shown_whole_and_only_the_property_is_cut(tmp_path):
    report, prs = build(tmp_path, deck={**DECK, "title": "T" * 300})
    assert "T" * 300 in texts(prs.slides[0])
    assert prs.core_properties.title == "T" * 255
