# Outline of a project plan

A project plan answers four questions: what work there is, when it is done, who answers for it and what could move the dates. Keep the sections that the user's organisation asks for; these are the usual ones.

| Section | Content | Built from |
|---------|---------|------------|
| Introduction | Purpose of the plan, what the project delivers, what is left out | Prose from the user's material |
| Work breakdown structure | The phases and their tasks, with one sentence on how the work was divided | `figure` with `diagram: {type: wbs}` |
| Schedule | The calendar rules (working days, holidays), the chart and the dates | `figure` with `diagram: {type: gantt}`, `schedule_table` |
| Milestones | Each milestone with its date and what it confirms | A `table` block; dates from `sedocs render` or the schedule table |
| Responsibilities | Who does and who answers for each task | `responsibility_matrix` |
| Assumptions and risks | What the dates depend on; each risk with its effect and the response | `bullets`, a `table` block |

Add only on request: budget, communication plan, quality plan, change control.

## Document spec

Save it next to the model, for example as `project-plan.yaml`, and build it with `sedocs build project-plan.yaml -o project-plan.docx`.

```yaml
document:
  title: Project Plan
  responsible:
    - {name: Alex Poe, role: Project manager}
  date: 2026-12-14
  version: "1.0"

model: project.yaml

profile:
  toc: true

sections:
  - heading: Introduction
    content:
      - What the project delivers and what this plan covers.
  - heading: Work breakdown structure
    content:
      - How the work was divided into phases and tasks.
      - figure:
          title: Work breakdown structure of the project
          diagram: {type: wbs}
  - heading: Schedule
    content:
      - The working days, the holidays and the rule that orders the phases.
      - figure:
          title: Gantt chart of the project
          diagram: {type: gantt}
      - schedule_table: Schedule of the project
  - heading: Milestones
    content:
      - table:
          title: Milestones of the project
          columns: [Milestone, Date, What it confirms]
          rows:
            - [Requirements approved, "January 21, 2027", The client accepts the requirements.]
  - heading: Responsibilities
    content:
      - responsibility_matrix: Responsibility matrix of the project
  - heading: Assumptions and risks
    content:
      - bullets:
          - An assumption the dates depend on.
      - table:
          title: Risks of the plan
          columns: [Risk, Effect, Response]
          rows:
            - [A risk, What it would delay, What the team does about it]
```

`sections` nest up to three levels, and `table` needs a `title`, `columns` and `rows`. See the skill `sedocs-document` for the cover, the profile and the other blocks.

## Checks before delivering

- The end of the plan in the schedule table matches the deadline the user gave, or the difference is stated in the document.
- Every milestone of the model appears in the milestones table with the date the schedule shows.
- No name is cut in the Gantt chart and no row of the matrix is empty except summary tasks and milestones.
- The document says which durations are estimates.
