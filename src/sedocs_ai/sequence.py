"""Sequence diagram: one scenario of a use case, in time order.

An entry of `diagrams:` with `type: sequence` lists `participants` (actors drawn as stick figures,
objects drawn as boxes) and `steps`: messages between them and fragments (`alt`, `opt`, `loop`,
`par`) that hold more steps. `check` reports every problem of an entry; `build_layout` places
everything and returns plain data, so tests can assert geometry; `render` draws that layout.
"""
from __future__ import annotations

from .model import Issue, Project
from .svg import (
    ACTOR_HALF_H,
    ARM_HALF,
    STROKE,
    arrow_filled,
    arrow_open,
    fx,
    line_path,
    stick_figure,
    svg_open,
    text_block,
    text_width,
    wrap_label,
)
from .usecase import DiagramError

PARTICIPANT_KINDS = ("actor", "object")
MESSAGE_KINDS = ("sync", "async", "reply", "create")
FRAGMENT_KINDS = ("alt", "opt", "loop", "par")
TOP_KEYS = ("id", "type", "title", "use_case", "participants", "steps")
PARTICIPANT_KEYS = ("id", "name", "kind", "actor")
MESSAGE_KEYS = ("from", "to", "message", "kind")
FRAGMENT_KEYS = ("fragment", "operands")
OPERAND_KEYS = ("guard", "steps")

MAX_WIDTH = 1300
WRAPS = (44, 34, 28, 24, 20, 16, 12)       # label wrap widths tried, widest first, until the diagram fits

MARGIN = 28
HEAD_FONT = 19
LABEL_FONT = 17
FRAME_FONT = 16
LABEL_LH = 21
HEAD_WRAP = 18
OBJ_MIN_W, OBJ_PAD, OBJ_LH, OBJ_MIN_H = 120, 26, 23, 46
ACTOR_NAME_LH = 22
MIN_GAP = 130                           # smallest distance between two lifelines
HEAD_GAP = 28                           # air between two neighbouring heads
LIFELINE_AIR = 24                       # room kept between a label and a lifeline it does not belong to
LABEL_AIR = 48                          # room kept between a label and the lifelines it spans
BAR_W, BAR_STEP = 12, 6                 # activation bar width and the shift of a nested bar
SELF_W, SELF_H = 44, 30
ROW_PAD, ROW_BOTTOM = 10, 16
TAG_H, GUARD_H = 26, 26
FRAME_PAD, FRAME_NEST = 16, 14


# ======================================================================= parsing and checking
def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _text(value) -> str:
    return "" if value is None else str(value).strip()


class _Parsed:
    """The entry in a normalised form, plus every issue found while reading it. Never raises."""

    def __init__(self, entry, project):
        self.issues: list[Issue] = []
        self.participants: list[dict] = []
        self.steps: list[dict] = []
        self.label = "diagram '?':"
        if not isinstance(entry, dict):
            self._add("error", "sequence-invalid-entry",
                      "the entry must be a mapping with 'id', 'type', 'participants' and 'steps'")
            return
        if not _is_blank(entry.get("id")):
            self.label = f"diagram '{_text(entry.get('id'))}':"
        else:
            self._add("error", "missing-field", "the entry has no 'id'; give it a short unique id")
        self._unknown_keys(entry, TOP_KEYS, "the diagram")
        use_case = entry.get("use_case")
        if use_case is not None and not self._known_use_case(project, use_case):
            self._add("error", "unknown-use-case",
                      f"'use_case' names '{_text(use_case)}', which is not a use case of the model; "
                      "use one of the ids under 'use_cases' or remove the key")
        self._read_participants(entry.get("participants"), project)
        self._ids = {p["id"] for p in self.participants}
        self.steps = self._read_steps(entry.get("steps"), "steps")
        self._meaning(self.steps)

    # -------------------------------------------------------------------- helpers
    def _add(self, level: str, code: str, message: str) -> None:
        self.issues.append(Issue(level, code, f"{self.label} {message}"))

    def _unknown_keys(self, mapping: dict, allowed, where: str) -> None:
        for key in mapping:
            if key not in allowed:
                self._add("error", "unknown-key", f"unknown key '{key}' in {where}; remove it or fix its spelling "
                                                  f"(allowed: {', '.join(allowed)})")

    @staticmethod
    def _known_use_case(project, use_case) -> bool:
        try:
            return project.use_case(_text(use_case)) is not None
        except Exception:  # a project that cannot answer is treated as not knowing the id
            return False

    @staticmethod
    def _actor_of(project, actor_id):
        try:
            return project.actor(actor_id)
        except Exception:
            return None

    # -------------------------------------------------------------------- participants
    def _read_participants(self, raw, project) -> None:
        if not isinstance(raw, list):
            if raw is None:
                self._add("error", "sequence-no-participant",
                          "the diagram has no participants; add 'participants' with at least one entry")
            else:
                self._add("error", "sequence-invalid-type", "'participants' must be a list of mappings")
            return
        if not raw:
            self._add("error", "sequence-no-participant",
                      "the diagram has no participants; add at least one entry under 'participants'")
        seen: set[str] = set()
        for position, item in enumerate(raw, 1):
            where = f"participant {position}"
            if not isinstance(item, dict):
                self._add("error", "sequence-invalid-type", f"{where} must be a mapping with 'id' and 'name' or 'actor'")
                continue
            self._unknown_keys(item, PARTICIPANT_KEYS, where)
            if _is_blank(item.get("id")):
                self._add("error", "missing-field", f"{where} has no 'id'")
                continue
            pid = _text(item.get("id"))
            where = f"participant '{pid}'"
            kind, name = item.get("kind"), item.get("name")
            if not _is_blank(item.get("actor")):
                actor = self._actor_of(project, _text(item.get("actor")))
                if actor is None:
                    self._add("error", "sequence-unknown-actor",
                              f"{where} names actor '{_text(item.get('actor'))}', which is not an actor of the model")
                    name = _text(item.get("actor"))
                else:
                    name = actor["name"] or pid
                if not _is_blank(kind) and kind != "actor":
                    self._add("error", "sequence-unknown-kind",
                              f"{where} has 'actor' and kind '{_text(kind)}'; an actor participant is always of kind actor")
                kind = "actor"
            else:
                if _is_blank(kind):
                    kind = "object"
                elif not (isinstance(kind, str) and kind in PARTICIPANT_KINDS):
                    self._add("error", "sequence-unknown-kind",
                              f"{where} has unknown kind '{_text(kind)}'; use 'actor' or 'object'")
                    kind = "object"
                name = _text(name) or pid
            if pid in seen:
                self._add("error", "duplicate-id", f"participant id '{pid}' is used twice; ids must be unique")
                continue
            seen.add(pid)
            self.participants.append({"id": pid, "name": str(name), "kind": kind, "index": len(self.participants)})

    # -------------------------------------------------------------------- steps
    def _read_steps(self, raw, where: str) -> list[dict]:
        if raw is None:
            return []
        if not isinstance(raw, list):
            self._add("error", "sequence-invalid-type", f"'{where}' must be a list of steps")
            return []
        out = []
        for position, item in enumerate(raw, 1):
            here = f"{where}, step {position}" if where != "steps" else f"step {position}"
            if isinstance(item, dict) and "fragment" in item:
                out.append(self._read_fragment(item, here))
            elif isinstance(item, dict) and any(key in item for key in MESSAGE_KEYS):
                out.append(self._read_message(item, here))
            else:
                self._add("error", "sequence-invalid-step",
                          f"{here} is neither a message ('from', 'to', 'message') nor a fragment ('fragment', 'operands')")
        return out

    def _read_message(self, raw: dict, where: str) -> dict:
        self._unknown_keys(raw, MESSAGE_KEYS, where)
        ends = {}
        for key in ("from", "to"):
            value = raw.get(key)
            if _is_blank(value):
                self._add("error", "missing-field", f"{where} has no '{key}'")
                ends[key] = None
            elif _text(value) not in self._ids:
                self._add("error", "sequence-unknown-participant",
                          f"{where} sends '{key}' to the id '{_text(value)}', which is not a participant; "
                          "add it under 'participants' or fix the id")
                ends[key] = None
            else:
                ends[key] = _text(value)
        kind = raw.get("kind")
        if _is_blank(kind):
            kind = "sync"
        elif not (isinstance(kind, str) and kind in MESSAGE_KINDS):
            self._add("error", "sequence-unknown-kind",
                      f"{where} has unknown kind '{_text(kind)}'; use sync, async, reply or create")
            kind = "sync"
        text = _text(raw.get("message"))
        if not text and kind != "reply":
            self._add("error", "missing-field", f"{where} has no 'message' text; only a reply may leave it out")
        return {"t": "msg", "from": ends["from"], "to": ends["to"], "kind": kind, "text": text, "where": where}

    def _read_fragment(self, raw: dict, where: str) -> dict:
        self._unknown_keys(raw, FRAGMENT_KEYS, where)
        op = raw.get("fragment")
        known = isinstance(op, str) and op in FRAGMENT_KINDS
        if not known:
            self._add("error", "sequence-unknown-fragment",
                      f"{where} has unknown fragment '{_text(op)}'; use alt, opt, loop or par")
        operands_raw = raw.get("operands")
        operands: list[dict] = []
        if not isinstance(operands_raw, list) or not operands_raw:
            self._add("error", "sequence-no-operand",
                      f"{where} ({_text(op)}) has no operands; add 'operands' with a 'guard' and 'steps' each")
            operands_raw = []
        for number, item in enumerate(operands_raw, 1):
            here = f"{where}, operand {number}"
            if not isinstance(item, dict):
                self._add("error", "sequence-invalid-type", f"{here} must be a mapping with 'guard' and 'steps'")
                continue
            self._unknown_keys(item, OPERAND_KEYS, here)
            steps = self._read_steps(item.get("steps"), here)
            if not steps:
                self._add("error", "sequence-empty-operand", f"{here} has no steps; add at least one message or remove it")
            guard = _text(item.get("guard")) or None
            if known and op != "par" and guard is None:
                self._add("warning", "sequence-missing-guard",
                          f"{here} of '{op}' has no 'guard'; write the condition in it, for example guard: slot is free")
            operands.append({"guard": guard, "steps": steps})
        if known and op in ("opt", "loop") and len(operands) > 1:
            self._add("error", "sequence-too-many-operands",
                      f"{where} is '{op}' with {len(operands)} operands; '{op}' takes exactly one (use 'alt' for alternatives)")
        if known and op == "alt" and len(operands) == 1:
            self._add("warning", "sequence-alt-single",
                      f"{where} is 'alt' with a single operand; use 'opt' for an optional part")
        return {"t": "frag", "op": str(op) if known else "alt", "operands": operands, "where": where}

    # -------------------------------------------------------------------- meaning across steps
    def _meaning(self, steps: list[dict]) -> None:
        touched: set[str] = set()
        pending: list[tuple[str, str]] = []
        self._walk(steps, touched, pending)
        for p in self.participants:
            if p["id"] not in touched:
                self._add("warning", "sequence-unused-participant",
                          f"participant '{p['id']}' takes part in no message; use it or remove it")

    def _walk(self, steps: list[dict], touched: set[str], pending: list[tuple[str, str]]) -> None:
        for step in steps:
            if step["t"] == "frag":
                before = list(pending)
                results = []
                for operand in step["operands"]:
                    pending[:] = before
                    self._walk(operand["steps"], touched, pending)
                    results.append(list(pending))
                pending[:] = [m for m in before if all(m in r for r in results)] if results else before
                continue
            frm, to, kind = step["from"], step["to"], step["kind"]
            if frm is None or to is None:
                continue
            if kind == "create":
                if frm == to:
                    self._add("error", "sequence-create-self",
                              f"{step['where']} creates '{to}' from itself; a participant is created by another one")
                elif to in touched:
                    self._add("error", "sequence-create-late",
                              f"{step['where']} creates '{to}', which already sent or received a message; "
                              "a create message must be the first thing that happens to its target")
            elif kind == "reply":
                match = next((m for m in reversed(pending) if m == (to, frm)), None)
                if match is None:
                    self._add("warning", "sequence-orphan-reply",
                              f"{step['where']} is a reply from '{frm}' to '{to}' but no earlier sync message "
                              f"from '{to}' to '{frm}' is waiting for it; add the call or make this a normal message")
                else:
                    pending.remove(match)
            elif kind == "sync":
                pending.append((frm, to))
            touched.update((frm, to))


def check(entry: dict, project: Project) -> list[Issue]:
    """Every problem of a sequence diagram entry. Never raises."""
    try:
        return _Parsed(entry, project).issues
    except Exception as exc:  # a defect here must never take the whole validation down
        return [Issue("error", "sequence-invalid-entry", f"diagram '?': the entry could not be read ({exc})")]


# ======================================================================= layout
def _head_spec(participant: dict) -> dict:
    lines = wrap_label(participant["name"], HEAD_WRAP)
    widest = max(text_width(line, HEAD_FONT, True) for line in lines)
    if participant["kind"] == "actor":
        half_w = max(ARM_HALF + 6, widest / 2 + 4)
        return {"lines": lines, "half_w": half_w, "up": ACTOR_HALF_H,
                "down": ACTOR_HALF_H + 8 + len(lines) * ACTOR_NAME_LH, "tip": ARM_HALF + 3}
    w = max(OBJ_MIN_W, widest + OBJ_PAD)
    h = max(OBJ_MIN_H, len(lines) * OBJ_LH + 18)
    return {"lines": lines, "half_w": w / 2, "up": h / 2, "down": h / 2, "tip": w / 2, "w": w, "h": h}


class _Plan:
    """Numbers the messages, wraps their labels and records which fragment holds what."""

    def __init__(self, parsed: _Parsed, wrap: int):
        self.wrap = wrap
        self.index = {p["id"]: p["index"] for p in parsed.participants}
        self.count = 0
        self.frags: list[dict] = []
        self.steps = self._steps(parsed.steps, None)

    def _steps(self, steps: list[dict], parent: int | None) -> list[dict]:
        out = []
        for step in steps:
            if step["t"] == "msg":
                self.count += 1
                text = f"{self.count}. {step['text']}" if step["text"] else f"{self.count}."
                lines = wrap_label(text, self.wrap)
                msg = {"t": "msg", "n": self.count, "kind": step["kind"], "from": step["from"], "to": step["to"],
                       "fi": self.index[step["from"]], "ti": self.index[step["to"]], "lines": lines,
                       "lw": max(text_width(line, LABEL_FONT) for line in lines), "frag": parent}
                out.append(msg)
                lo, hi = min(msg["fi"], msg["ti"]), max(msg["fi"], msg["ti"])
                up = parent
                while up is not None:
                    frag = self.frags[up]
                    frag["lo"], frag["hi"] = min(frag["lo"], lo), max(frag["hi"], hi)
                    up = frag["parent"]
                continue
            frag = {"t": "frag", "idx": len(self.frags), "op": step["op"], "parent": parent, "children": [],
                    "operands": [], "h": 0, "lo": 10 ** 6, "hi": -1}
            self.frags.append(frag)
            if parent is not None:
                self.frags[parent]["children"].append(frag["idx"])
            for operand in step["operands"]:
                frag["operands"].append({"guard": operand["guard"], "steps": self._steps(operand["steps"], frag["idx"])})
            frag["h"] = 1 + max((self.frags[c]["h"] for c in frag["children"]), default=-1)
            out.append(frag)
        return out

    def pad(self, frag: dict) -> float:
        return FRAME_PAD + FRAME_NEST * frag["h"]

    def need(self, frag: dict) -> float:
        """Width the operator tag and the guards need."""
        tag_w = text_width(frag["op"], FRAME_FONT, True) + 22
        widths = [text_width(f"[{o['guard']}]", FRAME_FONT) if o["guard"] else 0 for o in frag["operands"]]
        first = tag_w + 12 + (widths[0] if widths else 0)
        rest = max(widths[1:], default=0) + 10
        return max(first, rest) + 24


def _solve_x(count: int, base_gaps: list[float], constraints: list[tuple[int, int, float]], x0: float) -> list[float]:
    """Lifeline positions: every constraint is a minimum distance between two lifelines."""
    gaps = list(base_gaps)
    for a, b, need in sorted(constraints, key=lambda c: (c[1] - c[0], c[0], c[1], c[2])):
        have = sum(gaps[a:b])
        if have < need:
            share = (need - have) / (b - a)
            for i in range(a, b):
                gaps[i] += share
    xs = [x0]
    for gap in gaps:
        xs.append(xs[-1] + gap)
    return xs[:count]


def _between(a: int, b: int) -> list[int]:
    """Indexes of the lifelines a message from a to b passes over, in the order it passes them."""
    return list(range(a + 1, b)) if b > a else list(range(a - 1, b, -1))


def _label_center(x_from: float, x_to: float, crossed: list[float], width: float) -> float:
    """Where a label goes: in the first stretch, counted from the sender, that holds it without touching a
    lifeline the message passes over; centred on the whole line when no stretch is wide enough."""
    cuts = [x_from] + crossed + [x_to]
    for a, b in zip(cuts, cuts[1:]):
        margin_a = 0 if a == x_from else LIFELINE_AIR
        margin_b = 0 if b == x_to else LIFELINE_AIR
        lo, hi = min(a, b), max(a, b)
        lo, hi = (lo + margin_a, hi - margin_b) if a < b else (lo + margin_b, hi - margin_a)
        if hi - lo >= width + 12:
            return (lo + hi) / 2
    return (x_from + x_to) / 2


def _layout(parsed: _Parsed, wrap: int, x0: float) -> dict:
    people = parsed.participants
    count = len(people)
    heads = [_head_spec(p) for p in people]
    plan = _Plan(parsed, wrap)
    pad_max = max((plan.pad(f) for f in plan.frags), default=0)

    created: dict[int, int] = {}
    messages_plan: list[dict] = []

    def collect(steps):
        for step in steps:
            if step["t"] == "msg":
                messages_plan.append(step)
                if step["kind"] == "create" and step["ti"] not in created:
                    created[step["ti"]] = step["n"]
            else:
                for operand in step["operands"]:
                    collect(operand["steps"])

    collect(plan.steps)

    # ------------------------------------------------------------ horizontal: lifelines
    base = [max(MIN_GAP, heads[i]["half_w"] + heads[i + 1]["half_w"] + HEAD_GAP) for i in range(count - 1)]
    constraints: list[tuple[int, int, float]] = []
    for msg in messages_plan:
        if msg["fi"] == msg["ti"]:
            if msg["fi"] + 1 < count:
                constraints.append((msg["fi"], msg["fi"] + 1, SELF_W + msg["lw"] + 36 + (pad_max if msg["frag"] is not None else 0)))
        else:
            lo, hi = min(msg["fi"], msg["ti"]), max(msg["fi"], msg["ti"])
            if msg["kind"] == "create":
                constraints.append((lo, hi, msg["lw"] + LABEL_AIR + heads[msg["ti"]]["half_w"]))
            elif hi - lo == 1:
                constraints.append((lo, hi, msg["lw"] + LABEL_AIR))
            else:   # the label sits in the stretch next to the sender, clear of the lifelines in between
                first = (lo, lo + 1) if msg["fi"] < msg["ti"] else (hi - 1, hi)
                constraints.append((first[0], first[1], msg["lw"] + LABEL_AIR))
    for frag in plan.frags:
        need = plan.need(frag)
        if frag["lo"] < frag["hi"]:
            constraints.append((frag["lo"], frag["hi"], need - 2 * plan.pad(frag)))
        elif frag["lo"] + 1 < count:
            constraints.append((frag["lo"], frag["lo"] + 1, need - plan.pad(frag) + 10))
    xs = _solve_x(count, base, constraints, x0)

    # ------------------------------------------------------------ vertical: rows, fragments, bars
    top = MARGIN
    initial = [i for i in range(count) if i not in created]
    head_cy = top + max([ACTOR_HALF_H] + [heads[i]["up"] for i in initial])
    zone = max([head_cy + heads[i]["down"] for i in initial] + [head_cy + ACTOR_HALF_H])
    state = {"y": zone + 26, "last": None}
    records: list[dict] = []
    frames: dict[int, dict] = {}
    bars: list[dict] = []
    stack: list[int] = []

    def place_message(msg: dict) -> dict:
        lab_h = len(msg["lines"]) * LABEL_LH
        rec = {"n": msg["n"], "kind": msg["kind"], "from": msg["from"], "to": msg["to"], "fi": msg["fi"],
               "ti": msg["ti"], "self": msg["fi"] == msg["ti"], "plan": msg, "fragments": list(stack),
               "lab_h": lab_h}
        cursor = state["y"]
        if rec["self"]:
            block = max(SELF_H, lab_h)
            top_y = cursor + ROW_PAD
            rec["y"] = top_y + (block - SELF_H) / 2
            rec["y2"] = rec["y"] + SELF_H
            state["y"] = top_y + block + ROW_BOTTOM
        else:
            y = cursor + ROW_PAD + lab_h + 6
            if msg["kind"] == "create":
                y = max(y, cursor + heads[msg["ti"]]["up"] + 8)
                state["y"] = y + heads[msg["ti"]]["down"] + 8
            else:
                state["y"] = y + ROW_BOTTOM
            rec["y"] = rec["y2"] = y
        state["last"] = rec
        records.append(rec)
        for idx in stack:
            frames[idx]["messages"].append(rec["n"])
        if stack:
            frames[stack[-1]]["direct"].append(rec)
        return rec

    def close_level(items: list[dict]) -> None:
        """Activation bars of one list of steps: a sync message opens one on its target."""
        end = state["y"] - 4
        open_bars: list[tuple[dict, dict]] = []
        for rec in items:
            if rec["kind"] == "reply":
                for pos in range(len(open_bars) - 1, -1, -1):
                    if open_bars[pos][0]["to"] == rec["from"] and open_bars[pos][0]["from"] == rec["to"]:
                        open_bars[pos][1]["y1"] = rec["y"] + 4
                        del open_bars[pos]
                        break
            elif rec["kind"] == "sync":
                bar = {"id": rec["to"], "index": rec["ti"], "y0": rec["y2"] - 4, "y1": end, "depth": 0,
                       "message": rec["n"]}
                bars.append(bar)
                open_bars.append((rec, bar))
        for _, bar in open_bars:
            bar["y1"] = max(bar["y1"], bar["y0"] + 16)

    def place_steps(steps: list[dict]) -> None:
        items = []
        for step in steps:
            if step["t"] == "msg":
                items.append(place_message(step))
            else:
                place_fragment(step)
        close_level(items)

    def place_fragment(frag: dict) -> None:
        state["y"] += 8
        info = {"idx": frag["idx"], "op": frag["op"], "parent": frag["parent"], "children": list(frag["children"]),
                "y0": state["y"], "messages": [], "direct": [], "operands": [], "h": frag["h"]}
        frames[frag["idx"]] = info
        stack.append(frag["idx"])
        state["y"] += TAG_H + 6
        for number, operand in enumerate(frag["operands"]):
            entry = {"guard": operand["guard"], "separator_y": None, "guard_y": None}
            if number == 0:
                entry["guard_y"] = info["y0"] + TAG_H / 2
            else:
                entry["separator_y"] = state["y"] + 4
                state["y"] += 8
                if operand["guard"]:
                    entry["guard_y"] = state["y"] + GUARD_H / 2 - 4
                    state["y"] += GUARD_H
            info["operands"].append(entry)
            place_steps(operand["steps"])
            state["y"] += 6
        stack.pop()
        info["y1"] = state["y"] + 4
        state["y"] = info["y1"] + 8

    place_steps(plan.steps)
    y_end = state["y"] + 16

    # bars: nesting depth on one lifeline, then geometry
    bars.sort(key=lambda b: (b["y0"], b["index"], b["message"]))
    for pos, bar in enumerate(bars):
        bar["depth"] = sum(1 for other in bars[:pos] if other["index"] == bar["index"] and other["y1"] >= bar["y0"])
        cx = xs[bar["index"]] + bar["depth"] * BAR_STEP
        bar["x0"], bar["x1"] = cx - BAR_W / 2, cx + BAR_W / 2

    def edge(index: int, y: float, side: int, ignore: dict | None = None) -> float:
        """x where a line leaves or reaches a lifeline at height y, on its left (-1) or right (+1) side."""
        covering = [b for b in bars if b["index"] == index and b["y0"] <= y <= b["y1"] and b is not ignore]
        if not covering:
            return xs[index]
        deepest = max(covering, key=lambda b: b["depth"])     # nested bars sit to the right of their parent
        return deepest["x0"] if side < 0 else deepest["x1"]

    # ------------------------------------------------------------ message geometry and labels
    out_messages = []
    for rec in records:
        msg = rec["plan"]
        fi, ti = rec["fi"], rec["ti"]
        lines = msg["lines"]
        box_h = len(lines) * LABEL_LH
        label: dict
        if rec["self"]:
            xs0 = edge(fi, rec["y"], 1)
            loop_x = xs0 + SELF_W
            xe = edge(fi, rec["y2"], 1)
            rec["x_from"], rec["x_to"], rec["loop_x"] = xs0, xe, loop_x
            cy = (rec["y"] + rec["y2"]) / 2
            lx = loop_x + 8
            label = {"lines": lines, "anchor": "start", "x": lx, "x0": lx, "x1": lx + msg["lw"],
                     "y0": cy - box_h / 2, "y1": cy + box_h / 2, "cy": cy}
        else:
            side = 1 if ti > fi else -1
            rec["x_from"] = edge(fi, rec["y"], side)
            if msg["kind"] == "create":
                rec["x_to"] = xs[ti] - side * heads[ti]["tip"]
            else:
                rec["x_to"] = edge(ti, rec["y"], -side)
            cx = _label_center(rec["x_from"], rec["x_to"], [xs[k] for k in _between(fi, ti)], msg["lw"])
            label = {"lines": lines, "anchor": "middle", "x": cx, "x0": cx - msg["lw"] / 2, "x1": cx + msg["lw"] / 2,
                     "y0": rec["y"] - 6 - box_h, "y1": rec["y"] - 6, "cy": rec["y"] - 6 - box_h / 2}
        rec["label"] = label
        left = min(rec["x_from"], rec["x_to"], label["x0"], xs[fi], xs[ti]) - (BAR_W if not rec["self"] else 0)
        right = max(rec["x_from"], rec["x_to"], label["x1"], xs[fi], xs[ti]) + (BAR_W if not rec["self"] else 0)
        if msg["kind"] == "create":
            left = min(left, xs[ti] - heads[ti]["half_w"])
            right = max(right, xs[ti] + heads[ti]["half_w"])
        rec["bbox"] = (left, right)
        out_messages.append({"n": rec["n"], "kind": rec["kind"], "from": rec["from"], "to": rec["to"],
                             "self": rec["self"], "y": rec["y"], "y2": rec["y2"], "x_from": rec["x_from"],
                             "x_to": rec["x_to"], "loop_x": rec.get("loop_x"), "label": label,
                             "fragments": rec["fragments"], "bbox": rec["bbox"]})

    # ------------------------------------------------------------ frames, innermost first
    for idx in sorted(frames, reverse=True):
        info, frag = frames[idx], plan.frags[idx]
        pad = plan.pad(frag)
        lows, highs = [], []
        for rec in info["direct"]:
            lows.append(rec["bbox"][0] - pad)
            highs.append(rec["bbox"][1] + pad)
        for child in info["children"]:
            lows.append(frames[child]["x0"] - FRAME_NEST)
            highs.append(frames[child]["x1"] + FRAME_NEST)
        info["x0"], info["x1"] = min(lows), max(highs)
        info["x1"] = max(info["x1"], info["x0"] + plan.need(frag))
        tag_w = text_width(info["op"], FRAME_FONT, True) + 22
        info["tag"] = {"x0": info["x0"], "y0": info["y0"], "x1": info["x0"] + tag_w, "y1": info["y0"] + TAG_H}
        for number, operand in enumerate(info["operands"]):
            operand["guard_x"] = info["x0"] + tag_w + 10 if number == 0 else info["x0"] + 10
        info["depth"] = 0
    for idx in sorted(frames):
        parent = frames[idx]["parent"]
        frames[idx]["depth"] = 0 if parent is None else frames[parent]["depth"] + 1

    # ------------------------------------------------------------ lifelines and heads
    lifelines = []
    for i, person in enumerate(people):
        spec = heads[i]
        if i in created:
            cy = next(r["y"] for r in records if r["n"] == created[i])
        else:
            cy = head_cy
        head = {"kind": person["kind"], "cy": cy, "x": xs[i], "lines": spec["lines"], "half_w": spec["half_w"],
                "top": cy - spec["up"], "bottom": cy + spec["down"], "created": i in created}
        if person["kind"] == "object":
            head.update({"w": spec["w"], "h": spec["h"]})
        lifelines.append({"id": person["id"], "name": person["name"], "kind": person["kind"], "x": xs[i],
                          "y0": head["bottom"], "y1": y_end, "head": head})

    xmin = min([l["head"]["x"] - l["head"]["half_w"] for l in lifelines] + [m["bbox"][0] for m in out_messages]
               + [f["x0"] for f in frames.values()])
    xmax = max([l["head"]["x"] + l["head"]["half_w"] for l in lifelines] + [m["bbox"][1] for m in out_messages]
               + [f["x1"] for f in frames.values()] + [b["x1"] for b in bars])
    fragments = [{"idx": f["idx"], "op": f["op"], "parent": f["parent"], "depth": f["depth"], "x0": f["x0"],
                  "x1": f["x1"], "y0": f["y0"], "y1": f["y1"], "tag": f["tag"], "messages": sorted(f["messages"]),
                  "operands": f["operands"]} for _, f in sorted(frames.items())]
    return {"width": xmax + MARGIN, "height": y_end + MARGIN, "xmin": xmin, "lifelines": lifelines,
            "messages": out_messages, "bars": bars, "fragments": fragments}


def build_layout(entry: dict, project: Project) -> dict:
    """Positions of everything in the diagram, as plain data (the drawing reads only this)."""
    parsed = _Parsed(entry, project)
    errors = [i for i in parsed.issues if i.level == "error"]
    if errors:
        raise DiagramError(errors[0].message)
    layout = None
    for wrap in WRAPS:
        layout = _layout(parsed, wrap, MARGIN + 10)
        shift = MARGIN - layout["xmin"]
        if shift > 0:
            layout = _layout(parsed, wrap, MARGIN + 10 + shift)
        if layout["width"] <= MAX_WIDTH:
            break
    layout["warnings"] = []
    if layout["width"] > MAX_WIDTH:
        layout["warnings"].append(f"{parsed.label} the diagram is {layout['width']:.0f} px wide even with wrapped labels; "
                                  "shorten the messages or use fewer participants")
    spans = {l["id"]: l["x"] for l in layout["lifelines"]}
    for msg in layout["messages"]:
        lab = msg["label"]
        if not msg["self"]:
            lo, hi = sorted((spans[msg["from"]], spans[msg["to"]]))
            if lab["x0"] < lo or lab["x1"] > hi:
                layout["warnings"].append(f"{parsed.label} the label of message {msg['n']} is wider than the space "
                                          "between its lifelines; shorten it")
    return layout


# ======================================================================= drawing
def _dash_line(points, width=2, dashed=False):
    return line_path(points, dashed=dashed, width=width)


def _draw_head(lifeline: dict) -> list[str]:
    head = lifeline["head"]
    out = []
    if head["kind"] == "actor":
        out.append(stick_figure(head["x"], head["cy"]))
        first = head["cy"] + ACTOR_HALF_H + 8 + ACTOR_NAME_LH / 2
        out.append(text_block(head["x"], first + (len(head["lines"]) - 1) * ACTOR_NAME_LH / 2, head["lines"],
                              HEAD_FONT, bold=True, line_height=ACTOR_NAME_LH))
    else:
        out.append(f'<rect x="{fx(head["x"] - head["w"] / 2)}" y="{fx(head["cy"] - head["h"] / 2)}" '
                   f'width="{fx(head["w"])}" height="{fx(head["h"])}" fill="white" stroke="{STROKE}" stroke-width="2"/>')
        out.append(text_block(head["x"], head["cy"], head["lines"], HEAD_FONT, bold=True, line_height=OBJ_LH))
    return out


def _draw_message(msg: dict) -> list[str]:
    out = []
    kind = msg["kind"]
    dashed = kind in ("reply", "create")
    filled = kind == "sync"
    if msg["self"]:
        points = [(msg["x_from"], msg["y"]), (msg["loop_x"], msg["y"]), (msg["loop_x"], msg["y2"]), (msg["x_to"], msg["y2"])]
    else:
        points = [(msg["x_from"], msg["y"]), (msg["x_to"], msg["y2"])]
    tip, prev = points[-1], points[-2]
    if filled:
        head, base = arrow_filled(tip, prev)
        out.append(_dash_line(points[:-1] + [base]))
        out.append(head)
    else:
        out.append(_dash_line(points, dashed=dashed))
        out.append(arrow_open(tip, prev))
    return out


def render(entry: dict, project: Project) -> tuple[str, list[str]]:
    """The SVG of the diagram and its layout warnings. Raises DiagramError when `check` finds an error."""
    layout = build_layout(entry, project)
    out = svg_open(layout["width"], layout["height"])
    for frame in layout["fragments"]:
        w, h = frame["x1"] - frame["x0"], frame["y1"] - frame["y0"]
        out.append(f'<rect x="{fx(frame["x0"])}" y="{fx(frame["y0"])}" width="{fx(w)}" height="{fx(h)}" '
                   f'fill="none" stroke="{STROKE}" stroke-width="2"/>')
        for operand in frame["operands"]:
            if operand["separator_y"] is not None:
                out.append(f'<line x1="{fx(frame["x0"])}" y1="{fx(operand["separator_y"])}" x2="{fx(frame["x1"])}" '
                           f'y2="{fx(operand["separator_y"])}" stroke="{STROKE}" stroke-width="1.5" stroke-dasharray="9 6"/>')
    for life in layout["lifelines"]:
        out.append(line_path([(life["x"], life["y0"]), (life["x"], life["y1"])], dashed=True, width=1.5))
    for bar in layout["bars"]:
        out.append(f'<rect x="{fx(bar["x0"])}" y="{fx(bar["y0"])}" width="{fx(bar["x1"] - bar["x0"])}" '
                   f'height="{fx(bar["y1"] - bar["y0"])}" fill="white" stroke="{STROKE}" stroke-width="2"/>')
    for msg in layout["messages"]:
        out.extend(_draw_message(msg))
    for msg in layout["messages"]:
        lab = msg["label"]
        pad = 3
        out.append(f'<rect x="{fx(lab["x0"] - pad)}" y="{fx(lab["y0"])}" width="{fx(lab["x1"] - lab["x0"] + 2 * pad)}" '
                   f'height="{fx(lab["y1"] - lab["y0"])}" fill="white" opacity="0.92"/>')
        out.append(text_block(lab["x"], lab["cy"], lab["lines"], LABEL_FONT, anchor=lab["anchor"], line_height=LABEL_LH))
    for frame in layout["fragments"]:       # tags and guards on top of lifelines and bars, so they stay readable
        tag = frame["tag"]
        pts = [(tag["x0"], tag["y0"]), (tag["x1"], tag["y0"]), (tag["x1"], tag["y1"] - 8), (tag["x1"] - 8, tag["y1"]),
               (tag["x0"], tag["y1"])]
        out.append(f'<polygon points="{" ".join(f"{fx(a)},{fx(b)}" for a, b in pts)}" fill="white" '
                   f'stroke="{STROKE}" stroke-width="2"/>')
        out.append(text_block((tag["x0"] + tag["x1"]) / 2, (tag["y0"] + tag["y1"]) / 2, [frame["op"]], FRAME_FONT, bold=True))
        for operand in frame["operands"]:
            if operand["guard"]:
                text = f"[{operand['guard']}]"
                gw = text_width(text, FRAME_FONT) + 8
                out.append(f'<rect x="{fx(operand["guard_x"] - 4)}" y="{fx(operand["guard_y"] - 11)}" width="{fx(gw)}" '
                           f'height="22" fill="white"/>')
                out.append(text_block(operand["guard_x"], operand["guard_y"], [text], FRAME_FONT, anchor="start"))
    for life in layout["lifelines"]:
        out.extend(_draw_head(life))
    out.append("</svg>")
    return "\n".join(out) + "\n", list(layout["warnings"])
