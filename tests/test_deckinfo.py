"""Reading a PowerPoint deck back: structure, loose ends and plain text (`inspect_deck`, `deck_text`)."""
import docx
import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from sedocs_ai.deckinfo import deck_text, inspect_deck, open_deck
from sedocs_ai.docinfo import DocumentError

TITLE_SLIDE, TITLE_CONTENT, TITLE_ONLY, BLANK, PICTURE_CAPTION = 0, 1, 5, 6, 8


def new_deck(size="4:3"):
    deck = Presentation()
    if size == "16:9":
        deck.slide_width, deck.slide_height = Emu(12192000), Emu(6858000)
    elif size != "4:3":
        deck.slide_width, deck.slide_height = Inches(size[0]), Inches(size[1])
    return deck


def add(deck, layout, title=None):
    slide = deck.slides.add_slide(deck.slide_layouts[layout])
    if title is not None and slide.shapes.title is not None:
        slide.shapes.title.text = title
    return slide


def save(deck, tmp_path, name="deck.pptx"):
    target = tmp_path / name
    deck.save(str(target))
    return target


def image(tmp_path):
    target = tmp_path / "logo.png"
    Image.new("RGB", (40, 20), "navy").save(target)
    return str(target)


def bullet(paragraph, tag="a:buChar"):
    properties = paragraph._p.get_or_add_pPr()
    properties.append(properties.makeelement(qn(tag), {"char": "-"} if tag == "a:buChar" else {"type": "arabicPeriod"}))


def textbox(slide, text, left=1, top=1, width=3, height=1, name=None):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    box.text_frame.text = text
    if name:
        box.name = name
    return box


def reading_deck(tmp_path):
    """Three slides: a cover, a slide with nested bullets, a picture and notes, and a slide with a table and a text box."""
    deck = new_deck()
    deck.core_properties.title = "Clinic Plan"
    deck.core_properties.author = "Jane Doe"
    cover = add(deck, TITLE_SLIDE, "Harbor Vet Clinic Plan")
    cover.placeholders[1].text_frame.text = "Jane Doe"
    scope = add(deck, TITLE_CONTENT, "Scope")
    frame = scope.placeholders[1].text_frame
    frame.text = "Intake desk"
    bullet(frame.paragraphs[0])
    sub = frame.add_paragraph()
    sub.text, sub.level = "Check in", 1
    frame.add_paragraph()                       # an empty paragraph is skipped
    last = frame.add_paragraph()
    last.text = "Triage"
    bullet(last)
    scope.shapes.add_picture(image(tmp_path), Inches(6), Inches(5), width=Inches(2))
    scope.notes_slide.notes_text_frame.text = "Mention the pilot.\nAsk about staffing."
    costs = add(deck, TITLE_ONLY, "Costs")
    table = costs.shapes.add_table(2, 2, Inches(1), Inches(1.5), Inches(6), Inches(1)).table
    for (row, column), value in {(0, 0): "Item", (0, 1): "Cost", (1, 0): "Vaccines", (1, 1): "120"}.items():
        table.cell(row, column).text = value
    textbox(costs, "Prices in USD", top=4)
    return save(deck, tmp_path)


# ------------------------------------------------------------------------------------------------------ opening
def test_open_deck_returns_a_presentation(tmp_path):
    deck = open_deck(reading_deck(tmp_path))
    assert len(deck.slides) == 3


def test_open_deck_reports_a_missing_file(tmp_path):
    target = tmp_path / "gone.pptx"
    for function in (open_deck, inspect_deck, deck_text):
        with pytest.raises(DocumentError) as raised:
            function(target)
        assert str(raised.value) == f"presentation not found: {target}"


def make_folder(path):
    path.mkdir()


def make_empty(path):
    path.write_bytes(b"")


def make_text(path):
    path.write_text("not a deck\n", encoding="utf-8")


def make_corrupt_zip(path):
    path.write_bytes(b"PK\x03\x04 this archive is cut short")


def make_docx(path):
    docx.Document().save(str(path))


@pytest.mark.parametrize("make", [make_folder, make_empty, make_text, make_corrupt_zip, make_docx])
def test_an_unreadable_file_is_one_error(tmp_path, make):
    target = tmp_path / "broken.pptx"
    make(target)
    for function in (open_deck, inspect_deck, deck_text):
        with pytest.raises(DocumentError) as raised:
            function(target)
        assert str(raised.value) == f"{target} cannot be read as a PowerPoint presentation"


# ---------------------------------------------------------------------------------------------------- inspecting
def test_inspect_reports_the_deck_and_one_entry_per_slide(tmp_path):
    info = inspect_deck(reading_deck(tmp_path))
    assert info["title"] == "Clinic Plan"
    assert info["author"] == "Jane Doe"
    assert info["size"] == "4:3"
    assert info["slides"] == [
        {"number": 1, "title": "Harbor Vet Clinic Plan", "words": 6, "pictures": 0, "tables": 0, "notes": 0},
        {"number": 2, "title": "Scope", "words": 6, "pictures": 1, "tables": 0, "notes": 6},
        {"number": 3, "title": "Costs", "words": 8, "pictures": 0, "tables": 1, "notes": 0},
    ]
    assert info["pictures"] == 1
    assert info["tables"] == 1
    assert info["dense"] == []
    assert info["problems"] == []


def test_title_falls_back_to_the_first_slide_then_to_nothing(tmp_path):
    deck = new_deck()
    assert inspect_deck(save(deck, tmp_path, "empty.pptx"))["title"] == ""
    add(deck, TITLE_ONLY, "Vaccination plan")
    info = inspect_deck(save(deck, tmp_path))
    assert info["title"] == "Vaccination plan"
    assert info["author"] == ""
    assert info["slides"][0]["notes"] == 0


@pytest.mark.parametrize("size, expected", [("16:9", "16:9"), ("4:3", "4:3"), ((10, 5), "10.00 x 5.00 in"),
                                           ((8.5, 11), "8.50 x 11.00 in")])
def test_size_is_a_ratio_or_inches(tmp_path, size, expected):
    assert inspect_deck(save(new_deck(size), tmp_path))["size"] == expected


def test_group_shapes_are_read_recursively(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Team")
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(Inches(1), Inches(2), Inches(3), Inches(1)).text_frame.text = "Front desk lead"
    group.shapes.add_picture(image(tmp_path), Inches(1), Inches(4), width=Inches(1))
    target = save(deck, tmp_path)
    entry = inspect_deck(target)["slides"][0]
    assert (entry["words"], entry["pictures"]) == (4, 1)
    assert deck_text(target) == "## Slide 1: Team\nFront desk lead\n"


def test_a_slide_over_80_words_is_dense_but_not_a_problem(tmp_path):
    deck = new_deck()
    add(deck, TITLE_ONLY, "Short")
    long_slide = add(deck, TITLE_CONTENT, "Long")
    long_slide.placeholders[1].text_frame.text = " ".join(["word"] * 89)
    exactly = add(deck, TITLE_CONTENT, "Limit")
    exactly.placeholders[1].text_frame.text = " ".join(["word"] * 79)
    info = inspect_deck(save(deck, tmp_path))
    assert [slide["words"] for slide in info["slides"]] == [1, 90, 80]
    assert info["dense"] == ["slide 2 'Long': 90 words"]
    assert info["problems"] == []


def test_the_words_of_a_table_do_not_make_a_slide_dense(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Requirements")
    table = slide.shapes.add_table(10, 2, Inches(1), Inches(2), Inches(8), Inches(4)).table
    for row in table.rows:
        for cell in row.cells:
            cell.text_frame.text = "five words in every cell"
    info = inspect_deck(save(deck, tmp_path))
    assert info["slides"][0]["words"] == 101 and info["dense"] == [] and info["problems"] == []


def test_notes_are_counted_apart_and_footers_are_left_out(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Hours")
    for placeholder in slide.slide_layout.placeholders:
        if placeholder.placeholder_format.type in (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER):
            slide.shapes.clone_placeholder(placeholder)
    for shape in slide.placeholders:
        if shape.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
            shape.text_frame.text = "Harbor Vet Clinic"
        elif shape.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
            shape.text_frame.text = "1"
    slide.notes_slide.notes_text_frame.text = "Open at eight"
    target = save(deck, tmp_path)
    entry = inspect_deck(target)["slides"][0]
    assert (entry["words"], entry["notes"]) == (1, 3)
    assert deck_text(target) == "## Slide 1: Hours\n\nNotes: Open at eight\n"


# ------------------------------------------------------------------------------------------------------ problems
def test_a_slide_without_a_title_is_a_problem(tmp_path):
    deck = new_deck()
    add(deck, TITLE_ONLY, "Plan")
    blank = add(deck, BLANK)
    textbox(blank, "Loose text")
    add(deck, TITLE_ONLY, "")
    info = inspect_deck(save(deck, tmp_path))
    assert info["problems"] == ["slide 2: no title", "slide 3: no title"]
    assert [slide["title"] for slide in info["slides"]] == ["Plan", "", ""]


def test_a_shape_beyond_the_slide_is_a_problem_with_a_tolerance(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Plan")
    textbox(slide, "Too wide", left=9, width=2, name="Wide box")
    textbox(slide, "Too low", top=7, height=1, name="Low box")
    textbox(slide, "Left of it", left=-0.5, name="Left box")
    textbox(slide, "Above it", top=-0.5, name="Top box")
    inside = textbox(slide, "Just inside", left=6, width=4, top=3, name="Edge box")
    inside.left = Emu(int(Inches(6)) + 9144)        # right edge 0.01 in over the border: within the tolerance
    info = inspect_deck(save(deck, tmp_path))
    assert info["problems"] == [f"slide 1 'Plan': a shape extends beyond the slide ({name})"
                                for name in ("Top box", "Left box", "Wide box", "Low box")]   # reading order


def test_an_empty_placeholder_is_a_problem_but_footers_and_filled_ones_are_not(tmp_path):
    deck = new_deck()
    empty = add(deck, TITLE_CONTENT, "Plan")
    name = empty.placeholders[1].name
    subtitle = add(deck, TITLE_SLIDE, "Cover")
    for placeholder in subtitle.slide_layout.placeholders:
        if placeholder.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
            subtitle.shapes.clone_placeholder(placeholder)          # an empty slide number is not a problem
    subtitle.placeholders[1].text_frame.text = "Jane Doe"
    pictured = add(deck, PICTURE_CAPTION, "Logo")
    pictured.placeholders[1].insert_picture(image(tmp_path))
    pictured.placeholders[2].text_frame.text = "Our sign"
    info = inspect_deck(save(deck, tmp_path))
    assert info["problems"] == [f"slide 1 'Plan': an empty placeholder is left ({name})"]
    assert info["slides"][2]["pictures"] == 1


def test_text_below_10_pt_reports_the_smallest_size_once_per_slide(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Fine print")
    first = textbox(slide, "Nine and a half", top=2)
    first.text_frame.paragraphs[0].runs[0].font.size = Pt(9.5)
    second = textbox(slide, "Eight", top=3)
    second.text_frame.paragraphs[0].runs[0].font.size = Pt(8)
    textbox(slide, "Exactly ten", top=4).text_frame.paragraphs[0].runs[0].font.size = Pt(10)
    textbox(slide, "No explicit size", top=5)
    paragraph = add(deck, TITLE_ONLY, "Paragraph size")
    box = textbox(paragraph, "Small by default", top=2)
    properties = box.text_frame.paragraphs[0]._p.get_or_add_pPr()
    properties.append(properties.makeelement(qn("a:defRPr"), {"sz": "700"}))
    cell = add(deck, TITLE_ONLY, "Table")
    table = cell.shapes.add_table(1, 1, Inches(1), Inches(2), Inches(3), Inches(1)).table
    table.cell(0, 0).text = "tiny"
    table.cell(0, 0).text_frame.paragraphs[0].runs[0].font.size = Pt(6.5)
    clean = add(deck, TITLE_ONLY, "Clean")
    textbox(clean, "Ten point", top=2).text_frame.paragraphs[0].runs[0].font.size = Pt(12)
    info = inspect_deck(save(deck, tmp_path))
    assert info["problems"] == ["slide 1 'Fine print': text below 10 pt (8 pt)",
                                "slide 2 'Paragraph size': text below 10 pt (7 pt)",
                                "slide 3 'Table': text below 10 pt (6.5 pt)"]


def test_problems_come_in_slide_order_and_an_untitled_slide_leaves_the_title_out(tmp_path):
    deck = new_deck()
    slide = add(deck, BLANK)
    textbox(slide, "Wide", left=9, width=3, name="Banner").text_frame.paragraphs[0].runs[0].font.size = Pt(9)
    info = inspect_deck(save(deck, tmp_path))
    assert info["problems"] == ["slide 1: no title", "slide 1: a shape extends beyond the slide (Banner)",
                                "slide 1: text below 10 pt (9 pt)"]


# ---------------------------------------------------------------------------------------------------- plain text
def test_deck_text_reads_the_deck_in_reading_order(tmp_path):
    target = reading_deck(tmp_path)
    assert deck_text(target) == (
        "## Slide 1: Harbor Vet Clinic Plan\n"
        "Jane Doe\n"
        "\n"
        "## Slide 2: Scope\n"
        "- Intake desk\n"
        "  - Check in\n"
        "- Triage\n"
        "\n"
        "Notes: Mention the pilot.\n"
        "Ask about staffing.\n"
        "\n"
        "## Slide 3: Costs\n"
        "Item | Cost\n"
        "Vaccines | 120\n"
        "\n"
        "Prices in USD\n"
    )


def test_deck_text_orders_shapes_top_to_bottom_then_left_to_right(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Order")
    textbox(slide, "bottom", top=5)
    textbox(slide, "right", left=5, top=2.02)
    textbox(slide, "left", left=1, top=2.0)
    textbox(slide, "middle", top=3.5)
    assert deck_text(save(deck, tmp_path)) == "## Slide 1: Order\nleft\nright\nmiddle\nbottom\n"


def test_deck_text_levels_bullets_numbers_and_empty_paragraphs(tmp_path):
    deck = new_deck()
    slide = add(deck, BLANK)
    frame = textbox(slide, "plain", name="Body").text_frame
    numbered = frame.add_paragraph()
    numbered.text = "numbered"
    bullet(numbered, "a:buAutoNum")
    frame.add_paragraph()
    deep = frame.add_paragraph()
    deep.text, deep.level = "deep", 2
    assert deck_text(save(deck, tmp_path)) == "## Slide 1\nplain\n- numbered\n    - deep\n"


def test_deck_text_table_cells_lose_their_line_breaks(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Grid")
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(6), Inches(1)).table
    table.cell(0, 0).text = "A"
    table.cell(0, 1).text = "B"
    table.cell(1, 0).text = "two\nlines"
    table.cell(1, 1).text = "x\vy"
    assert deck_text(save(deck, tmp_path)) == "## Slide 1: Grid\nA | B\ntwo lines | x y\n"


# ---------------------------------------------------------------- decks made in PowerPoint, found in review
def test_a_placeholder_that_holds_a_chart_is_not_empty(tmp_path):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    deck = new_deck()
    slide = add(deck, TITLE_CONTENT, "Visits")
    data = CategoryChartData()
    data.categories = ["Jan", "Feb"]
    data.add_series("Visits", (10, 12))
    body = slide.placeholders[1]
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, body.left, body.top, body.width, body.height, data)
    mark = chart._element.makeelement(qn("p:ph"), {"idx": "1"})       # as PowerPoint stores a chart put in the placeholder
    chart._element.xpath("./p:nvGraphicFramePr/p:nvPr")[0].append(mark)
    body._element.getparent().remove(body._element)
    info = inspect_deck(save(deck, tmp_path))
    assert Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes[1].is_placeholder
    assert info["problems"] == []


def test_a_shape_of_a_kind_that_cannot_be_told_is_read_without_failing(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Odd")
    box = textbox(slide, "Still read")
    box._element.nvSpPr.cNvSpPr.attrib.pop("txBox")
    box._element.spPr.remove(box._element.spPr.find(qn("a:prstGeom")))
    target = save(deck, tmp_path)
    assert inspect_deck(target)["slides"][0]["words"] == 3
    assert deck_text(target) == "## Slide 1: Odd\nStill read\n"


def test_a_line_break_inside_a_paragraph_is_read_as_a_space(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_ONLY, "Breaks")
    paragraph = textbox(slide, "placeholder").text_frame.paragraphs[0]
    paragraph.text = "first line\vsecond line"
    slide.notes_slide.notes_text_frame.text = "say this\vthen that"
    assert deck_text(save(deck, tmp_path)) == "## Slide 1: Breaks\nfirst line second line\n\nNotes: say this then that\n"


def test_text_in_a_content_placeholder_is_a_list_item_unless_its_bullet_is_removed(tmp_path):
    deck = new_deck()
    slide = add(deck, TITLE_CONTENT, "Points")
    frame = slide.placeholders[1].text_frame
    frame.text = "inherits its bullet"
    plain = frame.add_paragraph()
    plain.text = "no bullet"
    plain._p.get_or_add_pPr().append(plain._p.makeelement(qn("a:buNone"), {}))
    assert deck_text(save(deck, tmp_path)) == "## Slide 1: Points\n- inherits its bullet\nno bullet\n"
