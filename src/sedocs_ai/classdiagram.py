"""Class diagram (`type: class`): classes, interfaces and enumerations with the relations between them.

`check` validates one entry of `diagrams:` and never raises. `build_layout` turns a valid entry into a plain
dict of positions (boxes, relation paths, text rectangles) and `render` draws that dict.

Layout in short: a parent of a generalization or realization sits in a row above its children; classes with no
such tie fill the rows in the order a walk through their relations visits them, and a row that would be wider
than a page is cut into several rows. Every box is top-aligned in its row, the rows are separated by gaps that
hold a few horizontal tracks and the boxes of a row by gaps that hold a few vertical tracks. Relations leave a
box through a port on one of its sides, run 28 px straight out and are then routed along the tracks by a search
that avoids every box, prefers few bends and keeps away from lines already drawn. Children of one parent in the
same row share one triangle and one horizontal bar. Texts (multiplicities, roles, labels) are put beside the line
at the first spot that overlaps no box, no line and no other text; when none is free a layout warning says so.
"""
from __future__ import annotations

import heapq
import math

from .model import Issue, Project
from .svg import (STROKE, arrow_hollow, arrow_open, drawn_width, fx, line_path, rounded_rect, svg_open,
                  text_block, text_width, wrap_label)
from .usecase import DiagramError

TYPE = "class"
TOP_KEYS = ("id", "type", "title", "use_case", "classes", "relations")
CLASS_KEYS = ("id", "name", "kind", "abstract", "stereotype", "attributes", "operations", "literals")
ATTRIBUTE_KEYS = ("name", "type", "visibility", "static")
OPERATION_KEYS = ("name", "params", "returns", "visibility", "static", "abstract")
RELATION_KEYS = ("from", "to", "kind", "label", "from_mult", "to_mult", "from_role", "to_role", "navigable")
CLASS_KINDS = ("class", "interface", "enumeration")
RELATION_KINDS = ("association", "aggregation", "composition", "generalization", "realization", "dependency")
INHERITANCE = ("generalization", "realization")
VISIBILITY = {"public": "+", "private": "-", "protected": "#", "package": "~"}

NAME_SIZE, NAME_LH = 19, 24
KEYWORD_SIZE, KEYWORD_LH = 16, 20
MEMBER_SIZE, MEMBER_LH = 16, 21
LABEL_SIZE, LABEL_LH = 16, 20
PAD_X, HEAD_PAD, MEMBER_PAD = 12, 8, 6
MIN_W = 130
NAME_CHARS = 26
WRAP_CHARS = 40
INDENT = 14                      # hanging indent of the continuation lines of a member
MARGIN = 24
PAGE_W = 1300
ROW_LIMIT = 1150                 # widest row before it is cut into two rows
GAP_ROWS = 100                   # width assumed for a gap between two boxes while rows are cut
STUB = 28                        # straight stretch between a box and the first track
TRACK = 16                       # distance between two parallel tracks
CLEAR = 6                        # room kept between a routed line and a box
BEND, OVERLAP, CROSS = 30, 600, 40
PORT_STEP = 28                   # distance between two ports on a left or a right side
LOOP_W = 56
DIAMOND_LEN, DIAMOND_HALF = 22, 8
SCALES = (1.0, 1.35, 1.8)
DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))                 # east, south, west, north
OUTWARD = {"right": 0, "bottom": 1, "left": 2, "top": 3}


# ====================================================================== check
def _scalar(value) -> bool:
    return isinstance(value, (str, int, float, bool))


def _text(value) -> str:
    return "" if value is None or not _scalar(value) else str(value).strip()


def check(entry, project: Project) -> list[Issue]:
    """Every problem of the entry; never raises."""
    issues: list[Issue] = []
    try:
        _check(entry, project, issues)
    except Exception as exc:  # pragma: no cover - the checks below are written to make this unreachable
        issues.append(Issue("error", "class-invalid", f"diagram '?': the entry could not be read ({type(exc).__name__}); "
                                                      "check its structure"))
    return issues


def _check(entry, project: Project, issues: list[Issue]) -> None:
    did = _text(entry.get("id")) if isinstance(entry, dict) else ""
    prefix = f"diagram '{did or '?'}':"

    def error(code: str, message: str) -> None:
        issues.append(Issue("error", code, f"{prefix} {message}"))

    def warning(code: str, message: str) -> None:
        issues.append(Issue("warning", code, f"{prefix} {message}"))

    def unknown_keys(mapping: dict, allowed: tuple, where: str) -> None:
        for key in mapping:
            if str(key) not in allowed:
                error("unknown-key", f"unknown key '{key}' in {where}: remove it (allowed: {', '.join(allowed)})")

    def optional_text(mapping: dict, key: str, where: str) -> None:
        value = mapping.get(key)
        if value is not None and not _scalar(value):
            error("class-invalid", f"'{key}' of {where} must be plain text")

    def optional_flag(mapping: dict, key: str, where: str) -> None:
        value = mapping.get(key)
        if value is not None and not isinstance(value, bool):
            error("class-invalid", f"'{key}' of {where} must be true or false")

    def members(raw: dict, key: str, keys: tuple, where: str, operation: bool) -> None:
        items = raw.get(key)
        if items is None:
            return
        if not isinstance(items, list):
            error("class-invalid", f"'{key}' of {where} must be a list")
            return
        for j, item in enumerate(items, start=1):
            mwhere = f"{key[:-1]} #{j} of {where}"
            if isinstance(item, dict):
                unknown_keys(item, keys, mwhere)
                if not _scalar(item.get("name")) or not _text(item.get("name")):
                    error("missing-field", f"{mwhere} has no 'name': give it one or write the member as a plain text")
                for text_key in (("params", "returns") if operation else ("type",)):
                    optional_text(item, text_key, mwhere)
                visibility = item.get("visibility")
                if visibility is not None and (not _scalar(visibility) or _text(visibility) not in VISIBILITY):
                    error("class-unknown-visibility", f"{mwhere}: visibility {visibility!r} is not one of "
                                                      f"{', '.join(VISIBILITY)}: change it")
                for flag in (("static", "abstract") if operation else ("static",)):
                    optional_flag(item, flag, mwhere)
            elif not _scalar(item) or not _text(item):
                error("class-invalid", f"{mwhere} must be a text or a mapping with a 'name'")

    if not isinstance(entry, dict):
        error("class-invalid", "the entry must be a mapping with 'id', 'type', 'classes' and 'relations'")
        return
    unknown_keys(entry, TOP_KEYS, "the diagram")
    if not did:
        error("missing-field", "'id' is missing: give the diagram a short id such as 'clinic-classes'"
              if entry.get("id") is None or entry.get("id") == "" else "'id' must be plain text")
    if "type" not in entry:
        error("missing-field", "'type' is missing: write 'type: class'")
    elif entry.get("type") != TYPE:
        error("class-invalid", f"'type' is {entry.get('type')!r}: this checker handles 'class' only")
    optional_text(entry, "title", "the diagram")
    use_case = entry.get("use_case")
    if use_case is not None:
        if not _scalar(use_case):
            error("class-invalid", "'use_case' must be the id of a use case")
        elif project.use_case(str(use_case)) is None:
            error("unknown-use-case", f"use case '{use_case}' is not in the model: use one of its ids or remove 'use_case'")

    # -------------------------------------------------------------- classes
    raw_classes = entry.get("classes")
    if raw_classes is not None and not isinstance(raw_classes, list):
        error("class-invalid", "'classes' must be a list of classes")
        raw_classes = []
    kinds: dict[str, str] = {}
    enumerations_without_literals: list[str] = []
    for i, raw in enumerate(raw_classes or [], start=1):
        where = f"class #{i}"
        if not isinstance(raw, dict):
            error("class-invalid", f"{where} must be a mapping with at least an 'id'")
            continue
        unknown_keys(raw, CLASS_KEYS, where)
        cid = raw.get("id")
        if not _scalar(cid) or not _text(cid):
            error("missing-field", f"{where} has no usable 'id': every class needs a short id")
            continue
        cid = _text(cid)
        where = f"class '{cid}'"
        raw_kind = raw.get("kind")
        kind = "class" if raw_kind is None else _text(raw_kind)
        if kind not in CLASS_KINDS:
            error("class-unknown-kind", f"{where}: kind {raw_kind!r} is not one of {', '.join(CLASS_KINDS)}: change it")
            kind = "class"
        if cid in kinds:
            error("duplicate-id", f"{where} is defined twice: every class needs its own id")
        else:
            kinds[cid] = kind
        optional_text(raw, "name", where)
        optional_text(raw, "stereotype", where)
        optional_flag(raw, "abstract", where)
        members(raw, "attributes", ATTRIBUTE_KEYS, where, operation=False)
        members(raw, "operations", OPERATION_KEYS, where, operation=True)
        literals = raw.get("literals")
        if literals is not None and not isinstance(literals, list):
            error("class-invalid", f"'literals' of {where} must be a list of texts")
            literals = []
        for j, item in enumerate(literals or [], start=1):
            if not _scalar(item) or not _text(item):
                error("class-invalid", f"literal #{j} of {where} must be a text")
        if kind != "enumeration" and literals:
            error("class-literals-misplaced", f"{where} is not an enumeration but has 'literals': "
                                              "set 'kind: enumeration' or move them to 'attributes'")
        if kind == "enumeration":
            for key in ("attributes", "operations"):
                if raw.get(key):
                    error("class-enumeration-members", f"{where} is an enumeration and cannot have '{key}': list its values in 'literals'")
            if not literals:
                enumerations_without_literals.append(cid)
    if not kinds:
        error("class-no-classes", "the diagram has no class: add 'classes' with at least one class")
    for cid in enumerations_without_literals:
        if cid in kinds:
            warning("class-enumeration-empty", f"enumeration '{cid}' has no literal: add 'literals' with its values")

    # -------------------------------------------------------------- relations
    raw_relations = entry.get("relations")
    if raw_relations is not None and not isinstance(raw_relations, list):
        error("class-invalid", "'relations' must be a list of relations")
        raw_relations = []
    valid: list[tuple[int, str, str, str, str]] = []                 # index, from, to, kind, label
    tied: set[str] = set()                                           # classes that are an end of some relation
    for i, raw in enumerate(raw_relations or [], start=1):
        where = f"relation #{i}"
        if not isinstance(raw, dict):
            error("class-invalid", f"{where} must be a mapping with 'from' and 'to'")
            continue
        unknown_keys(raw, RELATION_KEYS, where)
        for key in ("label", "from_mult", "to_mult", "from_role", "to_role"):
            optional_text(raw, key, where)
        optional_flag(raw, "navigable", where)
        ends = []
        for key in ("from", "to"):
            value = raw.get(key)
            if not _scalar(value) or not _text(value):
                error("missing-field", f"{where} has no '{key}': name the id of a class")
                ends.append(None)
            else:
                ends.append(_text(value))
        raw_kind = raw.get("kind")
        kind = "association" if raw_kind is None else _text(raw_kind)
        bad = None in ends
        if kind not in RELATION_KINDS:
            error("class-unknown-relation-kind", f"{where}: kind {raw_kind!r} is not one of {', '.join(RELATION_KINDS)}: change it")
            bad = True
        if None in ends:
            continue
        frm, to = ends
        where = f"relation #{i} ({frm} -> {to})"
        for key, end in (("from", frm), ("to", to)):
            if end not in kinds:
                error("class-unknown-endpoint", f"{where}: '{key}' refers to '{end}', which is not a class of this diagram: "
                                                "use the id of a class")
                bad = True
        tied.update((frm, to))
        if bad:
            continue
        label = _text(raw.get("label")) if _scalar(raw.get("label")) else ""
        valid.append((i, frm, to, kind, label))
        if kind in INHERITANCE:
            if any(_scalar(raw.get(k)) and _text(raw.get(k)) for k in ("from_mult", "to_mult", "from_role", "to_role")):
                error("class-inheritance-detail", f"{where}: a {kind} takes no multiplicity and no role: remove them")
            if frm == to:
                error("class-inheritance-self", f"{where}: a class cannot be its own {'parent' if kind == 'generalization' else 'interface'}: "
                                                "change 'from' or 'to'")
            if kind == "realization" and kinds[to] != "interface":
                error("class-realization-target", f"{where}: a realization must end at an interface, and '{to}' is a {kinds[to]}: "
                                                  "set 'kind: interface' on it or use a generalization")
            if kind == "generalization" and (kinds[frm] == "interface") != (kinds[to] == "interface"):
                error("class-interface-generalization", f"{where}: a generalization cannot join an interface and a "
                                                        "class: use a realization from the class to the interface")
        if raw.get("navigable") is True and kind != "association":
            warning("class-navigable-kind", f"{where}: 'navigable' only means something on an association: remove it "
                                            "or change the kind")

    # a cycle of generalizations
    parents: dict[str, list[str]] = {}
    for _, frm, to, kind, _ in valid:
        if kind == "generalization" and frm != to:
            parents.setdefault(frm, []).append(to)
    state: dict[str, int] = {}

    def visit(node: str, path: list[str]) -> None:
        state[node] = 1
        for nxt in parents.get(node, []):
            if state.get(nxt) == 1:
                loop = path[path.index(nxt):] + [nxt]
                error("class-generalization-cycle", f"the generalizations form a cycle ({' -> '.join(loop)}): "
                                                    "a class cannot be its own ancestor; remove one of them")
            elif nxt not in state:
                visit(nxt, path + [nxt])
        state[node] = 2

    for node in list(parents):
        if node not in state:
            visit(node, [node])

    seen: dict[tuple, int] = {}
    for _, frm, to, kind, label in valid:
        key = (kind, frm, to, label)
        seen[key] = seen.get(key, 0) + 1
    for (kind, frm, to, label), count in seen.items():
        if count > 1:
            warning("class-duplicate-relation", f"{count} {kind} relations join '{frm}' and '{to}'"
                                                f"{' with the label ' + repr(label) if label else ' with no label'}: "
                                                "remove the repeated ones or tell them apart with a label")
    if len(kinds) > 1:
        for cid in kinds:
            if cid not in tied:
                warning("class-isolated", f"class '{cid}' takes part in no relation: relate it to another class or remove it")


# ====================================================================== model
def _require_valid(entry, project: Project) -> None:
    first = next((i for i in check(entry, project) if i.level == "error"), None)
    if first is not None:
        raise DiagramError(first.message)


def _member(item, operation: bool) -> dict:
    if not isinstance(item, dict):
        return {"text": _text(item), "underline": False, "italic": False}
    sign = VISIBILITY.get(_text(item.get("visibility")), "")
    sign = sign + " " if sign else ""
    name = _text(item["name"])
    if operation:
        text = f"{sign}{name}({_text(item.get('params'))})"
        if _text(item.get("returns")):
            text += f": {_text(item.get('returns'))}"
    else:
        text = f"{sign}{name}" + (f": {_text(item.get('type'))}" if _text(item.get("type")) else "")
    return {"text": text, "underline": item.get("static") is True, "italic": operation and item.get("abstract") is True}


def _model(entry: dict) -> tuple[list[dict], list[dict]]:
    classes = []
    for raw in entry["classes"]:
        cid = _text(raw["id"])
        classes.append({
            "id": cid, "name": _text(raw.get("name")) or cid, "kind": _text(raw.get("kind")) or "class",
            "abstract": raw.get("abstract") is True, "stereotype": _text(raw.get("stereotype")),
            "attributes": [_member(m, False) for m in raw.get("attributes") or []],
            "operations": [_member(m, True) for m in raw.get("operations") or []],
            "literals": [{"text": _text(item), "underline": False, "italic": False} for item in raw.get("literals") or []],
        })
    relations = []
    for raw in entry.get("relations") or []:
        relations.append({"from": _text(raw["from"]), "to": _text(raw["to"]),
                          "kind": _text(raw.get("kind")) or "association", "label": _text(raw.get("label")),
                          "from_mult": _text(raw.get("from_mult")), "to_mult": _text(raw.get("to_mult")),
                          "from_role": _text(raw.get("from_role")), "to_role": _text(raw.get("to_role")),
                          "navigable": raw.get("navigable") is True})
    return classes, relations


# ====================================================================== boxes
def _wrap_hard(text: str, limit: int) -> list[str]:
    """Word wrap that also cuts a word longer than the limit, filling the rest of the current line first."""
    if all(len(word) <= limit for word in text.split()):
        return wrap_label(text, limit)
    lines: list[str] = []
    for raw in text.split("\n"):
        current = ""
        for word in raw.split():
            while len(word) > limit - (len(current) + 1 if current else 0):
                room = limit - (len(current) + 1 if current else 0)
                if current and room < 8:
                    lines.append(current)
                    current = ""
                    continue
                head = word[:room]
                lines.append(f"{current} {head}" if current else head)
                word, current = word[room:], ""
            current = f"{current} {word}" if current else word
        lines.append(current)
    return lines


def _size_box(node: dict) -> None:
    """Fills keyword, name_lines, compartments, head_h, w and h of a class as the entry describes it."""
    kind = node["kind"]
    keyword = {"interface": "«interface»", "enumeration": "«enumeration»"}.get(kind) \
        or (f"«{node['stereotype']}»" if node["stereotype"] else "")
    if kind == "enumeration":
        groups = [("literals", node["literals"])] if node["literals"] else []
    elif kind == "class":
        groups = [("attributes", node["attributes"]), ("operations", node["operations"])] \
            if node["attributes"] or node["operations"] else []
    else:
        groups = [g for g in (("attributes", node["attributes"]), ("operations", node["operations"])) if g[1]]
    name_lines = _wrap_hard(node["name"], NAME_CHARS)
    widest = max(text_width(line, NAME_SIZE, True) for line in name_lines)
    if keyword:
        widest = max(widest, text_width(keyword, KEYWORD_SIZE))
    compartments = []
    for key, items in groups:
        rows = []
        for item in items:
            lines = _wrap_hard(item["text"], WRAP_CHARS)
            rows.append(dict(item, lines=lines))
            for k, line in enumerate(lines):
                widest = max(widest, text_width(line, MEMBER_SIZE) + (INDENT if k else 0))
        count = sum(len(row["lines"]) for row in rows)
        compartments.append({"kind": key, "members": rows, "h": 2 * MEMBER_PAD + (count * MEMBER_LH if count else 12)})
    node["keyword"] = keyword
    node["name_lines"] = name_lines
    node["compartments"] = compartments
    node["head_h"] = 2 * HEAD_PAD + (KEYWORD_LH if keyword else 0) + len(name_lines) * NAME_LH
    node["w"] = max(MIN_W, widest + 2 * PAD_X)
    node["h"] = node["head_h"] + sum(c["h"] for c in compartments)


# ====================================================================== routing grid
class _Grid:
    """Tracks crossing at nodes; a route is a cheapest path that avoids every obstacle and prefers free tracks."""

    def __init__(self, xs, ys, obstacles) -> None:
        self.xs = sorted({round(float(x), 2) for x in xs})
        self.ys = sorted({round(float(y), 2) for y in ys})
        self.ix = {x: i for i, x in enumerate(self.xs)}
        self.iy = {y: i for i, y in enumerate(self.ys)}
        self.obstacles = obstacles
        self.used: set[tuple] = set()
        self.hnodes: set[tuple] = set()
        self.vnodes: set[tuple] = set()
        self._free_cache: dict[tuple, bool] = {}

    def node(self, point) -> tuple[int, int]:
        return self.ix[round(point[0], 2)], self.iy[round(point[1], 2)]

    def free(self, a, b) -> bool:
        key = (a, b) if a <= b else (b, a)
        if key not in self._free_cache:
            x0, x1 = sorted((self.xs[a[0]], self.xs[b[0]]))
            y0, y1 = sorted((self.ys[a[1]], self.ys[b[1]]))
            self._free_cache[key] = not any(x0 < r + CLEAR and x1 > l - CLEAR and y0 < d + CLEAR and y1 > t - CLEAR
                                            for l, t, r, d in self.obstacles)
        return self._free_cache[key]

    def mark(self, points) -> None:
        for p, q in zip(points, points[1:]):
            a, b = self.node(p), self.node(q)
            if a == b:
                continue
            if a[1] == b[1]:
                lo, hi = sorted((a[0], b[0]))
                self.used.update(((i, a[1]), (i + 1, a[1])) for i in range(lo, hi))
                self.hnodes.update((i, a[1]) for i in range(lo, hi + 1))
            else:
                lo, hi = sorted((a[1], b[1]))
                self.used.update(((a[0], j), (a[0], j + 1)) for j in range(lo, hi))
                self.vnodes.update((a[0], j) for j in range(lo, hi + 1))

    def route(self, start, start_dir: int, goal, goal_dir: int):
        """Points from start to goal (both on the grid), or None. The search leaves start along start_dir for free."""
        s, g = self.node(start), self.node(goal)
        gx, gy = self.xs[g[0]], self.ys[g[1]]

        def estimate(n) -> float:
            return abs(self.xs[n[0]] - gx) + abs(self.ys[n[1]] - gy)

        heap = [(estimate(s), 0.0, 0, s, start_dir)]
        best = {(s, start_dir): 0.0}
        prev: dict = {}
        counter, total, final = 1, math.inf, None
        while heap:
            f, cost, _, node, d = heapq.heappop(heap)
            if f >= total:
                break
            if cost > best.get((node, d), math.inf):
                continue
            if node == g:
                finish = cost + (0 if d == goal_dir else BEND)
                if finish < total:
                    total, final = finish, (node, d)
                continue
            for nd, (dx, dy) in enumerate(DIRS):
                if nd == (d + 2) % 4:
                    continue
                nxt = (node[0] + dx, node[1] + dy)
                if not (0 <= nxt[0] < len(self.xs) and 0 <= nxt[1] < len(self.ys)) or not self.free(node, nxt):
                    continue
                step = abs(self.xs[nxt[0]] - self.xs[node[0]]) + abs(self.ys[nxt[1]] - self.ys[node[1]])
                if nd != d:
                    step += BEND
                if ((node, nxt) if node <= nxt else (nxt, node)) in self.used:
                    step += OVERLAP
                if nxt in (self.vnodes if dx else self.hnodes):
                    step += CROSS
                new = cost + step
                if new < best.get((nxt, nd), math.inf):
                    best[(nxt, nd)] = new
                    prev[(nxt, nd)] = (node, d)
                    heapq.heappush(heap, (new + estimate(nxt), new, counter, nxt, nd))
                    counter += 1
        if final is None:
            return None
        chain = [final]
        while chain[-1] in prev:
            chain.append(prev[chain[-1]])
        return [(self.xs[n[0]], self.ys[n[1]]) for n, _ in reversed(chain)]


def _simplify(points):
    """Drop repeated points and the middle point of three on one line."""
    out: list[tuple[float, float]] = []
    for p in points:
        p = (float(p[0]), float(p[1]))
        if out and abs(out[-1][0] - p[0]) < 0.01 and abs(out[-1][1] - p[1]) < 0.01:
            continue
        while len(out) >= 2 and ((abs(out[-2][0] - out[-1][0]) < 0.01 and abs(out[-1][0] - p[0]) < 0.01)
                                 or (abs(out[-2][1] - out[-1][1]) < 0.01 and abs(out[-1][1] - p[1]) < 0.01)):
            out.pop()
        out.append(p)
    return out


# ====================================================================== text placement
def _overlap(a, b, margin=0.0) -> bool:
    return a[0] < b[2] + margin and b[0] < a[2] + margin and a[1] < b[3] + margin and b[1] < a[3] + margin


def _segment_rect(p, q, margin=1.5):
    return (min(p[0], q[0]) - margin, min(p[1], q[1]) - margin, max(p[0], q[0]) + margin, max(p[1], q[1]) + margin)


def _end_candidates(points, w, h, decoration, sides):
    """Rectangles beside the first segments of a path that starts at a box, nearest to the box first."""
    for k in range(min(3, len(points) - 1)):
        a, b = points[k], points[k + 1]
        length = abs(b[0] - a[0]) + abs(b[1] - a[1])
        if length < 1:
            continue
        horizontal = abs(a[1] - b[1]) < 0.01
        sign = 1 if (b[0] > a[0] if horizontal else b[1] > a[1]) else -1
        extent = w if horizontal else h
        offsets = list(range(3, int(length - extent) + 1, 5)) or [max(0.0, (length - extent) / 2)]
        for s in offsets:
            for side in sides:
                o = 11 if k == 0 and s < decoration + 6 else 4
                if horizontal:
                    x0 = a[0] + s if sign > 0 else a[0] - s - w
                    y0 = a[1] - o - h if side == 0 else a[1] + o
                else:
                    y0 = a[1] + s if sign > 0 else a[1] - s - h
                    x0 = a[0] + o if side == 0 else a[0] - o - w
                yield (x0, y0, x0 + w, y0 + h)


def _middle_candidates(points, w, h):
    segs = [(p, q) for p, q in zip(points, points[1:]) if abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 16]
    segs.sort(key=lambda s: -(abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1])))
    for p, q in segs:
        if abs(p[0] - q[0]) < 0.01:                                         # vertical
            lo, hi = sorted((p[1], q[1]))
            for frac in (0.5, 0.35, 0.65, 0.2, 0.8):
                cy = lo + (hi - lo) * frac
                for side in (1, -1):
                    x = p[0] + 7 if side == 1 else p[0] - 7 - w
                    yield (x, cy - h / 2, x + w, cy + h / 2)
        else:                                                               # horizontal
            lo, hi = sorted((p[0], q[0]))
            for frac in (0.5, 0.35, 0.65, 0.2, 0.8):
                cx = lo + (hi - lo) * frac
                for side in (-1, 1):
                    y = p[1] - 6 - h if side == -1 else p[1] + 6
                    yield (cx - w / 2, y, cx + w / 2, y + h)


# ====================================================================== layout
def build_layout(entry: dict, project: Project) -> dict:
    """Positions of every class box, relation path and text rectangle. Raises DiagramError on an invalid entry."""
    _require_valid(entry, project)
    classes, relations = _model(entry)
    best = None
    for scale in SCALES:
        layout = _layout(classes, relations, scale)
        if best is None or len(layout["warnings"]) < len(best["warnings"]):
            best = layout
        if not layout["warnings"]:
            break
    return best


def _layout(classes: list[dict], relations: list[dict], scale: float) -> dict:
    nodes = []
    index_of: dict[str, int] = {}
    for c in classes:
        node = dict(c)
        _size_box(node)
        node["extra"] = 0.0
        node["loop_base"] = 0.0
        index_of[c["id"]] = len(nodes)
        nodes.append(node)
    count = len(nodes)
    rels = [dict(r, index=i, src=index_of[r["from"]], dst=index_of[r["to"]]) for i, r in enumerate(relations)]
    flow = [r for r in rels if r["src"] != r["dst"]]
    loops: dict[int, list[dict]] = {}
    for r in rels:
        if r["src"] == r["dst"]:
            loops.setdefault(r["src"], []).append(r)
    for n, group in loops.items():
        span = 44 if any(r["from_role"] or r["to_role"] for r in group) else 30
        label_w = max((text_width(r["label"], LABEL_SIZE) for r in group if r["label"]), default=0)
        need = 26 + (len(group) - 1) * (span + 52) + span + 30
        nodes[n].update(loop_span=span, loop_slot=span + 52, extra=LOOP_W + 12 + (label_w + 8 if label_w else 0),
                        loop_need=need, loop_base=need + 14)
        nodes[n]["h"] = max(nodes[n]["h"], need)

    # ---- rows: ranks from the hierarchy, order from a walk through the relations, rows cut to the page width
    inheritance = [r for r in flow if r["kind"] in INHERITANCE]
    # every relation points down the page (a parent above its children, a whole above its parts, `from` above `to`);
    # inheritance goes first and a relation that would close a cycle is left out of the ranking
    below: list[list[int]] = [[] for _ in range(count)]

    def reaches(a: int, b: int) -> bool:
        stack, visited = [a], {a}
        while stack:
            u = stack.pop()
            if u == b:
                return True
            for v in below[u]:
                if v not in visited:
                    visited.add(v)
                    stack.append(v)
        return False

    for r in inheritance + [r for r in flow if r["kind"] not in INHERITANCE]:
        up, down = (r["dst"], r["src"]) if r["kind"] in INHERITANCE else (r["src"], r["dst"])
        if not reaches(down, up):
            below[up].append(down)
    rank = [0] * count
    for _ in range(count):
        changed = False
        for u in range(count):
            for v in below[u]:
                if rank[v] < rank[u] + 1:
                    rank[v] = rank[u] + 1
                    changed = True
        if not changed:
            break
    has_parent = {v for u in range(count) for v in below[u]}
    for u in range(count):                                         # a class nothing points to sits just above its first child
        if u not in has_parent and below[u]:
            rank[u] = min(rank[v] for v in below[u]) - 1
    adj: list[set[int]] = [set() for _ in range(count)]
    for r in flow:
        adj[r["src"]].add(r["dst"])
        adj[r["dst"]].add(r["src"])
    degree = [len(a) for a in adj]
    order: list[int] = []
    seen: set[int] = set()
    for start in sorted(range(count), key=lambda i: (-degree[i], i)):
        if start in seen:
            continue
        seen.add(start)
        queue = [start]
        while queue:
            u = queue.pop(0)
            order.append(u)
            for v in sorted(adj[u], key=lambda v: (-degree[v], v)):
                if v not in seen:
                    seen.add(v)
                    queue.append(v)
    depth = max(rank) + 1
    rows: list[list[int]] = [[u for u in order if rank[u] == r] for r in range(depth)]

    def sweep(indices, toward: int) -> None:
        for r in indices:
            pos = {u: (i + 0.5) / len(row) for row in rows for i, u in enumerate(row)}

            def key(u: int) -> float:
                ns = [pos[m] for m in adj[u] if rank[m] == r + toward]
                return sum(ns) / len(ns) if ns else pos[u]
            rows[r] = sorted(rows[r], key=key)

    for _ in range(3):
        sweep(range(1, depth), -1)
        sweep(range(depth - 2, -1, -1), 1)

    def width_of(u: int) -> float:
        return nodes[u]["w"] + nodes[u]["extra"]

    children = {r["src"] for r in inheritance}
    final_rows: list[list[int]] = []
    last_cut: list[int] | None = None                  # the last row of the latest rank that had to be cut
    for row in rows:
        if last_cut is not None:
            # a class of the next rank may fill the last cut row when it relates to none of its classes and fits
            used = sum(width_of(u) for u in last_cut) + GAP_ROWS * (len(last_cut) - 1)
            rest = []
            for u in row:
                if not adj[u] & set(last_cut) and used + GAP_ROWS + width_of(u) <= ROW_LIMIT:
                    last_cut.append(u)
                    used += GAP_ROWS + width_of(u)
                else:
                    rest.append(u)
            row = rest
            if not row:
                continue
        if sum(width_of(u) for u in row) + GAP_ROWS * (len(row) - 1) <= ROW_LIMIT:
            final_rows.append(row)
            last_cut = None
            continue
        chunks: list[list[int]] = []
        current: list[int] = []
        used = 0.0
        for u in row:
            add = width_of(u) + (GAP_ROWS if current else 0)
            if current and used + add > ROW_LIMIT:
                chunks.append(current)
                current, used, add = [], 0.0, width_of(u)
            current.append(u)
            used += add
        chunks.append(current)
        if not any(u in children for u in row):                    # a snake keeps the end of a row above the start of the next
            chunks = [c if k % 2 == 0 else c[::-1] for k, c in enumerate(chunks)]
        final_rows.extend(chunks)
        last_cut = final_rows[-1]
    rows = final_rows
    row_of = {u: r for r, row in enumerate(rows) for u in row}
    col_of = {u: i for row in rows for i, u in enumerate(row)}

    # ---- ports: which side every relation end uses
    tokens: dict[int, dict] = {}
    ports: dict[tuple[int, str], list[int]] = {}

    def new_token(node: int, side: str, others: list[int]) -> int:
        t = len(tokens)
        tokens[t] = {"node": node, "side": side, "others": others}
        ports.setdefault((node, side), []).append(t)
        return t

    groups: dict[tuple, dict] = {}
    for r in flow:
        a, b = r["src"], r["dst"]
        r["group"] = None
        if r["kind"] in INHERITANCE and row_of[a] > row_of[b]:
            key = (b, r["kind"], row_of[a])
            groups.setdefault(key, {"parent": b, "kind": r["kind"], "row": row_of[a], "rels": []})["rels"].append(r)
            r["group"] = key
            r["tok_s"], r["tok_d"] = new_token(a, "top", [b]), None
            continue
        if row_of[a] != row_of[b]:
            sa, sb = ("bottom", "top") if row_of[a] < row_of[b] else ("top", "bottom")
        elif abs(col_of[a] - col_of[b]) == 1:
            sa, sb = ("right", "left") if col_of[a] < col_of[b] else ("left", "right")
        else:
            sa = sb = "top"
        r["tok_s"], r["tok_d"] = new_token(a, sa, [b]), new_token(b, sb, [a])
    for key, g in groups.items():
        g["ptok"] = new_token(g["parent"], "bottom", [r["src"] for r in g["rels"]])
    for (n, side), toks in ports.items():
        if side in ("top", "bottom"):
            nodes[n]["w"] = max(nodes[n]["w"], 36 * (len(toks) + 1))
        else:
            base = nodes[n]["loop_base"] if side == "right" else 24
            nodes[n]["h"] = max(nodes[n]["h"], (base if base else 24) + PORT_STEP * (len(toks) - 1) + 16)

    # ---- x positions
    incident = [len(a) for a in adj]
    tracks_between = {}
    for row in rows:
        for a, b in zip(row, row[1:]):
            tracks_between[(a, b)] = math.ceil((3 + min(3, (incident[a] + incident[b]) // 4)) * scale)

    def gap(a: int, b: int) -> float:
        return 2 * STUB + TRACK * (tracks_between[(a, b)] - 1)

    cx: dict[int, float] = {}
    for row in rows:
        x = 0.0
        for k, u in enumerate(row):
            if k:
                x += gap(row[k - 1], u)
            cx[u] = x + nodes[u]["w"] / 2
            x += nodes[u]["w"] + nodes[u]["extra"]

    def place(row: list[int], desired: dict[int, float]) -> None:
        xs: list[float] = []
        for i, u in enumerate(row):
            lo = -1e9
            if i:
                p = row[i - 1]
                lo = xs[-1] + nodes[p]["w"] / 2 + nodes[p]["extra"] + gap(p, u) + nodes[u]["w"] / 2
            xs.append(max(desired[u], lo))
        if row:
            shift = sum(desired[u] - x for u, x in zip(row, xs)) / len(row)
            xs = [x + shift for x in xs]
            for i in range(1, len(xs)):
                p = row[i - 1]
                xs[i] = max(xs[i], xs[i - 1] + nodes[p]["w"] / 2 + nodes[p]["extra"] + gap(p, row[i]) + nodes[row[i]]["w"] / 2)
        for u, x in zip(row, xs):
            cx[u] = x

    def wish(u: int, rows_ok) -> float:
        ns = [cx[m] for m in adj[u] if rows_ok(row_of[m])]
        return sum(ns) / len(ns) if ns else cx[u]

    for _ in range(8):
        for r in range(1, len(rows)):
            place(rows[r], {u: wish(u, lambda rm, r=r: rm < r) for u in rows[r]})
        for r in range(len(rows) - 2, -1, -1):
            place(rows[r], {u: wish(u, lambda rm, r=r: rm > r) for u in rows[r]})

    # ---- y positions: the gap between two rows holds as many tracks as lines may need
    through = [0] * max(len(rows) - 1, 0)
    above = [0] * (len(rows) + 1)
    for key, g in groups.items():
        for k in range(row_of[g["parent"]], g["row"]):
            through[k] += 1
    for r in flow:
        if r["group"] is not None:
            continue
        a, b = row_of[r["src"]], row_of[r["dst"]]
        if a != b:
            for k in range(min(a, b), max(a, b)):
                through[k] += 1
        elif r["tok_s"] is not None and tokens[r["tok_s"]]["side"] == "top":
            above[a] += 1
    gap_tracks = [math.ceil(min(10, max(3, 1 + through[k] + above[k + 1])) * scale) for k in range(len(rows) - 1)]
    row_h = [max(nodes[u]["h"] for u in row) for row in rows]
    top = {}
    y = 0.0
    row_top = []
    for r, row in enumerate(rows):
        row_top.append(y)
        for u in row:
            top[u] = y
        y += row_h[r] + (2 * STUB + TRACK * (gap_tracks[r] - 1) if r < len(rows) - 1 else 0)

    def box(u: int):
        return (cx[u] - nodes[u]["w"] / 2, top[u], cx[u] + nodes[u]["w"] / 2, top[u] + nodes[u]["h"])

    # ---- port coordinates
    point: dict[int, tuple[float, float]] = {}
    for (n, side), toks in ports.items():
        l, t, r_, d = box(n)
        if side in ("top", "bottom"):
            toks.sort(key=lambda tk: (sum(cx[o] for o in tokens[tk]["others"]) / len(tokens[tk]["others"]), tk))
            for k, tk in enumerate(toks):
                x = l + 10 + (r_ - l - 20) * (k + 1) / (len(toks) + 1)
                point[tk] = (x, t if side == "top" else d)
        else:
            base = nodes[n]["loop_base"] if side == "right" and nodes[n]["loop_base"] else 24
            toks.sort()
            for k, tk in enumerate(toks):
                point[tk] = (l if side == "left" else r_, t + base + PORT_STEP * k)

    def stub(tk: int) -> tuple[float, float]:
        x, y_ = point[tk]
        dx, dy = DIRS[OUTWARD[tokens[tk]["side"]]]
        return x + dx * STUB, y_ + dy * STUB

    # ---- the grid
    xs: list[float] = []
    ys: list[float] = []
    obstacles: list[tuple[float, float, float, float]] = []
    for u in range(count):
        l, t, r_, d = box(u)
        obstacles.append((l, t, r_, d))
        if nodes[u]["extra"]:
            obstacles.append((r_, t, r_ + nodes[u]["extra"], t + nodes[u]["loop_need"]))
        xs += [l - STUB, r_ + STUB, r_ + nodes[u]["extra"] + STUB]
        ys += [d + STUB, t - STUB]
    for tk in tokens:
        xs.append(point[tk][0])
        ys.append(point[tk][1])
        sx, sy = stub(tk)
        xs.append(sx)
        ys.append(sy)
    for r, row in enumerate(rows):
        bottom = max(top[u] + nodes[u]["h"] for u in row)
        if r < len(rows) - 1:
            ys += [bottom + STUB + TRACK * k for k in range(gap_tracks[r])]
            ys += [row_top[r + 1] - STUB - TRACK * k for k in range(gap_tracks[r])]
        for a, b in zip(row, row[1:]):
            lo = box(a)[2] + nodes[a]["extra"] + STUB
            xs += [lo + TRACK * k for k in range(tracks_between[(a, b)])]
        first, last = row[0], row[-1]
        xs += [box(first)[0] - STUB - TRACK * k for k in range(4)]
        xs += [box(last)[2] + nodes[last]["extra"] + STUB + TRACK * k for k in range(4)]
    ys += [row_top[0] - STUB - TRACK * k for k in range(3 + above[0])]
    last_bottom = max(top[u] + nodes[u]["h"] for u in rows[-1])
    ys += [last_bottom + STUB + TRACK * k for k in range(4)]

    # ---- trees of generalizations and realizations first, then every other relation, short ones first
    paths: dict[int, list] = {}
    heads: dict[int, bool] = {}
    warnings: list[str] = []
    for key in groups:
        g = groups[key]
        kids = sorted(g["rels"], key=lambda r: r["index"])
        px, py = point[g["ptok"]]
        kx = [point[r["tok_s"]][0] for r in kids]
        for k in kx:
            xs.append(k)
        xs.append(min(max(px, min(kx)), max(kx)))
    grid = _Grid(xs, ys, obstacles)
    for key in sorted(groups, key=lambda k: (groups[k]["parent"], groups[k]["row"], k[1])):
        g = groups[key]
        kids = sorted(g["rels"], key=lambda r: r["index"])
        px, py = point[g["ptok"]]
        child_points = [point[r["tok_s"]] for r in kids]
        bar_y = child_points[0][1] - STUB
        kx = [p[0] for p in child_points]
        jx = min(max(px, min(kx)), max(kx))
        found = grid.route((px, py + STUB), 1, (jx, bar_y), 1)
        if found is None:
            warnings.append(f"a line of {nodes[g['parent']]['id']} could not avoid a box")
            found = [(px, py + STUB), (jx, bar_y)]
        grid.mark(found)
        grid.mark([(min(kx), bar_y), (max(kx), bar_y)])
        trunk = [(px, py)] + found
        for k, r in enumerate(kids):
            cp = child_points[k]
            own = [cp, (cp[0], bar_y), (jx, bar_y)]
            if k == 0:
                own += list(reversed(trunk))
            paths[r["index"]] = _simplify(own)
            heads[r["index"]] = k == 0
    others = [r for r in flow if r["group"] is None]
    others.sort(key=lambda r: (abs(point[r["tok_s"]][0] - point[r["tok_d"]][0]) + abs(point[r["tok_s"]][1] - point[r["tok_d"]][1]),
                               r["index"]))
    for r in others:
        ts, td = r["tok_s"], r["tok_d"]
        a, b = stub(ts), stub(td)
        found = grid.route(a, OUTWARD[tokens[ts]["side"]], b, (OUTWARD[tokens[td]["side"]] + 2) % 4)
        if found is None:
            warnings.append(f"a line from {r['from']} to {r['to']} could not avoid a box")
            found = [a, b]
        grid.mark(found)
        for s in (a, b):
            grid.hnodes.add(grid.node(s))
            grid.vnodes.add(grid.node(s))
        paths[r["index"]] = _simplify([point[ts]] + found + [point[td]])
        heads[r["index"]] = True
    for n, group in loops.items():
        l, t, r_, d = box(n)
        for k, r in enumerate(sorted(group, key=lambda g_: g_["index"])):
            y1 = t + 26 + k * nodes[n]["loop_slot"]
            y2 = y1 + nodes[n]["loop_span"]
            paths[r["index"]] = [(r_, y1), (r_ + LOOP_W, y1), (r_ + LOOP_W, y2), (r_, y2)]
            heads[r["index"]] = True

    # ---- texts
    box_rects = [box(u) for u in range(count)]
    segments = [(p, q) for pts in paths.values() for p, q in zip(pts, pts[1:])]
    segment_rects = [_segment_rect(p, q) for p, q in segments]
    placed: list[tuple[float, float, float, float]] = []
    labels: list[dict] = []

    def free_hits(rect) -> int:
        hits = sum(_overlap(rect, b, 1) for b in box_rects) + sum(_overlap(rect, p, 2) for p in placed)
        return hits + sum(_overlap(rect, s) for s in segment_rects)

    def put(text: str, candidates, rel: dict, role: str) -> None:
        w, h = text_width(text, LABEL_SIZE) + 4, LABEL_LH
        best, best_hits = None, 10 ** 9
        for rect in candidates(w, h):
            hits = free_hits(rect)
            if hits < best_hits:
                best, best_hits = rect, hits
                if not hits:
                    break
        if best is None:
            x, y_ = paths[rel["index"]][0]
            best, best_hits = (x + 6, y_ + 6, x + 6 + w, y_ + 6 + h), 1
        placed.append(best)
        labels.append({"text": text, "x": best[0], "y": best[1], "w": best[2] - best[0], "h": best[3] - best[1],
                       "relation": rel["index"], "role": role})
        if best_hits:
            warnings.append(f"text '{text}' of relation {rel['from']} -> {rel['to']} overlaps another element")

    def decoration(rel: dict, end: str) -> int:
        if end == "from":
            return DIAMOND_LEN if rel["kind"] in ("aggregation", "composition") else 0
        if rel["kind"] in INHERITANCE:
            return 16
        return 14 if rel["kind"] == "dependency" or (rel["kind"] == "association" and rel["navigable"]) else 0

    for r in rels:
        pts = paths[r["index"]]
        for text, end, sides, role in ((r["from_mult"], "from", (0, 1), "multiplicity"), (r["to_mult"], "to", (0, 1), "multiplicity"),
                                       (r["from_role"], "from", (1, 0), "role"), (r["to_role"], "to", (1, 0), "role")):
            if text:
                line = pts if end == "from" else pts[::-1]
                put(text, lambda w, h, line=line, end=end, sides=sides, r=r: _end_candidates(line, w, h, decoration(r, end), sides),
                    r, role)
    for r in rels:
        if r["label"]:
            put(r["label"], lambda w, h, r=r: _middle_candidates(paths[r["index"]], w, h), r, "label")

    return _finish(nodes, box, paths, heads, rels, labels, warnings)


def _finish(nodes, box, paths, heads, rels, labels, warnings: list[str]) -> dict:
    xs, ys = [], []
    for u in range(len(nodes)):
        l, t, r, d = box(u)
        xs += [l, r]
        ys += [t, d]
    for pts in paths.values():
        for x, y in pts:
            xs.append(x)
            ys.append(y)
    for label in labels:
        xs += [label["x"], label["x"] + label["w"]]
        ys += [label["y"], label["y"] + label["h"]]
    dx, dy = MARGIN - min(xs), MARGIN - min(ys)
    classes = []
    for u, node in enumerate(nodes):
        l, t, r, d = box(u)
        y = t + dy
        compartments = []
        y += node["head_h"]
        for comp in node["compartments"]:
            compartments.append({"kind": comp["kind"], "y": y, "h": comp["h"], "members": comp["members"]})
            y += comp["h"]
        classes.append({"id": node["id"], "name": node["name"], "kind": node["kind"], "abstract": node["abstract"],
                        "keyword": node["keyword"], "name_lines": node["name_lines"], "head_h": node["head_h"],
                        "x": l + dx, "y": t + dy, "w": r - l, "h": d - t, "compartments": compartments})
    out_relations = []
    for rel in rels:
        pts = [(x + dx, y + dy) for x, y in paths[rel["index"]]]
        out_relations.append({"index": rel["index"], "from": rel["from"], "to": rel["to"], "kind": rel["kind"],
                              "navigable": rel["navigable"], "points": pts, "head": heads[rel["index"]],
                              "dashed": rel["kind"] in ("realization", "dependency"),
                              "loop": rel["src"] == rel["dst"]})
    out_labels = [dict(label, x=label["x"] + dx, y=label["y"] + dy) for label in labels]
    width = max(xs) - min(xs) + 2 * MARGIN
    warnings = list(warnings)
    if width > PAGE_W:
        warnings.append(f"the diagram is {width:.0f} px wide, more than a page ({PAGE_W} px): "
                        "split the classes into two diagrams")
    return {"width": width, "height": max(ys) - min(ys) + 2 * MARGIN, "classes": classes, "relations": out_relations,
            "labels": out_labels, "warnings": warnings}


# ====================================================================== drawing
def _diamond(tip, toward, filled: bool):
    """Diamond whose tip is on the box; returns (svg, far vertex) and the line starts at the far vertex."""
    ux, uy = toward[0] - tip[0], toward[1] - tip[1]
    length = math.hypot(ux, uy) or 1.0
    ux, uy = ux / length, uy / length
    far = (tip[0] + ux * DIAMOND_LEN, tip[1] + uy * DIAMOND_LEN)
    mid = (tip[0] + ux * DIAMOND_LEN / 2, tip[1] + uy * DIAMOND_LEN / 2)
    corners = [tip, (mid[0] - uy * DIAMOND_HALF, mid[1] + ux * DIAMOND_HALF), far,
               (mid[0] + uy * DIAMOND_HALF, mid[1] - ux * DIAMOND_HALF)]
    d = " ".join(f"{fx(x)},{fx(y)}" for x, y in corners)
    fill = STROKE if filled else "white"
    return f'<polygon points="{d}" fill="{fill}" stroke="{STROKE}" stroke-width="2" stroke-linejoin="miter"/>', far


def _member_svg(x: float, top: float, member: dict) -> list[str]:
    """The lines of one member; a continuation line is indented."""
    lines = member["lines"]
    out = [text_block(x, top + MEMBER_LH / 2, lines[:1], MEMBER_SIZE, anchor="start", line_height=MEMBER_LH,
                      italic=member["italic"])]
    if len(lines) > 1:
        rest = lines[1:]
        out.append(text_block(x + INDENT, top + MEMBER_LH + len(rest) * MEMBER_LH / 2, rest, MEMBER_SIZE, anchor="start",
                              line_height=MEMBER_LH, italic=member["italic"]))
    if member["underline"]:
        # rsvg-convert ignores text-decoration, so the underline is a thin line under each wrapped line
        for k, line in enumerate(lines):
            x0 = x + (INDENT if k else 0)
            y = top + MEMBER_LH * (k + 0.5) + MEMBER_SIZE * 0.35 + 3
            out.append(line_path([(x0, y), (x0 + drawn_width(line, MEMBER_SIZE), y)], width=1))
    return out


def _draw(layout: dict) -> str:
    out = svg_open(layout["width"], layout["height"])
    for rel in layout["relations"]:
        pts = list(rel["points"])
        kind = rel["kind"]
        extra = []
        if kind in ("aggregation", "composition"):
            mark, pts[0] = _diamond(pts[0], pts[1], kind == "composition")
            extra.append(mark)
        if rel["head"]:
            if kind in INHERITANCE:
                head, pts[-1] = arrow_hollow(pts[-1], pts[-2])
                extra.append(head)
            elif kind == "dependency" or (kind == "association" and rel["navigable"]):
                extra.append(arrow_open(pts[-1], pts[-2]))
        out.append(line_path(pts, dashed=rel["dashed"]))
        out.extend(extra)
    for c in layout["classes"]:
        out.append(rounded_rect(c["x"], c["y"], c["w"], c["h"], 0))
        cx = c["x"] + c["w"] / 2
        y = c["y"] + HEAD_PAD
        if c["keyword"]:
            out.append(text_block(cx, y + KEYWORD_LH / 2, [c["keyword"]], KEYWORD_SIZE, line_height=KEYWORD_LH))
            y += KEYWORD_LH
        out.append(text_block(cx, y + len(c["name_lines"]) * NAME_LH / 2, c["name_lines"], NAME_SIZE, bold=True,
                              italic=c["abstract"], line_height=NAME_LH))
        for comp in c["compartments"]:
            out.append(line_path([(c["x"], comp["y"]), (c["x"] + c["w"], comp["y"])], width=1.5))
            row_top = comp["y"] + MEMBER_PAD
            for member in comp["members"]:
                out.extend(_member_svg(c["x"] + PAD_X, row_top, member))
                row_top += len(member["lines"]) * MEMBER_LH
    for label in layout["labels"]:
        out.append(text_block(label["x"] + label["w"] / 2, label["y"] + label["h"] / 2, [label["text"]], LABEL_SIZE,
                              line_height=LABEL_LH))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render(entry: dict, project: Project) -> tuple[str, list[str]]:
    """The SVG text and the layout warnings. Raises DiagramError when `check` reports an error."""
    layout = build_layout(entry, project)
    return _draw(layout), list(layout["warnings"])
