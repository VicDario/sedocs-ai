"""Entity-relationship diagram (`type: er`), drawn in crow's foot notation.

`check` validates one entry of `diagrams:` and never raises. `build_layout` turns a valid entry into a plain
dict of positions (entity boxes, relationship paths, end symbols, label boxes) and `render` draws that dict.

Layout in short: entities sit on a grid of at most three columns, placed so that related entities are
neighbours. Between the rows and between the columns run channels that hold no box. A relationship leaves its
entities by a side port and runs in the channels only, in one of three shapes: horizontal-vertical-horizontal,
vertical-horizontal-vertical, or (when it crosses two or more rows and changes column) vertical-horizontal-
vertical-horizontal. Lanes of one channel are shared only by lines whose spans on the grid are disjoint, so a
line never crosses a box. Each end carries a crow's foot symbol in a straight stub outside the box. Labels are
placed beside a segment of their own line at the first spot that overlaps nothing; when none is free, the
channels are widened and everything is tried again.
"""
from __future__ import annotations

import math

from .model import Issue, Project
from .svg import (STROKE, drawn_width, esc, fx, line_path, svg_open, text_block, text_width, wrap_label)
from .usecase import DiagramError

TYPE = "er"
TOP_KEYS = ("id", "type", "title", "use_case", "entities", "relationships")
ENTITY_KEYS = ("id", "name", "description", "attributes")
ATTRIBUTE_KEYS = ("name", "type", "pk", "fk", "required", "unique", "description")
RELATIONSHIP_KEYS = ("from", "to", "from_card", "to_card", "label", "identifying")
CARDINALITIES = ("1", "0..1", "1..*", "0..*")
MANY = ("1..*", "0..*")

HEAD_SIZE, HEAD_LH = 19, 24
NAME_SIZE, TYPE_SIZE, KEY_SIZE = 17, 16, 15
ROW_LH, ROW_PAD = 20, 4
PAD_X, PAD_Y = 12, 8
COL_GAP = 14
MIN_W = 170
HEAD_CHARS, NAME_CHARS, TYPE_CHARS = 30, 26, 22
KEY_MIN_W = 26
LABEL_SIZE, LABEL_LH, LABEL_CHARS = 16, 20, 20
LABEL_PAD = 4

PORT_STEP = 30        # distance between two ports on one side of a box
PORT_TOP = 30         # first port of a left or right side, measured from the top of the box
PORT_END = 22         # least distance from a port to the end of its side
STUB = 34             # straight stretch from a box to the first bend: the end symbol lives there
LANE_STEP = 22
SYM_LEN = 28          # reach of an end symbol along the line
SYM_HALF = 10         # half width of the zone an end symbol occupies
OFFSET = 12           # distance between a label and the line it belongs to
MARGIN = 24
MAX_PAGE = 1300
MIN_V_GAP, MIN_H_GAP = 110, 84
SCALES = (1.0, 1.25, 1.6, 2.0, 2.6)


# ====================================================================== check
def _scalar(value) -> bool:
    return isinstance(value, (str, int, float, bool))


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _card(value) -> str | None:
    """The cardinality as one of CARDINALITIES, or None when the value is not one."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = str(value).strip()
    return text if text in CARDINALITIES else None


def check(entry, project: Project) -> list[Issue]:
    """Every problem of the entry; never raises."""
    issues: list[Issue] = []
    try:
        _check(entry, project, issues)
    except Exception as exc:  # pragma: no cover - the checks above are written to make this unreachable
        issues.append(Issue("error", "er-invalid", f"diagram '?': the entry could not be read ({type(exc).__name__}); "
                                                   "check its structure"))
    return issues


def _check(entry, project: Project, issues: list[Issue]) -> None:
    did = _text(entry.get("id")) if isinstance(entry, dict) and _scalar(entry.get("id")) else ""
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
            error("er-invalid", f"'{key}' of {where} must be plain text")

    def flag(mapping: dict, key: str, where: str) -> bool:
        value = mapping.get(key)
        if value is not None and not isinstance(value, bool):
            error("er-not-boolean", f"'{key}' of {where} must be true or false, not {value!r}")
            return False
        return value is True

    if not isinstance(entry, dict):
        error("er-invalid", "the entry must be a mapping with 'id', 'type', 'entities' and 'relationships'")
        return
    unknown_keys(entry, TOP_KEYS, "the diagram")
    if not did:
        error("missing-field", "'id' is missing: give the diagram a short id such as 'ER-01'"
              if entry.get("id") is None or entry.get("id") == "" else "'id' must be plain text")
    if "type" not in entry:
        error("missing-field", "'type' is missing: write 'type: er'")
    elif entry.get("type") != TYPE:
        error("er-invalid", f"'type' is {entry.get('type')!r}: this checker handles 'er' only")
    optional_text(entry, "title", "the diagram")
    use_case = entry.get("use_case")
    if use_case is not None:
        if not _scalar(use_case):
            error("er-invalid", "'use_case' must be the id of a use case")
        elif project.use_case(str(use_case)) is None:
            error("unknown-use-case", f"use case '{use_case}' is not in the model: use one of its ids or remove 'use_case'")

    # -------------------------------------------------------------- entities
    raw_entities = entry.get("entities")
    if raw_entities is not None and not isinstance(raw_entities, list):
        error("er-invalid", "'entities' must be a list of entities")
        raw_entities = []
    entity_ids: list[str] = []
    references: list[tuple[str, str, object]] = []          # entity id, attribute name, raw fk
    primary: dict[str, bool] = {}
    attribute_count: dict[str, int] = {}
    for i, raw in enumerate(raw_entities or [], start=1):
        where = f"entity #{i}"
        if not isinstance(raw, dict):
            error("er-invalid", f"{where} must be a mapping with at least an 'id'")
            continue
        unknown_keys(raw, ENTITY_KEYS, where)
        eid = raw.get("id")
        if not _scalar(eid) or not _text(eid):
            error("missing-field", f"{where} has no usable 'id': every entity needs a short id")
            continue
        eid = _text(eid)
        where = f"entity '{eid}'"
        known = eid in entity_ids
        if known:
            error("duplicate-id", f"{where} is defined twice: every entity needs its own id")
        else:
            entity_ids.append(eid)
        for key in ("name", "description"):
            optional_text(raw, key, where)
        attributes = raw.get("attributes")
        if attributes is not None and not isinstance(attributes, list):
            error("er-invalid", f"'attributes' of {where} must be a list of attributes")
            attributes = []
        names: list[str] = []
        has_pk = False
        for j, attr in enumerate(attributes or [], start=1):
            awhere = f"attribute #{j} of {where}"
            if not isinstance(attr, dict):
                error("er-invalid", f"{awhere} must be a mapping with at least a 'name'")
                continue
            unknown_keys(attr, ATTRIBUTE_KEYS, awhere)
            for key in ("type", "description"):
                optional_text(attr, key, awhere)
            pk = flag(attr, "pk", awhere)
            flag(attr, "required", awhere)
            flag(attr, "unique", awhere)
            name = attr.get("name")
            if not _scalar(name) or not _text(name):
                error("missing-field", f"{awhere} has no 'name': give every attribute a name")
                continue
            name = _text(name)
            awhere = f"attribute '{name}' of {where}"
            if name in names:
                error("er-duplicate-attribute", f"{awhere} is defined twice: attribute names must be unique inside an entity")
            names.append(name)
            has_pk = has_pk or pk
            if attr.get("fk") is not None:
                references.append((eid, name, attr.get("fk")))
        if not known:
            primary[eid] = has_pk
            attribute_count[eid] = len(names)
    if not entity_ids:
        error("er-no-entities", "the diagram has no entity: add 'entities' with at least one entity")

    for eid, name, fk in references:
        if isinstance(fk, bool) or not _scalar(fk) or _text(fk) not in entity_ids:
            error("er-unknown-fk", f"attribute '{name}' of entity '{eid}' has fk {fk!r}, which is not the id of an entity of "
                                   "this diagram: write the id of the entity it references")

    # -------------------------------------------------------------- relationships
    raw_relationships = entry.get("relationships")
    if raw_relationships is not None and not isinstance(raw_relationships, list):
        error("er-invalid", "'relationships' must be a list of relationships")
        raw_relationships = []
    valid: list[tuple[int, str, str, str, str]] = []        # index, from, to, from_card, to_card
    for i, raw in enumerate(raw_relationships or [], start=1):
        where = f"relationship #{i}"
        if not isinstance(raw, dict):
            error("er-invalid", f"{where} must be a mapping with 'from', 'to', 'from_card' and 'to_card'")
            continue
        unknown_keys(raw, RELATIONSHIP_KEYS, where)
        optional_text(raw, "label", where)
        flag(raw, "identifying", where)
        ends = []
        for key in ("from", "to"):
            value = raw.get(key)
            if not _scalar(value) or not _text(value):
                error("missing-field", f"{where} has no '{key}': name an entity")
                ends.append(None)
            else:
                ends.append(_text(value))
        if None not in ends:
            where = f"relationship #{i} ({ends[0]} -> {ends[1]})"
        cards = []
        for key in ("from_card", "to_card"):
            value = raw.get(key)
            if value is None:
                error("missing-field", f"{where} has no '{key}': write one of 1, 0..1, 1..*, 0..*")
                cards.append(None)
            elif _card(value) is None:
                error("er-unknown-cardinality", f"{where}: '{key}' is {value!r}: use one of 1, 0..1, 1..*, 0..*")
                cards.append(None)
            else:
                cards.append(_card(value))
        bad = False
        for key, end in zip(("from", "to"), ends):
            if end is not None and end not in entity_ids:
                error("er-unknown-entity", f"{where}: '{key}' refers to '{end}', which is not an entity of this diagram: "
                                           "use the id of one of its entities")
                bad = True
        if None in ends or bad:
            continue
        valid.append((i, ends[0], ends[1], cards[0] or "", cards[1] or ""))

    joined: set[frozenset] = {frozenset((frm, to)) for _, frm, to, _, _ in valid}
    for i, frm, to, from_card, to_card in valid:
        if from_card in MANY and to_card in MANY:
            warning("er-many-to-many", f"relationship #{i} ({frm} -> {to}) is many on both sides: a relational model resolves it "
                                       "with an associative entity that holds a key of each side")
    for eid in entity_ids:
        if not attribute_count.get(eid):
            warning("er-empty-entity", f"entity '{eid}' has no attribute: list at least its primary key")
        elif not primary.get(eid):
            warning("er-no-primary-key", f"entity '{eid}' has attributes but no primary key: mark one with 'pk: true'")
    if len(entity_ids) > 1:
        used = {end for _, frm, to, _, _ in valid for end in (frm, to)}
        for eid in entity_ids:
            if eid not in used:
                warning("er-isolated-entity", f"entity '{eid}' takes part in no relationship: relate it to another entity "
                                              "or remove it")
    for eid, name, fk in references:
        if not isinstance(fk, bool) and _scalar(fk) and _text(fk) in entity_ids and frozenset((eid, _text(fk))) not in joined:
            warning("er-fk-without-relationship", f"attribute '{name}' of entity '{eid}' references '{_text(fk)}' but no "
                                                  f"relationship joins '{eid}' and '{_text(fk)}': add one")


# ====================================================================== model
def _require_valid(entry, project: Project) -> None:
    first = next((i for i in check(entry, project) if i.level == "error"), None)
    if first is not None:
        raise DiagramError(first.message)


def _model(entry: dict) -> dict:
    entities = []
    for raw in entry["entities"]:
        eid = _text(raw["id"])
        attributes = []
        for attr in raw.get("attributes") or []:
            pk = attr.get("pk") is True
            fk = _text(attr.get("fk")) if attr.get("fk") is not None else ""
            attributes.append({"name": _text(attr["name"]), "type": _text(attr.get("type")), "pk": pk, "fk": fk,
                               "key": ", ".join(k for k, on in (("PK", pk), ("FK", bool(fk))) if on)})
        entities.append({"id": eid, "name": _text(raw.get("name")) or eid, "attributes": attributes})
    index = {e["id"]: i for i, e in enumerate(entities)}
    relationships = []
    for i, raw in enumerate(entry.get("relationships") or []):
        relationships.append({"index": i, "from": _text(raw["from"]), "to": _text(raw["to"]), "a": index[_text(raw["from"])],
                              "b": index[_text(raw["to"])], "from_card": _card(raw["from_card"]), "to_card": _card(raw["to_card"]),
                              "label": _text(raw.get("label")), "identifying": raw.get("identifying") is True})
    return {"entities": entities, "relationships": relationships}


# ====================================================================== entity boxes
def _wrap(text: str, chars: int) -> list[str]:
    """Word wrap that also cuts a word longer than the line."""
    out: list[str] = []
    for line in wrap_label(text, chars):
        while len(line) > chars:
            out.append(line[:chars])
            line = line[chars:]
        out.append(line)
    return out or [""]


def _size_entity(ent: dict) -> None:
    """Fill head_lines, rows (relative y, height, texts), column widths and the natural size w0, h0."""
    ent["head_lines"] = _wrap(ent["name"], HEAD_CHARS)
    head_h = len(ent["head_lines"]) * HEAD_LH + 2 * PAD_Y
    rows, y = [], head_h + 3
    for attr in ent["attributes"]:
        name_lines = _wrap(attr["name"], NAME_CHARS)
        type_lines = _wrap(attr["type"], TYPE_CHARS) if attr["type"] else [""]
        h = max(len(name_lines), len(type_lines)) * ROW_LH + 2 * ROW_PAD
        rows.append({"dy": y, "h": h, "key": attr["key"], "pk": attr["pk"], "name_lines": name_lines, "type_lines": type_lines})
        y += h
    key_w = max([text_width(r["key"], KEY_SIZE) for r in rows] + [KEY_MIN_W])
    name_w = max([text_width(line, NAME_SIZE) for r in rows for line in r["name_lines"]] + [0])
    type_w = max([text_width(line, TYPE_SIZE) for r in rows for line in r["type_lines"]] + [0])
    head_w = max(text_width(line, HEAD_SIZE, True) for line in ent["head_lines"]) + 2 * PAD_X
    body_w = 2 * PAD_X + key_w + COL_GAP + name_w + (COL_GAP + type_w if type_w else 0)
    ent.update(rows=rows, head_h=head_h, key_w=key_w, name_w=name_w, type_w=type_w,
               w0=max(MIN_W, head_w, body_w), h0=y + 6 if rows else head_h + 26)


# ====================================================================== grid placement
def _distance_cost(cell: list[tuple[int, int]], pairs: list[tuple[int, int, int]]) -> int:
    total = 0
    for i, j, weight in pairs:
        dr, dc = abs(cell[i][0] - cell[j][0]), abs(cell[i][1] - cell[j][1])
        total += weight * (dr + dc + (1 if dr and dc else 0))
    return total


def _place(count: int, pairs: list[tuple[int, int, int]], ncols: int) -> list[tuple[int, int]]:
    """Cells (row, column) for `count` entities: related entities end up close; empty rows and columns are dropped."""
    rows = math.ceil(count / ncols)
    cells = [(r, c) for r in range(rows) for c in range(ncols)]
    degree = [0] * count
    for i, j, weight in pairs:
        degree[i] += weight
        degree[j] += weight
    weight_to = [[0] * count for _ in range(count)]
    for i, j, weight in pairs:
        weight_to[i][j] += weight
        weight_to[j][i] += weight
    best_cost, best = None, None
    for start in cells[:12]:
        cell: list[tuple[int, int] | None] = [None] * count
        free = list(cells)
        first = max(range(count), key=lambda e: (degree[e], -e))
        cell[first] = start
        free.remove(start)
        placed = [first]
        rest = [e for e in range(count) if e != first]
        while rest:
            nxt = max(rest, key=lambda e: (sum(weight_to[e][p] for p in placed), degree[e], -e))
            near = [(p, weight_to[nxt][p]) for p in placed if weight_to[nxt][p]]

            def spot_cost(spot, near=near):
                return sum(w * (abs(spot[0] - cell[p][0]) + abs(spot[1] - cell[p][1])
                                + (1 if spot[0] != cell[p][0] and spot[1] != cell[p][1] else 0)) for p, w in near)
            spot = min(free, key=spot_cost)
            cell[nxt] = spot
            free.remove(spot)
            placed.append(nxt)
            rest.remove(nxt)
        current = _distance_cost(cell, pairs)
        for _ in range(30):                                  # move or swap while the total distance drops
            improved = False
            for e in range(count):
                for spot in cells:
                    if spot == cell[e]:
                        continue
                    other = next((o for o in range(count) if cell[o] == spot), None)
                    old = cell[e]
                    cell[e] = spot
                    if other is not None:
                        cell[other] = old
                    cost = _distance_cost(cell, pairs)
                    if cost < current:
                        current, improved = cost, True
                    else:
                        cell[e] = old
                        if other is not None:
                            cell[other] = spot
            if not improved:
                break
        if best_cost is None or current < best_cost:
            best_cost, best = current, list(cell)
    used_rows = sorted({c[0] for c in best})
    used_cols = sorted({c[1] for c in best})
    return [(used_rows.index(r), used_cols.index(c)) for r, c in best]


# ====================================================================== routing plan
def _plan(relationships: list[dict], cell: list[tuple[int, int]]) -> list[dict]:
    """Shape, sides, channels and grid spans of every relationship."""
    load: dict[tuple[str, int], int] = {}

    def pick(first: tuple[str, int], second: tuple[str, int]) -> tuple[str, int]:
        return first if load.get(first, 0) <= load.get(second, 0) else second

    plans = []
    for rel in relationships:
        a, b = rel["a"], rel["b"]
        (ra, ca), (rb, cb) = cell[a], cell[b]
        facing = False
        if a == b:
            shape, sides, chans = "HVH", ("R", "R"), [("v", ca + 1)]
        elif ra == rb and abs(ca - cb) == 1:
            shape, sides, chans, facing = "HVH", ("R", "L") if ca < cb else ("L", "R"), [("v", max(ca, cb))], True
        elif ca == cb and abs(ra - rb) == 1:
            shape, sides, chans = "VHV", ("B", "T") if ra < rb else ("T", "B"), [("h", max(ra, rb))]
        elif ra == rb:
            above = pick(("h", ra), ("h", ra + 1))
            shape, sides, chans = "VHV", ("T", "T") if above == ("h", ra) else ("B", "B"), [above]
        elif ca == cb:
            left = pick(("v", ca), ("v", ca + 1))
            shape, sides, chans = "HVH", ("L", "L") if left == ("v", ca) else ("R", "R"), [left]
        elif abs(ra - rb) == 1:
            shape, sides, chans = "VHV", ("B", "T") if rb > ra else ("T", "B"), [("h", max(ra, rb))]
        else:
            down = rb > ra
            shape = "VHVH"
            sides = ("B" if down else "T", "L" if cb > ca else "R")
            chans = [("h", ra + 1 if down else ra), ("v", cb if cb > ca else cb + 1)]
        for chan in chans:
            load[chan] = load.get(chan, 0) + 1
        spans = [(min(ca, cb), max(ca, cb)) if kind == "h" else (min(ra, rb), max(ra, rb)) for kind, _ in chans]
        plans.append({"rel": rel, "shape": shape, "sides": sides, "chans": chans, "spans": spans, "facing": facing})
    return plans


def _assign_lanes(plans: list[dict]) -> dict[tuple[str, int], int]:
    """Lane of every (route, channel use) and the lane count of every channel; lanes are shared by disjoint spans."""
    uses: dict[tuple[str, int], list[tuple[int, int, int, int]]] = {}
    for p, plan in enumerate(plans):
        for slot, chan in enumerate(plan["chans"]):
            lo, hi = plan["spans"][slot]
            uses.setdefault(chan, []).append((lo, hi, p, slot))
    counts: dict[tuple[str, int], int] = {}
    for chan, items in uses.items():
        ends: list[int] = []
        for lo, hi, p, slot in sorted(items):
            for lane, last in enumerate(ends):
                if last < lo:
                    ends[lane] = hi
                    break
            else:
                lane = len(ends)
                ends.append(hi)
            plans[p].setdefault("lanes", {})[slot] = lane
        counts[chan] = len(ends)
    return counts


def _ports(plans: list[dict], cell: list[tuple[int, int]]) -> dict[tuple[int, str], list[tuple[int, int]]]:
    """Per (entity, side), the (route, end) pairs from the first port to the last, ordered to avoid crossings."""
    found: dict[tuple[int, str], list[tuple]] = {}
    for p, plan in enumerate(plans):
        rel = plan["rel"]
        for end, (ent, other, side) in enumerate(((rel["a"], rel["b"], plan["sides"][0]), (rel["b"], rel["a"], plan["sides"][1]))):
            orow, ocol = cell[other]
            rank = 0 if plan["facing"] else 2 if ent == other else 1      # a straight line first, a loop last
            key = (ocol, orow, p, end) if side in "TB" else (rank, orow, ocol, p, end)
            found.setdefault((ent, side), []).append((key, p, end))
    return {k: [(p, end) for _, p, end in sorted(v)] for k, v in found.items()}


# ====================================================================== geometry
def _intersects(rect, other, margin=0.0) -> bool:
    return (rect[0] < other[2] + margin and other[0] - margin < rect[2]
            and rect[1] < other[3] + margin and other[1] - margin < rect[3])


def _seg_box(p, q, margin=0.0):
    return (min(p[0], q[0]) - margin, min(p[1], q[1]) - margin, max(p[0], q[0]) + margin, max(p[1], q[1]) + margin)


def _clean(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop repeated points and middle points of a straight run."""
    out: list[tuple[float, float]] = []
    for pt in points:
        if out and abs(out[-1][0] - pt[0]) < 0.01 and abs(out[-1][1] - pt[1]) < 0.01:
            continue
        out.append(pt)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        if (abs(a[0] - b[0]) < 0.01 and abs(b[0] - c[0]) < 0.01) or (abs(a[1] - b[1]) < 0.01 and abs(b[1] - c[1]) < 0.01):
            del out[i]
        else:
            i += 1
    return out


def _candidates(points, w, h):
    """Boxes beside the segments of a path: the middle segment first, then the longer ones; both sides of each."""
    segs = [(p, q) for p, q in zip(points, points[1:]) if abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 16]
    total = sum(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in zip(points, points[1:]))
    walked, order = 0.0, []
    for p, q in zip(points, points[1:]):
        length = abs(p[0] - q[0]) + abs(p[1] - q[1])
        order.append((abs(walked + length / 2 - total / 2), p, q))
        walked += length
    middle = min(order, key=lambda o: o[0])[1:] if order else None
    segs.sort(key=lambda s: -(abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1])))
    if middle in segs:
        segs.remove(middle)
        segs.insert(0, middle)
    for p, q in segs:
        if p[0] == q[0]:                                        # vertical
            lo, hi = sorted((p[1], q[1]))
            for frac in (0.5, 0.3, 0.7, 0.15, 0.85):
                cy = lo + (hi - lo) * frac
                cy = min(max(cy, lo + h / 2 + 4), hi - h / 2 - 4) if hi - lo >= h + 8 else (lo + hi) / 2
                for side in (1, -1):
                    x = p[0] + OFFSET if side == 1 else p[0] - OFFSET - w
                    yield (x, cy - h / 2, x + w, cy + h / 2)
        else:                                                   # horizontal
            lo, hi = sorted((p[0], q[0]))
            for frac in (0.5, 0.3, 0.7, 0.15, 0.85):
                cx = lo + (hi - lo) * frac
                cx = min(max(cx, lo + w / 2 + 4), hi - w / 2 - 4) if hi - lo >= w + 8 else (lo + hi) / 2
                for side in (-1, 1):
                    y = p[1] - OFFSET - h if side == -1 else p[1] + OFFSET
                    yield (cx - w / 2, y, cx + w / 2, y + h)


def _channel(count: int, outer: int, minimum: float, step: float, scale: float) -> tuple[float, list[float]]:
    """Size of a channel and the offset of each lane from its start. `outer` is 0 (no), -1 (first) or 1 (last)."""
    if outer:
        if not count:
            return MARGIN, []
        size = STUB + (count - 1) * step + MARGIN
        return size, [size - STUB - j * step if outer < 0 else STUB + j * step for j in range(count)]
    size = max(minimum, 2 * STUB + (count - 1) * step if count else 0)
    return size, [size / 2 + (j - (count - 1) / 2) * step for j in range(count)]


def _symbol(card: str, port, u) -> str:
    """Crow's foot end symbol at `port`; `u` is the unit vector pointing away from the box."""
    n = (-u[1], u[0])

    def at(d, k=0.0):
        return (port[0] + u[0] * d + n[0] * k, port[1] + u[1] * d + n[1] * k)

    def bar(d):
        a, b = at(d, 8), at(d, -8)
        return f'<line x1="{fx(a[0])}" y1="{fx(a[1])}" x2="{fx(b[0])}" y2="{fx(b[1])}" stroke="{STROKE}" stroke-width="2"/>'

    def circle(d):
        c = at(d)
        return f'<circle cx="{fx(c[0])}" cy="{fx(c[1])}" r="5" fill="white" stroke="{STROKE}" stroke-width="2"/>'

    def foot():
        apex = at(14)
        parts = []
        for k in (9, 0, -9):
            e = at(0, k)
            parts.append(f'<line x1="{fx(apex[0])}" y1="{fx(apex[1])}" x2="{fx(e[0])}" y2="{fx(e[1])}" '
                         f'stroke="{STROKE}" stroke-width="2"/>')
        return "".join(parts)

    body = {"1": lambda: bar(9) + bar(17), "0..1": lambda: bar(9) + circle(19),
            "1..*": lambda: foot() + bar(21), "0..*": lambda: foot() + circle(22)}[card]()
    return f'<g data-card="{esc(card)}">{body}</g>'


def _geometry(model: dict, cell: list[tuple[int, int]], plans: list[dict], lane_counts, ports, scale: float) -> dict:
    ents = model["entities"]
    rows = 1 + max(r for r, _ in cell)
    cols = 1 + max(c for _, c in cell)
    step = LANE_STEP + (scale - 1) * 8

    # box sizes: natural size, then room for the ports of each side
    size = []
    for i, ent in enumerate(ents):
        w, h = ent["w0"], ent["h0"]
        for side in "LR":
            n = len(ports.get((i, side), []))
            if n:
                h = max(h, PORT_TOP + (n - 1) * PORT_STEP + PORT_END)
        for side in "TB":
            n = len(ports.get((i, side), []))
            if n:
                w = max(w, (n - 1) * PORT_STEP + 2 * (PORT_END + 12))
        size.append((w, h))
    col_w = [max((size[i][0] for i in range(len(ents)) if cell[i][1] == c), default=0) for c in range(cols)]
    row_h = [max((size[i][1] for i in range(len(ents)) if cell[i][0] == r), default=0) for r in range(rows)]

    # channels
    demand = {k: 0.0 for k in range(cols + 1)}
    for plan in plans:
        if plan["facing"] and plan["rel"]["label"]:
            lines = _wrap(plan["rel"]["label"], LABEL_CHARS)
            demand[plan["chans"][0][1]] = max(demand[plan["chans"][0][1]], max(text_width(t, LABEL_SIZE) for t in lines) + 16)
    v_min = MIN_V_GAP + (scale - 1) * 90
    h_min = MIN_H_GAP + (scale - 1) * 70
    v_chan = [_channel(lane_counts.get(("v", k), 0), -1 if k == 0 else 1 if k == cols else 0, max(v_min, demand[k]), step, scale)
              for k in range(cols + 1)]
    h_chan = [_channel(lane_counts.get(("h", k), 0), -1 if k == 0 else 1 if k == rows else 0, h_min, step, scale)
              for k in range(rows + 1)]
    v_start, col_x, x = [], [], 0.0
    for k in range(cols + 1):
        v_start.append(x)
        x += v_chan[k][0]
        if k < cols:
            col_x.append(x)
            x += col_w[k]
    h_start, row_y, y = [], [], 0.0
    for k in range(rows + 1):
        h_start.append(y)
        y += h_chan[k][0]
        if k < rows:
            row_y.append(y)
            y += row_h[k]

    boxes = []
    for i, ent in enumerate(ents):
        r, c = cell[i]
        w, h = size[i]
        boxes.append({"x": col_x[c] + (col_w[c] - w) / 2, "y": row_y[r], "w": w, "h": h})

    def port_point(ent: int, side: str, slot: int, total: int):
        b = boxes[ent]
        if side == "L":
            return (b["x"], b["y"] + PORT_TOP + slot * PORT_STEP), (-1, 0)
        if side == "R":
            return (b["x"] + b["w"], b["y"] + PORT_TOP + slot * PORT_STEP), (1, 0)
        px = b["x"] + b["w"] / 2 + (slot - (total - 1) / 2) * PORT_STEP
        return ((px, b["y"]), (0, -1)) if side == "T" else ((px, b["y"] + b["h"]), (0, 1))

    ends: dict[tuple[int, int], tuple] = {}
    for (ent, side), items in ports.items():
        for slot, (p, end) in enumerate(items):
            ends[(p, end)] = port_point(ent, side, slot, len(items)) + (side,)

    routes = []
    for p, plan in enumerate(plans):
        (pa, ua, sa), (pb, ub, sb) = ends[(p, 0)], ends[(p, 1)]
        lanes = []
        for slot, (kind, k) in enumerate(plan["chans"]):
            offset = (v_chan if kind == "v" else h_chan)[k][1][plan["lanes"][slot]]
            lanes.append((v_start if kind == "v" else h_start)[k] + offset)
        shape = plan["shape"]
        if shape == "HVH":
            pts = [pa, (lanes[0], pa[1]), (lanes[0], pb[1]), pb]
        elif shape == "VHV":
            pts = [pa, (pa[0], lanes[0]), (pb[0], lanes[0]), pb]
        else:
            pts = [pa, (pa[0], lanes[0]), (lanes[1], lanes[0]), (lanes[1], pb[1]), pb]
        routes.append({"plan": plan, "points": _clean(pts), "ends": [(pa, ua, sa), (pb, ub, sb)]})

    # labels
    node_rects = [(b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]) for b in boxes]
    symbol_rects = []
    for route in routes:
        for port, u, _ in route["ends"]:
            far = (port[0] + u[0] * SYM_LEN, port[1] + u[1] * SYM_LEN)
            symbol_rects.append(_seg_box(port, far, SYM_HALF))
    segments = [_seg_box(p, q, 2.5) for route in routes for p, q in zip(route["points"], route["points"][1:])]
    placed: list[tuple] = []
    failed = 0
    for route in routes:
        label = route["plan"]["rel"]["label"]
        route["label_lines"] = _wrap(label, LABEL_CHARS) if label else []
        route["label_box"] = None
        if not label:
            continue
        w = max(text_width(t, LABEL_SIZE) for t in route["label_lines"]) + 2 * LABEL_PAD
        h = len(route["label_lines"]) * LABEL_LH + LABEL_PAD
        best, best_hits = None, None
        for box in _candidates(route["points"], w, h):
            hits = sum(_intersects(box, r, 3) for r in node_rects) + sum(_intersects(box, r, 2) for r in symbol_rects)
            hits += sum(_intersects(box, o, 3) for o in placed) + sum(_intersects(box, s) for s in segments)
            if best_hits is None or hits < best_hits:
                best, best_hits = box, hits
            if hits == 0:
                break
        if best is None:                                        # a line with no segment of 16 px: beside its start
            x0, y0 = route["points"][0]
            best, best_hits = (x0 + OFFSET, y0 - h / 2, x0 + OFFSET + w, y0 + h / 2), 0
        if best_hits:
            failed += 1
        placed.append(best)
        route["label_box"] = best
    return {"boxes": boxes, "routes": routes, "failed_labels": failed}


def _finish(model: dict, cell, geo: dict, warnings: list[str]) -> dict:
    ents = model["entities"]
    xs, ys = [], []
    for b in geo["boxes"]:
        xs += [b["x"], b["x"] + b["w"]]
        ys += [b["y"], b["y"] + b["h"]]
    for route in geo["routes"]:
        for x, y in route["points"]:
            xs.append(x)
            ys.append(y)
        for port, u, _ in route["ends"]:
            xs.append(port[0] + u[0] * SYM_LEN)
            ys.append(port[1] + u[1] * SYM_LEN)
        if route["label_box"]:
            xs += [route["label_box"][0], route["label_box"][2]]
            ys += [route["label_box"][1], route["label_box"][3]]
    dx, dy = MARGIN - min(xs), MARGIN - min(ys)

    entities = []
    for ent, b in zip(ents, geo["boxes"]):
        x, y = b["x"] + dx, b["y"] + dy
        key_x = x + PAD_X
        name_x = key_x + ent["key_w"] + COL_GAP
        rows = [{"y": y + r["dy"], "h": r["h"], "key": r["key"], "pk": r["pk"], "name_lines": r["name_lines"],
                 "type_lines": r["type_lines"]} for r in ent["rows"]]
        entities.append({"id": ent["id"], "name": ent["name"], "x": x, "y": y, "w": b["w"], "h": b["h"], "head_h": ent["head_h"],
                         "head_lines": ent["head_lines"], "rows": rows, "key_x": key_x, "name_x": name_x,
                         "type_x": name_x + ent["name_w"] + COL_GAP})
    relationships = []
    for route in geo["routes"]:
        rel = route["plan"]["rel"]
        box = route["label_box"]
        relationships.append({
            "index": rel["index"], "from": rel["from"], "to": rel["to"], "from_card": rel["from_card"], "to_card": rel["to_card"],
            "label": rel["label"] or None, "identifying": rel["identifying"],
            "points": [(x + dx, y + dy) for x, y in route["points"]],
            "ends": [{"entity": e, "card": c, "side": s, "port": (p[0] + dx, p[1] + dy), "dir": u}
                     for (p, u, s), e, c in zip(route["ends"], (rel["from"], rel["to"]), (rel["from_card"], rel["to_card"]))],
            "label_lines": route["label_lines"],
            "label_box": None if box is None else {"x": box[0] + dx, "y": box[1] + dy, "w": box[2] - box[0], "h": box[3] - box[1]},
        })
    return {"width": max(xs) - min(xs) + 2 * MARGIN, "height": max(ys) - min(ys) + 2 * MARGIN, "entities": entities,
            "relationships": relationships, "warnings": warnings}


def build_layout(entry: dict, project: Project) -> dict:
    """The geometry `render` draws. Raises DiagramError when `check` reports an error."""
    _require_valid(entry, project)
    model = _model(entry)
    did = _text(entry["id"])
    for ent in model["entities"]:
        _size_entity(ent)
    count = len(model["entities"])
    weights: dict[tuple[int, int], int] = {}
    for rel in model["relationships"]:
        if rel["a"] != rel["b"]:
            pair = (min(rel["a"], rel["b"]), max(rel["a"], rel["b"]))
            weights[pair] = weights.get(pair, 0) + 1
    pairs = [(i, j, w) for (i, j), w in sorted(weights.items())]
    natural = 1 if count == 1 else 2 if count in (2, 4) else 3
    options = [natural] + [n for n in (2, 1) if n < natural]
    best = None
    for ncols in options:
        cell = _place(count, pairs, ncols)
        plans = _plan(model["relationships"], cell)
        lane_counts = _assign_lanes(plans)
        ports = _ports(plans, cell)
        for scale in SCALES:
            geo = _geometry(model, cell, plans, lane_counts, ports, scale)
            layout = _finish(model, cell, geo, [])
            key = (geo["failed_labels"], layout["width"] > MAX_PAGE, layout["width"])
            if best is None or key < best[0]:
                best = (key, layout, geo["failed_labels"])
            if geo["failed_labels"] == 0 and layout["width"] <= MAX_PAGE:
                return layout
            if layout["width"] > MAX_PAGE:
                break                                           # wider channels only make it wider: try fewer columns
    _, layout, failed = best
    if failed:
        layout["warnings"].append(f"diagram '{did}': {failed} relationship label(s) could not be placed without touching "
                                  "a line or a box: shorten the labels or the number of relationships")
    if layout["width"] > MAX_PAGE:
        layout["warnings"].append(f"diagram '{did}': the diagram is {round(layout['width'])} px wide, wider than a page "
                                  f"({MAX_PAGE} px): split it into several diagrams")
    return layout


# ====================================================================== drawing
def _draw(layout: dict) -> str:
    out = svg_open(layout["width"], layout["height"])
    for rel in layout["relationships"]:
        out.append(line_path(rel["points"], dashed=not rel["identifying"]))
    for ent in layout["entities"]:
        out.append(f'<rect x="{fx(ent["x"])}" y="{fx(ent["y"])}" width="{fx(ent["w"])}" height="{fx(ent["h"])}" '
                   f'fill="white" stroke="{STROKE}" stroke-width="2"/>')
        out.append(f'<line x1="{fx(ent["x"])}" y1="{fx(ent["y"] + ent["head_h"])}" x2="{fx(ent["x"] + ent["w"])}" '
                   f'y2="{fx(ent["y"] + ent["head_h"])}" stroke="{STROKE}" stroke-width="2"/>')
        out.append(text_block(ent["x"] + ent["w"] / 2, ent["y"] + ent["head_h"] / 2, ent["head_lines"], HEAD_SIZE,
                              bold=True, line_height=HEAD_LH))
        for row in ent["rows"]:
            cy = row["y"] + row["h"] / 2
            if row["key"]:
                out.append(text_block(ent["key_x"], cy, [row["key"]], KEY_SIZE, anchor="start", bold=True))
            out.append(text_block(ent["name_x"], cy, row["name_lines"], NAME_SIZE, anchor="start", line_height=ROW_LH))
            if row["pk"]:                                       # drawn, because the SVG converter ignores text-decoration
                first = cy - (len(row["name_lines"]) - 1) * ROW_LH / 2 + NAME_SIZE * 0.35
                for i, text in enumerate(row["name_lines"]):
                    y = first + i * ROW_LH + 3
                    out.append(f'<line data-underline="1" x1="{fx(ent["name_x"])}" y1="{fx(y)}" '
                               f'x2="{fx(ent["name_x"] + drawn_width(text, NAME_SIZE))}" y2="{fx(y)}" '
                               f'stroke="{STROKE}" stroke-width="1.5"/>')
            if any(row["type_lines"]):
                out.append(text_block(ent["type_x"], cy, row["type_lines"], TYPE_SIZE, anchor="start", line_height=ROW_LH))
    for rel in layout["relationships"]:
        for end in rel["ends"]:
            out.append(_symbol(end["card"], end["port"], end["dir"]))
    for rel in layout["relationships"]:
        box = rel["label_box"]
        if box:
            out.append(text_block(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2, rel["label_lines"], LABEL_SIZE,
                                  line_height=LABEL_LH))
    out.append("</svg>")
    return "\n".join(out)


def render(entry: dict, project: Project) -> tuple[str, list[str]]:
    """The SVG text and the layout warnings. Raises DiagramError when `check` reports an error."""
    layout = build_layout(entry, project)
    return _draw(layout), list(layout["warnings"])
