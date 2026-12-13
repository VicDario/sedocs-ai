"""The project plan: its validation and the computed schedule.

The plan is the optional `plan` mapping of the project model: tasks with dates, dependencies and
responsibilities. `check` reports what is wrong with it (called by `validate`) and `schedule` computes
the dates of every task. The Gantt chart, the breakdown diagram and the planning tables are drawn from
that schedule and never read the plan directly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .model import Issue, Project, _cycle, _duplicates

DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")     # in the order of date.weekday()
DEFAULT_WORKING_DAYS = DAY_NAMES[:5]
PLAN_KEYS = {"start", "working_days", "holidays", "tasks"}
TASK_KEYS = {"id", "name", "tasks", "start", "end", "duration", "milestone", "depends_on",
             "responsible", "accountable", "consulted", "informed"}
ROLE_KEYS = ("responsible", "accountable", "consulted", "informed")
MAX_DURATION = 10000        # working days; keeps the date arithmetic far from the end of the calendar
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class PlanError(Exception):
    """The plan has errors, so no schedule can be computed."""


@dataclass(eq=False)
class _Task:
    code: str
    level: int
    parent: "_Task | None"
    id: str = ""
    name: str = ""
    summary: bool = False
    milestone: bool = False
    start: date | None = None
    end: date | None = None
    duration: int | None = None
    has_start: bool = False             # written, even if the value is wrong
    has_end: bool = False
    has_duration: bool = False
    depends: list[str] = field(default_factory=list)
    responsible: list[str] = field(default_factory=list)
    accountable: str | None = None
    consulted: list[str] = field(default_factory=list)
    informed: list[str] = field(default_factory=list)
    children: list["_Task"] = field(default_factory=list)
    inherits_dependency: bool = False   # an ancestor writes a dependency
    needs: list["_Task"] = field(default_factory=list)      # valid dependencies, written here or on an ancestor
    leaves: list["_Task"] = field(default_factory=list)     # the leaf tasks at or under this one

    @property
    def label(self) -> str:
        return f"task '{self.id}'" if self.id else f"task number {self.code}"

    @property
    def name_in_messages(self) -> str:
        return self.id or self.code

    def ancestors(self) -> list["_Task"]:
        found, node = [], self.parent
        while node is not None:
            found.append(node)
            node = node.parent
        return found


class _Plan:
    """The plan read into tasks, with the issues found while reading and checking it."""

    def __init__(self, project: Project):
        self.project = project
        self.issues: list[Issue] = []
        self.tasks: list[_Task] = []                    # outline order: depth first, as written
        self.start: date | None = None
        self.has_start = False
        self.work: set[int] = set(range(5))             # weekday numbers that are worked
        self.holidays: set[date] = set()
        self.team: dict[str, dict] = {}
        self.result: dict | None = None
        plan = project.plan
        assert isinstance(plan, dict)
        self._read_team()
        self._read_plan(plan)
        self._check_tasks()
        if not self.errors():
            self._compute()

    # ------------------------------------------------------------------ issues
    def error(self, code: str, message: str) -> None:
        self.issues.append(Issue("error", code, message))

    def warning(self, code: str, message: str) -> None:
        self.issues.append(Issue("warning", code, message))

    def errors(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.level == "error"]

    # ------------------------------------------------------------------ values
    @staticmethod
    def _scalar(value) -> str | None:
        """An id as text: text or a number, never a list, a mapping or a boolean."""
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return None
        return str(value)

    def _date(self, where: str, value) -> date | None:
        """A date from a YAML date or from text YYYY-MM-DD; an error otherwise."""
        if isinstance(value, datetime):
            found = None
        elif isinstance(value, date):
            return value
        elif isinstance(value, str) and _ISO_DATE.fullmatch(value.strip()):
            try:
                return date.fromisoformat(value.strip())
            except ValueError:
                found = None
        else:
            found = None
        self.error("invalid-value", f"{where} must be a date written YYYY-MM-DD, found: {value!r}")
        return found

    def _ids(self, who: str, key: str, value) -> list[str]:
        if value is None:
            return []
        found = []
        for item in value if isinstance(value, (list, tuple)) else [value]:
            text = self._scalar(item)
            if text is None or not text.strip():
                self.error("invalid-value", f"{who}: {key} must hold ids, found: {item!r}")
            else:
                found.append(text)
        return found

    # ------------------------------------------------------------------ reading
    def _read_team(self) -> None:
        ids = []
        for number, member in enumerate(self.project.team, 1):
            raw = member.get("id")
            if raw is None:
                continue
            text = self._scalar(raw)
            if text is None or not text.strip():
                self.error("invalid-value", f"team member number {number}: id must be text, found: {raw!r}")
                continue
            ids.append(text)
            self.team.setdefault(text, member)
        for member_id in _duplicates(ids):
            self.error("duplicate-id", f"team member id '{member_id}' is used more than once")

    def _read_plan(self, plan: dict) -> None:
        stray = sorted(str(key) for key in set(plan) - PLAN_KEYS)
        if stray:
            self.error("unknown-key", f"plan has unknown key(s) {', '.join(stray)}")
        self.has_start = plan.get("start") is not None
        if self.has_start:
            self.start = self._date("plan.start", plan["start"])
        days = plan.get("working_days")
        if days is not None:
            valid = isinstance(days, list) and days and all(isinstance(day, str) and day in DAY_NAMES for day in days)
            if valid:
                self.work = {DAY_NAMES.index(day) for day in days}
            else:
                self.error("invalid-value", f"plan.working_days must be a non-empty list of {', '.join(DAY_NAMES)}, found: {days!r}")
        holidays = plan.get("holidays")
        if holidays is not None:
            if not isinstance(holidays, list):
                self.error("invalid-value", f"plan.holidays must be a list of dates, found: {holidays!r}")
            else:
                for item in holidays:
                    found = self._date("plan.holidays entries", item)
                    if found:
                        self.holidays.add(found)
        tasks = plan.get("tasks")
        if tasks is None or tasks == []:
            self.error("missing-field", "plan has no tasks: 'plan.tasks' needs at least one task")
        elif not isinstance(tasks, list):
            self.error("invalid-value", f"plan.tasks must be a list of tasks, found: {tasks!r}")
        else:
            self._read_tasks(tasks, None)

    def _read_tasks(self, items: list, parent: _Task | None) -> list[_Task]:
        found = []
        for number, raw in enumerate(items, 1):
            code = f"{parent.code}.{number}" if parent else str(number)
            if not isinstance(raw, dict):
                self.error("invalid-value", f"task number {code} must be a mapping, found: {raw!r}")
                continue
            found.append(self._read_task(raw, parent, code))
        return found

    def _read_task(self, raw: dict, parent: _Task | None, code: str) -> _Task:
        node = _Task(code=code, level=code.count(".") + 1, parent=parent)
        self.tasks.append(node)
        for key, attribute in (("id", "id"), ("name", "name")):
            value = raw.get(key)
            text = self._scalar(value) if value is not None else ""
            if text is None:
                self.error("invalid-value", f"{node.label}: {key} must be text, found: {value!r}")
                text = ""
            setattr(node, attribute, text if text.strip() else "")
            if key == "id" and not node.id:
                self.error("missing-field", f"{node.label} has no id")
        if node.id and not node.name:
            self.error("missing-field", f"{node.label} has no name")
        stray = sorted(str(key) for key in set(raw) - TASK_KEYS)
        if stray:
            self.error("unknown-key", f"{node.label} has unknown key(s) {', '.join(stray)}")

        subtasks = raw.get("tasks")
        if subtasks is not None and not isinstance(subtasks, list):
            self.error("invalid-value", f"{node.label}: tasks must be a list of tasks, found: {subtasks!r}")
        node.summary = isinstance(subtasks, list) and bool(subtasks)

        node.has_start, node.has_end, node.has_duration = (raw.get(key) is not None for key in ("start", "end", "duration"))
        if node.has_start:
            node.start = self._date(f"{node.label}: start", raw["start"])
        if node.has_end:
            node.end = self._date(f"{node.label}: end", raw["end"])
        if node.has_duration:
            value = raw["duration"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                self.error("invalid-value", f"{node.label}: duration must be a whole number of working days, at least 1, found: {value!r}")
            elif value > MAX_DURATION:
                self.error("invalid-value", f"{node.label}: duration is too large ({value}); the most is {MAX_DURATION} working days")
            else:
                node.duration = value
        milestone = raw.get("milestone")
        if milestone is not None and not isinstance(milestone, bool):
            self.error("invalid-value", f"{node.label}: milestone must be true or false, found: {milestone!r}")
        node.milestone = milestone is True

        node.depends = self._ids(node.label, "depends_on", raw.get("depends_on"))
        node.responsible = self._ids(node.label, "responsible", raw.get("responsible"))
        node.consulted = self._ids(node.label, "consulted", raw.get("consulted"))
        node.informed = self._ids(node.label, "informed", raw.get("informed"))
        accountable = raw.get("accountable")
        if accountable is not None:
            text = self._scalar(accountable)
            if text is None or not text.strip():
                self.error("invalid-value", f"{node.label}: accountable must be exactly one id, found: {accountable!r}")
            else:
                node.accountable = text
        node.inherits_dependency = bool(parent and (parent.depends or parent.inherits_dependency))

        self._check_dates(node, raw)
        if node.summary:
            node.children = self._read_tasks(subtasks, node)
        return node

    def _check_dates(self, node: _Task, raw: dict) -> None:
        if node.summary:
            for key in ("start", "end", "duration", "milestone"):
                if raw.get(key) is not None:
                    self.error("invalid-value", f"{node.label} is a summary task, so it cannot have {key}: its dates come from its subtasks")
            return
        if node.milestone:
            if node.has_end or node.has_duration:
                self.error("invalid-value", f"{node.label} is a milestone, so it cannot have end or duration")
        else:
            if node.end and node.duration:
                self.error("invalid-value", f"{node.label} has both end and duration: give only one")
            if not (node.has_end or node.has_duration):
                self.error("task-no-end", f"{node.label} has neither end nor duration")
        if node.start and node.end and node.end < node.start:
            self.error("invalid-value", f"{node.label}: end {node.end} is before start {node.start}")
        if not (node.has_start or node.depends or node.inherits_dependency or self.has_start):
            self.error("task-no-start", f"{node.label} has no way to get a start: give it a start or a dependency, or set plan.start")

    # ------------------------------------------------------------------ checking
    def _is_work(self, day: date) -> bool:
        return day.weekday() in self.work and day not in self.holidays

    def _check_tasks(self) -> None:
        ids = [node.id for node in self.tasks if node.id]
        for task_id in _duplicates(ids):
            self.error("duplicate-id", f"task id '{task_id}' is used more than once")
        by_id: dict[str, _Task] = {}
        for node in self.tasks:
            if node.id:
                by_id.setdefault(node.id, node)
        for node in self.tasks:
            node.leaves = [node] if not node.summary else []
        for node in reversed(self.tasks):                   # a subtask comes after its summary task
            if node.parent is not None and node.parent.summary:
                node.parent.leaves = node.leaves + node.parent.leaves

        for node in self.tasks:
            valid: list[_Task] = []
            for dep_id in node.depends:
                target = by_id.get(dep_id)
                if target is None:
                    self.error("unknown-task", f"{node.label} depends on '{dep_id}', which is not a task")
                elif target is node:
                    self.error("self-reference", f"{node.label} depends on itself")
                elif target in node.ancestors():
                    self.error("self-reference", f"{node.label} depends on '{dep_id}', which is one of its ancestors")
                elif node in target.ancestors():
                    self.error("self-reference", f"{node.label} depends on '{dep_id}', which is one of its descendants")
                elif target not in valid:
                    valid.append(target)
            inherited = node.parent.needs if node.parent else []
            node.needs = inherited + [target for target in valid if target not in inherited]

        graph = {leaf.code: [other.code for dep in leaf.needs for other in dep.leaves] for leaf in self.tasks if not leaf.summary}
        names = {node.code: node.name_in_messages for node in self.tasks}
        cycle = _cycle(graph)
        if cycle:
            self.error("dependency-cycle", f"dependencies form a cycle: {' → '.join(names[code] for code in cycle)}")

        named = False
        for node in self.tasks:
            for key in ROLE_KEYS:
                value = getattr(node, key)
                members = [value] if isinstance(value, str) else value or []
                named = named or bool(members)
                for member in members:
                    if member not in self.team:
                        self.error("unknown-team-member", f"{node.label} names '{member}' in {key}, which is not a team member with that id")
            for key in ("start", "end"):
                written = getattr(node, key)
                if written and not self._is_work(written):
                    self.warning("non-working-date", f"{node.label}: {key} {written} is not a working day")
        if named:
            for node in self.tasks:
                if node.summary or node.milestone:      # a milestone is an event: nobody carries it out
                    continue
                if not node.responsible:
                    self.warning("task-no-responsible", f"{node.label} has no responsible team member")
                if not node.accountable:
                    self.warning("task-no-accountable", f"{node.label} has no accountable team member")

    # ------------------------------------------------------------------ the schedule
    def _next_work(self, day: date) -> date:
        while not self._is_work(day):
            day += timedelta(days=1)
        return day

    def _complete(self, start: date, days: int) -> date:
        """The working day on which `days` working days, counted from `start` and including it, are complete."""
        day, counted = start, 0
        while True:
            if self._is_work(day):
                counted += 1
                if counted == days:
                    return day
            day += timedelta(days=1)

    def _count(self, start: date, end: date) -> int:
        total, day = 0, start
        while day <= end:
            total += self._is_work(day)
            day += timedelta(days=1)
        return total

    def _compute(self) -> None:
        spans: dict[str, tuple[date, date, int]] = {}
        at: list[_Task] = []

        def leaf(first: _Task) -> None:
            pending = [first]           # no recursion: a chain of dependencies can be longer than the call stack
            while pending:
                node = pending[-1]
                if node.code in spans:
                    pending.pop()
                    continue
                waits_for = [other for dep in node.needs for other in dep.leaves]
                missing = [other for other in waits_for if other.code not in spans]
                if missing:
                    pending.extend(reversed(missing))
                else:
                    pending.pop()
                    place(node, max((spans[other.code][1] for other in waits_for), default=None))

        def place(node: _Task, latest: date | None) -> None:
            at.append(node)
            origin = "the start {start} that its dependencies allow"
            if node.start:
                start = node.start
            elif latest:
                start = self._next_work(latest) if node.milestone else self._next_work(latest + timedelta(days=1))
            else:
                start, origin = self._next_work(self.start), "{start}, the first working day of the plan"
            if node.milestone:
                end, duration = start, 0
            elif node.end:
                end, duration = node.end, self._count(start, node.end)
                if end < start:
                    self.error("invalid-value", f"{node.label}: end {end} is before {origin.format(start=start)}")
            else:
                end, duration = self._complete(start, node.duration), node.duration
            spans[node.code] = (start, end, duration)

        try:
            for node in self.tasks:
                if not node.summary:
                    leaf(node)
            for node in reversed(self.tasks):
                if node.summary:
                    start = min(spans[child.code][0] for child in node.children)
                    end = max(spans[child.code][1] for child in node.children)
                    spans[node.code] = (start, end, self._count(start, end))
        except OverflowError:
            self.error("invalid-value", f"{at[-1].label}: its dates go beyond the end of the calendar" if at else "the dates of the plan go beyond the end of the calendar")
            return
        if self.errors():
            return

        for node in self.tasks:             # a written start that a dependency does not allow
            if node.summary or not node.start:
                continue
            for dep in node.needs:
                dep_end = max(spans[other.code][1] for other in dep.leaves)
                if node.start < dep_end or (node.start == dep_end and not node.milestone):
                    self.warning("starts-before-dependency", f"{node.label} starts on {node.start}, which is not after the end of '{dep.name_in_messages}' ({dep_end})")

        members = [{"id": member_id, "name": str(member.get("name") or ""), "role": str(member.get("role") or "")}
                   for member_id, member in self.team.items()]
        rows = [{"id": node.id, "code": node.code, "name": node.name, "level": node.level,
                 "parent": node.parent.id if node.parent else None, "children": [child.id for child in node.children],
                 "summary": node.summary, "milestone": node.milestone,
                 "start": spans[node.code][0], "end": spans[node.code][1], "duration": spans[node.code][2],
                 "depends_on": list(node.depends), "responsible": list(node.responsible), "accountable": node.accountable,
                 "consulted": list(node.consulted), "informed": list(node.informed)} for node in self.tasks]
        self.result = {"start": min(row["start"] for row in rows), "end": max(row["end"] for row in rows),
                       "tasks": rows, "team": members}


def task_count(project: Project) -> int:
    """How many tasks the plan holds at every depth; counted from the model as written, so also when it has errors."""
    def count(items) -> int:
        tasks = [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
        return len(tasks) + sum(count(item.get("tasks")) for item in tasks)
    return count(project.plan.get("tasks")) if isinstance(project.plan, dict) else 0


def check(project: Project) -> list[Issue]:
    """Errors and warnings of the plan; nothing when the model has no plan."""
    if project.plan is None:
        return []
    return _Plan(project).issues


def schedule(project: Project) -> dict[str, Any] | None:
    """The computed schedule of the plan (see the module docstring), or None when the model has no plan.

    Raises PlanError when the plan has errors; `check` lists them.
    """
    if project.plan is None:
        return None
    plan = _Plan(project)
    errors = plan.errors()
    if errors:
        raise PlanError(f"the plan has {len(errors)} error(s); the first: {errors[0].message}")
    assert plan.result is not None
    return plan.result
