---
name: sedocs-slides
description: "Trigger: slide deck, slides, presentation, PowerPoint, pptx, kickoff deck, review or defense presentation. Build a deck from a deck spec and the project model, and check how it looks."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.6.0"
---

## Activation Contract

Load to present a project: a kickoff, a requirements or design review, a progress report or a final delivery. The deck is a PowerPoint file built from a deck spec (`deck.yaml`), with the diagrams and tables of the same `project.yaml` model the documents use.

## Hard Rules

- A deck needs a title, the responsible people and a date. Ask for them; never guess names.
- Ask who the audience is and how long the talk lasts before choosing slides. Plan one to two minutes per content slide.
- Take every fact, figure and table from the model or the user's material. Never invent content to fill a slide.
- A deck is not the document: one idea per slide, at most six short points, no paragraphs copied from the report. What the presenter says goes in `notes`.
- Show a part, not everything: select with the options of the block (`kind`, `module`, `use_case`) instead of putting a whole table on screen.
- A warning that text does not fit is resolved by shortening or splitting the slide, never by lowering the smallest font size.
- After every build run `sedocs inspect` and open the slide images of `sedocs preview`. Do not report a deck nobody looked at.

## Decision Gates

| Situation | Action |
|-----------|--------|
| The spec format, a slide key, the profile or an error message | Read `references/deck-spec.md` |
| Which slides a kind of presentation needs | Read `references/presentation-outlines.md` |
| The model lacks what a slide must show | Load skill `sedocs` and complete the model first; run `sedocs check` |
| A table continues over many slides | Filter it, or show its three most important rows as bullets and leave the table to the document |
| A diagram is tall or its text is too small on the slide | Give it the whole slide without text, draw a smaller part (one module, fewer use cases), or leave it to the document |
| A picture that is not in the model (a screen, a photo) | `figure` with `path` to a PNG or JPEG next to the spec |
| The organisation's colours and font | `profile` with `colors` and `fonts.body`; a `.pptx` template is not supported |
| The user wants the document too | Load skill `sedocs-document`; both are built from the same model |

## Execution Steps

1. Read the model and the user's material; agree the audience, the time and the message of the talk.
2. Write the outline as slide titles, each one saying its point, grouped under `section` dividers.
3. Write `deck.yaml`: the cover data under `deck`, then one entry per slide with its text, figure or table, and `notes`.
4. Build: `sedocs build deck.yaml -o <file>.pptx`. Fix every error; resolve every warning.
5. Check: `sedocs inspect <file>.pptx` must end without problems; `sedocs preview <file>.pptx` and look at every slide image: nothing cut, nothing too small to read, no slide that is mostly empty.
6. Read `sedocs text <file>.pptx` once as the audience would and cut what does not serve the message.

## Output Contract

Return: the deck path with its counts of slides, figures and tables, the outline (slide titles), the result of `sedocs inspect`, the warnings left with their reasons, the time the deck is planned for, and every assumption or content the user still has to provide.

## References

- `references/deck-spec.md` — every key of the deck spec, how text, tables and figures are fitted, the profile settings and the commands that read a deck.
- `references/presentation-outlines.md` — slide outlines for the common presentations of a project and a complete deck spec.
