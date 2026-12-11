# Activity diagram

Notation follows UML 2.5.1 activity diagrams. An entry of `diagrams:` with `type: activity` draws one.

## When to choose it

- The question is "what happens, in what order, and who does it?": a workflow, a business process, the logic of a use case with branches.
- Parallel work (two things happen at once) or responsibility across roles: an activity diagram shows both, with a fork and with swimlanes.
- Not the right choice: the life of one object with states and events (use a state diagram) or messages between objects over time (use a sequence diagram).

## Keys of an entry

| Key | Meaning |
|-----|---------|
| `id` | Unique id of the diagram (required) |
| `type` | `activity` |
| `title` | Optional text, not drawn |
| `use_case` | Optional id of a use case of the model |
| `lanes` | Optional list of `{id, name}` or `{id, actor}`; `actor` takes the name of that actor |
| `nodes` | List of `{id, kind, text, lane}` |
| `flows` | List of `{from, to, guard}`; `guard` is optional |

Any other key is an error. Without `lanes` there are no swimlanes and no node may carry `lane`; with `lanes` every node needs one.

## Node kinds

| Kind | Drawn as | Notes |
|------|----------|-------|
| `initial` | Filled circle | Exactly one per diagram |
| `action` | Rounded rectangle | `text` required; a verb phrase |
| `decision` | Diamond | One incoming flow, at least two outgoing flows, each with a `guard`; optional `text` is the question, written beside it |
| `merge` | Diamond | Joins alternative paths: two or more incoming, one outgoing |
| `fork` | Thick bar | Starts parallel paths: one incoming, two or more outgoing |
| `join` | Thick bar | Waits for all parallel paths: two or more incoming, one outgoing |
| `final` | Circle in a ring | Ends the whole activity |
| `flow_final` | Circle with a cross | Ends one path only |

## What `sedocs check` reports

Errors (the diagram is not drawn): no node; duplicate ids; unknown kind; a flow whose end is not a node; not exactly one `initial`; no `final`; a node that cannot be reached from the initial node; a node other than `final` or `flow_final` with no outgoing flow; a flow into `initial` or out of a final node; a decision with fewer than two outgoing flows or a flow without `guard`; a merge or join with fewer than two incoming or not exactly one outgoing flow; a fork with not exactly one incoming or fewer than two outgoing flows; an `action` or `initial` with more than one outgoing flow (use a decision or a fork); an unknown lane; an unknown use case.

Warnings: a `guard` on a flow that does not leave a decision; two flows of one decision with the same `guard`; a lane without nodes.

## Example

```yaml
id: clinic-visit
type: activity
use_case: UC-1.01
lanes: [{id: desk, actor: receptionist}, {id: vet, actor: veterinarian}]
nodes:
  - {id: start, kind: initial, lane: desk}
  - {id: book, kind: action, text: Book the appointment, lane: desk}
  - {id: slot, kind: decision, text: "Is the slot free?", lane: desk}
  - {id: split, kind: fork, lane: desk}
  - {id: remind, kind: action, text: Send a reminder to the pet owner, lane: desk}
  - {id: prepare, kind: action, text: Prepare the exam room, lane: vet}
  - {id: sync, kind: join, lane: vet}
  - {id: exam, kind: action, text: Examine the pet, lane: vet}
  - {id: treat, kind: decision, text: "Treatment needed?", lane: vet}
  - {id: give, kind: action, text: Treat the pet, lane: vet}
  - {id: after, kind: merge, lane: vet}
  - {id: close, kind: action, text: Record the visit, lane: vet}
  - {id: done, kind: final, lane: vet}
  - {id: cancelled, kind: flow_final, lane: desk}
flows:
  - {from: start, to: book}
  - {from: book, to: slot}
  - {from: slot, to: split, guard: slot free}
  - {from: slot, to: book, guard: slot taken}
  - {from: slot, to: cancelled, guard: owner cancels}
  - {from: split, to: remind}
  - {from: split, to: prepare}
  - {from: remind, to: sync}
  - {from: prepare, to: sync}
  - {from: sync, to: exam}
  - {from: exam, to: treat}
  - {from: treat, to: give, guard: needed}
  - {from: treat, to: after, guard: not needed}
  - {from: give, to: after}
  - {from: after, to: close}
  - {from: close, to: done}
```

## Common modelling mistakes

- Two flows leaving an `action`: the reader cannot tell if it is a choice or parallel work. Add a `decision` (with guards) or a `fork`.
- A `fork` without a `join`, or a `join` fed by a path that never forked: parallel work must be closed by the join that matches it.
- Guards that overlap or leave gaps ("amount > 100" and "amount > 50"): make them exclusive and complete, or end with `[else]`.
- A loop written as a copy of the earlier actions: send a flow back to the earlier node instead.
- Actions named as nouns or screens ("Invoice form"): name what is done ("Fill the invoice").
- Using `final` on a branch that only ends one path while others continue: use `flow_final`.
- Lanes for things that are not roles or systems (steps, dates): lanes answer "who does this?".
