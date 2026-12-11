# State machine diagram

Notation follows UML 2.5.1 (state machine diagrams). One entry of `diagrams:` in the project model with `type: state`.

## When to use it

Use a state machine when one object has a life cycle: it stays in a state until an event moves it to another, and what is allowed depends on the state (an appointment, an invoice, an order). Do not use it for the steps of a procedure (use an activity diagram) or for who talks to whom (use a sequence diagram).

## Keys of an entry

- `id`, `type: state`: required. `title` and `use_case` (id of a use case of the model) are optional.
- `states`: list of `{id, name, entry, do, exit, internal}`.
  - `name` defaults to the id. `entry`, `do`, `exit` are short texts drawn as `entry / ...`, `do / ...`, `exit / ...`.
  - `internal`: list of `{event, guard, action}` drawn inside the state; the state stays the same and `entry` and `exit` do not run again.
- `transitions`: list of `{from, to, event, guard, action}`.
- Reserved ids: `initial` is the initial pseudostate (filled circle) and `final` the final state (circle in a ring). Use them in `from` and `to` only; no state may take them as its id.

Label of a transition: `event [guard] / action`, each part only when present. A transition from a state to itself is drawn as a loop beside the state.

## What `sedocs check` verifies

Errors:
- no state, duplicate ids, a state whose id is `initial` or `final`;
- a transition whose `from` or `to` is neither a state nor a reserved id;
- not exactly one transition from `initial`; a transition into `initial` or out of `final`;
- an `event` or `guard` on the transition from `initial`;
- a state that cannot be reached from `initial`;
- two transitions out of the same state with the same `event` and `guard`;
- unknown keys at any level, an unknown `use_case`.

Warnings:
- a transition between states with neither `event` nor `guard`;
- a state with no outgoing transition (add a transition to `final` if the object ends there);
- no transition to `final` at all.

## Example

```yaml
id: appointment-life-cycle
type: state
title: Life cycle of an appointment
states:
  - id: requested
    name: Requested
  - id: confirmed
    name: Confirmed
    entry: send confirmation to the owner
    internal:
      - event: owner changes phone number
        action: update contact
  - id: checked_in
    name: Checked in
  - id: in_consultation
    name: In consultation
    entry: open medical record
    do: record findings
    exit: close medical record
  - id: completed
    name: Completed
  - id: cancelled
    name: Cancelled
transitions:
  - {from: initial, to: requested}
  - {from: requested, to: confirmed, event: receptionist confirms}
  - {from: requested, to: cancelled, event: owner withdraws}
  - {from: confirmed, to: confirmed, event: owner reschedules, action: store new date}
  - {from: confirmed, to: cancelled, event: owner cancels, guard: more than 24 h ahead}
  - {from: confirmed, to: checked_in, event: pet arrives}
  - {from: checked_in, to: in_consultation, event: vet calls the pet}
  - {from: in_consultation, to: checked_in, event: vet waits for lab results}
  - {from: in_consultation, to: completed, event: vet closes the visit, action: issue invoice}
  - {from: completed, to: final}
  - {from: cancelled, to: final}
```

## Common modelling mistakes

- States named as actions ("Confirm appointment"). A state is a condition that lasts: "Confirmed". The action belongs on the transition.
- Transitions without an event. Say what happens that moves the object; the tool warns when both `event` and `guard` are missing.
- Unreachable states: a state nobody can enter is dead, or a transition is missing.
- Dead ends: a state with no way out, when the object really ends there, needs a transition to `final`.
- Two transitions out of one state with the same event and no guard: the diagram does not say which one fires. Add a guard.
- Packing a whole procedure into `do`. Keep `entry`, `do` and `exit` to one short phrase; longer behaviour is an activity diagram.
- Mixing objects: one diagram describes the life cycle of one kind of object.
