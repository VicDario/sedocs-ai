"""Work breakdown structure diagram: the plan as a tree drawn from a computed schedule.

The root box holds the title. The tasks of level 1 stand in one row below it; the tasks of deeper
levels hang below their parent in a column, each level indented a little more and joined to its parent
by a vertical line with a short horizontal stub into every child. The input is the schedule of
`planning.schedule`: only `tasks` is read, and of each task its id, code, name, parent, level, summary
and milestone keys.
"""
from __future__ import annotations

from .svg import STROKE, diamond, drawn_width, esc, fx, line_path, rounded_rect, svg_open, text_block_top
from .usecase import DiagramError

PAGE_WIDTH = 1300       # the width at which a diagram fills a page
NAME_FONT = 16
CODE_FONT = 15
LINE_H = 19
CODE_H = 20
PAD = 8
COL_W = 148             # width of a level 1 box; the boxes of a branch share its right edge
COL_GAP = 8
MARGIN = 20
INDENT = 12             # how far each level moves to the right
MIN_W = 84              # narrowest box; deeper levels make the columns wider instead
V_GAP = 12
ROOT_GAP = 44           # between the root box and the row of level 1
ROOT_FONT = 20
ROOT_MAX_CHARS = 48
SUMMARY_FILL = "#e3e3e3"
ROOT_FILL = "#c9c9c9"
DIAMOND_HALF = 7


def _chunks(word: str, width: float, size: float) -> list[str]:
    """Break a word that is wider than the line into pieces that fit."""
    pieces, current = [], ""
    for char in word:
        if current and drawn_width(current + char, size) > width:
            pieces.append(current)
            current = char
        else:
            current += char
    return pieces + [current]


def _wrap(text: str, width: float, size: float, factor: float = 1.0) -> list[str]:
    """Greedy word wrap on the width the text is really drawn at (`factor` allows for a bold face)."""
    def wide(s):
        return drawn_width(s, size) * factor

    lines: list[str] = []
    current = ""
    for word in str(text).split():
        for piece in (_chunks(word, width / factor, size) if wide(word) > width else [word]):
            trial = f"{current} {piece}" if current else piece
            if current and wide(trial) > width:
                lines.append(current)
                current = piece
            else:
                current = trial
    if current or not lines:
        lines.append(current)
    return lines


def _box(task: dict, x: float, y: float, level: int, col_w: float) -> dict:
    width = max(col_w - INDENT * (level - 1), MIN_W)
    bold = bool(task["summary"])
    lines = _wrap(task["name"], width - 2 * PAD, NAME_FONT, 1.08 if bold else 1.0)
    height = 2 * PAD + CODE_H + len(lines) * LINE_H
    return {"task": task, "x": x, "y": y, "w": width, "h": height, "lines": lines}


def _place(task, children, x, y, level, col_w, boxes, links) -> tuple[dict, float]:
    """Place a task and everything under it; returns its box and the y where the next box of the column may start."""
    box = _box(task, x, y, level, col_w)
    boxes.append(box)
    y = box["y"] + box["h"] + V_GAP
    kids = []
    for child in children.get(task["id"], []):
        kid, y = _place(child, children, x + INDENT, y, level + 1, col_w, boxes, links)
        kids.append(kid)
    if kids:
        links.append((box, kids))
    return box, y


def _draw_box(box: dict) -> str:
    task = box["task"]
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    if task["summary"]:
        kind = "summary"
        shape = (f'<rect x="{fx(x)}" y="{fx(y)}" width="{fx(w)}" height="{fx(h)}" rx="0" '
                 f'fill="{SUMMARY_FILL}" stroke="{STROKE}" stroke-width="3"/>')
    elif task["milestone"]:
        kind = "milestone"
        shape = rounded_rect(x, y, w, h, radius=20)
    else:
        kind = "leaf"
        shape = rounded_rect(x, y, w, h, radius=6)
    parts = [f'<g class="{kind}" id="{esc(task["id"])}">', shape,
             text_block_top(x + PAD, y + PAD, [str(task["code"])], CODE_FONT, bold=True, line_height=CODE_H),
             text_block_top(x + PAD, y + PAD + CODE_H, box["lines"], NAME_FONT, line_height=LINE_H,
                            bold=bool(task["summary"]))]
    if task["milestone"]:
        parts.append(diamond(x + w - PAD - DIAMOND_HALF, y + PAD + CODE_H / 2, DIAMOND_HALF))
    parts.append("</g>")
    return "".join(parts)


def render_wbs(schedule: dict, title: str | None = None) -> tuple[str, list[str]]:
    tasks = list((schedule or {}).get("tasks") or [])
    if not tasks:
        raise DiagramError("the plan has no tasks: add tasks under 'plan.tasks' in the project model")
    children: dict[str, list[dict]] = {}
    top = []
    for task in tasks:
        if task["parent"] is None:
            top.append(task)
        else:
            children.setdefault(task["parent"], []).append(task)

    deepest = max(int(t["level"]) for t in tasks)
    col_w = max(COL_W, MIN_W + INDENT * (deepest - 1))
    row_w = len(top) * col_w + (len(top) - 1) * COL_GAP

    root_lines = _wrap(title or "WBS", ROOT_MAX_CHARS * ROOT_FONT * 0.5, ROOT_FONT, 1.1)
    root_w = max(drawn_width(line, ROOT_FONT) * 1.1 for line in root_lines) + 4 * PAD
    root_h = 2 * PAD + len(root_lines) * 26
    width = max(row_w, root_w) + 2 * MARGIN
    row_x = (width - row_w) / 2
    row_y = MARGIN + root_h + ROOT_GAP

    boxes: list[dict] = []
    links: list[tuple[dict, list[dict]]] = []
    bottom = row_y
    for i, task in enumerate(top):
        _, end = _place(task, children, row_x + i * (col_w + COL_GAP), row_y, 1, col_w, boxes, links)
        bottom = max(bottom, end - V_GAP)
    height = bottom + MARGIN
    heads = [b for b in boxes if b["task"]["parent"] is None]

    out = svg_open(width, height)
    root_x = (width - root_w) / 2
    root_cx = width / 2
    connectors = []
    bus_y = MARGIN + root_h + ROOT_GAP / 2
    connectors.append(line_path([(root_cx, MARGIN + root_h), (root_cx, bus_y)]))
    centres = [b["x"] + b["w"] / 2 for b in heads]
    if min(centres) != max(centres) or centres[0] != root_cx:
        connectors.append(line_path([(min(min(centres), root_cx), bus_y), (max(max(centres), root_cx), bus_y)]))
    for b in heads:
        connectors.append(line_path([(b["x"] + b["w"] / 2, bus_y), (b["x"] + b["w"] / 2, b["y"])]))
    for parent, kids in links:
        vx = parent["x"] + INDENT / 2
        last_mid = kids[-1]["y"] + kids[-1]["h"] / 2
        connectors.append(line_path([(vx, parent["y"] + parent["h"]), (vx, last_mid)]))
        for kid in kids:
            mid = kid["y"] + kid["h"] / 2
            connectors.append(line_path([(vx, mid), (kid["x"], mid)]))
    out.append('<g class="connectors">' + "".join(connectors) + "</g>")

    out.append('<g class="root" id="root">'
               f'<rect x="{fx(root_x)}" y="{fx(MARGIN)}" width="{fx(root_w)}" height="{fx(root_h)}" '
               f'fill="{ROOT_FILL}" stroke="{STROKE}" stroke-width="3"/>'
               + text_block_top(root_cx, MARGIN + PAD, root_lines, ROOT_FONT, anchor="middle", line_height=26, bold=True)
               + "</g>")
    out.extend(_draw_box(b) for b in boxes)
    out.append("</svg>")

    warnings = []
    if width > PAGE_WIDTH:
        warnings.append(f"the breakdown has {len(top)} branches of level 1 and the diagram is {fx(width)} px wide, "
                        f"more than {PAGE_WIDTH} px; it is scaled down to fit a page")
    return "\n".join(out) + "\n", warnings
