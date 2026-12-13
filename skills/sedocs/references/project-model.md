# The project model

One YAML file, usually `project.yaml`, holds everything the artefacts are generated from. Create a starter with `sedocs init`. Validate with `sedocs check project.yaml` (add `--strict` to fail on warnings).

## Fields

```yaml
project:
  name: Appointment Booking System      # required
  organization: Harbor Vet Clinic       # optional, shown on covers
  language: en                          # en or es (or a locale such as es-CL): language of every generated label

actors:
  - id: receptionist                    # used in references; never shown
    name: Receptionist                  # shown in diagrams and tables
    kind: human                         # human | system
    type: primary                       # primary | secondary | external
    description: Front-desk staff who book appointments.

requirements:
  functional:
    - {id: FR-01, name: Book appointment, description: "The system shall ...", actors: [receptionist]}
  non_functional:
    - {id: NFR-01, category: Performance, name: Response time, description: "... under 2 seconds ..."}

business_rules:
  - {id: BR-01, description: "An appointment needs a registered pet.", requirements: [FR-01]}

modules:
  - {id: M1, name: Scheduling}

use_cases:
  - id: UC-1.01
    name: Book appointment
    module: M1
    actors: [receptionist]
    requirements: [FR-01]
    includes: [UC-1.05]                 # this use case always runs UC-1.05
    extends:                            # this use case adds behaviour to the target, under a condition
      - {target: UC-1.02, condition: the slot is taken}
    specializes: UC-1.03                # this use case is a kind of UC-1.03
    purpose: ...
    description: ...
    preconditions: [...]
    postconditions: [...]
    main_flow: [...]                    # numbered automatically
    alternative_flows: ["1a. ..."]
    exceptions: ["4a. ..."]

test_cases:                             # optional: the test plan, skill sedocs-test-plan
  - id: TC-01
    name: Book an appointment in a free slot
    use_case: UC-01                     # what the case traces to: a use case, requirements or both
    requirements: [FR-01]
    level: system                       # unit | integration | system | acceptance
    priority: high                      # high | medium | low
    preconditions: [...]
    data: [...]
    steps:
      - {action: Choose a free slot, expected: The slot is shown as selected}
    expected: The appointment is saved.  # required unless every step has its own
    status: not_run                     # not_run | passed | failed | blocked

context:
  flows:
    - {actor: receptionist, direction: in, label: Appointment data}    # in: towards the system
    - {actor: receptionist, direction: out, label: Calendar}           # out: from the system

diagrams:                               # optional: saved diagram settings and diagrams with their own content
  - id: uc-scheduling
    type: usecase
    module: M1
    positions: {UC-1.03: [640, 300]}    # manual position of one element, in drawing coordinates
  - id: AD-01                           # activity, state and sequence diagrams hold their own content;
    type: activity                      # see the references of the skill sedocs-behavior
    use_case: UC-1.01                   # optional link to the use case it details
    nodes: [...]
    flows: [...]
  - id: ER-01                           # class and er diagrams too; see the references of the
    type: er                            # skill sedocs-structure
    entities: [...]
    relationships: [...]

team:                                   # optional; `id` is optional too and only needed to name the member in the plan
  - {id: analyst, name: Jane Doe, role: Business analyst}
  - {id: manager, name: John Roe, role: Project manager}

plan:                                   # optional; tasks with dates, dependencies and responsibilities
  start: 2027-01-04                     # where a task with no start and no dependency begins
  working_days: [mon, tue, wed, thu, fri]    # the default
  holidays: [2027-01-06]                # days that are not worked
  tasks:
    - id: T1                            # unique among all tasks at every depth
      name: Inception
      tasks:                            # subtasks: T1 is a summary task, its dates come from them
        - {id: T1.1, name: Interviews, duration: 5, responsible: analyst, accountable: manager, informed: manager}
        - {id: T1.2, name: Requirements baseline, duration: 3, depends_on: T1.1, responsible: [analyst], accountable: manager}
    - {id: M1, name: Baseline approved, milestone: true, depends_on: T1}
```

A task has `id`, `name`, optional `tasks`, and for a leaf task `start` or `end` (YYYY-MM-DD), `duration` (whole working days, at least 1) or `milestone: true`, `depends_on` (one id or a list; finish-to-start), and `responsible`, `consulted`, `informed` (team ids) and `accountable` (exactly one team id). A task starts on the first working day after its dependencies, a milestone on the day they end; a dependency on a summary task waits for its end and one written on a summary task applies to every task under it. `sedocs_ai.planning.schedule(project)` computes the dates.

Identifiers are free text: keep the convention the project already uses (FR-01, RF-01, REQ-12). Quote any value that contains a comma or a colon when using the `{...}` form.

## Validation codes

Errors (exit code 1): `missing-field`, `duplicate-id`, `invalid-value`, `unknown-key`, `unknown-actor`, `unknown-requirement`, `unknown-module`, `unknown-use-case`, `unknown-diagram-type`, `self-reference`, `include-cycle`, `generalization-cycle`, `test-no-steps`, `test-no-expected`. A plan adds `unknown-task`, `dependency-cycle`, `task-no-start`, `task-no-end` and `unknown-team-member`; `missing-field`, `duplicate-id` (also for the `id` of `team`), `invalid-value`, `unknown-key` and `self-reference` apply to its tasks too.

Each entry of `diagrams` of type `activity`, `state`, `sequence`, `class` or `er` is checked too. Its messages start with `diagram '<id>':` and its own codes start with the type, for example `activity-...`. The id of such an entry must be unique among the diagrams.

Warnings (the model is probably incomplete):

| Code | Meaning | Usual fix |
|------|---------|-----------|
| `uncovered-requirement` | A functional requirement has no use case | Add the use case or link an existing one |
| `unused-actor` | An actor takes part in no use case | Link it or remove it |
| `orphan-use-case` | A use case has no actor and nothing includes it | Give it an actor or a relation |
| `untraced-use-case` | A use case names no requirement | Add `requirements` |
| `untraced-test-case` | A test case names no use case and no requirement | Add `use_case` or `requirements` |
| `untested-requirement` | No test case covers a requirement (only when the model has test cases) | Add a test case, or list the requirement in one |
| `untested-use-case` | No test case names a use case (only when the model has test cases) | Add a test case for it |
| `starts-before-dependency` | A task with a written `start` begins on or before the end of a task it depends on | Move the start or remove the dependency |
| `non-working-date` | A written `start` or `end` falls on a day that is not worked | Pick a working day, or change `working_days` or `holidays` |
| `task-no-responsible` | A leaf task that is not a milestone has no `responsible` (only when some task names a team member) | Add `responsible` |
| `task-no-accountable` | A leaf task that is not a milestone has no `accountable` (only when some task names a team member) | Add `accountable` |
