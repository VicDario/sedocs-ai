"""Build a PowerPoint deck from a deck spec and the project model.

A deck spec is a YAML mapping with `deck` (the cover data), `slides` and, optionally, `model` and `profile`.
The slides are drawn at fixed positions on the plain layouts of the default presentation, so the result does
not depend on a template; colours and font come from the profile.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import docx
import yaml
from PIL import Image, UnidentifiedImageError
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from . import citations
from .citations import is_text as _is_text
from .document import INLINE, MODEL_BLOCKS, BuildError, _Builder, refuse_unwritable
from .raster import RenderError
from .svg import CHAR_W, CHAR_W_BOLD, drawn_width
from .usecase import DiagramError
from .yamlfile import parse, why_unreadable

SIZES = {"16:9": (13.333, 7.5), "4:3": (10.0, 7.5)}        # inches
MARGIN = 0.6                    # left and right of every slide, inches
TITLE_TOP, TITLE_H = 0.35, 0.95
BODY_TOP = 1.6                  # the body starts under the title and its rule
FOOTER_H = 0.3
BODY_BOTTOM_GAP = 0.75          # from the bottom of the body to the bottom of the slide
LINE = 1.2                      # line height, in font sizes
PARAGRAPH_GAP = 0.45            # space after a paragraph, in font sizes
SAFETY = 1.06                   # measured widths are for Arial; other fonts and bold run a little wider
CELL_PAD_X, CELL_PAD_Y = 0.08, 0.04     # inside every table cell, inches
CAPTION_H = 0.4                 # under a figure, when it has a caption
NOTE_H = 0.35                   # under a table, for the line that explains it
TEXT_SHARE = 0.36               # of the body, for the text that goes left of a figure
COLUMN_GAP = 0.4
PICTURES = ("PNG", "JPEG", "GIF", "BMP", "TIFF")
PLAIN_TABLE_STYLE = "{5940675A-B579-460E-94D1-54222C63F5DA}"    # no style, table grid: every colour is set here
TABLE_BLOCKS = ("table",) + MODEL_BLOCKS
SLIDE_KEYS = ("title", "text", "bullets", "numbered", "figure") + TABLE_BLOCKS + ("notes",)
LAYOUT_COVER, LAYOUT_CONTENT, LAYOUT_TITLE_ONLY = 0, 1, 5


@dataclass
class DeckReport:
    output: Path
    slides: int = 0
    figures: int = 0
    tables: int = 0
    warnings: list[str] = field(default_factory=list)


class _Source(_Builder):
    """The document builder as the source of a deck: its model, profile, language, cover data, diagrams and
    table blocks. A table block records its tables here instead of writing them into a Word document."""
    KIND = "deck"
    REQUIRED = ("title", "responsible", "date")
    COVER_TEXT = _Builder.COVER_TEXT + ("subtitle",)

    def __init__(self, spec: dict, base_dir: Path, output: Path):
        super().__init__({key: spec[key] for key in ("deck", "model", "profile") if key in spec}, base_dir, output)
        self.doc = docx.Document()      # takes the paragraphs a block writes around its tables; never saved
        self.usable = Inches(10)        # only the proportions of the column widths are read
        self.tables: list[dict] = []
        self._title = ""

    def _captioned(self, kind: str, title: str, source, draw) -> None:
        self._title = title
        draw(keep_with_caption=False)

    def _about_table(self) -> str:
        return ""                       # the slide names the table

    def _table(self, columns: list[str], rows: list[list], widths=None, center=(), label_cols=()) -> None:
        columns = [str(c) for c in columns]
        rows = [[("" if cell is None else str(cell)) for cell in row] for row in rows]
        for row in rows:
            if len(row) != len(columns):
                raise BuildError(f"a row has {len(row)} cells for {len(columns)} columns")   # the slide is named around it
        shares = self._widths(columns, rows, widths)
        self.tables.append({"title": self._title, "columns": columns, "rows": rows, "center": tuple(center),
                            "label_cols": tuple(label_cols), "shares": [share / sum(shares) for share in shares]})


def _plain(text: str) -> str:
    """Text without its bold and italic marks."""
    return "".join(part[2:-2] if part.startswith("**") else part[1:-1] if part.startswith("*") and len(part) > 2 else part
                   for part in INLINE.split(text))


def _line_count(text: str, size: float, width_pt: float, bold: bool = False) -> int:
    """Lines a text takes at a font size in a column of that width, wrapping at spaces."""
    lines, current = 1, 0.0
    wider = SAFETY * (CHAR_W_BOLD / CHAR_W if bold else 1.0)
    space = drawn_width(" ", size) * wider
    for word in _plain(text).split():
        width = drawn_width(word, size) * wider
        if current and current + space + width > width_pt:
            lines, current = lines + 1, 0.0
        current += (space if current else 0.0) + width
        if current > width_pt > 0:              # a word longer than the line is broken where the line ends
            more = math.ceil(current / width_pt) - 1
            lines, current = lines + more, current - more * width_pt
    return lines


class _Deck:
    def __init__(self, spec: dict, base_dir: Path, output: Path):
        if output.suffix.lower() != ".pptx":
            raise BuildError(f"a deck is written as a .pptx file, not '{output.suffix or output.name}'")
        self.source = _Source(spec, base_dir, output)
        self.meta, self.profile, self.colors = self.source.meta, self.source.profile, self.source.colors
        self.subtitle = str((spec.get("deck") or {}).get("subtitle") or "")
        self.font = str(self.profile["fonts"]["body"])
        self.sizes = self.profile["slides"]
        self.width, self.height = SIZES[self.sizes["size"]]
        self.body = (MARGIN, BODY_TOP, self.width - 2 * MARGIN, self.height - BODY_TOP - BODY_BOTTOM_GAP)
        self.entries = spec.get("slides")
        if not isinstance(self.entries, list):
            raise BuildError("'slides' must be a list of slides" if self.entries else "the deck has no 'slides'")
        if not self.entries:
            raise BuildError("the deck has no 'slides'")
        self.report = DeckReport(output)

    # ------------------------------------------------------------------ the deck
    def build(self) -> DeckReport:
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(self.width), Inches(self.height)
        self._cover()
        for entry in self.entries:
            self.where = f"slide {len(self.prs.slides) + 1}"
            try:
                self._slide(entry)
            except (TypeError, ValueError, ArithmeticError) as exc:     # a value of a kind no check foresaw
                raise self._fail(f"a value has the wrong type ({exc})") from exc
        properties = self.prs.core_properties
        properties.title = self.meta["title"][:255]         # a property holds 255 characters; the cover shows the whole title
        properties.author = ", ".join(name for name, _ in self.meta["people"])[:255]
        properties.last_modified_by = properties.author
        properties.comments = ""
        try:
            self.report.output.parent.mkdir(parents=True, exist_ok=True)
            self.prs.save(str(self.report.output))
        except OSError as exc:
            raise BuildError(f"cannot write {self.report.output}: {exc.strerror or exc}") from exc
        self.report.slides = len(self.prs.slides)
        self.report.figures, self.report.tables = self.source.counters["figure"], self.source.counters["table"]
        return self.report

    def _fail(self, message: str) -> BuildError:
        return BuildError(f"{self.where}: {message}")

    # ------------------------------------------------------------------ drawing
    def _color(self, key: str) -> RGBColor:
        return RGBColor.from_string(str(self.colors[key]))

    def _place(self, shape, left: float, top: float, width: float, height: float) -> None:
        shape.left, shape.top, shape.width, shape.height = Inches(left), Inches(top), Inches(width), Inches(height)

    def _frame(self, shape, anchor=MSO_ANCHOR.TOP):
        frame = shape.text_frame
        frame.word_wrap, frame.auto_size, frame.vertical_anchor = True, MSO_AUTO_SIZE.NONE, anchor
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        return frame

    def _runs(self, paragraph, text: str, size: float, color: str = "accent", bold: bool = False) -> None:
        """Write text with its **bold** and *italic* marks into a paragraph."""
        for part in INLINE.split(str(text)):
            if not part:
                continue
            if part.startswith("{cite:"):
                raise self._fail("citations are not supported in a deck; write the reference as text")
            strong = part.startswith("**")
            italic = not strong and part.startswith("*") and len(part) > 2
            run = paragraph.add_run()
            run.text = part[2:-2] if strong else part[1:-1] if italic else part
            run.font.name, run.font.size, run.font.bold, run.font.italic = self.font, Pt(size), bold or strong, italic
            run.font.color.rgb = self._color(color)

    def _line(self, frame, text: str, size: float, color: str = "accent", bold: bool = False, first: bool = False,
              align=PP_ALIGN.LEFT, after: float = 0.0):
        paragraph = frame.paragraphs[0] if first else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.space_after = Pt(after)
        self._runs(paragraph, text, size, color, bold)
        return paragraph

    def _box(self, slide, name: str, left: float, top: float, width: float, height: float, anchor=MSO_ANCHOR.TOP):
        shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
        shape.name = name
        return shape, self._frame(shape, anchor)

    def _bar(self, slide, name: str, left: float, top: float, width: float, height: float, behind: bool = False):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
        shape.name = name
        shape.fill.solid()
        shape.fill.fore_color.rgb = self._color("accent")
        shape.line.fill.background()
        shape.shadow.inherit = False
        if behind:                              # under the title, which the layout placed first
            tree = shape._element.getparent()
            tree.remove(shape._element)
            tree.insert(2, shape._element)
        return shape

    def _title(self, slide, text: str, size: float, top: float, height: float, color: str = "accent",
               anchor=MSO_ANCHOR.BOTTOM):
        title = slide.shapes.title
        self._place(title, MARGIN, top, self.width - 2 * MARGIN, height)
        while size > 20 and _line_count(text, size, (self.width - 2 * MARGIN) * 72, bold=True) > 2:
            size -= 2                           # a long title is set smaller rather than pushed off the slide
        frame = self._frame(title, anchor)
        self._line(frame, text, size, color, bold=True, first=True)
        return title

    @staticmethod
    def _drop(shape) -> None:
        shape._element.getparent().remove(shape._element)

    # ------------------------------------------------------------------ slides
    def _cover(self) -> None:
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[LAYOUT_COVER])
        self.where = "slide 1"
        left, wide = MARGIN + 0.35, self.width - 2 * MARGIN - 0.35
        self._bar(slide, "Accent", 0, 0, 0.3, self.height)
        self._title(slide, self.meta["title"], 40, 1.6, 1.5)
        self._place(slide.shapes.title, left, 1.6, wide, 1.5)
        subtitle = slide.placeholders[1]
        if self.subtitle:
            self._place(subtitle, left, 3.25, wide, 0.7)
            self._line(self._frame(subtitle), self.subtitle, 22, "muted", first=True)
        else:
            self._drop(subtitle)
        lines = [(self.meta["project"], 18, "accent", True, 0.0), (self.meta["organization"], 18, "accent", False, 14.0)]
        lines += [(f"{name} ({role})" if role else name, 16, "accent", False, 0.0) for name, role in self.meta["people"]]
        lines.append((self.meta["date"], 16, "muted", False, 0.0))
        lines = [line for line in lines if line[0]]
        if lines and lines[0][0] == self.meta["title"]:     # a deck titled after its project names it once
            lines = lines[1:]
        _, frame = self._box(slide, "Cover details", left, 4.3, wide, self.height - 4.3 - 0.6)
        for index, (text, size, color, bold, after) in enumerate(lines):
            paragraph = self._line(frame, text, size, color, bold, first=index == 0, after=after)
            if text == self.meta["date"] and index:
                paragraph.space_before = Pt(10)

    def _slide(self, entry) -> None:
        if not isinstance(entry, dict):
            raise self._fail(f"a slide is a mapping, found {entry!r}")
        heading = entry.get("section") if "section" in entry else entry.get("title")
        if not heading or not _is_text(heading):
            raise self._fail("a slide needs 'title', or 'section' for a divider")
        self.where += f" '{heading}'"
        notes = entry.get("notes") or []
        notes = notes if isinstance(notes, list) else [notes]
        if not all(_is_text(note) for note in notes):
            raise self._fail("'notes' is text or a list of paragraphs")
        if "section" in entry:
            if set(entry) - {"section", "notes"}:
                raise self._fail("a divider takes only 'section' and 'notes'")
            slide = self._divider(str(heading))
        else:
            unknown = sorted(str(key) for key in set(entry) - set(SLIDE_KEYS))
            if unknown:
                raise self._fail(f"unknown key(s) {', '.join(unknown)} (known: {', '.join(SLIDE_KEYS)}, section)")
            slide = self._content(str(heading), entry)
        if notes:
            slide.notes_slide.notes_text_frame.text = "\n".join(str(note) for note in notes)

    def _divider(self, heading: str):
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[LAYOUT_TITLE_ONLY])
        self._bar(slide, "Background", 0, 0, self.width, self.height, behind=True)
        self._title(slide, heading, 36, 0, self.height, color="header_text", anchor=MSO_ANCHOR.MIDDLE)
        return slide

    def _content(self, heading: str, entry: dict):
        items = self._items(entry)
        blocks = [key for key in entry if key in TABLE_BLOCKS]
        if blocks and "figure" in entry:
            raise self._fail("a slide holds one figure or one table, not both")
        if len(blocks) > 1:
            raise self._fail(f"a slide holds one table, found {', '.join(blocks)}")
        if blocks:
            if items:
                raise self._fail("a slide with a table holds only the table; put the text on the slide before it")
            return self._table_slides(heading, blocks[0], entry[blocks[0]])
        if "figure" in entry:
            return self._figure_slide(heading, entry["figure"], items)
        if not items:
            raise self._fail("the slide has no content: give it text, a list, a figure or a table")
        slide = self._new_slide(heading, LAYOUT_CONTENT)
        self._body(slide.placeholders[1], items, *self.body)
        return slide

    def _new_slide(self, heading: str, layout: int):
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[layout])
        self._title(slide, heading, 28, TITLE_TOP, TITLE_H)
        self._bar(slide, "Rule", MARGIN, TITLE_TOP + TITLE_H + 0.08, 1.2, 0.05)
        self._footer(slide)
        return slide

    def _footer(self, slide) -> None:
        top = self.height - 0.2 - FOOTER_H
        box, frame = self._box(slide, "Footer", MARGIN, top, self.width - 2 * MARGIN - 1.0, FOOTER_H, MSO_ANCHOR.MIDDLE)
        self._as_placeholder(box, "ftr", 11)
        self._line(frame, _plain(self.meta["title"]), 10, "muted", first=True)
        box, frame = self._box(slide, "Slide number", self.width - MARGIN - 0.9, top, 0.9, FOOTER_H, MSO_ANCHOR.MIDDLE)
        self._as_placeholder(box, "sldNum", 12)
        paragraph = frame.paragraphs[0]
        paragraph.alignment = PP_ALIGN.RIGHT
        number = OxmlElement("a:fld")           # a field that PowerPoint fills with the number of the slide
        number.set("id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}")
        number.set("type", "slidenum")
        look = OxmlElement("a:rPr")
        look.set("lang", "en-US")
        look.set("sz", "1000")
        fill = OxmlElement("a:solidFill")
        color = OxmlElement("a:srgbClr")
        color.set("val", str(self.colors["muted"]))
        fill.append(color)
        look.append(fill)
        face = OxmlElement("a:latin")
        face.set("typeface", self.font)
        look.append(face)
        shown = OxmlElement("a:t")
        shown.text = str(len(self.prs.slides))
        number.append(look)
        number.append(shown)
        paragraph._p.append(number)

    @staticmethod
    def _as_placeholder(shape, kind: str, index: int) -> None:
        """Mark a text box as the footer or the slide number of its slide, so a reader can tell it from the content."""
        mark = OxmlElement("p:ph")
        mark.set("type", kind)
        mark.set("sz", "quarter")
        mark.set("idx", str(index))
        shape._element.nvSpPr.nvPr.append(mark)
        shape._element.nvSpPr.cNvSpPr.attrib.pop("txBox", None)

    # ------------------------------------------------------------------ figures
    def _figure_slide(self, heading: str, value, items):
        if isinstance(value, str):
            value = {"path": value}
        if not isinstance(value, dict) or not (value.get("path") or value.get("diagram")):
            raise self._fail("a figure needs 'path' or 'diagram'")
        unknown = sorted(str(key) for key in set(value) - {"path", "diagram", "caption"})
        if unknown:
            raise self._fail(f"unknown figure key(s) {', '.join(unknown)} (known: path, diagram, caption)")
        if value.get("path") and value.get("diagram"):
            raise self._fail("a figure takes 'path' or 'diagram', not both")
        caption = value.get("caption") or ""
        if not _is_text(caption):
            raise self._fail("the caption of a figure is text")
        if value.get("diagram"):
            image = self._diagram(value["diagram"], heading)
        else:
            image = self.source.base_dir / str(value["path"])
            try:
                found = image.is_file()
            except OSError:                     # a name the file system cannot hold
                found = False
            if not found:
                raise self._fail(f"file not found: {image}")
            image = image.resolve()
        try:
            with Image.open(image) as opened:
                (pixels_w, pixels_h), kind = opened.size, opened.format
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
            kind = None         # not a picture, cut short, or a header that claims a size no picture has
        if kind not in PICTURES:
            raise self._fail(f"{image.name} is not a picture PowerPoint can hold (use PNG or JPEG)")
        self.source.counters["figure"] += 1
        slide = self._new_slide(heading, LAYOUT_CONTENT if items else LAYOUT_TITLE_ONLY)
        left, top, width, height = self.body
        if items:                               # text left, figure right
            column = width * TEXT_SHARE
            self._body(slide.placeholders[1], items, left, top, column, height)
            left, width = left + column + COLUMN_GAP, width - column - COLUMN_GAP
        caption = str(caption)
        room = height - (CAPTION_H if caption else 0.0)
        scale = min(width / pixels_w, room / pixels_h)
        drawn_w, drawn_h = pixels_w * scale, pixels_h * scale
        x, y = left + (width - drawn_w) / 2, top if items else top + (room - drawn_h) / 2
        picture = slide.shapes.add_picture(str(image), Inches(x), Inches(y), Inches(drawn_w), Inches(drawn_h))
        picture.name = "Figure"
        described = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", _plain(caption or heading))   # XML holds no control characters
        picture._element.xpath(".//p:cNvPr")[0].set("descr", described)                     # read by screen readers
        if caption:
            _, frame = self._box(slide, "Caption", left, y + drawn_h + 0.08, width, CAPTION_H - 0.08)
            self._line(frame, caption, 12, "muted", first=True, align=PP_ALIGN.CENTER)
        return slide

    def _diagram(self, ref, heading: str) -> Path:
        """PNG of a diagram of the model, with its problems and warnings named by the slide."""
        source, named = self.source, f"figure '{heading}': "
        seen = len(source.report.warnings)
        try:
            image, _ = source._render_diagram(ref, heading)
        except (BuildError, DiagramError, RenderError) as exc:
            raise self._fail(str(exc).removeprefix(named)) from exc
        except (TypeError, ValueError) as exc:
            raise self._fail(f"a value has the wrong type ({exc})") from exc
        self.report.warnings += [f"{self.where}: {warning.removeprefix(named)}" for warning in source.report.warnings[seen:]]
        return image

    # ------------------------------------------------------------------ tables
    def _table_slides(self, heading: str, kind: str, value):
        """The slides of a table block: one table after another, each continued on as many slides as it needs."""
        source = self.source
        if kind == "table":
            if not isinstance(value, dict) or not value.get("columns") or not isinstance(value.get("rows"), list):
                raise self._fail("a table needs 'columns' and 'rows'")
            unknown = sorted(str(key) for key in set(value) - {"columns", "rows", "widths", "center"})
            if unknown:
                raise self._fail(f"unknown table key(s) {', '.join(unknown)} (known: columns, rows, widths, center)")
            if not isinstance(value["columns"], list) or not all(isinstance(row, list) for row in value["rows"]):
                raise self._fail("'columns' is a list of headings and every row is a list of cells")
            count, widths, center = len(value["columns"]), value.get("widths"), value.get("center") or []
            if widths is not None and not (isinstance(widths, list) and len(widths) == count
                                           and all(_is_share(w) for w in widths)):
                raise self._fail("'widths' is one positive number per column")
            if not isinstance(center, list) or not all(
                    isinstance(c, int) and not isinstance(c, bool) and 0 <= c < count for c in center):
                raise self._fail(f"'center' lists column numbers from 0 to {count - 1}")
        elif source.project is None:
            raise self._fail(f"block '{kind}' needs a project model; set 'model:' in the spec")
        source.tables, source._title, source._where = [], "", self.where
        seen = len(source.report.warnings)
        try:
            if kind == "table":
                source._check_cells(value["columns"], value["rows"])
                source._table(value["columns"], value["rows"], widths=value.get("widths"),
                              center=tuple(value.get("center") or ()))
            else:
                getattr(source, "_b_" + kind)(value)
        except (BuildError, DiagramError, RenderError, citations.CitationError) as exc:
            raise self._fail(str(exc)) from exc
        except (TypeError, ValueError, ArithmeticError) as exc:     # a value of the wrong kind, such as text for a width
            raise self._fail(f"a value has the wrong type ({exc})") from exc
        if not source.tables:                   # the document leaves the table out with a warning; a slide cannot be empty
            causes = [w.removeprefix(f"{self.where}: ").removesuffix("; no table was written") for w in source.report.warnings[seen:]]
            raise self._fail(causes[0] if causes else f"block '{kind}' has no table to show")
        note = source._label("raci_legend") if kind == "responsibility_matrix" else ""
        left, top, width, height = self.body
        room = height - (NOTE_H if note else 0.0)
        first = None
        for table in source.tables:
            title = str(table["title"]) if len(source.tables) > 1 and table["title"] else heading
            size, head, pages = self._paged(table, width, room)
            for number, page in enumerate(pages, 1):
                slide = self._new_slide(f"{title} ({number}/{len(pages)})" if len(pages) > 1 else title, LAYOUT_TITLE_ONLY)
                used = self._draw_table(slide, table, size, head, page, left, top, width)
                first = first or slide
            if note:
                _, frame = self._box(slide, "Table note", left, top + used + 0.08, width, NOTE_H - 0.08)
                self._line(frame, note, 11, "muted", first=True)
            source.counters["table"] += 1
        return first

    def _row_height(self, cells: list[str], widths: list[float], size: float, bold=()) -> float:
        """Height of a table row in inches: its tallest cell."""
        tallest = max(sum(_line_count(line, size, (width - 2 * CELL_PAD_X) * 72, bold=bold is True or index in bold)
                          for line in text.split("\n"))
                      for index, (text, width) in enumerate(zip(cells, widths)))
        return tallest * size * LINE / 72 + 2 * CELL_PAD_Y

    def _paged(self, table: dict, width: float, height: float) -> tuple[float, float, list[list[tuple[list[str], float]]]]:
        """Font size of a table, the height of its header, and its rows with their heights split into slides.
        The text shrinks before the table is split."""
        widths = [share * width for share in table["shares"]]
        has_header = any(table["columns"])
        size, smallest = float(self.sizes["table_font_size"]), float(self.sizes["min_table_font_size"])
        while True:
            head = self._row_height(table["columns"], widths, size, bold=True) if has_header else 0.0
            heights = [self._row_height(row, widths, size, table["label_cols"]) for row in table["rows"]]
            if head + sum(heights) <= height or size <= smallest:
                break
            size = max(smallest, size - 1)
        if any(head + tall > height for tall in heights):
            self.report.warnings.append(f"{self.where}: a row of the table is taller than the slide; shorten its text")
        pages, current, used = [], [], head
        for row, tall in zip(table["rows"], heights):
            if current and used + tall > height:
                pages.append(current)
                current, used = [], head
            current.append((row, tall))
            used += tall
        pages.append(current)
        return size, head, pages

    def _draw_table(self, slide, table: dict, size: float, head: float, page, left: float, top: float, width: float) -> float:
        """Draw one slide's share of a table and return its height in inches."""
        lines = ([(table["columns"], head, True)] if any(table["columns"]) else []) + [(row, tall, False) for row, tall in page]
        height = sum(tall for _, tall, _ in lines)
        frame = slide.shapes.add_table(len(lines), len(table["columns"]), Inches(left), Inches(top), Inches(width), Inches(height))
        frame.name = "Table"
        drawn = frame.table
        drawn.first_row, drawn.horz_banding = lines[0][2], False
        frame._element.graphic.graphicData.tbl.tblPr.find(qn("a:tableStyleId")).text = PLAIN_TABLE_STYLE
        widths = [int(Inches(width) * share) for share in table["shares"]]
        widths[-1] += Inches(width) - sum(widths)
        for grid, wide in zip(drawn._tbl.tblGrid.gridCol_lst, widths):
            grid.w = wide                       # not column.width: each of those sums every column again
        frame.width = sum(widths)
        for number, (cells, tall, header) in enumerate(lines):
            drawn.rows[number].height = Inches(tall)
            for index, text in enumerate(cells):
                label = not header and index in table["label_cols"]
                self._cell(drawn.cell(number, index), text, size, header, label, header or index in table["center"])
        return height

    def _cell(self, cell, text: str, size: float, header: bool, label: bool, centered: bool) -> None:
        cell.margin_left = cell.margin_right = Inches(CELL_PAD_X)
        cell.margin_top = cell.margin_bottom = Inches(CELL_PAD_Y)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.fill.solid()
        cell.fill.fore_color.rgb = (self._color("accent") if header else self._color("label_fill") if label
                                    else RGBColor(0xFF, 0xFF, 0xFF))
        properties = cell._tc.get_or_add_tcPr()
        for position, side in enumerate(("a:lnL", "a:lnR", "a:lnT", "a:lnB")):      # the four borders go before the fill
            line = OxmlElement(side)
            line.set("w", str(Pt(0.75)))
            fill = OxmlElement("a:solidFill")
            color = OxmlElement("a:srgbClr")
            color.set("val", str(self.colors["border"]))
            fill.append(color)
            line.append(fill)
            properties.insert(position, line)
        frame = cell.text_frame
        frame.word_wrap = True
        for number, line in enumerate(text.split("\n")):
            paragraph = self._line(frame, line, size, "header_text" if header else "accent", bold=header or label,
                                   first=number == 0, align=PP_ALIGN.CENTER if centered else PP_ALIGN.LEFT)
            if not line:                        # an empty cell keeps the size of the table, not the default one
                paragraph._p.get_or_add_endParaRPr().set("sz", str(int(size * 100)))

    # ------------------------------------------------------------------ text
    def _items(self, entry: dict) -> list[tuple[int, str, str]]:
        """The body of a slide as (level, text, mark) with mark 'none', 'bullet' or 'number'."""
        items: list[tuple[int, str, str]] = []
        text = entry.get("text")
        for paragraph in (text if isinstance(text, list) else [text] if text else []):
            if not _is_text(paragraph):
                raise self._fail("'text' is a paragraph or a list of paragraphs")
            items.append((0, str(paragraph), "none"))
        if entry.get("bullets") is not None and entry.get("numbered") is not None:
            raise self._fail("use 'bullets' or 'numbered', not both")
        for key, mark in (("bullets", "bullet"), ("numbered", "number")):
            listed = entry.get(key)
            if listed is None:
                continue
            if not isinstance(listed, list):
                raise self._fail(f"'{key}' must be a list")
            shape = "a list item is text, or one text with the list of its sub-items"
            for item in listed:
                if isinstance(item, dict):
                    if len(item) != 1 or not isinstance(next(iter(item.values())), list):
                        raise self._fail(f"{shape}, found {item!r}")
                    (head, children), = item.items()
                    items.append((0, str(head), mark))
                    for child in children:
                        if not _is_text(child):
                            raise self._fail(f"a list has one level of sub-items, found {child!r}")
                        items.append((1, str(child), "bullet"))
                elif _is_text(item):
                    items.append((0, str(item), mark))
                else:
                    raise self._fail(f"{shape}, found {item!r}")
        return items

    @staticmethod
    def _indent(level: int, mark: str) -> tuple[float, float]:
        """Left margin and hanging indent of a paragraph, in inches."""
        if mark == "none":
            return 0.0, 0.0
        return (0.85, 0.3) if level else (0.4, 0.4)

    def _fit(self, items, width: float, height: float) -> tuple[float, float]:
        """The largest allowed font size at which the items fit, and the height they need at it, in inches."""
        largest, smallest = float(self.sizes["font_size"]), float(self.sizes["min_font_size"])
        size, needed = largest, 0.0
        while True:
            needed = 0.0
            for level, text, mark in items:
                own = size - 2 if level else size
                lines = _line_count(text, own, (width - self._indent(level, mark)[0]) * 72)
                needed += (lines * LINE + PARAGRAPH_GAP) * own / 72
            if needed <= height or size <= smallest:
                return size, needed
            size = max(smallest, size - 2)

    def _body(self, shape, items, left: float, top: float, width: float, height: float) -> None:
        self._place(shape, left, top, width, height)
        frame = self._frame(shape)
        size, needed = self._fit(items, width, height)
        if needed > height:
            self.report.warnings.append(f"{self.where}: the text does not fit: it needs about {needed:.1f} in of height at "
                                        f"{size:g} pt and the slide has {height:.1f} in; shorten it or split the slide")
        for index, (level, text, mark) in enumerate(items):
            own = size - 2 if level else size
            paragraph = self._line(frame, text, own, first=index == 0, after=own * PARAGRAPH_GAP)
            paragraph.line_spacing = LINE - 0.1
            paragraph.level = level
            margin, hanging = self._indent(level, mark)
            properties = paragraph._p.get_or_add_pPr()
            properties.set("marL", str(Inches(margin)))
            properties.set("indent", str(-Inches(hanging)))
            for tag, values in {"none": [("a:buNone", {})],
                                "bullet": [("a:buFont", {"typeface": "Arial"}), ("a:buChar", {"char": "–" if level else "•"})],
                                "number": [("a:buFont", {"typeface": "+mj-lt"}), ("a:buAutoNum", {"type": "arabicPeriod"})]}[mark]:
                element = OxmlElement(tag)
                for name, value in values.items():
                    element.set(name, value)
                properties.insert_element_before(element, "a:tabLst", "a:defRPr", "a:extLst")


# ---------------------------------------------------------------------------------------------- loading
def spec_kind(path: str | Path) -> str:
    """'deck' for a spec with slides, 'document' otherwise; a file that cannot be read counts as a document spec."""
    try:
        spec = parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return "document"
    return "deck" if isinstance(spec, dict) and "slides" in spec else "document"


def _is_share(value) -> bool:
    """A column width: a positive number that is not beyond the largest number a computer holds."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:
        return False


def load_deck_spec(path: str | Path) -> tuple[dict, Path]:
    path = Path(path)
    try:
        spec = parse(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BuildError(f"deck spec not found: {path}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise BuildError(f"cannot read {path}: {why_unreadable(exc)}") from exc
    except yaml.YAMLError as exc:
        raise BuildError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(spec, dict):
        raise BuildError(f"{path} must contain a YAML mapping")
    if "sections" in spec and "slides" in spec:
        raise BuildError(f"{path} has both 'sections' and 'slides': a spec is a document or a deck")
    unknown = sorted(str(key) for key in set(spec) - {"deck", "profile", "model", "slides"})
    if unknown:
        raise BuildError(f"{path}: unknown top-level key(s) {', '.join(unknown)}")
    refuse_unwritable(spec, path)
    return spec, path.resolve().parent


def build_deck(spec_path: str | Path, output: str | Path | None = None) -> DeckReport:
    spec, base_dir = load_deck_spec(spec_path)
    target = Path(output) if output else base_dir / "out" / (Path(spec_path).stem + ".pptx")
    return _Deck(spec, base_dir, target.resolve()).build()
