# Presentation outlines

Outlines for the presentations a project usually gives. Each line is a slide: its point, and the block that shows it. Adapt them to the audience and the time; drop what the audience already knows.

## Before the outline

- **Message**: write in one sentence what the audience should decide or remember. Every slide serves it.
- **Time**: one to two minutes per content slide. Fifteen minutes is eight to ten slides, not twenty.
- **Titles**: a title states the point (`The reception loses two hours a day on the phone`), not the topic (`Problem`).
- **Density**: at most six points per slide and one line per point. Detail goes in `notes` or stays in the document.
- **Tables and diagrams**: show the part the talk is about. Name on the slide what to look at.
- **Order**: the conclusion or the request comes early and again at the end.

## Project kickoff

| Slide | Shows |
|-------|-------|
| Why this project | The problem in the client's words: `text` and `bullets` |
| What the first release delivers | Scope in and out: `numbered`, one line for what is left out |
| Who uses the system | `figure` with `diagram: {type: context}` |
| What it does | `figure` with a use case diagram of the main module |
| Schedule | `figure` with `diagram: {type: gantt}`; the milestones in `notes` |
| Who does what | `responsibility_matrix` |
| What we need from you | Requests with a date: `bullets` |

## Requirements review

| Slide | Shows |
|-------|-------|
| What we were asked | Sources of the requirements and how they were gathered |
| Actors | `actors_table` |
| Functional requirements | `requirements_table: {kind: functional}`, one module at a time when they are many |
| Quality requirements | `requirements_table: {kind: non_functional}` or the three that shape the design as `bullets` |
| Use cases | `figure` with one use case diagram per module |
| One use case in detail | `use_case_card` of the most important one |
| Coverage | `traceability_table`, or the gaps it shows as `bullets` |
| Open questions | What the audience must decide: `numbered` |

## Design review

| Slide | Shows |
|-------|-------|
| What the design must achieve | The requirements that drive it: `bullets` |
| Structure | `figure` with the class diagram, or the part under review |
| Data | `figure` with the entity-relationship diagram; `data_dictionary` only for the entities in question |
| Behaviour | `figure` with an activity, state or sequence diagram of the hardest flow |
| Decisions and alternatives | One slide per decision: what was chosen, what was left, why |
| Risks | `table` with risk, effect and response |

## Test plan or test report

| Slide | Shows |
|-------|-------|
| What is tested and how | Levels and scope: `bullets` |
| Coverage | `test_coverage_table` |
| Test cases | `test_case_table` filtered by `module` or `priority`; one `test_case_card` as an example |
| Results or readiness | Numbers the user provides in a `table`; never invented |

## Progress report

| Slide | Shows |
|-------|-------|
| Where we are | Status in one sentence; done, in progress, next: `bullets` |
| Schedule | `figure` with the Gantt chart; what moved and why in `text` |
| Risks and blockers | `table` with risk, effect and response |
| Decisions needed | `numbered`, each with who decides and by when |

## Final delivery or defense

| Slide | Shows |
|-------|-------|
| The problem and the result | Before and after, in the client's terms |
| What was built | Context or use case diagram; a `figure` with `path` to a screen of the product |
| How it was built | The design in one diagram |
| How we know it works | `test_coverage_table` and the results |
| What is left and what we learned | `bullets` |

## A complete deck spec

`examples/harbor-clinic/deck.yaml` in the repository of the tool is a kickoff deck built from the example model. Its shape:

```yaml
deck:
  title: Project Kickoff
  subtitle: What we build, when, and who does what
  responsible:
    - {name: Alex Poe, role: Project manager}
  date: 2027-01-04
model: project.yaml
slides:
  - title: Why this project
    text: Today every appointment of the clinic is booked by phone and written in a paper diary.
    bullets:
      - The reception spends most of the day on the phone
      - Clients get no confirmation of their visit
    notes: Start with a busy Monday at the reception.
  - section: Scope
  - title: Who uses the system
    bullets:
      - The reception and the veterinarians work in it every day
      - The pet owner only receives messages
    figure:
      diagram: {type: context}
  - title: Functional requirements
    requirements_table: {kind: functional}
  - section: Plan
  - title: Schedule
    figure:
      diagram: {type: gantt}
      caption: Twelve weeks, with the go-live at the end of March
  - title: Who does what
    responsibility_matrix:
  - section: Questions
```
