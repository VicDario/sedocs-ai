---
name: sedocs-behavior
description: "Trigger: activity diagram, state diagram, state machine, sequence diagram, swimlanes, workflow, life cycle, interaction. Model behavior diagrams in the project model and draw them."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.2.0"
---

## Activation Contract

Load to describe how something behaves in a project that has a `project.yaml` model: the steps of a process (activity), the life cycle of one object (state machine) or one scenario of messages between participants (sequence).

## Hard Rules

- Edit the model, never the drawing: each diagram is one entry of `diagrams` with `id`, `type` and its content. Layout is automatic; an entry holds no coordinates.
- Pick the diagram by the question it answers. Who does what, in which order: activity. Which states one object goes through and what moves it: state. Which messages one scenario exchanges, in time order: sequence.
- One diagram, one subject: one process, one object, one scenario. Split a diagram that mixes two.
- Take the content from the model and the user's material. Link the diagram to its use case with `use_case` and reuse the names of actors and use cases; never invent steps, states or messages.
- `sedocs check` must end with 0 errors before rendering. Resolve or report every warning.
- Look at the rendered PNG before reporting a diagram as done.

## Decision Gates

| Situation | Action |
|-----------|--------|
| Flow of a use case with decisions, loops or work in parallel | `type: activity`; read `references/activity-diagram.md` |
| Several roles take part in a process | Add `lanes`, one per role, and place every node in a lane |
| An entity has named statuses and rules on how they change | `type: state`; read `references/state-diagram.md` |
| Objects or systems collaborate in one scenario | `type: sequence`; read `references/sequence-diagram.md` |
| A sequence needs more than one alternative path | Use an `alt` fragment, or draw one diagram per scenario |
| More than about 15 nodes, 8 states or 20 messages | Split the diagram; a figure must stay readable on one page |
| Render prints a layout warning | Simplify or reorder the entry, render again; report what remains |
| User asks for the diagram inside a document | Use a `figure` block with `diagram: <id>`; load skill `sedocs-document` |

## Execution Steps

1. Read the reference of the diagram type before writing the entry.
2. Add the entry under `diagrams` in the model, with a unique `id` and, when it details a use case, `use_case`.
3. Run `sedocs check <model>`; fix every error the entry reports, then resolve or report each warning.
4. Render: `sedocs render activity <model> --diagram-id AD-01 -o diagrams/ad-01.png` (the same form for `state` and `sequence`).
5. Open the PNG. Check that it reads as the process, life cycle or scenario the user described, and fix it through the model.
6. Compare with the related artefacts: an activity diagram follows the main and alternative flows of its use case card; a state diagram uses the status names of the requirements and business rules.

## Output Contract

Return: diagrams added or changed (id, type and subject), the `sedocs check` summary line, paths of the images rendered, remaining warnings, and any assumption made about the behavior.

## References

- `references/activity-diagram.md` — nodes, flows, swimlanes and the rules checked.
- `references/state-diagram.md` — states, transitions, labels and the rules checked.
- `references/sequence-diagram.md` — participants, messages, fragments and the rules checked.
