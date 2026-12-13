"""Gantt chart: one row per task, the label column on the left and a time axis with the bars on the right.

It is drawn only from the computed schedule of `planning.schedule` (see the contract there). The time
scale is linear in calendar days; the length of the plan decides whether the axis shows days, weeks or
months so that its labels never overlap.
"""
from __future__ import annotations

from datetime import date, timedelta

from . import i18n
from .svg import STROKE, arrow_filled, diamond, drawn_width, esc, fx, line_path, svg_open, text_block, text_width
from .usecase import DiagramError

MAX_WIDTH = 1300            # a plan of up to twelve months prints at the page width
MARGIN = 24
LABEL_FONT = 16
AXIS_FONT = 14
TITLE_FONT = 22
TITLE_H = 46
ROW_H = 30
HEADER_ROW_H = 26
INDENT = 14                 # per level
LABEL_PAD = 8
LABEL_MIN, LABEL_MAX = 200, 440
BAR_H = 16
SUMMARY_H = 7
CAP = 10                    # width of the wedge at each end of a summary bar
MILESTONE_HALF = 9
INSET = 8                   # how far inside the successor an arrow drops onto it
GUTTER = 12                 # run of an arrow before it turns
HEAD = 9
LEAF_FILL = "#c4c4c4"
GRID = "#dcdcdc"
MONTH_GRID = "#9a9a9a"
ROW_LINE = "#ececec"

DAY_MIN, DAY_MAX = 22, 36           # pixels of one day when the axis shows days
WEEK_MIN, WEEK_MAX = 28, 70         # pixels of one week when the axis shows weeks
MONTH_MIN = 60                      # pixels of one month when the axis shows months
MONTH_DAYS = 30.4375


def _cells(kind: str, a0: date, a1: date) -> list[tuple[date, date]]:
    """The units of a kind between a0 and a1 (end exclusive), the first and last clipped to them."""
    out, d = [], a0
    while d < a1:
        if kind == "day":
            nxt = d + timedelta(days=1)
        elif kind == "week":
            nxt = d + timedelta(days=7)
        elif kind == "month":
            nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        else:
            nxt = date(d.year + 1, 1, 1)
        nxt = min(nxt, a1)
        out.append((d, nxt))
        d = nxt
    return out


def _fits(text: str, width: float) -> bool:
    return drawn_width(text, AXIS_FONT) + 8 <= width


def _row_texts(formats: list[list[str]], widths: list[float]) -> list[str]:
    """One text per cell. `formats[i]` holds the candidates of cell i, longest first. The whole row uses the
    longest format that fits every inner cell (the first and last may be clipped), so the labels are alike;
    a clipped cell takes a shorter one, or nothing, when its own does not fit."""
    inner = range(1, len(widths) - 1) if len(widths) > 2 else range(len(widths))
    depth = len(formats[0])
    level = next((k for k in range(depth) if all(_fits(formats[i][k], widths[i]) for i in inner)), depth - 1)
    texts_ = []
    for options, width in zip(formats, widths):
        texts_.append(next((o for o in options[level:] if _fits(o, width)), ""))
    return texts_


def _check(schedule: dict) -> list[dict]:
    tasks = list(schedule.get("tasks") or []) if isinstance(schedule, dict) else []
    if not tasks:
        raise DiagramError("the plan has no tasks: add 'plan.tasks' entries to the model")
    return tasks


def _label_text(task: dict) -> str:
    return f"{task['code']} {task['name']}"


def _label_width(text: str, bold: bool) -> float:
    """Width of a label as drawn; the bold face is about a tenth wider than the regular one."""
    return drawn_width(text, LABEL_FONT) * (1.1 if bold else 1)


def _shorten(text: str, room: float, bold: bool) -> str:
    if _label_width(text, bold) <= room:
        return text
    while text and _label_width(text + "…", bold=bold) > room:
        text = text[:-1]
    return text.rstrip() + "…"


def render_gantt(schedule: dict, title: str | None = None, language: str = "en") -> tuple[str, list[str]]:
    lang = i18n.language(language)
    tasks = _check(schedule)
    warnings: list[str] = []
    first = min(t["start"] for t in tasks)
    last = max(t["end"] for t in tasks)

    # --- label column
    indents = {t["id"]: MARGIN + LABEL_PAD + (t["level"] - 1) * INDENT for t in tasks}
    wanted = max(indents[t["id"]] - MARGIN + _label_width(_label_text(t), t["summary"]) + LABEL_PAD for t in tasks)
    label_w = min(LABEL_MAX, max(LABEL_MIN, wanted))
    tx0 = MARGIN + label_w
    room = MAX_WIDTH - MARGIN - tx0

    # --- time scale: days, weeks or months, whichever is the finest that fits the page width
    n_days = (last - first).days + 1
    week0 = first - timedelta(days=first.weekday())
    week1 = last + timedelta(days=7 - last.weekday())
    month0 = first.replace(day=1)
    month1 = date(last.year + (last.month == 12), last.month % 12 + 1, 1)
    if n_days * DAY_MIN <= room:
        kind, a0, a1 = "day", first, last + timedelta(days=1)
        ppd = min(room / n_days, DAY_MAX)
    elif ((week1 - week0).days // 7) * WEEK_MIN <= room:
        kind, a0, a1 = "week", week0, week1
        ppd = min(room / (week1 - week0).days, WEEK_MAX / 7)
    else:
        kind, a0, a1 = "month", month0, month1
        ppd = max(min(room / (month1 - month0).days, 4.0), MONTH_MIN / MONTH_DAYS)
    tx1 = tx0 + (a1 - a0).days * ppd
    width = tx1 + MARGIN
    if title:
        width = max(width, text_width(title, TITLE_FONT, True) + 2 * MARGIN)
    if width > MAX_WIDTH:
        warnings.append(f"the chart is {round(width)} px wide, wider than {MAX_WIDTH} px, so it prints smaller "
                        "than the other diagrams: shorten the plan or split it into phases")

    def x_of(d: date) -> float:
        return tx0 + (d - a0).days * ppd

    # --- vertical layout
    top = MARGIN + (TITLE_H if title else 0)
    header_h = 2 * HEADER_ROW_H
    rows_top = top + header_h
    height = rows_top + len(tasks) * ROW_H + MARGIN
    centre = {t["id"]: rows_top + (i + 0.5) * ROW_H for i, t in enumerate(tasks)}

    out = svg_open(width, height)
    if title:
        out.append(text_block(width / 2, MARGIN + TITLE_H / 2 - 4, [title], TITLE_FONT, bold=True))

    # --- axis: the upper row is years (month scale) or months, the lower one months (month scale) or the units
    upper_kind, lower_kind = ("year", "month") if kind == "month" else ("month", kind)
    short, full = i18n.month_names(lang, short=True), i18n.month_names(lang)
    for row, cell_kind in enumerate((upper_kind, lower_kind)):
        cells = _cells(cell_kind, a0, a1)
        widths = [x_of(c1) - x_of(c0) for c0, c1 in cells]
        if cell_kind == "year":
            formats = [[str(c0.year)] for c0, _ in cells]
        elif cell_kind == "month" and row == 0:
            formats = [[f"{full[c0.month - 1].capitalize()} {c0.year}", f"{short[c0.month - 1].capitalize()} {c0.year}",
                        full[c0.month - 1].capitalize(), short[c0.month - 1].capitalize()] for c0, _ in cells]
        elif cell_kind == "month":
            formats = [[full[c0.month - 1].capitalize(), short[c0.month - 1].capitalize()] for c0, _ in cells]
        else:
            formats = [[str(c0.day)] for c0, _ in cells]
        for (c0, c1), text in zip(cells, _row_texts(formats, widths)):
            if text:
                out.append(text_block((x_of(c0) + x_of(c1)) / 2, top + (row + 0.5) * HEADER_ROW_H, [text], AXIS_FONT))

    # --- grid: a light line at every unit of the lower row, a darker one at every unit of the upper row
    bottom = rows_top + len(tasks) * ROW_H
    for c0, _ in _cells(lower_kind, a0, a1)[1:]:
        x = x_of(c0)
        out.append(f'<line class="grid" x1="{fx(x)}" y1="{fx(top + HEADER_ROW_H)}" x2="{fx(x)}" y2="{fx(bottom)}" '
                   f'stroke="{GRID}" stroke-width="1"/>')
    for c0, _ in _cells(upper_kind, a0, a1)[1:]:
        x = x_of(c0)
        # not across the row of unit labels: a week that holds the change of month would be struck through
        for ya, yb in ((top, top + HEADER_ROW_H), (rows_top, bottom)):
            out.append(f'<line class="grid-major" x1="{fx(x)}" y1="{fx(ya)}" x2="{fx(x)}" y2="{fx(yb)}" '
                       f'stroke="{MONTH_GRID}" stroke-width="1"/>')
    for i in range(len(tasks) + 1):
        y = rows_top + i * ROW_H
        out.append(f'<line x1="{fx(MARGIN)}" y1="{fx(y)}" x2="{fx(tx1)}" y2="{fx(y)}" '
                   f'stroke="{ROW_LINE if i else STROKE}" stroke-width="{1 if i else 1.5}"/>')
    out.append(f'<line x1="{fx(MARGIN)}" y1="{fx(top)}" x2="{fx(tx1)}" y2="{fx(top)}" stroke="{STROKE}" stroke-width="1.5"/>')
    out.append(f'<line class="axis-left" x1="{fx(tx0)}" y1="{fx(top)}" x2="{fx(tx0)}" y2="{fx(bottom)}" '
               f'stroke="{STROKE}" stroke-width="1.5"/>')
    out.append(f'<line class="axis-right" x1="{fx(tx1)}" y1="{fx(top)}" x2="{fx(tx1)}" y2="{fx(bottom)}" '
               f'stroke="{STROKE}" stroke-width="1.5"/>')

    # --- labels
    cut = []
    for t in tasks:
        text = _label_text(t)
        shown = _shorten(text, tx0 - LABEL_PAD - indents[t["id"]], t["summary"])
        if shown != text:
            cut.append(t["name"])
        out.append(text_block(indents[t["id"]], centre[t["id"]], [shown], LABEL_FONT, anchor="start", bold=t["summary"]))
    if cut:
        warnings.append("names shortened to fit the label column: " + "; ".join(cut))

    # --- bars and milestones; `ends` keeps where an arrow leaves and arrives
    ends: dict[str, tuple[float, float, float, float, float]] = {}   # left, right, inner x, top, bottom
    diamond_x: dict[str, float] = {}                                 # centre of each milestone
    for t in tasks:
        cy = centre[t["id"]]
        tid = esc(t["id"])
        if t["milestone"]:
            cx = x_of(t["start"] + timedelta(days=1))      # the end of its day: where a task that it closes ends
            shape = diamond(cx, cy, MILESTONE_HALF).replace('fill="white"', f'fill="{STROKE}"')
            out.append(f'<g class="milestone" data-task="{tid}">{shape}</g>')
            ends[t["id"]] = (cx, cx + MILESTONE_HALF, cx, cy - MILESTONE_HALF, cy + MILESTONE_HALF)
            diamond_x[t["id"]] = cx
            continue
        x0, x1 = x_of(t["start"]), x_of(t["end"] + timedelta(days=1))
        half_h = (SUMMARY_H / 2) if t["summary"] else BAR_H / 2
        ends[t["id"]] = (x0, x1, x0 + min(INSET, (x1 - x0) / 2), cy - half_h, cy + half_h)
        if t["summary"]:
            out.append(f'<rect class="summary" data-task="{tid}" x="{fx(x0)}" y="{fx(cy - SUMMARY_H / 2)}" '
                       f'width="{fx(x1 - x0)}" height="{SUMMARY_H}" fill="{STROKE}" stroke="{STROKE}" stroke-width="1"/>')
            for xa, xb in ((x0, x0 + CAP), (x1, x1 - CAP)):
                out.append(f'<polygon class="cap" data-task="{tid}" points="{fx(xa)},{fx(cy - SUMMARY_H / 2)} '
                           f'{fx(xb)},{fx(cy - SUMMARY_H / 2)} {fx(xa)},{fx(cy + 7)}" fill="{STROKE}" stroke="{STROKE}" '
                           f'stroke-width="1" stroke-linejoin="round"/>')
        else:
            out.append(f'<rect class="bar" data-task="{tid}" x="{fx(x0)}" y="{fx(cy - BAR_H / 2)}" width="{fx(x1 - x0)}" '
                       f'height="{BAR_H}" rx="2" fill="{LEAF_FILL}" stroke="{STROKE}" stroke-width="1.5"/>')

    # --- dependencies: from the end of the predecessor to the start of the successor
    for t in tasks:
        for pred in t["depends_on"]:
            if pred not in ends:
                continue
            x1, y1 = ends[pred][1], centre[pred]
            x2, y2 = ends[t["id"]][0], centre[t["id"]]
            xv = ends[t["id"]][2]
            down = y2 > y1
            if pred in diamond_x and diamond_x[pred] <= x2 and xv < x1:
                # the successor starts where the milestone is: straight from the edge of the diamond onto it
                reach = MILESTONE_HALF - (xv - diamond_x[pred])
                tip = (xv, ends[t["id"]][3] if down else ends[t["id"]][4])
                head, base = arrow_filled(tip, (xv, tip[1] + (-HEAD if down else HEAD)), HEAD)
                pts = [(xv, y1 + (reach if down else -reach)), tip]
            elif x2 >= x1:              # along the predecessor's row, then onto the nearest edge of the successor
                tip = (xv, ends[t["id"]][3] if down else ends[t["id"]][4])
                head, base = arrow_filled(tip, (xv, tip[1] + (-HEAD if down else HEAD)), HEAD)
                pts = [(x1, y1), (xv, y1), tip]
            else:                       # the successor starts before the predecessor ends: elbow into its row
                xa, xb = x1 + GUTTER, max(x2 - GUTTER, tx0 + 3)
                ym = y1 + (ROW_H / 2 if y2 > y1 else -ROW_H / 2)
                pts = [(x1, y1), (xa, y1), (xa, ym), (xb, ym), (xb, y2), (x2, y2)]
                head, base = arrow_filled(pts[-1], pts[-2], HEAD)
            line = line_path(pts[:-1] + [base], width=1.5)
            line = line.replace("<polyline ", f'<polyline class="dependency" data-from="{esc(pred)}" '
                                              f'data-to="{esc(t["id"])}" ', 1)
            out.append(line)
            out.append(head.replace("<polygon ", '<polygon class="arrow-head" ', 1))
    out.append("</svg>")
    return "\n".join(out) + "\n", warnings
