"""Registry of the diagram types.

Use case and context diagrams are drawn from the model itself. Behavior diagrams (activity, state,
sequence) and structure diagrams (class, er) carry their own content in an entry of `diagrams`; each
type lives in its own module with the same two functions: `check(entry, project)` returns the issues
of an entry and `render(entry, project)` returns its SVG and the layout warnings. The Gantt chart and
the work breakdown structure are drawn from the schedule of `plan`; they are never an entry of `diagrams`.
"""
from __future__ import annotations

import importlib

from .model import Issue, Project
from .usecase import DiagramError, options_problem

MODEL_TYPES = ("usecase", "context")
BEHAVIOR_TYPES = ("activity", "state", "sequence")
STRUCTURE_TYPES = ("class", "er")
ENTRY_TYPES = BEHAVIOR_TYPES + STRUCTURE_TYPES      # the types whose content is their entry of `diagrams`
ALL_TYPES = MODEL_TYPES + ENTRY_TYPES              # what an entry of `diagrams` can be
PLAN_TYPES = ("gantt", "wbs")                       # drawn from `plan`
RENDER_TYPES = ALL_TYPES + PLAN_TYPES               # what the command line and a figure can draw
PLAN_NOUNS = {"gantt": "a Gantt chart", "wbs": "a work breakdown structure diagram"}
_MODULES = {"class": "classdiagram", "er": "erdiagram"}     # a type whose module has another name


def _module(kind: str):
    return importlib.import_module(f"{__package__}.{_MODULES.get(kind, kind)}")


def find(project: Project, diagram_id: str) -> dict | None:
    """The entry of `diagrams` with that id, as a copy."""
    return next((dict(d) for d in project.diagrams if str(d.get("id")) == str(diagram_id)), None)


def check_entry(entry: dict, project: Project) -> list[Issue]:
    return list(_module(str(entry.get("type"))).check(entry, project))


def render_entry(entry: dict, project: Project) -> tuple[str, list[str]]:
    """SVG and layout warnings of an entry diagram; raises DiagramError when the entry has errors."""
    return _module(str(entry.get("type"))).render(entry, project)


def plan_of(project: Project) -> dict:
    """The computed schedule of the model; a model without a plan, or with a plan in error, is a DiagramError."""
    from .planning import PlanError, schedule      # imported here: only the planning artefacts need it

    try:
        plan = schedule(project)
    except PlanError as exc:
        raise DiagramError(str(exc)) from exc
    if plan is None:
        raise DiagramError("the model has no plan: add 'plan' with its tasks")
    return plan


def render_plan(kind: str, project: Project, title: str | None = None) -> tuple[str, list[str]]:
    """SVG and layout warnings of a Gantt chart or of the work breakdown structure of the plan."""
    plan = plan_of(project)
    if kind == "gantt":
        from .gantt import render_gantt

        return render_gantt(plan, title, project.language)
    from .wbs import render_wbs

    return render_wbs(plan, title or project.name or None)


def check_diagrams(project: Project) -> list[Issue]:
    """Issues of every entry of `diagrams`: its id, its type and, for a type with its own content, that content."""
    issues: list[Issue] = []
    # A diagram with its own content is found by its id alone, so its id must be unique. Saved use case
    # settings that share an id among themselves stay accepted, as they were before such diagrams existed.
    ids = [str(entry.get("id") or "").strip() for entry in project.diagrams]
    exclusive = {diagram_id for diagram_id, entry in zip(ids, project.diagrams) if entry.get("type") in ENTRY_TYPES}
    seen: set[str] = set()
    for number, (diagram_id, entry) in enumerate(zip(ids, project.diagrams), 1):
        name = f"diagram '{diagram_id}'" if diagram_id else f"diagram number {number}"
        kind = entry.get("type", "usecase")
        if diagram_id and diagram_id in seen and diagram_id in exclusive:
            issues.append(Issue("error", "duplicate-id", f"{name}: this id is used by more than one diagram"))
        seen.add(diagram_id)
        if kind not in ALL_TYPES:
            issues.append(Issue("error", "unknown-diagram-type",
                                f"{name}: unknown type '{kind}' (use {', '.join(ALL_TYPES[:-1])} or {ALL_TYPES[-1]})"))
            continue
        if kind in ENTRY_TYPES:
            if not diagram_id:
                issues.append(Issue("error", "missing-field",
                                    f"{name}: add an 'id', so that a figure or the command line can name it"))
            issues += check_entry(entry, project)
        elif kind == "usecase":             # saved settings of a use case diagram: the drawing would fail on them
            problem = options_problem({key: value for key, value in entry.items() if key not in ("id", "type")})
            if problem:
                issues.append(Issue("error", "diagram-options", f"{name}: {problem}"))
    return issues
