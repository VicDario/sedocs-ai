---
name: sedocs
description: "Trigger: software engineering document, requirements spec, SRS, use case spec, analysis document, sedocs. Plan and build engineering documents from one project model."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.6.0"
---

## Activation Contract

Load when the user asks for a software engineering document or several artefacts of one project: requirement tables, use case diagrams and cards, a context diagram, behavior diagrams, a class diagram or data model, a traceability table, a test plan, the Word document that holds them, or a review of a document against a rubric or checklist.
For a single artefact go straight to the matching skill in Decision Gates.

## Hard Rules

- The project model (`project.yaml`) is the single source of truth. Never write an identifier, actor or requirement into a document that is not in the model.
- Never invent facts about the project. Ask the user, or mark an assumption as an assumption in the text.
- Run `sedocs check` after every model edit; do not build a document while it reports errors.
- A document needs a title, the responsible people and a date. Ask for them; never guess names.
- Keep earlier deliverables stable: extend the model and the specs, do not rewrite content the user already approved.
- Write the documents in the language of the model; keep one term per concept across artefacts.

## Decision Gates

| Need | Action |
|------|--------|
| `sedocs` command missing | Run `sedocs doctor`; if not found, follow `${CLAUDE_SKILL_DIR}/references/install.md` |
| No `project.yaml` yet | `sedocs init <dir>`, then fill the model from the user's material |
| Actors, use cases, diagrams, cards | Load skill `sedocs-use-cases` |
| Activity, state machine or sequence diagram | Load skill `sedocs-behavior` |
| Class diagram, entity-relationship diagram, data dictionary | Load skill `sedocs-structure` |
| Test cases, test plan, test coverage | Load skill `sedocs-test-plan` |
| Word document, cover, tables, citations, company template | Load skill `sedocs-document` |
| Check a document against a rubric or checklist | Load skill `sedocs-review` |
| Project plan, schedule, Gantt chart, work breakdown structure, responsibility matrix | Load skill `sedocs-planning` |
| Slide deck or presentation of the project | Load skill `sedocs-slides` |
| Artefact with no skill yet (budget, risk register) | Say it is not covered in this version; offer a hand-written table or figure block |

## Execution Steps

1. Read what the user provided (brief, statement, rubric, earlier documents) and list the artefacts the deliverable needs.
2. Locate or create the model. Read `${CLAUDE_SKILL_DIR}/references/project-model.md` before editing it.
3. Update the model first, then run `sedocs check <model>` and fix every error; report warnings to the user.
4. Produce each artefact with its skill, in dependency order: requirements, use cases, behavior diagrams, structure diagrams, test cases, document.
5. Build with `sedocs build`, then `sedocs inspect` and `sedocs preview`; look at the page images before reporting.

## Output Contract

Return: files created or changed, the result of `sedocs check` (errors and warnings), the document path with its counts of tables, figures and citations, assumptions made, and what still needs the user's decision.

## References

- `references/project-model.md` — every field of the project model and the validation codes.
- `references/install.md` — installing the command-line tool and its optional system tools.
