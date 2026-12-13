# The plan in the project model

The plan is the optional `plan` mapping of `project.yaml`. The people it names are members of `team`.

```yaml
team:
  - {id: manager, name: Alex Poe, role: Project manager}     # a member named by a task needs an id
  - {id: analyst, name: Jane Doe, role: Business analyst}

plan:
  start: 2027-01-04                       # start of a task with no start and no dependency
  working_days: [mon, tue, wed, thu, fri] # optional; this is the default
  holidays: [2027-01-18]                  # optional; days that are not worked
  tasks:
    - id: P1
      name: Inception
      tasks:                              # a task with subtasks is a summary task
        - {id: P1.1, name: Interviews, duration: 5, responsible: analyst, accountable: manager}
        - {id: P1.2, name: Requirements, duration: 8, depends_on: P1.1,
           responsible: analyst, accountable: manager, consulted: [manager]}
        - {id: P1.3, name: Requirements approved, milestone: true, depends_on: P1.2}
    - id: P2
      name: Design
      depends_on: P1                      # written on a summary task: all its subtasks wait
      tasks:
        - {id: P2.1, name: Architecture, start: 2027-01-25, end: 2027-02-05}
```

## Keys of a task

| Key | Meaning |
|-----|---------|
| `id`, `name` | Required. The id is unique among all tasks, at every depth |
| `tasks` | Subtasks, to any depth. The task becomes a summary task |
| `duration` | Whole number of working days, at least 1 |
| `start`, `end` | Dates (`YYYY-MM-DD`), kept as written. Give `end` or `duration`, not both |
| `milestone: true` | A point in time. No `end`, no `duration` |
| `depends_on` | One id or a list: the task starts after those tasks end (finish-to-start) |
| `responsible` | One or more team ids: who does the work |
| `accountable` | Exactly one team id: who answers for the result |
| `consulted`, `informed` | Team ids: asked before, told after |

## How the dates are computed

- Start of a leaf task: its `start`; otherwise the first working day after the latest end among its dependencies and those written on its ancestors; otherwise `plan.start`. A milestone falls on that latest end itself.
- End: its `end`; otherwise the day on which `duration` working days are complete, counting the start day. A duration of 1 ends on the start day.
- A summary task spans its subtasks and takes no `start`, `end`, `duration` or `milestone`. Depending on a summary task waits for its end.
- A computed date always falls on a working day. Each task gets a breakdown code from its position: 1, 1.1, 1.2, 2.

Not covered: lags and other kinds of dependency, percent complete, critical path, resource levelling.

## What `sedocs check` reports

Errors: `missing-field` (no `id`, no `name`, a plan without tasks), `duplicate-id`, `unknown-task` (a dependency that is not a task), `self-reference` (on itself, an ancestor or a descendant), `dependency-cycle`, `task-no-start`, `task-no-end`, `invalid-value` (`end` with `duration`, `end` before `start`, dates on a summary task or a milestone with a duration, a wrong date, duration or `working_days`, more than one `accountable`), `unknown-team-member`, `unknown-key`.

Warnings: `starts-before-dependency` (a written `start` that does not wait for a dependency), `non-working-date` (a written date on a day off), and, once any task names a team member, `task-no-responsible` and `task-no-accountable` for each leaf task that is not a milestone.

The summary line counts the tasks: `..., 16 tasks; 0 errors, 0 warnings`.

## Commands

```
sedocs render gantt project.yaml -o gantt.png     # Gantt chart; --title adds a title
sedocs render wbs project.yaml -o wbs.png         # work breakdown structure; --title replaces the project name
```

The Gantt chart shows one row per task, bars for tasks, thin dark bars for summary tasks, diamonds for milestones at the end of their day and arrows for the dependencies written. Its axis shows months with days or weeks, chosen by the length of the plan, in the language of the model. A plan of up to a year fits the width of a page; a longer one is drawn wider and reported with a warning. A name too long for the label column is cut and reported.

## Blocks of a document

| Block | Value |
|-------|-------|
| `figure` with `diagram: {type: wbs}` | The breakdown diagram. `title` inside `diagram` replaces the project name in the root box |
| `figure` with `diagram: {type: gantt}` | The Gantt chart. `title` inside `diagram` adds a title above it |
| `schedule_table` | Title text, or `{title, source}`: code, task, start, end, working days and the codes of the tasks it depends on |
| `responsibility_matrix` | Title text, or `{title, source}`: one row per task, one column per team member with an `id` (its role, or its name; members with the same role also show their name), the letters R, A, C, I and a line that explains them |

A block stops the build when the model has no plan, and the matrix when no task names a team member.
