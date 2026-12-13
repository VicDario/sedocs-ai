---
name: sedocs-planning
description: "Trigger: project plan, schedule, Gantt chart, work breakdown structure, WBS, milestones, responsibility matrix, RACI. Keep the plan of a project in its model and draw the planning artefacts from it."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.5.0"
---

## Activation Contract

Load to plan the work of a project that has a `project.yaml` model: break the work into tasks under `plan`, let the tool compute the schedule, and produce the work breakdown structure, the Gantt chart, the schedule table and the responsibility matrix, alone or inside a project plan document.

## Hard Rules

- Edit the model, never the output: tasks, dates and responsibilities live under `plan` and `team`; diagrams and tables are built from them.
- Never invent a date, a duration or a person. Take them from the user's material or ask. Mark an estimate as one.
- Write durations and dependencies and let the tool compute the dates. Write a `start` or an `end` only when the date is fixed from outside (a contract date, a booked room).
- A task with subtasks has no dates of its own. Break work down until each leaf task has one result and one accountable member.
- A milestone is an event with a result that can be checked, not a task. It takes no duration.
- Name team members by their `id`. Each leaf task gets one `accountable` and at least one `responsible`.
- `sedocs check` must end with 0 errors before drawing or building. Resolve or report every warning.

## Decision Gates

| Situation | Action |
|-----------|--------|
| The plan format, the date rules or a validation code | Read `references/plan.md` |
| The user gives only phases and a deadline | Ask for the tasks of each phase and their durations; do not spread the time evenly |
| A task waits for another | `depends_on` with the id of the task, or of a phase to wait for all of it |
| A whole phase waits for another | Write `depends_on` once on the phase |
| A fixed date contradicts a dependency | `sedocs check` warns `starts-before-dependency`: tell the user and ask which one holds |
| Days off | `working_days` and `holidays` under `plan` |
| Only a chart or a breakdown | `sedocs render gantt` or `sedocs render wbs` |
| A project plan document | Follow `references/project-plan-outline.md`; load skill `sedocs-document` for the spec format |
| The chart is too wide or a name is cut | Shorten the task names; split a plan longer than a year into one chart per phase |

## Execution Steps

1. Read the model and the user's material: phases, tasks, durations, fixed dates, people.
2. Add `id` to the `team` members and write `plan` with nested `tasks`.
3. Run `sedocs check <model>`; fix every error and resolve or report each warning.
4. Draw: `sedocs render wbs <model> -o wbs.png` and `sedocs render gantt <model> -o gantt.png`. Open the images and check that the order, the dates and the arrows say what the user described.
5. For a document, write the spec from `references/project-plan-outline.md` and build it: `sedocs build <spec> -o <file>.docx`, then `sedocs inspect` and the pages of `sedocs preview`.
6. Compare the end date of the plan with the deadline the user gave, and say so when they differ.

## Output Contract

Return: the tasks added (code, name, dates computed), the start and end of the plan, the milestones with their dates, the `sedocs check` summary line, the files written, remaining warnings with their reasons, and every estimate or assumption made.

## References

- `references/plan.md` — the `plan` and `team` format, how dates are computed, the rules checked, the commands and the blocks.
- `references/project-plan-outline.md` — sections of a project plan and a complete document spec.
