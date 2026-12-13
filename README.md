# sedocs-ai

[![CI](https://github.com/VicDario/sedocs-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/VicDario/sedocs-ai/actions/workflows/ci.yml)

Software engineering documents from a single project model.

You describe a project once, in one YAML file: actors, requirements, business rules, modules and use cases. `sedocs` validates that model and generates the artefacts from it: UML use case diagrams, a context diagram, activity, state machine and sequence diagrams, class and entity-relationship diagrams with their data dictionary, requirement and traceability tables, use case cards, test cases with their coverage table, the Word document that holds them and the slide deck that presents them. It also reviews a finished document against a rubric or checklist. Because everything comes from the same model, identifiers and names stay consistent across the whole document.

The repository has two layers:

- **A command-line tool**, `sedocs`, that works on its own.
- **Agent skills** that teach an AI coding agent how to use the tool: what to ask, which rules to follow and how to check the result. They are packaged as a Claude Code plugin and are plain Markdown folders, so other agents can use them too.

Status: version 0.6. See [Roadmap](#roadmap) for what is not covered yet.

## Install

The command-line tool, with [uv](https://docs.astral.sh/uv/):

```
uv tool install git+https://github.com/VicDario/sedocs-ai
sedocs doctor
```

The skills, as a Claude Code plugin:

```
/plugin install sedocs-ai --marketplace VicDario/sedocs-ai
```

On older versions of Claude Code, add the marketplace first:

```
/plugin marketplace add VicDario/sedocs-ai
/plugin install sedocs-ai@sedocs-ai
```

For another agent, copy the folders under `skills/` to wherever that agent reads skills from.

`sedocs doctor` lists the optional system tools: an SVG converter (librsvg, Inkscape or ImageMagick) for PNG diagrams and diagrams inside documents, and LibreOffice plus poppler for the PDF preview.

## Quick start

```
sedocs init docs                 # starter docs/project.yaml and docs/document.yaml
sedocs check docs/project.yaml   # validate the model
sedocs render usecase docs/project.yaml -o docs/diagrams/use-cases.png
sedocs build docs/document.yaml  # writes docs/out/document.docx
sedocs inspect docs/out/document.docx
sedocs preview docs/out/document.docx
```

A slide deck is built the same way, from a spec with `slides`:

```
sedocs build examples/harbor-clinic/deck.yaml   # writes examples/harbor-clinic/out/deck.pptx
sedocs preview examples/harbor-clinic/out/deck.pptx
```

A complete example with an invented company lives in [`examples/harbor-clinic`](examples/harbor-clinic):

```
sedocs build examples/harbor-clinic/document.yaml
```

## Commands

| Command | What it does |
|---------|--------------|
| `sedocs init [DIR] [--lang en\|es]` | Writes a starter project model and document spec |
| `sedocs check MODEL [--strict]` | Reports broken references as errors and coverage gaps as warnings |
| `sedocs render usecase MODEL -o FILE` | Use case diagram, laid out automatically; `--module`, `--use-cases`, `--diagram-id`, `--show-ids` |
| `sedocs render context MODEL -o FILE` | Context diagram with the data flows of each actor; `--title` names the system, and the options of the other diagrams are refused |
| `sedocs render activity MODEL --diagram-id ID -o FILE` | Activity diagram, with swimlanes when the entry has lanes; the same form draws `state` and `sequence` |
| `sedocs render class MODEL --diagram-id ID -o FILE` | Class diagram; the same form draws `er`, the entity-relationship diagram in crow's foot notation |
| `sedocs render gantt MODEL -o FILE` | Gantt chart of the plan of the model: tasks, summary tasks, milestones and dependencies; the same form draws `wbs`, the work breakdown structure; `--title` |
| `sedocs build SPEC [-o FILE]` | Builds the Word document, or the PowerPoint deck when the spec has `slides` instead of `sections` |
| `sedocs inspect FILE` | Outline, captions and loose ends of a `.docx`; slides and loose ends of a `.pptx` |
| `sedocs text FILE [-o FILE]` | The content of a document or a deck as plain text, in reading order |
| `sedocs review FILE.docx --rubric RUBRIC.yaml` | Reviews a document against a rubric or checklist: automatic checks, judgments with evidence from `--judgments`, a Markdown report with the score and what is missing |
| `sedocs preview FILE` | PDF and one image per page of a document, or per slide of a deck |
| `sedocs doctor` | Which external tools are installed |

Diagram output is `.svg` or `.png`, chosen by the file extension.

## What the documents look like

- **Cover**: title, project, responsible people and date are required. Organisation, logo, version and status are optional. Nothing else is assumed.
- **Your organisation's template**: point the profile to a `.docx`; `{{title}}`, `{{responsible}}`, `{{date}}` and the other placeholders are filled in, and the content goes where the `{{content}}` paragraph is.
- **Captions**: numbered with Word caption fields, above or below the table or figure, with an optional source line.
- **Citations**: APA 7, as Word citation fields with a bibliography that Word can manage.
- **Language**: English or Spanish labels, set per project or per document.
- **Slide decks**: a cover with the same data, divider slides, text that shrinks to fit, diagrams scaled to the slide, tables that continue on the next slide with their header, and speaker notes. The deck spec is documented in [`skills/sedocs-slides/references/deck-spec.md`](skills/sedocs-slides/references/deck-spec.md).

The spec, the content blocks and the profile settings are documented in [`skills/sedocs-document/references/document-spec.md`](skills/sedocs-document/references/document-spec.md). The project model is documented in [`skills/sedocs/references/project-model.md`](skills/sedocs/references/project-model.md).

## Skills

| Skill | Use it for |
|-------|-----------|
| `sedocs` | Planning a deliverable and routing to the right skill; owns the project model rules |
| `sedocs-use-cases` | Actors, use cases, relations, cards, use case and context diagrams |
| `sedocs-behavior` | Activity, state machine and sequence diagrams, each an entry of the model |
| `sedocs-structure` | Class diagrams, entity-relationship diagrams and the data dictionary |
| `sedocs-test-plan` | Test cases traced to use cases and requirements, and the test plan document |
| `sedocs-planning` | The plan of the project: work breakdown structure, Gantt chart, schedule and responsibility matrix |
| `sedocs-document` | The Word document: cover, sections, tables, figures, citations, templates |
| `sedocs-slides` | The slide deck of a presentation: cover, text, diagrams and tables of the model, speaker notes |
| `sedocs-review` | Reviewing a document against a rubric or checklist and reporting what is missing |

Each skill can be used alone. In Claude Code they are invoked as `/sedocs-ai:sedocs`, `/sedocs-ai:sedocs-use-cases`, `/sedocs-ai:sedocs-behavior`, `/sedocs-ai:sedocs-structure`, `/sedocs-ai:sedocs-test-plan`, `/sedocs-ai:sedocs-planning`, `/sedocs-ai:sedocs-document`, `/sedocs-ai:sedocs-slides` and `/sedocs-ai:sedocs-review`, or picked up automatically from the request.

## Roadmap

Not covered in this version:

- In a deck: a `.pptx` template of the organisation, citations, charts, and reviewing a deck against a rubric.
- In a plan: lags between tasks, percent complete, critical path.

Known limits: automatic layout handles two columns of use cases and reports any line that crosses a use case, to be fixed with manual positions; the table of contents is a Word field that Word fills in when it is updated.

## Development

```
uv venv && uv pip install -e ".[dev]"
.venv/bin/python -m pytest
claude plugin validate .
```

The examples and tests use invented companies and people only. `scripts/privacy_scan.py` rejects text shaped like a national ID number and any term from an optional local list, `.private/forbidden-terms.txt`, which is git-ignored. Every pull request runs the tests and this scan on GitHub; the term list is never published, so there the scan checks ID-shaped numbers only. To run it with your own list before every commit:

```
printf '#!/bin/sh\nexec python3 scripts/privacy_scan.py\n' > .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit
```

## License

Apache-2.0. See [LICENSE](LICENSE).
