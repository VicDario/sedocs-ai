"""Read a PowerPoint deck back and report its structure, its loose ends and its text."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.oxml.ns import qn
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.placeholder import PlaceholderPicture

from .docinfo import DocumentError, reading

EMU_PER_INCH = 914400
BEYOND_TOLERANCE = int(0.02 * EMU_PER_INCH)     # a shape may stick out of the slide by this much
SAME_LINE = int(0.1 * EMU_PER_INCH)             # shapes whose tops differ by less read left to right
DENSE_WORDS = 80
MIN_POINTS = 10

TITLES = (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)
FOOTERS = (PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER)


def open_deck(path: str | Path):
    """Open a PowerPoint deck; a missing file or one that is not a presentation is a DocumentError."""
    target = Path(str(path))
    if not target.exists():
        raise DocumentError(f"presentation not found: {target}")
    try:
        return Presentation(str(target))
    except Exception as exc:        # a corrupt package fails in several ways (zip, xml, wrong content type, a folder)
        raise DocumentError(f"{target} cannot be read as a PowerPoint presentation") from exc


# ------------------------------------------------------------------------------------------------------- shapes
def _placeholder_type(shape):
    return shape.placeholder_format.type if shape.is_placeholder else None


def _is_title(shape) -> bool:
    return _placeholder_type(shape) in TITLES


def _is_footer(shape) -> bool:
    return _placeholder_type(shape) in FOOTERS


def _kind(shape):
    """The type of a shape, or None for one the library cannot tell (it is then read as a plain shape)."""
    try:
        return shape.shape_type
    except NotImplementedError:
        return None


def _is_group(shape) -> bool:
    return _kind(shape) == MSO_SHAPE_TYPE.GROUP


def _is_picture(shape) -> bool:
    return isinstance(shape, PlaceholderPicture) or _kind(shape) == MSO_SHAPE_TYPE.PICTURE


def _is_table(shape) -> bool:
    return bool(getattr(shape, "has_table", False))


def _ordered(shapes) -> list:
    """Shapes top to bottom, and left to right within a line."""
    pending = sorted(shapes, key=lambda s: ((s.top or 0), (s.left or 0)))
    result: list = []
    line: list = []
    line_top = 0
    for shape in pending:
        top = shape.top or 0
        if line and top - line_top > SAME_LINE:
            result.extend(sorted(line, key=lambda s: s.left or 0))
            line = []
        if not line:
            line_top = top
        line.append(shape)
    result.extend(sorted(line, key=lambda s: s.left or 0))
    return result


def _leaves(shapes) -> list:
    """Every shape in reading order, groups replaced by what they hold."""
    result: list = []
    for shape in _ordered(shapes):
        if _is_group(shape):
            result.extend(_leaves(shape.shapes))
        else:
            result.append(shape)
    return result


def _slide_title(slide) -> str:
    title = slide.shapes.title
    return title.text_frame.text.strip() if title is not None and title.has_text_frame else ""


def _body(slide) -> list:
    """The shapes that carry the content: no title, no slide number, date or footer."""
    return [s for s in _leaves(slide.shapes) if not _is_title(s) and not _is_footer(s)]


def _cell_text(cell) -> str:
    return " ".join(cell.text.replace("\v", " ").split())


def _rows(table) -> list[list[str]]:
    return [[_cell_text(cell) for cell in row.cells] for row in table.rows]


def _line(paragraph) -> str:
    """The text of a paragraph on one line: a line break inside it reads as a space."""
    return " ".join(paragraph.text.replace("\v", " ").split())


def _paragraph_texts(shape) -> list[str]:
    return [_line(p) for p in shape.text_frame.paragraphs] if shape.has_text_frame else []


def _words(slide, tables: bool = True) -> int:
    count = len(_slide_title(slide).split())
    for shape in _body(slide):
        if _is_table(shape):
            count += sum(len(cell.split()) for row in _rows(shape.table) for cell in row) if tables else 0
        else:
            count += sum(len(text.split()) for text in _paragraph_texts(shape))
    return count


def _notes(slide) -> list[str]:
    if not slide.has_notes_slide or slide.notes_slide.notes_text_frame is None:
        return []
    return [_line(p) for p in slide.notes_slide.notes_text_frame.paragraphs if p.text.strip()]


# ------------------------------------------------------------------------------------------------------ problems
def _paragraphs_with_text(shape):
    frames = []
    if _is_table(shape):
        frames = [cell.text_frame for row in shape.table.rows for cell in row.cells]
    elif shape.has_text_frame:
        frames = [shape.text_frame]
    for frame in frames:
        for paragraph in frame.paragraphs:
            if paragraph.text.strip():
                yield paragraph


def _smallest_size(slide):
    """The smallest explicit font size, in points, of the text of the slide (None when no size is set)."""
    sizes = []
    for shape in _leaves(slide.shapes):
        if _is_footer(shape):
            continue
        for paragraph in _paragraphs_with_text(shape):
            sizes.extend(int(v) / 100 for v in paragraph._p.xpath("./a:pPr/a:defRPr/@sz"))
            sizes.extend(run.font.size.pt for run in paragraph.runs if run.font.size is not None)
    return min(sizes) if sizes else None


def _is_empty_placeholder(shape) -> bool:
    if not shape.is_placeholder or _is_title(shape) or _is_footer(shape):
        return False
    if _is_table(shape) or _is_picture(shape) or isinstance(shape, GraphicFrame):      # a chart or a diagram fills it too
        return False
    return not (shape.has_text_frame and shape.text_frame.text.strip())


def _sticks_out(shape, width: int, height: int) -> bool:
    if None in (shape.left, shape.top, shape.width, shape.height):
        return False
    return (shape.left < -BEYOND_TOLERANCE or shape.top < -BEYOND_TOLERANCE
            or shape.left + shape.width > width + BEYOND_TOLERANCE
            or shape.top + shape.height > height + BEYOND_TOLERANCE)


def _problems(slide, number: int, title: str, width: int, height: int) -> list[str]:
    label = f"slide {number} '{title}'" if title else f"slide {number}"
    found = [] if title else [f"slide {number}: no title"]
    # A group is judged by its own extent, which holds its children.
    found += [f"{label}: a shape extends beyond the slide ({shape.name})"
              for shape in _ordered(slide.shapes) if _sticks_out(shape, width, height)]
    found += [f"{label}: an empty placeholder is left ({shape.name})"
              for shape in _leaves(slide.shapes) if _is_empty_placeholder(shape)]
    smallest = _smallest_size(slide)
    if smallest is not None and smallest < MIN_POINTS:
        found.append(f"{label}: text below {MIN_POINTS} pt ({smallest:g} pt)")
    return found


def _size_label(width: int, height: int) -> str:
    ratio = width / height if height else 0
    if abs(ratio - 16 / 9) < 0.01:
        return "16:9"
    if abs(ratio - 4 / 3) < 0.01:
        return "4:3"
    return f"{width / EMU_PER_INCH:.2f} x {height / EMU_PER_INCH:.2f} in"


def inspect_deck(path: str | Path) -> dict:
    deck = open_deck(path)
    with reading(path, "a PowerPoint presentation"):
        return _inspect(deck)


def _inspect(deck) -> dict:
    width, height = deck.slide_width or 0, deck.slide_height or 0
    slides, dense, problems = [], [], []
    pictures = tables = 0
    for number, slide in enumerate(deck.slides, start=1):
        title = _slide_title(slide)
        shapes = _leaves(slide.shapes)
        entry = {"number": number, "title": title, "words": _words(slide),
                 "pictures": sum(_is_picture(s) for s in shapes), "tables": sum(_is_table(s) for s in shapes),
                 "notes": sum(len(line.split()) for line in _notes(slide))}
        slides.append(entry)
        pictures += entry["pictures"]
        tables += entry["tables"]
        read = _words(slide, tables=False)      # a table is looked up, not read: its words do not make a slide dense
        if read > DENSE_WORDS:
            label = f"slide {number} '{title}'" if title else f"slide {number}"
            dense.append(f"{label}: {read} words")
        problems.extend(_problems(slide, number, title, width, height))
    properties = deck.core_properties
    return {"title": (properties.title or "").strip() or (slides[0]["title"] if slides else ""),
            "author": (properties.author or "").strip(), "size": _size_label(width, height),
            "slides": slides, "pictures": pictures, "tables": tables, "dense": dense, "problems": problems}


# ------------------------------------------------------------------------------------------------------- text
def _is_item(paragraph, listed: bool = False) -> bool:
    """Whether a paragraph is a list item. `listed` says its shape is a content placeholder, where a paragraph
    takes its bullet from the layout unless the bullet is removed."""
    properties = paragraph._p.pPr
    marks = {tag for tag in ("a:buChar", "a:buAutoNum", "a:buNone")
             if properties is not None and properties.find(qn(tag)) is not None}
    if "a:buNone" in marks:
        return False
    return bool(marks) or paragraph.level > 0 or listed


def _slide_lines(slide) -> list[str]:
    lines: list[str] = []
    after_table = False
    for shape in _body(slide):
        if _is_table(shape):
            lines.extend(" | ".join(row) for row in _rows(shape.table))
            after_table = True
            continue
        listed = _placeholder_type(shape) in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)
        for paragraph in (shape.text_frame.paragraphs if shape.has_text_frame else []):
            text = _line(paragraph)
            if not text:
                continue
            if after_table:
                lines.append("")
                after_table = False
            lines.append("  " * paragraph.level + "- " + text if _is_item(paragraph, listed) else text)
    return lines


def deck_text(path: str | Path) -> str:
    """The deck as plain text in reading order: '## Slide N: Title', its text, list items, rows with cells split by ' | '."""
    deck = open_deck(path)
    with reading(path, "a PowerPoint presentation"):
        blocks = []
        for number, slide in enumerate(deck.slides, start=1):
            title = _slide_title(slide)
            lines = [f"## Slide {number}: {title}" if title else f"## Slide {number}"] + _slide_lines(slide)
            notes = _notes(slide)
            if notes:
                lines += ["", "Notes: " + notes[0]] + notes[1:]
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks) + "\n"
