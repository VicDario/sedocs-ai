"""Figures and tables on the slides of a deck: placement, the blocks of the model, and tables that continue."""
import shutil
import struct
import zlib
from datetime import date

import pytest
import yaml
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches

from sedocs_ai.deck import build_deck
from sedocs_ai.document import BuildError

HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))
DECK = {"title": "Design Review", "responsible": "Jane Doe", "date": date(2027, 1, 4)}
BODY_TOP, BODY_BOTTOM = Inches(1.6), Inches(7.5 - 0.75)
TABLE = {"columns": ["Risk", "Effect", "Response"], "widths": [30, 20, 50], "center": [1],
         "rows": [["Late requirements", "High", "Changes go through the project manager"],
                  ["Staff not available", "Low", "Interviews are booked two weeks ahead"]]}


def build(tmp_path, slides, model=None, **top):
    spec = {"deck": DECK, "slides": slides, **top}
    if model is not None:
        (tmp_path / "project.yaml").write_text(yaml.safe_dump(model, sort_keys=False, allow_unicode=True), encoding="utf-8")
        spec["model"] = "project.yaml"
    path = tmp_path / "deck.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    report = build_deck(path, tmp_path / "out.pptx")
    return report, Presentation(str(report.output))


def error(tmp_path, slides, model=None) -> str:
    with pytest.raises(BuildError) as raised:
        build(tmp_path, slides, model)
    return str(raised.value)


def image(tmp_path, width=800, height=400, name="shot.png"):
    Image.new("RGB", (width, height), "#2563EB").save(tmp_path / name)
    return name


def pictures(slide):
    return [shape for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]


def tables(slide):
    return [shape for shape in slide.shapes if shape.has_table]


def cells(frame) -> list[list[str]]:
    return [[cell.text_frame.text for cell in row.cells] for row in frame.table.rows]


def font_sizes(frame) -> set[float]:
    return {run.font.size.pt for row in frame.table.rows for cell in row.cells for p in cell.text_frame.paragraphs for run in p.runs}


def fill(cell) -> str:
    return str(cell.fill.fore_color.rgb)


def titles(prs) -> list[str]:
    return [slide.shapes.title.text_frame.text for slide in prs.slides]


# ---------------------------------------------------------------- figures
@pytest.mark.parametrize("width, height", [(800, 400), (300, 900)])
def test_a_picture_fills_the_body_and_keeps_its_proportions(width, height, tmp_path):
    report, prs = build(tmp_path, [{"title": "Screen", "figure": {"path": image(tmp_path, width, height)}}])
    (picture,) = pictures(prs.slides[1])
    assert report.figures == 1 and report.warnings == []
    assert picture.width / picture.height == pytest.approx(width / height, rel=0.01)
    assert picture.top >= BODY_TOP and picture.top + picture.height <= BODY_BOTTOM
    assert picture.left >= Inches(0.6) and picture.left + picture.width <= prs.slide_width - Inches(0.6) + 1
    touches_width = picture.width >= prs.slide_width - Inches(1.2) - Inches(0.01)
    touches_height = picture.height >= BODY_BOTTOM - BODY_TOP - Inches(0.01)
    assert touches_width or touches_height                              # as large as the body allows
    assert picture.left + picture.width / 2 == pytest.approx(prs.slide_width / 2, abs=Inches(0.01))     # centred


def test_text_goes_left_of_a_picture(tmp_path):
    _, prs = build(tmp_path, [{"title": "Screen", "bullets": ["One", "Two"], "figure": {"path": image(tmp_path)}}])
    slide = prs.slides[1]
    (picture,) = pictures(slide)
    body = next(shape for shape in slide.placeholders if shape.placeholder_format.idx == 1)
    assert [p.text for p in body.text_frame.paragraphs] == ["One", "Two"]
    assert body.left + body.width < picture.left                        # side by side, without touching
    assert picture.left + picture.width <= prs.slide_width - Inches(0.6) + 1


def test_a_picture_has_its_caption_under_it_and_as_its_description(tmp_path):
    _, prs = build(tmp_path, [{"title": "Screen", "figure": {"path": image(tmp_path), "caption": "The booking screen"}}])
    slide = prs.slides[1]
    (picture,) = pictures(slide)
    caption = next(shape for shape in slide.shapes if shape.name == "Caption")
    assert caption.text_frame.text == "The booking screen" and caption.top >= picture.top + picture.height
    assert caption.top + caption.height <= BODY_BOTTOM
    assert picture._element.xpath(".//p:cNvPr")[0].get("descr") == "The booking screen"


def test_a_picture_without_a_caption_is_described_by_the_title_of_its_slide(tmp_path):
    _, prs = build(tmp_path, [{"title": "Screen", "figure": {"path": image(tmp_path)}}])
    assert pictures(prs.slides[1])[0]._element.xpath(".//p:cNvPr")[0].get("descr") == "Screen"


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_a_diagram_of_the_model_is_drawn_on_its_slide(tmp_path, example_data):
    slides = [{"title": "Use cases", "figure": {"diagram": {"type": "usecase", "module": "M1"}}},
              {"title": "Schedule", "figure": {"diagram": {"type": "gantt"}}}]
    report, prs = build(tmp_path, slides, example_data)
    assert report.figures == 2
    for slide in list(prs.slides)[1:]:
        (picture,) = pictures(slide)
        assert picture.top >= BODY_TOP and picture.top + picture.height <= BODY_BOTTOM
    assert pictures(prs.slides[2])[0].width > Inches(9)                 # wider than it is on a page
    assert sorted(p.name for p in (tmp_path / ".sedocs").glob("*.png")) == ["out-figure1.png", "out-figure2.png"]


# ---------------------------------------------------------------- tables
def test_a_table_is_drawn_with_its_header_widths_and_alignment(tmp_path):
    report, prs = build(tmp_path, [{"title": "Risks", "table": TABLE}])
    (frame,) = tables(prs.slides[1])
    table = frame.table
    assert (report.tables, report.warnings) == (1, [])
    assert cells(frame) == [TABLE["columns"], *TABLE["rows"]]
    assert frame.top >= BODY_TOP and frame.top + frame.height <= BODY_BOTTOM
    assert frame.left == Inches(0.6) and frame.width == pytest.approx(prs.slide_width - Inches(1.2), abs=20)
    widths = [column.width / frame.width for column in table.columns]
    assert widths == pytest.approx([0.3, 0.2, 0.5], abs=0.005)
    header, first = table.rows[0].cells, table.rows[1].cells
    assert {fill(cell) for cell in header} == {"374151"} and fill(first[0]) == "FFFFFF"
    assert all(run.font.bold for cell in header for run in cell.text_frame.paragraphs[0].runs)
    assert str(header[0].text_frame.paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"
    assert first[1].text_frame.paragraphs[0].alignment == PP_ALIGN.CENTER and first[0].text_frame.paragraphs[0].alignment != PP_ALIGN.CENTER
    assert font_sizes(frame) == {16.0}                                  # a short table is set large


def test_a_table_of_the_model_holds_what_the_document_table_holds(tmp_path, example_data):
    report, prs = build(tmp_path, [{"title": "Actors", "actors_table": None},
                                   {"title": "Functional requirements", "requirements_table": {"kind": "functional"}}], example_data)
    actors, requirements = cells(tables(prs.slides[1])[0]), cells(tables(prs.slides[2])[0])
    assert report.tables == 2
    assert [row[0] for row in actors[1:]] == [actor["name"] for actor in example_data["actors"]]
    assert [row[0] for row in requirements[1:]] == [r["id"] for r in example_data["requirements"]["functional"]]
    assert titles(prs)[1:] == ["Actors", "Functional requirements"]


def test_a_long_table_continues_on_the_next_slides_with_its_header(tmp_path):
    rows = [[f"R-{n:02d}", f"The system keeps requirement number {n} for the clinic", "High"] for n in range(1, 61)]
    report, prs = build(tmp_path, [{"title": "Requirements", "table": {"columns": ["Id", "Requirement", "Priority"], "rows": rows}}])
    slides = list(prs.slides)[1:]
    assert len(slides) >= 3 and report.tables == 1 and report.warnings == []
    assert titles(prs)[1:] == [f"Requirements ({n}/{len(slides)})" for n in range(1, len(slides) + 1)]
    seen = []
    for slide in slides:
        (frame,) = tables(slide)
        found = cells(frame)
        assert found[0] == ["Id", "Requirement", "Priority"]             # the header is repeated
        assert frame.top + frame.height <= BODY_BOTTOM
        assert font_sizes(frame) == {10.0}                              # shrunk as far as allowed before splitting
        seen += found[1:]
    assert seen == rows                                                  # every row once, in order


def test_a_table_that_fits_after_shrinking_stays_on_one_slide(tmp_path):
    rows = [[f"R-{n:02d}", f"The system keeps requirement number {n} for the clinic"] for n in range(1, 19)]
    _, prs = build(tmp_path, [{"title": "Requirements", "table": {"columns": ["Id", "Requirement"], "rows": rows}}])
    assert len(prs.slides) == 2
    (size,) = font_sizes(tables(prs.slides[1])[0])
    assert 10.0 <= size < 16.0


def test_a_card_keeps_its_label_column(tmp_path, example_data):
    _, prs = build(tmp_path, [{"title": "Book appointment", "use_case_card": "UC-1.01"}], example_data)
    slides = list(prs.slides)[1:]
    first = tables(slides[0])[0].table
    assert first.rows[0].cells[0].text_frame.text == "ID" and first.rows[0].cells[1].text_frame.text == "UC-1.01"
    label = first.rows[0].cells[0]
    assert fill(label) == "F3F4F6" and all(run.font.bold for run in label.text_frame.paragraphs[0].runs)
    assert all(title.startswith("Book appointment") for title in titles(prs)[1:])


def test_a_block_with_several_tables_gives_each_its_own_slides(tmp_path, example_data):
    report, prs = build(tmp_path, [{"title": "Cards", "use_case_cards": "M2"}], example_data)
    in_module = [uc for uc in example_data["use_cases"] if uc["module"] == "M2"]
    assert report.tables == len(in_module) >= 2
    starts = [title for title in titles(prs)[1:] if not title.endswith(")") or "(1/" in title]
    assert [s.split(" (1/")[0] for s in starts] == [f"Use case {uc['id']}: {uc['name']}" for uc in in_module]


def test_the_responsibility_matrix_keeps_the_line_that_explains_its_letters(tmp_path, example_data):
    _, prs = build(tmp_path, [{"title": "Who does what", "responsibility_matrix": None}], example_data)
    last = list(prs.slides)[-1]
    legend = next(shape for shape in last.shapes if shape.name == "Table note")
    (frame,) = tables(last)
    assert legend.text_frame.text == "R: responsible. A: accountable. C: consulted. I: informed."
    assert legend.top >= frame.top + frame.height and legend.top + legend.height <= BODY_BOTTOM
    assert cells(tables(prs.slides[1])[0])[0][:3] == ["WBS", "Task", "Project manager"]


def test_a_row_taller_than_the_slide_is_reported(tmp_path):
    long_text = " ".join(["The clinic books, moves and cancels appointments without a phone call."] * 150)
    report, prs = build(tmp_path, [{"title": "Notes", "table": {"columns": ["Topic", "Detail"], "rows": [["Booking", long_text]]}}])
    assert len(prs.slides) == 2
    assert report.warnings == ["slide 2 'Notes': a row of the table is taller than the slide; shorten its text"]


# ---------------------------------------------------------------- what stops the build
@pytest.mark.parametrize("slide, message", [
    ({"title": "T", "figure": {"path": "shot.png"}, "table": TABLE}, "slide 2 'T': a slide holds one figure or one table, not both"),
    ({"title": "T", "table": TABLE, "actors_table": None}, "slide 2 'T': a slide holds one table, found table, actors_table"),
    ({"title": "T", "table": TABLE, "bullets": ["a"]}, "slide 2 'T': a slide with a table holds only the table"),
    ({"title": "T", "figure": {"caption": "c"}}, "slide 2 'T': a figure needs 'path' or 'diagram'"),
    ({"title": "T", "figure": {"path": "shot.png", "width_in": 3}}, "slide 2 'T': unknown figure key(s) width_in (known: path, diagram, caption)"),
    ({"title": "T", "figure": {"path": "missing.png"}}, "slide 2 'T': file not found:"),
    ({"title": "T", "figure": {"path": "deck.yaml"}}, "slide 2 'T': deck.yaml is not a picture PowerPoint can hold (use PNG or JPEG)"),
    ({"title": "T", "figure": {"diagram": "UCD-01"}}, "slide 2 'T': a diagram needs a project model; set 'model:' in the spec"),
    ({"title": "T", "actors_table": None}, "slide 2 'T': block 'actors_table' needs a project model; set 'model:' in the spec"),
    ({"title": "T", "table": {"columns": ["A", "B"], "rows": [["only one"]]}}, "slide 2 'T': a row has 1 cells for 2 columns"),
    ({"title": "T", "table": {"rows": []}}, "slide 2 'T': a table needs 'columns' and 'rows'"),
    ({"title": "T", "table": {**TABLE, "source": "x", "colour": "red"}}, "slide 2 'T': unknown table key(s) colour, source (known: columns, rows, widths, center)"),
])
def test_a_slide_whose_figure_or_table_cannot_be_drawn_is_named(slide, message, tmp_path):
    image(tmp_path)
    assert message in error(tmp_path, [slide])


@pytest.mark.parametrize("slide, message", [
    ({"title": "T", "use_case_card": "UC-9.99"}, "slide 2 'T': use case 'UC-9.99' is not defined in the model"),
    ({"title": "T", "figure": {"diagram": "NO-SUCH"}}, "slide 2 'T': diagram 'NO-SUCH' is not defined under 'diagrams' in the model"),
    ({"title": "T", "figure": {"diagram": {"type": "pie"}}}, "slide 2 'T': unknown diagram type 'pie'"),
    ({"title": "T", "requirements_table": {"kind": "functional", "colour": "red"}}, "slide 2 'T': requirements_table: unknown option(s) colour"),
])
def test_a_block_of_the_model_that_cannot_be_drawn_is_named_by_its_slide(slide, message, tmp_path, example_data):
    assert message in error(tmp_path, [slide], example_data)


def test_the_table_sizes_come_from_the_profile(tmp_path):
    _, prs = build(tmp_path, [{"title": "Risks", "table": TABLE}], profile={"slides": {"table_font_size": 14}})
    assert font_sizes(tables(prs.slides[1])[0]) == {14.0}


def test_a_table_of_test_cases_that_selects_nothing_stops_the_build(tmp_path, example_data):
    message = error(tmp_path, [{"title": "Tests", "test_case_table": {"module": "M2", "level": "system", "priority": "low"}}], example_data)
    assert message in ("slide 2 'Tests': no test case matches the filter", "slide 2 'Tests': the model has no test cases")


def test_notes_of_a_table_that_continues_go_on_its_first_slide(tmp_path):
    rows = [[f"R-{n:02d}", f"Requirement number {n}"] for n in range(1, 61)]
    _, prs = build(tmp_path, [{"title": "Requirements", "notes": "Read only the first three.",
                               "table": {"columns": ["Id", "Requirement"], "rows": rows}}])
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Read only the first three."
    assert not any(slide.has_notes_slide for slide in list(prs.slides)[2:])


# ---------------------------------------------------------------- values of the wrong shape
@pytest.mark.parametrize("change, message", [
    ({"widths": [-1, 2, 3]}, "slide 2 'T': 'widths' is one positive number per column"),
    ({"widths": [0, 0, 0]}, "slide 2 'T': 'widths' is one positive number per column"),
    ({"widths": ["a", "b", "c"]}, "slide 2 'T': 'widths' is one positive number per column"),
    ({"widths": [1, 2]}, "slide 2 'T': 'widths' is one positive number per column"),
    ({"widths": [1, 2, float("nan")]}, "slide 2 'T': 'widths' is one positive number per column"),
    ({"center": [5]}, "slide 2 'T': 'center' lists column numbers from 0 to 2"),
    ({"center": ["Effect"]}, "slide 2 'T': 'center' lists column numbers from 0 to 2"),
    ({"center": 1}, "slide 2 'T': 'center' lists column numbers from 0 to 2"),
])
def test_table_options_of_the_wrong_shape_stop_the_build(change, message, tmp_path):
    assert message in error(tmp_path, [{"title": "T", "table": {**TABLE, **change}}])


@pytest.mark.parametrize("slide, message", [
    ({"title": "T", "bullets": [{"a": [{"b": ["c"]}]}]}, "slide 2 'T': a list has one level of sub-items, found {'b': ['c']}"),
    ({"title": "T", "text": {"k": "v"}}, "slide 2 'T': 'text' is a paragraph or a list of paragraphs"),
    ({"title": "T", "text": ["fine", ["nested"]]}, "slide 2 'T': 'text' is a paragraph or a list of paragraphs"),
    ({"title": "T", "bullets": ["a"], "notes": {"n": 1}}, "slide 2 'T': 'notes' is text or a list of paragraphs"),
    ({"section": "T", "notes": [["x"]]}, "slide 2 'T': 'notes' is text or a list of paragraphs"),
    ({"title": "T", "figure": {"path": "shot.png", "diagram": "UCD-01"}}, "slide 2 'T': a figure takes 'path' or 'diagram', not both"),
    ({"title": "T", "figure": {"path": "w" * 300 + ".png"}}, "slide 2 'T': file not found:"),
    ({"title": "T", "figure": {"path": "shot.png", "caption": ["a"]}}, "slide 2 'T': the caption of a figure is text"),
])
def test_values_of_the_wrong_shape_stop_the_build(slide, message, tmp_path):
    image(tmp_path)
    assert message in error(tmp_path, [slide])


def test_a_control_character_in_a_caption_is_refused_with_its_place(tmp_path):
    said = error(tmp_path, [{"title": "Screen", "figure": {"path": image(tmp_path), "caption": "Booking\x00 screen\x0b"}}])
    assert said == (f"{tmp_path / 'deck.yaml'}: the text at slides[0].figure.caption holds U+0000, "
                    "a character a document cannot hold; remove it")
    assert not (tmp_path / "out.pptx").exists()


def test_notes_given_as_paragraphs_are_kept_as_paragraphs(tmp_path):
    _, prs = build(tmp_path, [{"title": "T", "bullets": ["a"], "notes": ["First.", "Second."]}])
    assert [p.text for p in prs.slides[1].notes_slide.notes_text_frame.paragraphs] == ["First.", "Second."]


# ---------------------------------------------------------------- what a deck spec may hold (unit D)
TEXTUAL = "text, a number or a date"


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_bytes(width=4, height=4) -> bytes:
    rows = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(rows)) + png_chunk(b"IEND", b""))


@pytest.mark.parametrize("name, content", [
    ("shot.svg", b"<svg xmlns='http://www.w3.org/2000/svg' width='4' height='4'/>"),
    ("empty.png", b""),
    ("cut.png", png_bytes()[:40]),
    ("flat.png", png_bytes(width=0)),
])
def test_a_figure_that_is_not_a_picture_is_refused_with_the_wording_of_the_document(tmp_path, name, content):
    (tmp_path / name).write_bytes(content)
    assert error(tmp_path, [{"title": "T", "figure": {"path": name}}]) == (
        f"slide 2 'T': {name} is not a picture PowerPoint can hold (use PNG or JPEG)")
    assert not (tmp_path / "out.pptx").exists()


@pytest.mark.parametrize("table, message", [
    ({"columns": ["A", "B"], "rows": "abc"}, "slide 2 'T': a table needs 'columns' and 'rows'"),
    ({"columns": ["A", "B"], "rows": ["ab"]}, "slide 2 'T': 'columns' is a list of headings and every row is a list of cells"),
    ({"columns": ["A", "B"], "rows": [["a", ["b"]]]}, f"slide 2 'T': row 1, column 2 must be {TEXTUAL}, found a list"),
    ({"columns": ["A", "B"], "rows": [["a", True]]}, f"slide 2 'T': row 1, column 2 must be {TEXTUAL}, found true or false"),
    ({"columns": ["A", "B"], "rows": [["a", {"b": 1}]]}, f"slide 2 'T': row 1, column 2 must be {TEXTUAL}, found a mapping"),
    ({"columns": ["A", ["B"]], "rows": [["a", "b"]]}, f"slide 2 'T': the heading of column 2 must be {TEXTUAL}, found a list"),
    ({"columns": ["A", None], "rows": [["a", "b"]]}, f"slide 2 'T': the heading of column 2 must be {TEXTUAL}, found nothing"),
    ({"columns": "AB", "rows": [["a", "b"]]}, "slide 2 'T': 'columns' is a list of headings and every row is a list of cells"),
    ({"columns": ["A", "B"], "rows": [["a", "b"]], "widths": [float("inf"), 1]}, "slide 2 'T': 'widths' is one positive number per column"),
])
def test_what_a_table_of_a_slide_may_hold(tmp_path, table, message):
    assert error(tmp_path, [{"title": "T", "table": table}]) == message
    assert not (tmp_path / "out.pptx").exists()


def test_an_empty_cell_and_numbers_in_a_table_of_a_slide_stay_as_they_were(tmp_path):
    _, prs = build(tmp_path, [{"title": "T", "table": {"columns": ["Day", 2026], "rows": [["Monday", None], [3, 4.5]]}}])
    assert cells(tables(prs.slides[1])[0]) == [["Day", "2026"], ["Monday", ""], ["3", "4.5"]]


@pytest.mark.parametrize("title, found", [([1, 2], "a list"), ({"a": 1}, "a mapping"), (True, "true or false")])
def test_the_title_of_a_table_of_the_model_on_a_slide_is_text_or_a_number(tmp_path, example_data, title, found):
    for block in ("actors_table", "requirements_table", "business_rules_table", "use_case_table", "traceability_table"):
        assert error(tmp_path, [{"title": "T", block: {"title": title}}], example_data) == (
            f"slide 2 'T': 'title' must be {TEXTUAL}, found {found}")


def test_a_table_with_a_thousand_columns_is_drawn(tmp_path):
    columns = [f"c{number}" for number in range(1000)]
    _, prs = build(tmp_path, [{"title": "T", "table": {"columns": columns, "rows": [[str(n) for n in range(1000)]]}}])
    frame = tables(prs.slides[1])[0]
    assert len(frame.table.columns) == 1000
    assert sum(column.width for column in frame.table.columns) == frame.width


def test_the_columns_of_a_table_are_still_drawn_at_their_widths(tmp_path):
    _, prs = build(tmp_path, [{"title": "T", "table": TABLE}])
    frame = tables(prs.slides[1])[0]
    assert [column.width / frame.width for column in frame.table.columns] == pytest.approx([0.3, 0.2, 0.5], abs=0.005)
    assert sum(column.width for column in frame.table.columns) == frame.width


def test_a_picture_whose_header_claims_an_enormous_size_is_refused(tmp_path):
    (tmp_path / "huge.png").write_bytes(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 100000, 100000, 8, 2, 0, 0, 0))
                                        + png_chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + png_chunk(b"IEND", b""))
    said = error(tmp_path, [{"title": "Screen", "figure": {"path": "huge.png"}}])
    assert said.endswith("huge.png is not a picture PowerPoint can hold (use PNG or JPEG)")


def test_a_width_too_large_to_be_a_number_is_refused_in_a_slide_table(tmp_path):
    said = error(tmp_path, [{"title": "T", "table": {"columns": ["A", "B"], "rows": [["a", "b"]], "widths": [10 ** 400, 1]}}])
    assert said == "slide 2 'T': 'widths' is one positive number per column"


def test_a_deck_whose_title_is_a_number_builds_with_it_as_text(tmp_path):
    path = tmp_path / "deck.yaml"
    path.write_text(yaml.safe_dump({"deck": {**DECK, "title": 2026}, "slides": [{"title": "Goals", "text": "Why."}]}), encoding="utf-8")
    prs = Presentation(str(build_deck(path, tmp_path / "out.pptx").output))
    assert prs.core_properties.title == "2026" and "2026" in titles(prs)[0]
