# Sequence diagram

Notation follows UML 2.5.1 (interactions: lifelines, messages, combined fragments).

## When to use it

- One scenario of one use case, in time order: "what talks to what, and in which order, when the pet owner books a slot".
- Use it when the order of the calls and who answers matters. For the rules of a decision use an activity diagram; for the life of one object use a state diagram.
- One diagram, one scenario. The success path first; each important failure gets its own diagram, or an `alt` fragment when it is short.

## Entry keys

An entry of `diagrams:` with `type: sequence`:

| Key | Meaning |
|-----|---------|
| `id` | Short unique id of the diagram (required). |
| `type` | Always `sequence`. |
| `title` | Optional text, not drawn. |
| `use_case` | Optional id of a use case of the model. |
| `participants` | List of `{id, name, kind}` or `{id, actor}`. |
| `steps` | List of messages and fragments, in time order. |

Any other key is an error (`unknown-key`).

## Participants

- `kind: object` (default): a box with its name. Use it for screens, services, controllers and stores.
- `kind: actor`: a stick figure. `{id: owner, actor: pet_owner}` takes the name of that actor of the model and is always an actor.
- Participants are drawn left to right in the order of the list: put the initiating actor first.

## Messages

`{from, to, message, kind}`. Messages are numbered 1, 2, 3 in the order of the steps, also inside fragments.

| `kind` | Drawn as | Use it for |
|--------|----------|-----------|
| `sync` (default) | solid line, filled arrowhead | a call that waits for its answer; opens an activation bar on the receiver |
| `async` | solid line, open arrowhead | a signal that does not wait (an email, an event) |
| `reply` | dashed line, open arrowhead | the answer to a `sync` call; `message` is optional; closes the bar |
| `create` | dashed line, open arrowhead | the sender creates the receiver, whose head is drawn at that height |

`from` equal to `to` is a self message, drawn as a loop beside the lifeline.

## Fragments

`{fragment, operands}` with `fragment` one of:

- `alt`: alternatives, one operand per branch (`else` is the next operand).
- `opt`: one optional part; exactly one operand.
- `loop`: a repeated part; exactly one operand.
- `par`: parts that run in parallel.

Each operand is `{guard, steps}`; the guard is drawn in square brackets. Fragments nest.

## What `sedocs check` verifies

Errors: no participant; duplicate ids; unknown participant kind, message kind or fragment; a message to or from an id that is not a participant; a message with no `message` text (only a reply may omit it); a fragment with no operand or an operand with no step; `opt` or `loop` with more than one operand; a `create` message to a participant that already sent or received something; a `create` message to oneself; an unknown `use_case`; an unknown key.

Warnings: `alt` with one operand (use `opt`); an `alt`, `opt` or `loop` operand with no guard; a reply that answers no earlier `sync` call; a participant that takes part in no message.

## Example

```yaml
id: SEQ-book-appointment
type: sequence
title: A pet owner books an appointment for a free slot
use_case: UC-1.01
participants:
  - {id: owner, actor: pet_owner}
  - {id: page, name: Booking page}
  - {id: controller, name: Booking controller}
  - {id: calendar, name: Clinic calendar}
steps:
  - {from: owner, to: page, message: choose vet and day}
  - {from: page, to: controller, message: find free slots}
  - {from: controller, to: calendar, message: list slots}
  - {from: calendar, to: controller, kind: reply, message: free slots}
  - {from: controller, to: page, kind: reply, message: slots to show}
  - fragment: alt
    operands:
      - guard: owner picks a slot
        steps:
          - {from: owner, to: page, message: confirm slot}
          - {from: page, to: controller, message: book slot}
          - {from: controller, to: calendar, message: reserve slot}
          - {from: calendar, to: controller, kind: reply, message: reserved}
          - {from: controller, to: owner, kind: async, message: send confirmation email}
          - {from: controller, to: page, kind: reply, message: appointment booked}
      - guard: no slot suits the owner
        steps:
          - {from: page, to: owner, kind: reply, message: suggest another day}
```

Read it as: the owner talks to the page; the page calls the controller, which asks the calendar. The `alt` splits the two outcomes.

## Common mistakes

- Several scenarios in one diagram. Split by scenario: success, then each failure that matters.
- Replies drawn as calls. A returned answer is `kind: reply` (dashed); a `sync` that points backwards makes the diagram look as if the callee starts new work.
- Messages with no receiver, or with the receiver missing from `participants`. Every message goes from one participant to another.
- Messages named after screens or buttons ("click") instead of what the receiver is asked to do ("book slot").
- Too many participants. More than six lifelines is hard to read: group internals into one participant or split the diagram.
- A guard that repeats the message. A guard is a condition ("slot is free"), not an action.
