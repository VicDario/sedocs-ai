"""State machine diagram (`type: state`): states with their compartments and the transitions between them.

`check` validates one entry of `diagrams:` and never raises. `build_layout` turns a valid entry into a plain
dict of positions (states, pseudostates, transition paths, label boxes) and `render` draws that dict.

Layout in short: states sit in layers by their longest path from `initial`; every transition leaves the bottom
of its source and enters the top of its target (the reverse for a way back). Horizontal runs use lanes in the
gap between two layers; a transition that skips a layer or goes back by more than one layer runs in a channel
outside all states, so a line never crosses a state. Labels are placed beside a segment of their own line
at the first spot that overlaps nothing; when none is free the whole layout is spread out and tried again.
"""
from __future__ import annotations

from .model import Issue, Project
from .svg import (CHAR_W, CHAR_W_BOLD, arrow_filled, final_node, initial_node, line_path, rounded_rect,
                  svg_open, text_block, text_block_top, text_width)
from .usecase import DiagramError

TYPE = "state"
RESERVED = ("initial", "final")
TOP_KEYS = ("id", "type", "title", "use_case", "states", "transitions")
STATE_KEYS = ("id", "name", "entry", "do", "exit", "internal")
TRANSITION_KEYS = ("from", "to", "event", "guard", "action")
INTERNAL_KEYS = ("event", "guard", "action")

NAME_SIZE, NAME_LH = 19, 24
DETAIL_SIZE, DETAIL_LH = 16, 20
LABEL_SIZE, LABEL_LH = 16, 20
PAD_X, PAD_Y = 14, 10
MIN_W, MAX_W = 130, 380
RADIUS = 14
INITIAL_R, FINAL_R = 11, 14
MARGIN = 24
LABEL_PAD = 4
LABEL_CHARS = 32
GAP_X = 60            # least horizontal room between two states of one layer
GAP_Y = 72            # least vertical room between two layers
STUB = 28             # straight stretch at both ends of a transition (the arrowhead lives there)
LANE_H = 30
LOOP_W = 34
CHANNEL_START, CHANNEL_STEP = 30, 26
PORT_INSET = RADIUS + 6
PORT_STEP = 22
SCALES = (1.0, 1.25, 1.6, 2.0, 2.6)


# ====================================================================== check
def _scalar(value) -> bool:
    return isinstance(value, (str, int, float, bool))


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def check(entry, project: Project) -> list[Issue]:
    """Every problem of the entry; never raises."""
    issues: list[Issue] = []
    try:
        _check(entry, project, issues)
    except Exception as exc:  # pragma: no cover - the checks above are written to make this unreachable
        issues.append(Issue("error", "state-invalid", f"diagram '?': the entry could not be read ({type(exc).__name__}); "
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
            error("state-invalid", f"'{key}' of {where} must be plain text")

    if not isinstance(entry, dict):
        error("state-invalid", "the entry must be a mapping with 'id', 'type', 'states' and 'transitions'")
        return
    unknown_keys(entry, TOP_KEYS, "the diagram")
    if not did:
        error("missing-field", "'id' is missing: give the diagram a short id such as 'appointment-life-cycle'"
              if entry.get("id") is None or entry.get("id") == "" else "'id' must be plain text")
    if "type" not in entry:
        error("missing-field", "'type' is missing: write 'type: state'")
    elif entry.get("type") != TYPE:
        error("state-invalid", f"'type' is {entry.get('type')!r}: this checker handles 'state' only")
    optional_text(entry, "title", "the diagram")
    use_case = entry.get("use_case")
    if use_case is not None:
        if not _scalar(use_case):
            error("state-invalid", "'use_case' must be the id of a use case")
        elif project.use_case(str(use_case)) is None:
            error("unknown-use-case", f"use case '{use_case}' is not in the model: use one of its ids or remove 'use_case'")

    # -------------------------------------------------------------- states
    raw_states = entry.get("states")
    if raw_states is not None and not isinstance(raw_states, list):
        error("state-invalid", "'states' must be a list of states")
        raw_states = []
    state_ids: list[str] = []
    for i, raw in enumerate(raw_states or [], start=1):
        where = f"state #{i}"
        if not isinstance(raw, dict):
            error("state-invalid", f"{where} must be a mapping with at least an 'id'")
            continue
        unknown_keys(raw, STATE_KEYS, where)
        sid = raw.get("id")
        if not _scalar(sid) or not _text(sid):
            error("missing-field", f"{where} has no usable 'id': every state needs a short id")
            continue
        sid = _text(sid)
        where = f"state '{sid}'"
        if sid in RESERVED:
            error("state-reserved-id", f"{where}: '{sid}' is reserved for the {'initial pseudostate' if sid == 'initial' else 'final state'}; "
                                       "choose another id and use the reserved one only in 'from' and 'to'")
        elif sid in state_ids:
            error("duplicate-id", f"{where} is defined twice: every state needs its own id")
        else:
            state_ids.append(sid)
        for key in ("name", "entry", "do", "exit"):
            optional_text(raw, key, where)
        internal = raw.get("internal")
        if internal is not None and not isinstance(internal, list):
            error("state-invalid", f"'internal' of {where} must be a list of {{event, guard, action}}")
            internal = []
        for j, item in enumerate(internal or [], start=1):
            iwhere = f"internal transition #{j} of {where}"
            if not isinstance(item, dict):
                error("state-invalid", f"{iwhere} must be a mapping with 'event', 'guard' and 'action'")
                continue
            unknown_keys(item, INTERNAL_KEYS, iwhere)
            for key in INTERNAL_KEYS:
                optional_text(item, key, iwhere)
            if not _scalar(item.get("event")) or not _text(item.get("event")):
                error("missing-field", f"{iwhere} has no 'event': say what triggers it")
    if not state_ids:
        error("state-no-states", "the diagram has no state: add 'states' with at least one state")

    # -------------------------------------------------------------- transitions
    raw_transitions = entry.get("transitions")
    if raw_transitions is not None and not isinstance(raw_transitions, list):
        error("state-invalid", "'transitions' must be a list of transitions")
        raw_transitions = []
    valid: list[tuple[int, str, str, str, str, str]] = []     # index, from, to, event, guard, action
    for i, raw in enumerate(raw_transitions or [], start=1):
        where = f"transition #{i}"
        if not isinstance(raw, dict):
            error("state-invalid", f"{where} must be a mapping with 'from' and 'to'")
            continue
        unknown_keys(raw, TRANSITION_KEYS, where)
        for key in ("event", "guard", "action"):
            optional_text(raw, key, where)
        ends = []
        for key in ("from", "to"):
            value = raw.get(key)
            if not _scalar(value) or not _text(value):
                error("missing-field", f"{where} has no '{key}': name a state, 'initial' or 'final'")
                ends.append(None)
            else:
                ends.append(_text(value))
        if None in ends:
            continue
        frm, to = ends
        where = f"transition #{i} ({frm} -> {to})"
        bad = False
        for key, end in (("from", frm), ("to", to)):
            if end not in state_ids and end not in RESERVED:
                error("state-unknown-endpoint", f"{where}: '{key}' refers to '{end}', which is not a state of this diagram: "
                                                "use a state id, 'initial' or 'final'")
                bad = True
        if to == "initial":
            error("state-into-initial", f"{where}: nothing may enter the initial pseudostate: change 'to'")
            bad = True
        if frm == "final":
            error("state-out-of-final", f"{where}: nothing may leave the final state: change 'from'")
            bad = True
        event, guard, action = (_text(raw.get(k)) if _scalar(raw.get(k)) else "" for k in ("event", "guard", "action"))
        if frm == "initial" and (event or guard):
            error("state-initial-label", f"{where}: the transition from 'initial' takes no event or guard: "
                                         "remove them (an action is allowed)")
        if not bad:
            valid.append((i, frm, to, event, guard, action))

    starts = [t for t in valid if t[1] == "initial"]
    if len(starts) != 1 and state_ids:
        error("state-initial-count", f"found {len(starts)} transitions from 'initial': exactly one must say where the object starts")
    if starts:
        reached, todo = {"initial"}, ["initial"]
        while todo:
            node = todo.pop()
            for _, frm, to, *_ in valid:
                if frm == node and to not in reached:
                    reached.add(to)
                    todo.append(to)
        for sid in state_ids:
            if sid not in reached:
                error("state-unreachable", f"state '{sid}' cannot be reached from 'initial': add a transition into it or remove it")
    seen: dict[tuple[str, str, str], int] = {}
    for _, frm, _, event, guard, _ in valid:
        if frm in state_ids:
            seen[(frm, event, guard)] = seen.get((frm, event, guard), 0) + 1
    for (frm, event, guard), count in seen.items():
        if count > 1:
            what = f"event '{event}'" + (f" and guard '{guard}'" if guard else "") if event or guard else "no event and no guard"
            error("state-ambiguous-transition", f"{count} transitions out of state '{frm}' have {what}: "
                                                "give each a different event or guard")
    for i, frm, to, event, guard, _ in valid:
        if frm in state_ids and to in state_ids and not event and not guard:
            warning("state-unlabeled-transition", f"transition #{i} ({frm} -> {to}) has neither event nor guard: say what triggers it")
    for sid in state_ids:
        if not any(t[1] == sid for t in valid):
            warning("state-no-outgoing", f"state '{sid}' has no outgoing transition: if the object ends there, "
                                         f"add a transition from '{sid}' to 'final'")
    if state_ids and not any(t[2] == "final" for t in valid):
        warning("state-no-final", "no transition goes to 'final': add one where the life cycle ends, or ignore this if it never ends")


# ====================================================================== model
def _label_parts(event: str, guard: str, action: str) -> list[str]:
    parts = [event] if event else []
    if guard:
        parts.append(f"[{guard}]")
    if action:
        parts.append(f"/ {action}")
    return parts


def _label_text(event: str, guard: str, action: str) -> str:
    return " ".join(_label_parts(event, guard, action))


def _label_lines(parts: list[str], size: float = LABEL_SIZE, chars: int = LABEL_CHARS) -> list[str]:
    """Join the parts of a label into lines of at most `chars` characters; a part breaks only when it is longer itself."""
    from .svg import wrap_label
    lines: list[str] = []
    current = ""
    for part in parts:
        if current and len(current) + 1 + len(part) <= chars:
            current += " " + part
            continue
        if current:
            lines.append(current)
        pieces = wrap_label(part, chars)
        lines.extend(pieces[:-1])
        current = pieces[-1]
    if current:
        lines.append(current)
    return lines


def _require_valid(entry, project: Project) -> None:
    first = next((i for i in check(entry, project) if i.level == "error"), None)
    if first is not None:
        raise DiagramError(first.message)


def _model(entry: dict) -> tuple[list[dict], list[dict]]:
    states = []
    for raw in entry["states"]:
        sid = _text(raw["id"])
        details = [f"{key} / {_text(raw.get(key))}" for key in ("entry", "do", "exit") if _text(raw.get(key))]
        for item in raw.get("internal") or []:
            details.append(_label_text(_text(item.get("event")), _text(item.get("guard")), _text(item.get("action"))))
        states.append({"id": sid, "name": _text(raw.get("name")) or sid, "details": details})
    transitions = []
    for index, raw in enumerate(entry["transitions"]):
        event, guard, action = (_text(raw.get(k)) for k in ("event", "guard", "action"))
        transitions.append({"index": index, "from": _text(raw["from"]), "to": _text(raw["to"]),
                            "parts": _label_parts(event, guard, action)})
    return states, transitions


# ====================================================================== geometry helpers
def _inside(rect, other, margin=0.0) -> bool:
    return (rect[0] < other[2] + margin and other[0] - margin < rect[2]
            and rect[1] < other[3] + margin and other[1] - margin < rect[3])


def _seg_box(p, q, margin=0.0):
    return (min(p[0], q[0]) - margin, min(p[1], q[1]) - margin, max(p[0], q[0]) + margin, max(p[1], q[1]) + margin)


def _count_collisions(box, node_rects, placed, segments, own_free=()) -> int:
    hits = 0
    for rect in node_rects:
        hits += _inside(box, rect, 3)
    for other in placed:
        hits += _inside(box, other, 3)
    for owner, p, q in segments:
        if owner in own_free:
            continue
        hits += _inside(box, _seg_box(p, q, 2.5))
    return hits


def _candidates(points, w, h):
    """Boxes beside the segments of a path, best first: long segments, their middle, then the other side."""
    segs = [(p, q) for p, q in zip(points, points[1:]) if abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 16]
    segs.sort(key=lambda s: -(abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1])))
    for p, q in segs:
        if p[0] == q[0]:                                        # vertical
            lo, hi = sorted((p[1], q[1]))
            for frac in (0.5, 0.3, 0.7, 0.15, 0.85):
                cy = lo + (hi - lo) * frac
                cy = min(max(cy, lo + h / 2 + 4), hi - h / 2 - 4) if hi - lo >= h + 8 else (lo + hi) / 2
                for side in (1, -1):
                    x = p[0] + 7 if side == 1 else p[0] - 7 - w
                    yield (x, cy - h / 2, x + w, cy + h / 2)
        else:                                                   # horizontal
            lo, hi = sorted((p[0], q[0]))
            for frac in (0.5, 0.3, 0.7, 0.15, 0.85):
                cx = lo + (hi - lo) * frac
                cx = min(max(cx, lo + w / 2 + 4), hi - w / 2 - 4) if hi - lo >= w + 8 else (lo + hi) / 2
                for side in (-1, 1):
                    y = p[1] - 6 - h if side == -1 else p[1] + 6
                    yield (cx - w / 2, y, cx + w / 2, y + h)


def _place_state_width(state: dict) -> None:
    """Size a state box from its text; fills name_lines, compartment, w, head_h and h."""
    from .svg import wrap_label
    inner = MAX_W - 2 * PAD_X
    state["name_lines"] = wrap_label(state["name"], max(6, int(inner / (NAME_SIZE * CHAR_W_BOLD))))
    state["compartment"] = [line for detail in state["details"]
                            for line in wrap_label(detail, max(8, int(inner / (DETAIL_SIZE * CHAR_W))))]
    widest = max([text_width(line, NAME_SIZE, True) for line in state["name_lines"]]
                 + [text_width(line, DETAIL_SIZE) for line in state["compartment"]])
    state["w"] = min(max(widest + 2 * PAD_X, MIN_W), MAX_W)
    state["head_h"] = len(state["name_lines"]) * NAME_LH + 2 * PAD_Y
    state["h"] = state["head_h"] + (len(state["compartment"]) * DETAIL_LH + PAD_Y if state["compartment"] else 0)


# ====================================================================== layering
def _layering(nodes: int, edges: list[tuple[int, int]], start: int):
    """Back edges by depth-first search, then the longest path from the start over the remaining edges."""
    out: list[list[int]] = [[] for _ in range(nodes)]
    for k, (u, _) in enumerate(edges):
        out[u].append(k)
    colour = [0] * nodes
    back: set[int] = set()
    preorder: list[int] = []
    stack = [(start, iter(out[start]))]
    colour[start] = 1
    preorder.append(start)
    while stack:
        node, it = stack[-1]
        for k in it:
            v = edges[k][1]
            if colour[v] == 1:
                back.add(k)
            elif colour[v] == 0:
                colour[v] = 1
                preorder.append(v)
                stack.append((v, iter(out[v])))
                break
        else:
            colour[node] = 2
            stack.pop()
    indeg = [0] * nodes
    for k, (u, v) in enumerate(edges):
        if k not in back and colour[u]:
            indeg[v] += 1
    layer = [0] * nodes
    ready = [start]
    while ready:
        u = ready.pop(0)
        for k in out[u]:
            if k in back:
                continue
            v = edges[k][1]
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                ready.append(v)
    return layer, back, preorder


def _order_layers(layer: list[int], edges, preorder: list[int]) -> list[list[int]]:
    depth = max(layer) + 1
    rows: list[list[int]] = [[] for _ in range(depth)]
    for node in preorder:
        rows[layer[node]].append(node)
    near: dict[int, list[int]] = {n: [] for n in preorder}
    for u, v in edges:
        if u != v and abs(layer[u] - layer[v]) == 1:
            near[u].append(v)
            near[v].append(u)

    def sweep(indices, toward):
        for r in indices:
            position = {n: i for rr in rows for i, n in enumerate(rr)}
            def key(n):
                ns = [position[m] for m in near[n] if layer[m] == r + toward]
                return sum(ns) / len(ns) if ns else position[n]
            rows[r] = sorted(rows[r], key=key)

    for _ in range(4):
        sweep(range(1, depth), -1)
        sweep(range(depth - 2, -1, -1), 1)
    return rows


# ====================================================================== layout
def build_layout(entry: dict, project: Project) -> dict:
    """Positions of every state, pseudostate, transition path and label box. Raises DiagramError on an invalid entry."""
    _require_valid(entry, project)
    states, transitions = _model(entry)
    best = None
    for scale in SCALES:
        layout = _layout(states, transitions, scale)
        if best is None or len(layout["warnings"]) < len(best["warnings"]):
            best = layout
        if not layout["warnings"]:
            break
    return best


def _layout(state_defs: list[dict], transitions: list[dict], scale: float) -> dict:
    # ---- nodes: states first, then the initial pseudostate, then one final node per transition into 'final'
    nodes: list[dict] = []
    index_of: dict[str, int] = {}
    for s in state_defs:
        s = dict(s)
        _place_state_width(s)
        s.update(kind="state", node=f"state:{s['id']}", extra_right=0.0)
        index_of[s["id"]] = len(nodes)
        nodes.append(s)
    start = len(nodes)
    nodes.append({"kind": "initial", "id": "initial", "node": "pseudo:initial", "w": 2 * INITIAL_R, "h": 2 * INITIAL_R,
                  "extra_right": 0.0})
    edges: list[dict] = []
    finals = 0
    for t in transitions:
        src = start if t["from"] == "initial" else index_of[t["from"]]
        if t["to"] == "final":
            finals += 1
            dst = len(nodes)
            nodes.append({"kind": "final", "id": "final", "node": f"pseudo:final:{finals}", "w": 2 * FINAL_R,
                          "h": 2 * FINAL_R, "extra_right": 0.0})
        else:
            dst = index_of[t["to"]]
        lines = _label_lines(t["parts"]) if t["parts"] else None
        box = None
        if lines:
            box = (max(text_width(line, LABEL_SIZE) for line in lines) + 2 * LABEL_PAD, len(lines) * LABEL_LH + LABEL_PAD)
        edges.append({"index": t["index"], "from": t["from"], "to": t["to"], "src": src, "dst": dst, "lines": lines, "box": box})

    loops: dict[int, list[dict]] = {}
    for e in edges:
        if e["src"] == e["dst"]:
            loops.setdefault(e["src"], []).append(e)
    for n, group in loops.items():
        slot = max((e["box"][1] if e["box"] else 0) + 8 for e in group)
        slot = max(slot, 2 * 12 + 14)
        nodes[n]["h"] = max(nodes[n]["h"], slot * len(group))
        nodes[n]["slot"] = slot
        nodes[n]["extra_right"] = LOOP_W + 8 + max((e["box"][0] if e["box"] else 0) for e in group) + 4

    flow = [e for e in edges if e["src"] != e["dst"]]
    layer, back, preorder = _layering(len(nodes), [(e["src"], e["dst"]) for e in flow], start)
    for k, e in enumerate(flow):
        d = layer[e["dst"]] - layer[e["src"]]
        e["kind"] = ("fwd" if d > 0 else "back") + ("-adj" if abs(d) == 1 else "-long")
        e["down"] = d > 0
    rows = _order_layers(layer, [(e["src"], e["dst"]) for e in flow], preorder)

    # ---- ports needed per node side decide the minimum width of a state
    need: dict[tuple[int, str], int] = {}
    for e in flow:
        s_side, t_side = ("bottom", "top") if e["down"] else ("top", "bottom")
        need[(e["src"], s_side)] = need.get((e["src"], s_side), 0) + 1
        need[(e["dst"], t_side)] = need.get((e["dst"], t_side), 0) + 1
    for (n, _), count in need.items():
        if nodes[n]["kind"] == "state":
            nodes[n]["w"] = max(nodes[n]["w"], 2 * PORT_INSET + PORT_STEP * (count + 1))

    # ---- x positions
    near: dict[int, list[int]] = {n: [] for n in range(len(nodes))}
    for e in flow:
        if abs(layer[e["src"]] - layer[e["dst"]]) == 1:
            near[e["src"]].append(e["dst"])
            near[e["dst"]].append(e["src"])
    cx = {}
    for row in rows:
        x = 0.0
        for n in row:
            cx[n] = x + nodes[n]["w"] / 2
            x += nodes[n]["w"] + nodes[n]["extra_right"] + GAP_X * scale
    gap_x = GAP_X * scale

    def place(row, desired):
        xs: list[float] = []
        for i, n in enumerate(row):
            lo = -1e9
            if i:
                p = row[i - 1]
                lo = xs[-1] + nodes[p]["w"] / 2 + nodes[p]["extra_right"] + gap_x + nodes[n]["w"] / 2
            xs.append(max(desired[n], lo))
        if row:
            shift = sum(desired[n] - x for n, x in zip(row, xs)) / len(row)
            xs = [x + shift for x in xs]
            # shifting left may break the order only if desired was ahead of the push; push again to be safe
            for i in range(1, len(xs)):
                p = row[i - 1]
                lo = xs[i - 1] + nodes[p]["w"] / 2 + nodes[p]["extra_right"] + gap_x + nodes[row[i]]["w"] / 2
                xs[i] = max(xs[i], lo)
        for n, x in zip(row, xs):
            cx[n] = x

    for _ in range(8):
        for r in range(1, len(rows)):
            place(rows[r], {n: (sum(cx[m] for m in near[n] if layer[m] == r - 1) / c if (c := sum(layer[m] == r - 1 for m in near[n])) else cx[n]) for n in rows[r]})
        for r in range(len(rows) - 2, -1, -1):
            place(rows[r], {n: (sum(cx[m] for m in near[n] if layer[m] == r + 1) / c if (c := sum(layer[m] == r + 1 for m in near[n])) else cx[n]) for n in rows[r]})

    left_edge = min(cx[n] - nodes[n]["w"] / 2 for n in cx)
    right_edge = max(cx[n] + nodes[n]["w"] / 2 + nodes[n]["extra_right"] for n in cx)
    centre = (left_edge + right_edge) / 2

    # ---- channels for edges that skip layers or go back by more than one layer
    longs = [e for e in flow if e["kind"].endswith("-long")]
    longs.sort(key=lambda e: (abs(layer[e["src"]] - layer[e["dst"]]), e["index"]))
    used = {1: 0, -1: 0}
    for e in longs:
        side = 1 if (cx[e["src"]] + cx[e["dst"]]) / 2 >= centre else -1
        e["channel"] = (right_edge + CHANNEL_START + used[side] * CHANNEL_STEP) if side == 1 \
            else (left_edge - CHANNEL_START - used[side] * CHANNEL_STEP)
        used[side] += 1

    # ---- ports
    port_users: dict[tuple[int, str], list[tuple[float, int, str]]] = {}
    for e in flow:
        other_s = e["channel"] if "channel" in e else cx[e["dst"]]
        other_t = e["channel"] if "channel" in e else cx[e["src"]]
        s_side, t_side = ("bottom", "top") if e["down"] else ("top", "bottom")
        port_users.setdefault((e["src"], s_side), []).append((other_s, e["index"], "s"))
        port_users.setdefault((e["dst"], t_side), []).append((other_t, e["index"], "t"))
    by_index = {e["index"]: e for e in flow}
    for (n, side), users in port_users.items():
        users.sort()
        node = nodes[n]
        for k, (_, idx, end) in enumerate(users):
            if node["kind"] == "state":
                inner = node["w"] - 2 * PORT_INSET
                x = cx[n] - node["w"] / 2 + PORT_INSET + inner * (k + 1) / (len(users) + 1)
            else:
                x = cx[n]
            by_index[idx]["port_" + end] = (x, side)

    # ---- lanes: horizontal runs between two layers
    runs: dict[int, list[dict]] = {}
    for e in flow:
        xs, xt = e["port_s"][0], e["port_t"][0]
        ls, lt = layer[e["src"]], layer[e["dst"]]
        e["runs"] = []
        if e["kind"] == "fwd-adj":
            spans = [(ls, xs, xt)] if abs(xs - xt) > 0.5 else []
        elif e["kind"] == "back-adj":
            spans = [(lt, xs, xt)] if abs(xs - xt) > 0.5 else []
        elif e["kind"] == "fwd-long":
            spans = [(ls, xs, e["channel"]), (lt - 1, e["channel"], xt)]
        else:
            spans = [(ls - 1, xs, e["channel"]), (lt, e["channel"], xt)]
        for gap, a, b in spans:
            run = {"gap": gap, "lo": min(a, b), "hi": max(a, b), "edge": e}
            e["runs"].append(run)
            runs.setdefault(gap, []).append(run)
    lanes_in_gap: dict[int, int] = {}
    for gap, rs in runs.items():
        last: list[float] = []
        for run in sorted(rs, key=lambda r: (r["lo"], r["hi"])):
            for k, edge_hi in enumerate(last):
                if edge_hi + 16 < run["lo"]:
                    last[k] = run["hi"]
                    run["lane"] = k
                    break
            else:
                run["lane"] = len(last)
                last.append(run["hi"])
        lanes_in_gap[gap] = len(last)

    # ---- y positions
    row_h = [max(nodes[n]["h"] for n in row) for row in rows]
    label_need: dict[int, float] = {}
    for e in flow:
        if e["box"]:
            for gap in ({layer[e["src"]]} if e["kind"] == "fwd-adj" else {min(layer[e["src"]], layer[e["dst"]])}
                        if e["kind"] == "back-adj" else set()):
                label_need[gap] = max(label_need.get(gap, 0), e["box"][1] + 18)
    gap_h = []
    for g in range(len(rows) - 1):
        lanes = lanes_in_gap.get(g, 0)
        gap_h.append(max(GAP_Y * scale, 2 * STUB + max(lanes - 1, 0) * LANE_H, label_need.get(g, 0)))
    row_top, y = [], 0.0
    for r, h in enumerate(row_h):
        row_top.append(y)
        y += h + (gap_h[r] if r < len(gap_h) else 0)
    cy = {n: row_top[layer[n]] + row_h[layer[n]] / 2 for n in cx}

    def lane_y(gap: int, lane: int) -> float:
        mid = row_top[gap] + row_h[gap] + gap_h[gap] / 2
        return mid + (lane - (lanes_in_gap[gap] - 1) / 2) * LANE_H

    def port_point(e, end):
        x, side = e["port_" + end]
        n = e["src"] if end == "s" else e["dst"]
        half = nodes[n]["h"] / 2
        return (x, cy[n] + (half if side == "bottom" else -half))

    for e in flow:
        ps, pt = port_point(e, "s"), port_point(e, "t")
        if e["kind"] in ("fwd-adj", "back-adj"):
            if e["runs"]:
                ly = lane_y(e["runs"][0]["gap"], e["runs"][0]["lane"])
                pts = [ps, (ps[0], ly), (pt[0], ly), pt]
            else:
                pts = [ps, (pt[0], pt[1])]
        else:
            r1, r2 = e["runs"]
            l1, l2 = lane_y(r1["gap"], r1["lane"]), lane_y(r2["gap"], r2["lane"])
            pts = [ps, (ps[0], l1), (e["channel"], l1), (e["channel"], l2), (pt[0], l2), pt]
        e["points"] = [(float(a), float(b)) for a, b in pts]

    # ---- loops
    for n, group in loops.items():
        node = nodes[n]
        right = cx[n] + node["w"] / 2
        top = cy[n] - node["h"] / 2
        slot = node["h"] / len(group)
        for k, e in enumerate(sorted(group, key=lambda g: g["index"])):
            mid = top + (k + 0.5) * slot
            e["points"] = [(right, mid - 12), (right + LOOP_W, mid - 12), (right + LOOP_W, mid + 12), (right, mid + 12)]
            e["loop"] = True
            if e["box"]:
                w, h = e["box"]
                x = right + LOOP_W + 8
                e["label_box"] = (x, mid - h / 2, x + w, mid + h / 2)

    # ---- labels
    node_rects = [(cx[n] - nodes[n]["w"] / 2, cy[n] - nodes[n]["h"] / 2, cx[n] + nodes[n]["w"] / 2, cy[n] + nodes[n]["h"] / 2)
                  for n in range(len(nodes))]
    segments = [(e["index"], p, q) for e in edges for p, q in zip(e["points"], e["points"][1:])]
    placed = [e["label_box"] for e in edges if e.get("label_box")]
    warnings: list[str] = []
    for e in sorted((e for e in flow if e["box"]), key=lambda e: e["index"]):
        w, h = e["box"]
        best_box, best_hits = None, 10 ** 9
        for box in _candidates(e["points"], w, h):
            hits = _count_collisions(box, node_rects, placed, segments)
            if hits < best_hits:
                best_box, best_hits = box, hits
                if hits == 0:
                    break
        if best_box is None:                                    # a path with no segment long enough: use its end
            px, py = e["points"][len(e["points"]) // 2]
            best_box, best_hits = (px + 7, py - h / 2, px + 7 + w, py + h / 2), 1
        e["label_box"] = best_box
        placed.append(best_box)
        if best_hits:
            warnings.append(f"label '{' '.join(e['lines'])}' of transition {e['from']} -> {e['to']} overlaps another element")

    return _finish(nodes, cx, cy, edges, layer, warnings)


def _finish(nodes, cx, cy, edges, layer, warnings: list[str]) -> dict:
    xs, ys = [], []
    for n, node in enumerate(nodes):
        xs += [cx[n] - node["w"] / 2, cx[n] + node["w"] / 2 + node["extra_right"]]
        ys += [cy[n] - node["h"] / 2, cy[n] + node["h"] / 2]
    for e in edges:
        for x, y in e["points"]:
            xs.append(x)
            ys.append(y)
        if e.get("label_box"):
            xs += [e["label_box"][0], e["label_box"][2]]
            ys += [e["label_box"][1], e["label_box"][3]]
    dx, dy = MARGIN - min(xs), MARGIN - min(ys)
    out_states, out_pseudo, node_names = [], [], {}
    for n, node in enumerate(nodes):
        node_names[n] = node["node"]
        if node["kind"] == "state":
            out_states.append({"id": node["id"], "node": node["node"], "name": node["name"], "x": cx[n] - node["w"] / 2 + dx,
                               "y": cy[n] - node["h"] / 2 + dy, "w": node["w"], "h": node["h"],
                               "name_lines": node["name_lines"], "compartment": node["compartment"],
                               "head_h": node["head_h"], "layer": layer[n]})
        else:
            out_pseudo.append({"id": node["id"], "node": node["node"], "kind": node["kind"], "cx": cx[n] + dx, "cy": cy[n] + dy,
                               "r": INITIAL_R if node["kind"] == "initial" else FINAL_R})
    out_transitions = []
    for e in sorted(edges, key=lambda e: e["index"]):
        box = e.get("label_box")
        out_transitions.append({
            "index": e["index"], "from": e["from"], "to": e["to"], "source": node_names[e["src"]], "target": node_names[e["dst"]],
            "points": [(x + dx, y + dy) for x, y in e["points"]], "loop": bool(e.get("loop")),
            "label": e["lines"],
            "label_box": None if not box else {"x": box[0] + dx, "y": box[1] + dy, "w": box[2] - box[0], "h": box[3] - box[1]},
        })
    return {"width": max(xs) - min(xs) + 2 * MARGIN, "height": max(ys) - min(ys) + 2 * MARGIN, "states": out_states,
            "pseudostates": out_pseudo, "transitions": out_transitions, "warnings": warnings}


# ====================================================================== drawing
def _draw(layout: dict) -> str:
    out = svg_open(layout["width"], layout["height"])
    for t in layout["transitions"]:
        pts = list(t["points"])
        head, base = arrow_filled(pts[-1], pts[-2])
        pts[-1] = base
        out.append(line_path(pts))
        out.append(head)
    for ps in layout["pseudostates"]:
        out.append(initial_node(ps["cx"], ps["cy"], ps["r"]) if ps["kind"] == "initial" else final_node(ps["cx"], ps["cy"], ps["r"]))
    for s in layout["states"]:
        out.append(rounded_rect(s["x"], s["y"], s["w"], s["h"], RADIUS))
        name_h = len(s["name_lines"]) * NAME_LH
        out.append(text_block(s["x"] + s["w"] / 2, s["y"] + PAD_Y + name_h / 2, s["name_lines"], NAME_SIZE, bold=True,
                              line_height=NAME_LH))
        if s["compartment"]:
            sep = s["y"] + s["head_h"]
            out.append(line_path([(s["x"], sep), (s["x"] + s["w"], sep)], width=1.5))
            out.append(text_block_top(s["x"] + PAD_X, sep + PAD_Y * 0.8, s["compartment"], DETAIL_SIZE, line_height=DETAIL_LH))
    for t in layout["transitions"]:
        if t["label"]:
            b = t["label_box"]
            out.append(text_block(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, t["label"], LABEL_SIZE, line_height=LABEL_LH))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render(entry: dict, project: Project) -> tuple[str, list[str]]:
    """The SVG text and the layout warnings. Raises DiagramError when `check` reports an error."""
    layout = build_layout(entry, project)
    return _draw(layout), list(layout["warnings"])
