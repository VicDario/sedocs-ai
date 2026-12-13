"""Build a PowerPoint deck from a deck spec and the project model.

A deck spec is a YAML mapping with `deck` (the cover data), `slides` and, optionally, `model` and `profile`.
The slides are drawn at fixed positions on the plain layouts of the default presentation, so the result does
not depend on a template; colours and font come from the profile.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from .document import INLINE, BuildError, _Builder
from .svg import drawn_width

SIZES = {"16:9": (13.333, 7.5), "4:3": (10.0, 7.5)}        # inches
MARGIN = 0.6                    # left and right of every slide, inches
TITLE_TOP, TITLE_H = 0.35, 0.95
BODY_TOP = 1.6                  # the body starts under the title and its rule
FOOTER_H = 0.3
BODY_BOTTOM_GAP = 0.75          # from the bottom of the body to the bottom of the slide
LINE = 1.2                      # line height, in font sizes
PARAGRAPH_GAP = 0.45            # space after a paragraph, in font sizes
SAFETY = 1.06                   # measured widths are for Arial; other fonts and bold run a little wider
SLIDE_KEYS = ("title", "text", "bullets", "numbered", "notes")
LAYOUT_COVER, LAYOUT_CONTENT, LAYOUT_TITLE_ONLY = 0, 1, 5


@dataclass
class DeckReport:
    output: Path
    slides: int = 0
    figures: int = 0
    tables: int = 0
    warnings: list[str] = field(default_factory=list)


class _Source(_Builder):
    """The document builder as the source of a deck: its model, profile, language and cover data."""
    KIND = "deck"
    REQUIRED = ("title", "responsible", "date")

    def __init__(self, spec: dict, base_dir: Path, output: Path):
        super().__init__({key: spec[key] for key in ("deck", "model", "profile") if key in spec}, base_dir, output)


def _plain(text: str) -> str:
    """Text without its bold and italic marks."""
    return "".join(part[2:-2] if part.startswith("**") else part[1:-1] if part.startswith("*") and len(part) > 2 else part
                   for part in INLINE.split(text))


def _line_count(text: str, size: float, width_pt: float) -> int:
    """Lines a text takes at a font size in a column of that width, wrapping at spaces."""
    lines, current = 1, 0.0
    space = drawn_width(" ", size) * SAFETY
    for word in _plain(text).split():
        width = drawn_width(word, size) * SAFETY
        if current and current + space + width > width_pt:
            lines, current = lines + 1, width
        else:
            current += (space if current else 0.0) + width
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
            self._slide(entry)
        properties = self.prs.core_properties
        properties.title = self.meta["title"]
        properties.author = ", ".join(name for name, _ in self.meta["people"])
        properties.last_modified_by = properties.author
        properties.comments = ""
        try:
            self.report.output.parent.mkdir(parents=True, exist_ok=True)
            self.prs.save(str(self.report.output))
        except OSError as exc:
            raise BuildError(f"cannot write {self.report.output}: {exc.strerror or exc}") from exc
        self.report.slides = len(self.prs.slides)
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
        if not heading or not isinstance(heading, (str, int, float)):
            raise self._fail("a slide needs 'title', or 'section' for a divider")
        self.where += f" '{heading}'"
        if "section" in entry:
            if set(entry) - {"section", "notes"}:
                raise self._fail("a divider takes only 'section' and 'notes'")
            slide = self._divider(str(heading))
        else:
            unknown = sorted(str(key) for key in set(entry) - set(SLIDE_KEYS))
            if unknown:
                raise self._fail(f"unknown key(s) {', '.join(unknown)} (known: {', '.join(SLIDE_KEYS)}, section)")
            slide = self._content(str(heading), entry)
        notes = entry.get("notes")
        if notes:
            slide.notes_slide.notes_text_frame.text = "\n".join(str(n) for n in notes) if isinstance(notes, list) else str(notes)

    def _divider(self, heading: str):
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[LAYOUT_TITLE_ONLY])
        self._bar(slide, "Background", 0, 0, self.width, self.height, behind=True)
        self._title(slide, heading, 36, 0, self.height, color="header_text", anchor=MSO_ANCHOR.MIDDLE)
        return slide

    def _content(self, heading: str, entry: dict):
        items = self._items(entry)
        if not items:
            raise self._fail("the slide has no content: give it 'text', 'bullets' or 'numbered'")
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[LAYOUT_CONTENT])
        self._title(slide, heading, 28, TITLE_TOP, TITLE_H)
        self._bar(slide, "Rule", MARGIN, TITLE_TOP + TITLE_H + 0.08, 1.2, 0.05)
        self._body(slide.placeholders[1], items, MARGIN, BODY_TOP, self.width - 2 * MARGIN, self.height - BODY_TOP - BODY_BOTTOM_GAP)
        self._footer(slide)
        return slide

    def _footer(self, slide) -> None:
        top = self.height - 0.2 - FOOTER_H
        _, frame = self._box(slide, "Footer", MARGIN, top, self.width - 2 * MARGIN - 1.0, FOOTER_H, MSO_ANCHOR.MIDDLE)
        self._line(frame, _plain(self.meta["title"]), 10, "muted", first=True)
        _, frame = self._box(slide, "Slide number", self.width - MARGIN - 0.9, top, 0.9, FOOTER_H, MSO_ANCHOR.MIDDLE)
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

    # ------------------------------------------------------------------ text
    def _items(self, entry: dict) -> list[tuple[int, str, str]]:
        """The body of a slide as (level, text, mark) with mark 'none', 'bullet' or 'number'."""
        items: list[tuple[int, str, str]] = []
        text = entry.get("text")
        for paragraph in (text if isinstance(text, list) else [text] if text else []):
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
                    items += [(1, str(child), "bullet") for child in children]
                elif isinstance(item, (str, int, float)) and not isinstance(item, bool):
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
        spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return "document"
    return "deck" if isinstance(spec, dict) and "slides" in spec else "document"


def load_deck_spec(path: str | Path) -> tuple[dict, Path]:
    path = Path(path)
    try:
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BuildError(f"deck spec not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise BuildError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(spec, dict):
        raise BuildError(f"{path} must contain a YAML mapping")
    if "sections" in spec and "slides" in spec:
        raise BuildError(f"{path} has both 'sections' and 'slides': a spec is a document or a deck")
    unknown = set(spec) - {"deck", "profile", "model", "slides"}
    if unknown:
        raise BuildError(f"{path}: unknown top-level key(s) {', '.join(sorted(unknown))}")
    return spec, path.resolve().parent


def build_deck(spec_path: str | Path, output: str | Path | None = None) -> DeckReport:
    spec, base_dir = load_deck_spec(spec_path)
    target = Path(output) if output else base_dir / "out" / (Path(spec_path).stem + ".pptx")
    return _Deck(spec, base_dir, target.resolve()).build()
