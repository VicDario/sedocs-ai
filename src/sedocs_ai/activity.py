"""Activity diagram: a UML flow of actions, decisions, forks and final nodes, optionally in swimlanes.

An entry of `diagrams:` with `type: activity` holds `lanes`, `nodes` and `flows`. `check` reports every
problem of the entry without raising. `build_layout` places the nodes on a grid (rows are the longest
path from the initial node, columns are lanes split into sub-columns where a flow branches) and routes
every flow in the channels between rows and columns, so a line never goes through a node. `render`
draws that layout.
"""
from __future__ import annotations

from .model import Issue, Project
from .svg import (CHAR_W, CHAR_W_BOLD, STROKE, arrow_filled, diamond, final_node, fx, initial_node, line_path,
                  rounded_rect, svg_open, text_block, text_width, wrap_label)
from .usecase import DiagramError

KINDS = ("initial", "action", "decision", "merge", "fork", "join", "final", "flow_final")
_TOP_KEYS = ("id", "type", "title", "use_case", "lanes", "nodes", "flows")
_LANE_KEYS = ("id", "name", "actor")
_NODE_KEYS = ("id", "kind", "text", "lane")
_FLOW_KEYS = ("from", "to", "guard")

# Text sizes: main text 18 to 20 px, secondary text 15 to 17 px.
ACTION_FONT, ACTION_LH = 18, 22
QUESTION_FONT, QUESTION_LH = 17, 20
GUARD_FONT, GUARD_LH = 16, 20
LANE_FONT, LANE_LH = 20, 24

ACTION_MAX_TEXT_W = 240
ACTION_MIN_W = 130
DECISION_HALF, MERGE_HALF = 28, 22
INITIAL_R, FINAL_R = 11, 14
BAR_H, BAR_MIN_W, BAR_PAD = 10, 90, 28
QUESTION_WRAP = 20

MARGIN_TOP, MARGIN_BOTTOM = 28, 34
GAP_MIN = 76                  # vertical room between two rows
CHANNEL_STEP = 24             # room for each extra line that shares a channel
GUTTER_MIN = 64               # horizontal room between two columns
CHANNEL_INSET = 18            # distance between a channel and the shapes beside it
HIT_PAD = 6                   # clearance kept between a line and a foreign shape
SHIFTS = (0, 1, -1, 2, -2, 3, -3, 4, -4)


# ======================================================================== checking
def _scalar(value) -> str | None:
    """A plain value as text; None for a mapping, a list or nothing."""
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    return None


def _entry_id(entry) -> str:
    return (_scalar(entry.get("id")) or "?") if isinstance(entry, dict) else "?"


def _analyse(entry, project: Project) -> tuple[list[Issue], dict]:
    """Every issue of the entry plus the normalised content the layout needs."""
    issues: list[Issue] = []
    model = {"id": _entry_id(entry), "lanes": [], "has_lanes": False, "nodes": [], "flows": []}
    did = model["id"]

    def error(code: str, message: str) -> None:
        issues.append(Issue("error", code, f"diagram '{did}': {message}"))

    def warning(code: str, message: str) -> None:
        issues.append(Issue("warning", code, f"diagram '{did}': {message}"))

    def unknown_keys(item: dict, allowed: tuple, where: str) -> None:
        for key in sorted(str(k) for k in item if k not in allowed):
            error("unknown-key", f"unknown key '{key}' in {where}; allowed keys are {', '.join(allowed)}")

    def items_of(value, name: str) -> list:
        if value is None:
            return []
        if not isinstance(value, list):
            error("invalid-value", f"'{name}' must be a list")
            return []
        return value

    if not isinstance(entry, dict):
        error("invalid-value", "the entry must be a mapping with id, type, nodes and flows")
        return issues, model
    unknown_keys(entry, _TOP_KEYS, "the diagram")
    if not _scalar(entry.get("id")):
        error("missing-field", "'id' is required")
    if entry.get("type") not in (None, "activity"):
        error("invalid-value", f"'type' must be 'activity', not '{_scalar(entry.get('type')) or '?'}'")
    if entry.get("title") is not None and _scalar(entry.get("title")) is None:
        error("invalid-value", "'title' must be text")
    if entry.get("use_case") is not None:
        uc_id = _scalar(entry.get("use_case"))
        if uc_id is None or project.use_case(uc_id) is None:
            error("unknown-use-case", f"'use_case' names '{uc_id or '?'}', which is not a use case of the model")

    # ---------------------------------------------------------------- lanes
    raw_lanes = items_of(entry.get("lanes"), "lanes")
    model["has_lanes"] = bool(raw_lanes)
    lane_ids: set[str] = set()
    for number, item in enumerate(raw_lanes, 1):
        if not isinstance(item, dict):
            error("invalid-value", f"lane number {number} must be a mapping with id and name or actor")
            continue
        unknown_keys(item, _LANE_KEYS, f"lane number {number}")
        lane_id = _scalar(item.get("id"))
        name = _scalar(item.get("name")) or ""
        actor_id = _scalar(item.get("actor"))
        if item.get("actor") is not None and not name:
            actor = project.actor(actor_id) if actor_id else None
            if actor is None:
                error("unknown-actor", f"lane '{lane_id or number}' names actor '{actor_id or '?'}', which is not defined")
            else:
                name = actor["name"]
        if not lane_id:
            error("missing-field", f"lane number {number} has no id")
            continue
        if lane_id in lane_ids:
            error("duplicate-id", f"lane id '{lane_id}' is used more than once")
            continue
        lane_ids.add(lane_id)
        if not name and item.get("actor") is None:
            error("missing-field", f"lane '{lane_id}' needs a 'name' or an 'actor'")
        model["lanes"].append({"id": lane_id, "name": name or lane_id})

    # ---------------------------------------------------------------- nodes
    raw_nodes = items_of(entry.get("nodes"), "nodes")
    if not raw_nodes:
        error("activity-no-nodes", "has no nodes; add at least an initial node, an action and a final node")
    node_ids: set[str] = set()
    for number, item in enumerate(raw_nodes, 1):
        if not isinstance(item, dict):
            error("invalid-value", f"node number {number} must be a mapping with id, kind and text")
            continue
        unknown_keys(item, _NODE_KEYS, f"node number {number}")
        node_id = _scalar(item.get("id"))
        if not node_id:
            error("missing-field", f"node number {number} has no id")
            continue
        if node_id in node_ids:
            error("duplicate-id", f"node id '{node_id}' is used more than once")
            continue
        node_ids.add(node_id)
        kind = _scalar(item.get("kind"))
        if kind is None and item.get("kind") is None:
            error("missing-field", f"node '{node_id}' has no kind; use one of {', '.join(KINDS)}")
        elif kind not in KINDS:
            error("activity-unknown-kind", f"node '{node_id}' has unknown kind '{kind or '?'}'; use one of {', '.join(KINDS)}")
            kind = None
        text = _scalar(item.get("text"))
        if item.get("text") is not None and text is None:
            error("invalid-value", f"node '{node_id}': 'text' must be text")
        if kind == "action" and not (text or "").strip():
            error("missing-field", f"action '{node_id}' needs a 'text'")
        lane = _scalar(item.get("lane"))
        if model["has_lanes"]:
            if lane is None:
                error("missing-field", f"node '{node_id}' needs a 'lane' because the diagram has lanes")
            elif lane not in lane_ids:
                error("activity-unknown-lane", f"node '{node_id}' is in lane '{lane}', which is not defined")
        elif item.get("lane") is not None:
            error("activity-lane-forbidden", f"node '{node_id}' has a 'lane' but the diagram has no lanes; "
                                             "remove it or define 'lanes'")
        model["nodes"].append({"id": node_id, "kind": kind, "text": (text or "").strip(), "lane": lane})

    # ---------------------------------------------------------------- flows
    kinds = {n["id"]: n["kind"] for n in model["nodes"]}
    raw_flows = items_of(entry.get("flows"), "flows")
    for number, item in enumerate(raw_flows, 1):
        if not isinstance(item, dict):
            error("invalid-value", f"flow number {number} must be a mapping with from, to and optional guard")
            continue
        unknown_keys(item, _FLOW_KEYS, f"flow number {number}")
        ends = {}
        for key in ("from", "to"):
            end = _scalar(item.get(key))
            if not end:
                error("missing-field", f"flow number {number} has no '{key}'")
            elif end not in kinds:
                error("activity-unknown-node", f"flow number {number} {key} '{end}', which is not a node")
            else:
                ends[key] = end
        guard = _scalar(item.get("guard"))
        if item.get("guard") is not None and guard is None:
            error("invalid-value", f"flow number {number}: 'guard' must be text")
        if len(ends) == 2:
            model["flows"].append({"from": ends["from"], "to": ends["to"], "guard": (guard or "").strip()})

    _check_graph(model, kinds, error, warning)
    return issues, model


def _check_graph(model: dict, kinds: dict, error, warning) -> None:
    """Rules that need the whole graph. Only nodes and flows that parsed are considered."""
    flows = model["flows"]
    outgoing = {n: [f for f in flows if f["from"] == n] for n in kinds}
    incoming = {n: [f for f in flows if f["to"] == n] for n in kinds}
    initials = [n for n, k in kinds.items() if k == "initial"]
    if kinds and len(initials) != 1:
        error("activity-initial-count", f"needs exactly one 'initial' node, found {len(initials)}")
    if kinds and "final" not in kinds.values():
        error("activity-no-final", "has no 'final' node; add one where the activity ends")

    for flow in flows:
        if kinds[flow["to"]] == "initial":
            error("activity-flow-into-initial", f"flow {flow['from']} -> {flow['to']} enters the initial node; nothing may flow into it")
        if kinds[flow["from"]] in ("final", "flow_final"):
            error("activity-flow-out-of-final", f"flow {flow['from']} -> {flow['to']} leaves a final node; nothing may flow out of it")

    if len(initials) == 1:
        seen, stack = {initials[0]}, [initials[0]]
        while stack:
            for flow in outgoing[stack.pop()]:
                if flow["to"] not in seen:
                    seen.add(flow["to"])
                    stack.append(flow["to"])
        for node in kinds:
            if node not in seen:
                error("activity-unreachable", f"node '{node}' cannot be reached from the initial node; connect it with a flow")

    for node, kind in kinds.items():
        out, inc = outgoing[node], incoming[node]
        if kind is not None and kind not in ("final", "flow_final") and not out:
            error("activity-dead-end", f"node '{node}' has no outgoing flow; add one or end the path in a final node")
        if kind in ("action", "initial") and len(out) > 1:
            error("activity-too-many-outgoing", f"{kind} '{node}' has {len(out)} outgoing flows; "
                                                "use a decision to choose or a fork to run in parallel")
        if kind == "decision":
            if len(out) < 2:
                error("activity-decision-branches", f"decision '{node}' needs at least two outgoing flows, found {len(out)}")
            for flow in out:
                if not flow["guard"]:
                    error("activity-decision-guard", f"flow {node} -> {flow['to']} leaves a decision and needs a 'guard'")
        if kind in ("merge", "join") and (len(inc) < 2 or len(out) != 1):
            error("activity-merge-shape", f"{kind} '{node}' needs at least two incoming flows and exactly one outgoing flow, "
                                          f"found {len(inc)} and {len(out)}")
        if kind == "fork" and (len(inc) != 1 or len(out) < 2):
            error("activity-fork-shape", f"fork '{node}' needs exactly one incoming flow and at least two outgoing flows, "
                                         f"found {len(inc)} and {len(out)}")

    for flow in flows:
        if flow["guard"] and kinds[flow["from"]] != "decision":
            warning("activity-stray-guard", f"guard '[{flow['guard']}]' on flow {flow['from']} -> {flow['to']} is ignored by "
                                            "readers: guards belong on flows that leave a decision")
    for node, kind in kinds.items():
        if kind == "decision":
            seen_guards: set[str] = set()
            for flow in outgoing[node]:
                if flow["guard"] and flow["guard"] in seen_guards:
                    warning("activity-duplicate-guard", f"two flows of decision '{node}' share the guard '[{flow['guard']}]'; "
                                                        "make the branches exclusive")
                seen_guards.add(flow["guard"])
    if model["has_lanes"]:
        used = {n["lane"] for n in model["nodes"]}
        for lane in model["lanes"]:
            if lane["id"] not in used:
                warning("activity-empty-lane", f"lane '{lane['id']}' has no node; remove it or move a node into it")


def check(entry: dict, project: Project) -> list[Issue]:
    """Every problem of an activity entry; never raises."""
    return _analyse(entry, project)[0]


# ======================================================================== layout
def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _seg_hits_rect(a, b, rect, pad: float = 0.0) -> bool:
    """True when the axis-aligned segment a-b enters the rectangle grown by pad."""
    return (max(a[0], b[0]) > rect[0] - pad and min(a[0], b[0]) < rect[2] + pad
            and max(a[1], b[1]) > rect[1] - pad and min(a[1], b[1]) < rect[3] + pad)


def _wrap(text: str, size: float, max_w: float) -> list[str]:
    return wrap_label(text, max(4, int(max_w / (size * CHAR_W))))


def _plan(model: dict) -> dict:
    """Ranks, columns and sizes: everything that does not depend on pixel positions."""
    nodes = model["nodes"]
    index = {n["id"]: i for i, n in enumerate(nodes)}
    flows = [(index[f["from"]], index[f["to"]], f["guard"]) for f in model["flows"]]
    count = len(nodes)
    out: list[list[int]] = [[] for _ in range(count)]
    for fi, (u, _v, _g) in enumerate(flows):
        out[u].append(fi)

    # Depth-first search from the initial node: an edge to a node still on the stack goes back (a loop).
    start = next(i for i, n in enumerate(nodes) if n["kind"] == "initial")
    state, back = [0] * count, set()
    state[start] = 1
    stack = [(start, iter(out[start]))]
    while stack:
        node, it = stack[-1]
        for fi in it:
            target = flows[fi][1]
            if state[target] == 1:
                back.add(fi)
            elif state[target] == 0:
                state[target] = 1
                stack.append((target, iter(out[target])))
                break
        else:
            state[node] = 2
            stack.pop()

    # Rank: longest path from the initial node over the flows that do not go back.
    forward_in: list[list[int]] = [[] for _ in range(count)]
    for fi, (u, v, _g) in enumerate(flows):
        if fi not in back:
            forward_in[v].append(fi)
    pending = [len(forward_in[v]) for v in range(count)]
    rank = [0] * count
    ready = [v for v in range(count) if pending[v] == 0]
    while ready:
        u = ready.pop(0)
        for fi in out[u]:
            if fi in back:
                continue
            v = flows[fi][1]
            rank[v] = max(rank[v], rank[u] + 1)
            pending[v] -= 1
            if pending[v] == 0:
                ready.append(v)

    lane_index = {lane["id"]: i for i, lane in enumerate(model["lanes"])}
    lane_of = [lane_index.get(n["lane"], 0) if model["has_lanes"] else 0 for n in nodes]
    lane_count = len(model["lanes"]) if model["has_lanes"] else 1

    # Sub-column of each node inside its lane: a node stays under its first predecessor; the other
    # children of a decision or a fork step aside (0, +1, -1, ...).
    # A node reached by several flows (a merge or a join) goes under the predecessor that is deepest.
    first_in = {v: max(forward_in[v], key=lambda fi: (rank[flows[fi][0]], -fi)) for v in range(count) if forward_in[v]}
    owned: list[list[int]] = [[] for _ in range(count)]
    for u in range(count):
        owned[u] = [flows[fi][1] for fi in out[u] if fi not in back and first_in.get(flows[fi][1]) == fi]
    offset, taken = {}, set()
    for v in sorted(range(count), key=lambda i: (rank[i], i)):
        wanted = 0
        if v in first_in:
            parent = flows[first_in[v]][0]
            siblings = [c for c in owned[parent] if lane_of[c] == lane_of[v]]
            base = offset[parent] if lane_of[parent] == lane_of[v] else 0
            wanted = base + SHIFTS[min(siblings.index(v), len(SHIFTS) - 1)]
        choice = wanted
        for step in SHIFTS + tuple(range(5, 40)) + tuple(range(-39, -4)):
            choice = wanted + step
            if (lane_of[v], choice, rank[v]) not in taken:
                break
        offset[v] = choice
        taken.add((lane_of[v], choice, rank[v]))

    used = {(lane_of[v], offset[v]) for v in range(count)} | {(i, 0) for i in range(lane_count)
                                                               if not any(lane_of[v] == i for v in range(count))}
    columns = sorted(used)
    col_of = {key: i for i, key in enumerate(columns)}

    planned = []
    for v, node in enumerate(nodes):
        kind, text = node["kind"], node["text"]
        item = {"i": v, "id": node["id"], "kind": kind, "text": text, "lane": lane_of[v], "rank": rank[v],
                "col": col_of[(lane_of[v], offset[v])], "lines": [], "qlines": []}
        if kind == "action":
            lines = _wrap(text, ACTION_FONT, ACTION_MAX_TEXT_W)
            w = max(ACTION_MIN_W, max(text_width(line, ACTION_FONT) for line in lines) + 40)
            h = max(54, len(lines) * ACTION_LH + 28)
            item.update(lines=lines, w=w, h=h, l=w / 2, r=w / 2)
        elif kind == "decision":
            half = DECISION_HALF
            item.update(w=2 * half, h=2 * half, l=half, r=half)
            if text:
                qlines = _wrap(text, QUESTION_FONT, QUESTION_WRAP * QUESTION_FONT * CHAR_W)
                qw = max(text_width(line, QUESTION_FONT) for line in qlines) + 10
                item.update(qlines=qlines, qw=qw, qh=len(qlines) * QUESTION_LH + 6, r=max(half, half / 2 + 10 + qw))
        elif kind == "merge":
            item.update(w=2 * MERGE_HALF, h=2 * MERGE_HALF, l=MERGE_HALF, r=MERGE_HALF)
        elif kind in ("fork", "join"):
            item.update(w=BAR_MIN_W, h=BAR_H, l=BAR_MIN_W / 2, r=BAR_MIN_W / 2)
        elif kind == "initial":
            item.update(w=2 * INITIAL_R, h=2 * INITIAL_R, l=INITIAL_R, r=INITIAL_R)
        else:
            item.update(w=2 * FINAL_R, h=2 * FINAL_R, l=FINAL_R, r=FINAL_R)
        planned.append(item)

    col_l = [60.0] * len(columns)
    col_r = [60.0] * len(columns)
    for item in planned:
        col_l[item["col"]] = max(col_l[item["col"]], item["l"])
        col_r[item["col"]] = max(col_r[item["col"]], item["r"])
    return {"nodes": planned, "flows": flows, "back": back, "columns": columns, "col_l": col_l, "col_r": col_r,
            "rows": max(rank) + 1, "lanes": model["lanes"] if model["has_lanes"] else [], "lane_count": lane_count,
            "gutter": GUTTER_MIN}


class _Geometry:
    """Pixel positions of the grid for given gutter widths and gap heights."""

    def __init__(self, plan: dict, gutters: list[float], gaps: list[float], header_h: float):
        self.plan = plan
        cols = len(plan["columns"])
        self.gx0, self.gx1, self.colx = [], [], []
        pos = 0.0
        for j in range(cols + 1):
            self.gx0.append(pos)
            pos += gutters[j]
            self.gx1.append(pos)
            if j < cols:
                self.colx.append(pos + plan["col_l"][j])
                pos += plan["col_l"][j] + plan["col_r"][j]
        self.width = pos
        col_lane = [lane for lane, _off in plan["columns"]]
        self.col_lane = col_lane
        self.boundary = {j for j in range(1, cols) if col_lane[j - 1] != col_lane[j]}
        firsts = {lane: col_lane.index(lane) for lane in range(plan["lane_count"])}
        lasts = {lane: len(col_lane) - 1 - col_lane[::-1].index(lane) for lane in range(plan["lane_count"])}
        self.lane_x = []
        for lane in range(plan["lane_count"]):
            left = 0.0 if lane == 0 else (self.gx0[firsts[lane]] + self.gx1[firsts[lane]]) / 2
            right = self.width if lane == plan["lane_count"] - 1 else (self.gx0[lasts[lane] + 1] + self.gx1[lasts[lane] + 1]) / 2
            self.lane_x.append((left, right))

        rows = plan["rows"]
        heights = [24.0] * rows
        for item in plan["nodes"]:
            heights[item["rank"]] = max(heights[item["rank"]], item["h"])
        self.rowtop, self.rowbot = [], []
        y = header_h + MARGIN_TOP
        for r in range(rows):
            self.rowtop.append(y)
            y += heights[r]
            self.rowbot.append(y)
            if r < rows - 1:
                y += gaps[r]
        self.height = y + MARGIN_BOTTOM

        self.nodes: list[dict] = []
        for item in plan["nodes"]:
            cx = self.colx[item["col"]]
            cy = (self.rowtop[item["rank"]] + self.rowbot[item["rank"]]) / 2
            box = {"id": item["id"], "kind": item["kind"], "i": item["i"], "rank": item["rank"], "col": item["col"],
                   "lane": item["lane"], "cx": cx, "cy": cy, "w": item["w"], "h": item["h"]}
            if item["kind"] in ("fork", "join"):
                xs = [cx]
                for u, v, _g in plan["flows"]:
                    if item["i"] in (u, v):
                        other = plan["nodes"][v if u == item["i"] else u]
                        if other["lane"] == item["lane"]:       # the bar only reaches its own lane
                            xs.append(self.colx[other["col"]])
                left, right = self.lane_x[item["lane"]]
                width = min(max(BAR_MIN_W, max(xs) - min(xs) + 2 * BAR_PAD), right - left - 20)
                x0 = _clamp((min(xs) + max(xs)) / 2 - width / 2, left + 10, right - 10 - width)
                box.update(w=width, x0=x0, x1=x0 + width)
            else:
                box.update(x0=cx - item["w"] / 2, x1=cx + item["w"] / 2)
            box.update(y0=cy - item["h"] / 2, y1=cy + item["h"] / 2)
            box["cx"] = (box["x0"] + box["x1"]) / 2 if item["kind"] in ("fork", "join") else cx
            self.nodes.append(box)

    def rect(self, node: dict) -> tuple[float, float, float, float]:
        return node["x0"], node["y0"], node["x1"], node["y1"]


def _channel(geo: _Geometry, known: dict, key: tuple, fi: int) -> float:
    """Coordinate of the line of flow `fi` in a channel: a gutter (x) or the gap below a row (y)."""
    kind, idx = key
    shared = known.get(key) or []
    n, k = (len(shared), shared.index(fi)) if fi in shared else (1, 0)
    if kind == "g":
        low, high = geo.gx0[idx] + CHANNEL_INSET, geo.gx1[idx] - CHANNEL_INSET
        if idx in geo.boundary:
            n += n % 2          # keep the lane border free of lines
    else:
        low, high = geo.rowbot[idx] + CHANNEL_INSET + 6, geo.rowtop[idx + 1] - CHANNEL_INSET - 6
    return low + (k + 0.5) * (high - low) / n


def _route(plan: dict, geo: _Geometry, known: dict) -> tuple[dict, dict, list[str]]:
    """Polyline of every flow, the channels each one uses, and layout warnings."""
    nodes, flows, back = geo.nodes, plan["flows"], plan["back"]
    cols = len(plan["columns"])
    usage: dict[tuple, list[int]] = {}
    ports: set[tuple[int, str]] = set()
    inports: set[tuple[int, str]] = set()      # vertices of a merge that already receive a flow
    routes: dict[int, list[tuple[float, float]]] = {}
    warnings: list[str] = []

    def chan(key, fi):
        return _channel(geo, known, key, fi)

    def hits(points, ignore) -> set[str]:
        found = set()
        for a, b in zip(points, points[1:]):
            for node in nodes:
                if node["i"] not in ignore and _seg_hits_rect(a, b, geo.rect(node), HIT_PAD):
                    found.add(node["id"])
        return found

    def forward(fi, u, v):
        sx = _clamp(v["cx"], u["x0"] + 8, u["x1"] - 8) if u["kind"] in ("fork", "join") else u["cx"]
        ex = _clamp(sx, v["x0"] + 8, v["x1"] - 8) if v["kind"] in ("fork", "join") else v["cx"]
        start, end = (sx, u["y1"]), (ex, v["y0"])
        cands = []
        if u["kind"] == "decision" and abs(v["cx"] - u["cx"]) > 1:
            side = "r" if v["cx"] > u["cx"] else "l"
            port = (u["x1"], u["cy"]) if side == "r" else (u["x0"], u["cy"])
            if (u["i"], side) not in ports and abs(ex - port[0]) >= 20 and (ex > port[0]) == (side == "r"):
                cands.append(([port, (ex, port[1]), end], [], (u["i"], side)))
        if abs(sx - ex) < 0.5:
            cands.append(([start, end], [], None))
        ru, rv = u["rank"], v["rank"]
        low = chan(("r", ru), fi)
        cands.append(([start, (sx, low), (ex, low), end], [("r", ru)], None))
        high = chan(("r", rv - 1), fi)
        if rv - 1 > ru:
            cands.append(([start, (sx, high), (ex, high), end], [("r", rv - 1)], None))
        if u["kind"] == "decision":     # leave by a side vertex, go down a gutter and come in from above
            for side, gutters in (("r", range(u["col"] + 1, cols + 1)), ("l", range(u["col"], -1, -1))):
                if (u["i"], side) in ports:
                    continue
                port = (u["x1"], u["cy"]) if side == "r" else (u["x0"], u["cy"])
                for j in gutters:
                    gx = chan(("g", j), fi)
                    cands.append(([port, (gx, port[1]), (gx, high), (ex, high), end], [("g", j), ("r", rv - 1)], (u["i"], side)))
        if rv - 1 > ru:
            middle = (sx + ex) / 2
            for j in sorted(range(cols + 1), key=lambda j: (abs((geo.gx0[j] + geo.gx1[j]) / 2 - middle), j)):
                gx = chan(("g", j), fi)
                cands.append(([start, (sx, low), (gx, low), (gx, high), (ex, high), end],
                              [("r", ru), ("g", j), ("r", rv - 1)], None))
        if v["kind"] == "merge":
            cands = merge_inputs(fi, u, v, cands, start, sx)
        return cands

    def merge_inputs(fi, u, v, tops, start, sx):
        """Every flow into a merge ends on the diamond: straight on top, from the sides on a side vertex."""
        sides = []
        wanted = "l" if sx < v["cx"] - 1 else "r"
        ru = u["rank"]
        low = chan(("r", ru), fi)
        for side in (wanted, "l" if wanted == "r" else "r"):
            if (v["i"], side) in inports:
                continue
            vx = v["x1"] if side == "r" else v["x0"]
            beyond = (sx > vx + 14) if side == "r" else (sx < vx - 14)
            if beyond:
                sides.append(([start, (sx, v["cy"]), (vx, v["cy"])], [], None, (v["i"], side)))
            gutters = range(v["col"] + 1, cols + 1) if side == "r" else range(v["col"], -1, -1)
            for j in gutters:
                gx = chan(("g", j), fi)
                if u["kind"] == "decision" and (u["i"], side) not in ports and (sx > u["x1"] if side == "r" else sx < u["x0"]):
                    port = (u["x1"], u["cy"]) if side == "r" else (u["x0"], u["cy"])
                    sides.append(([port, (gx, port[1]), (gx, v["cy"]), (vx, v["cy"])], [("g", j)], (u["i"], side), (v["i"], side)))
                if u["kind"] == "decision" and u["col"] == v["col"] and (u["i"], side) not in ports:
                    port = (u["x1"], u["cy"]) if side == "r" else (u["x0"], u["cy"])
                    sides.append(([port, (gx, port[1]), (gx, v["cy"]), (vx, v["cy"])], [("g", j)], (u["i"], side), (v["i"], side)))
                sides.append(([start, (sx, low), (gx, low), (gx, v["cy"]), (vx, v["cy"])],
                              [("r", ru), ("g", j)], None, (v["i"], side)))
        tops = [(pts, keys, port, (v["i"], "t")) for pts, keys, port in tops]
        straight = [c for c in tops if len(c[0]) == 2]
        free_top = (v["i"], "t") not in inports
        return (straight if free_top else []) + sides + (tops if free_top else []) + tops

    def backward(fi, u, v):
        if u is v:
            j = u["col"] + 1
            gx = chan(("g", j), fi)
            top = u["y0"] - 16
            return [([(u["x1"], u["cy"]), (gx, u["cy"]), (gx, top), (u["cx"], top), (u["cx"], u["y0"])], [("g", j)], None)]
        right = range(max(u["col"], v["col"]) + 1, cols + 1)
        left = range(min(u["col"], v["col"]), -1, -1)
        ordered = []
        for side, gutters in (("r", right), ("l", left)):
            if (u["i"], side) in ports:
                continue
            for j in gutters:
                gx = chan(("g", j), fi)
                ps = (u["x1"], u["cy"]) if side == "r" else (u["x0"], u["cy"])
                pe = (v["x1"], v["cy"]) if side == "r" else (v["x0"], v["cy"])
                clash = (v["i"], side) in ports or (v["i"], side) in inports
                ordered.append((clash, len(ordered), ([ps, (gx, ps[1]), (gx, pe[1]), pe], [("g", j)], (u["i"], side))))
        return [cand for _c, _n, cand in sorted(ordered, key=lambda t: (t[0], t[1]))]

    # Forward flows first so that they claim the side vertices they need; then the loops, shortest first,
    # so that inner loops sit closer to the nodes than the outer ones.
    def straight_into_merge(fi):
        u, v = nodes[flows[fi][0]], nodes[flows[fi][1]]
        return 0 if v["kind"] == "merge" and u["kind"] not in ("fork", "join") and abs(u["cx"] - v["cx"]) < 0.5 else 1
    order = sorted((fi for fi in range(len(flows)) if fi not in back), key=lambda fi: (straight_into_merge(fi), fi))
    order += sorted((fi for fi in range(len(flows)) if fi in back),
                    key=lambda fi: (nodes[flows[fi][0]]["rank"] - nodes[flows[fi][1]]["rank"], fi))
    for fi in order:
        u, v = nodes[flows[fi][0]], nodes[flows[fi][1]]
        cands = backward(fi, u, v) if fi in back else forward(fi, u, v)
        if not cands:                   # every side vertex is taken: share one
            ports.clear()
            cands = backward(fi, u, v)
        best = None
        for cand in cands:
            points, keys, port = cand[:3]
            found = hits(points, {u["i"], v["i"]})
            if best is None or len(found) < len(best[3]):
                best = (points, keys, port, found, cand[3] if len(cand) > 3 else None)
            if not found:
                break
        points, keys, port, found, vertex = best
        if vertex:
            inports.add(vertex)
        if found:
            warnings.append(f"flow {u['id']} -> {v['id']} crosses node {', '.join(sorted(found))}")
        routes[fi] = points
        for key in keys:
            usage.setdefault(key, []).append(fi)
        if port:
            ports.add(port)
    return routes, usage, warnings


def _place_labels(plan: dict, geo: _Geometry, routes: dict, warnings: list[str]) -> tuple[dict, dict]:
    """Rectangles for the guards of the flows and the questions of the decisions."""
    obstacles = []                                  # segments no label may cover
    for points in routes.values():
        obstacles += list(zip(points, points[1:]))
    if plan["lanes"]:
        for left, _right in geo.lane_x[1:]:
            obstacles.append(((left, 0.0), (left, geo.height)))
        obstacles.append(((0.0, geo.rowtop[0] - MARGIN_TOP), (geo.width, geo.rowtop[0] - MARGIN_TOP)))
    placed: list[tuple[float, float, float, float]] = []

    def free(rect, own: int | None) -> bool:
        if rect[0] < 2 or rect[1] < 2 or rect[2] > geo.width - 2:
            return False
        if any(_seg_hits_rect(a, b, rect, 2) for a, b in obstacles):
            return False
        if any(node["i"] != own and _seg_hits_rect((node["x0"], node["y0"]), (node["x1"], node["y1"]), rect, 3)
               for node in geo.nodes):
            return False
        return not any(rect[0] < p[2] + 2 and rect[2] > p[0] - 2 and rect[1] < p[3] + 2 and rect[3] > p[1] - 2
                       for p in placed)

    questions = {}
    for node in geo.nodes:
        item = plan["nodes"][node["i"]]
        if not item["qlines"]:
            continue
        w, h, half = item["qw"], item["qh"], DECISION_HALF
        cx, cy = node["cx"], node["cy"]
        spots = [(cx + half / 2 + 6, cy - half / 2 - 2 - h), (cx - half / 2 - 6 - w, cy - half / 2 - 2 - h),
                 (cx + half / 2 + 6, cy + half / 2 + 2), (cx - half / 2 - 6 - w, cy + half / 2 + 2)]
        rects = [(x, y, x + w, y + h) for x, y in spots]
        rect = next((r for r in rects if free(r, node["i"])), None)
        if rect is None:
            rect = rects[0]
            warnings.append(f"the question of decision {node['id']} overlaps another element")
        placed.append(rect)
        questions[node["i"]] = rect

    labels = {}
    for fi, (u, v, guard) in enumerate(plan["flows"]):
        if not guard:
            continue
        text = f"[{guard}]"
        w, h = text_width(text, GUARD_FONT) + 10, GUARD_LH
        points = routes[fi]
        candidates = []
        for a, b in zip(points, points[1:]):
            length = abs(b[0] - a[0]) + abs(b[1] - a[1])
            if length < 14:
                continue
            for t in range(0, int(length), 14):
                if a[0] == b[0]:
                    sign = 1 if b[1] > a[1] else -1
                    y0 = a[1] + t if sign > 0 else a[1] - t - h
                    candidates += [(a[0] + 8, y0, a[0] + 8 + w, y0 + h), (a[0] - 8 - w, y0, a[0] - 8, y0 + h)]
                else:
                    sign = 1 if b[0] > a[0] else -1
                    x0 = a[0] + 6 + t if sign > 0 else a[0] - 6 - t - w
                    candidates += [(x0, a[1] - 5 - h, x0 + w, a[1] - 5), (x0, a[1] + 5, x0 + w, a[1] + 5 + h)]
        rect = next((c for c in candidates if free(c, None)), None)
        if rect is None:
            rect = candidates[0] if candidates else (points[0][0] + 8, points[0][1], points[0][0] + 8 + w, points[0][1] + h)
            warnings.append(f"the guard '{text}' of flow {plan['nodes'][u]['id']} -> {plan['nodes'][v]['id']} "
                            "overlaps another element")
        placed.append(rect)
        labels[fi] = rect
    return questions, labels


def build_layout(entry: dict, project: Project) -> dict:
    """Positions and sizes of every lane, node and flow of a valid activity entry."""
    issues, model = _analyse(entry, project)
    first = next((i for i in issues if i.level == "error"), None)
    if first is not None:
        raise DiagramError(first.message)
    plan = _plan(model)
    cols = len(plan["columns"])

    header_h = 0.0
    if plan["lanes"]:
        probe = _Geometry(plan, [plan["gutter"]] * (cols + 1), [GAP_MIN] * max(plan["rows"] - 1, 0), 0.0)
        longest = 1
        for lane, (left, right) in zip(plan["lanes"], probe.lane_x):
            lane["lines"] = wrap_label(lane["name"], max(6, int((right - left - 20) / (LANE_FONT * CHAR_W_BOLD))))
            longest = max(longest, len(lane["lines"]))
        header_h = longest * LANE_LH + 24

    gutters, gaps, known = [plan["gutter"]] * (cols + 1), [GAP_MIN] * max(plan["rows"] - 1, 0), {}
    for _ in range(4):          # widen the channels until every line has room, then it is stable
        geo = _Geometry(plan, gutters, gaps, header_h)
        routes, usage, warnings = _route(plan, geo, known)
        new_gutters = [max(plan["gutter"], 2 * CHANNEL_INSET + CHANNEL_STEP * (len(usage.get(("g", j), [])) + (
            len(usage.get(("g", j), [])) % 2 if j in geo.boundary else 0))) for j in range(cols + 1)]
        new_gaps = [max(GAP_MIN, 2 * CHANNEL_INSET + 12 + CHANNEL_STEP * len(usage.get(("r", r), [])))
                    for r in range(plan["rows"] - 1)]
        if usage == known and new_gutters == gutters and new_gaps == gaps:
            break
        known, gutters, gaps = usage, new_gutters, new_gaps
    questions, labels = _place_labels(plan, geo, routes, warnings)

    for box in geo.nodes:       # a bar must not run into a neighbour of its row
        if box["kind"] in ("fork", "join"):
            for other in geo.nodes:
                if other["i"] != box["i"] and other["rank"] == box["rank"] and \
                        _seg_hits_rect((box["x0"], box["y0"]), (box["x1"], box["y1"]), geo.rect(other), 2):
                    warnings.append(f"the bar {box['id']} runs into node {other['id']}")

    right = max([geo.width] + [r[2] + 12 for r in list(questions.values()) + list(labels.values())])
    width = right
    if plan["lanes"]:
        geo.lane_x[-1] = (geo.lane_x[-1][0], width)
    nodes = []
    for box in geo.nodes:
        item = plan["nodes"][box["i"]]
        node = {"id": box["id"], "kind": box["kind"], "text": item["text"], "lines": item["lines"],
                "lane": plan["lanes"][item["lane"]]["id"] if plan["lanes"] else None,
                "x": box["cx"], "y": box["cy"], "w": box["w"], "h": box["h"],
                "x0": box["x0"], "y0": box["y0"], "x1": box["x1"], "y1": box["y1"]}
        if box["i"] in questions:
            x0, y0, x1, y1 = questions[box["i"]]
            node["question"] = {"lines": item["qlines"], "x0": x0, "y0": y0, "x1": x1, "y1": y1}
        nodes.append(node)
    flows = []
    for fi, (u, v, guard) in enumerate(plan["flows"]):
        flow = {"from": plan["nodes"][u]["id"], "to": plan["nodes"][v]["id"], "guard": guard,
                "points": routes[fi], "loop": fi in plan["back"], "label": None}
        if fi in labels:
            x0, y0, x1, y1 = labels[fi]
            flow["label"] = {"text": f"[{guard}]", "x0": x0, "y0": y0, "x1": x1, "y1": y1}
        flows.append(flow)
    lanes = []
    for lane, (left, right_edge) in zip(plan["lanes"], geo.lane_x):
        lanes.append({"id": lane["id"], "name": lane["name"], "lines": lane["lines"], "x0": left, "x1": right_edge,
                      "y0": 0.0, "y1": geo.height, "header_h": header_h})
    return {"id": model["id"], "width": width, "height": geo.height, "header_h": header_h, "lanes": lanes,
            "nodes": nodes, "flows": flows, "warnings": warnings}


# ======================================================================== drawing
def _draw_node(out: list[str], node: dict) -> None:
    kind, cx, cy = node["kind"], node["x"], node["y"]
    if kind == "action":
        out.append(rounded_rect(node["x0"], node["y0"], node["w"], node["h"]))
        out.append(text_block(cx, cy, node["lines"], ACTION_FONT, line_height=ACTION_LH))
    elif kind in ("decision", "merge"):
        out.append(diamond(cx, cy, node["w"] / 2))
    elif kind in ("fork", "join"):
        out.append(f'<rect x="{fx(node["x0"])}" y="{fx(node["y0"])}" width="{fx(node["w"])}" height="{fx(node["h"])}" '
                   f'fill="{STROKE}"/>')
    elif kind == "initial":
        out.append(initial_node(cx, cy))
    elif kind == "final":
        out.append(final_node(cx, cy))
    else:
        r, d = FINAL_R, FINAL_R * 0.6
        out.append(f'<circle cx="{fx(cx)}" cy="{fx(cy)}" r="{r}" fill="white" stroke="{STROKE}" stroke-width="2"/>')
        out.append(line_path([(cx - d, cy - d), (cx + d, cy + d)]))
        out.append(line_path([(cx - d, cy + d), (cx + d, cy - d)]))
    question = node.get("question")
    if question:
        out.append(_label_text(question["lines"], question, QUESTION_FONT, QUESTION_LH))


def _label_text(lines: list[str], rect: dict, size: int, line_height: int) -> str:
    return text_block(rect["x0"] + 5, (rect["y0"] + rect["y1"]) / 2, lines, size, anchor="start", line_height=line_height)


def render_layout(layout: dict) -> str:
    out = svg_open(layout["width"], layout["height"])
    if layout["lanes"]:
        out.append(f'<rect x="1" y="1" width="{fx(layout["width"] - 2)}" height="{fx(layout["height"] - 2)}" '
                   f'fill="none" stroke="{STROKE}" stroke-width="2"/>')
        out.append(line_path([(1, layout["header_h"]), (layout["width"] - 1, layout["header_h"])]))
        for lane in layout["lanes"]:
            if lane["x0"] > 0:
                out.append(line_path([(lane["x0"], 1), (lane["x0"], layout["height"] - 1)]))
            out.append(text_block((lane["x0"] + lane["x1"]) / 2, layout["header_h"] / 2, lane["lines"], LANE_FONT,
                                  bold=True, line_height=LANE_LH))
    for flow in layout["flows"]:
        points = flow["points"]
        head, base = arrow_filled(points[-1], points[-2])
        out.append(line_path(points[:-1] + [base]))
        out.append(head)
    for node in layout["nodes"]:
        _draw_node(out, node)
    for flow in layout["flows"]:
        if flow["label"]:
            out.append(_label_text([flow["label"]["text"]], flow["label"], GUARD_FONT, GUARD_LH))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render(entry: dict, project: Project) -> tuple[str, list[str]]:
    """The SVG of an activity entry and the layout warnings; DiagramError when `check` finds an error."""
    layout = build_layout(entry, project)
    return render_layout(layout), list(layout["warnings"])
