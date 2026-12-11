# Class diagram

Notation follows UML 2.5.1 (class diagrams). One entry of `diagrams:` in the project model with `type: class`.

## When to use it

Use a class diagram to show the kinds of things a system keeps track of, what each one knows and does, and how they relate: who owns whom, who inherits from whom, who depends on whom. Do not use it for the order of events (use a sequence diagram), for the life cycle of one object (use a state machine) or for the tables of a database (use an entity-relationship diagram).

## Keys of an entry

- `id`, `type: class`: required. `title` (not drawn) and `use_case` (id of a use case of the model) are optional.
- `classes`: list of `{id, name, kind, abstract, stereotype, attributes, operations, literals}`.
  - `name` defaults to the id. `kind` is `class` (default), `interface` (header shows `«interface»`) or `enumeration` (header shows `«enumeration»`).
  - `abstract: true` writes the name in italics. `stereotype` is a text drawn as `«text»` above the name of a `class`; it is ignored on an interface or an enumeration.
  - `attributes`: each one a text shown as written, or `{name, type, visibility, static}` shown as `+ name: type`.
  - `operations`: each one a text shown as written, or `{name, params, returns, visibility, static, abstract}` shown as `+ name(params): returns`. `params` is one text.
  - `visibility` is `public` (`+`), `private` (`-`), `protected` (`#`) or `package` (`~`); without it no sign is drawn. `static: true` underlines the member; an `abstract` operation is in italics.
  - `literals`: the values of an enumeration, a list of texts.
  - A class box has three compartments. An empty attributes or operations compartment is drawn for a `class` only when the other one has content; an interface draws only the compartments that have content. A member longer than about 40 characters wraps with a hanging indent.
- `relations`: list of `{from, to, kind, label, from_mult, to_mult, from_role, to_role, navigable}`. `from` and `to` are class ids; `kind` defaults to `association`.

| `kind` | Drawing | Reads as |
| --- | --- | --- |
| `association` | solid line (open arrowhead at `to` when `navigable: true`) | `from` knows `to` |
| `aggregation` | hollow diamond at `from` | `from` is the whole, `to` a part that can live alone |
| `composition` | filled diamond at `from` | `from` is the whole, `to` dies with it |
| `generalization` | solid line, hollow triangle at `to` | `from` is a kind of `to` (the parent) |
| `realization` | dashed line, hollow triangle at `to` | `from` implements the interface `to` |
| `dependency` | dashed line, open arrowhead at `to` | `from` uses `to` |

Multiplicities (`1`, `0..1`, `*`, `1..*`) are written next to their end, roles on the other side of the line, `label` beside the middle of the line. A relation from a class to itself is drawn as a loop beside the box. The parent of a generalization or realization is placed above its children; children of one parent in the same row share one triangle. Classes with no such tie are placed in rows; a row that would be wider than a page is cut into several rows, and classes of the next level join the last of those rows when they relate to none of its classes. The example below comes out about 1130 px wide and 1220 px tall.

## What `sedocs check` verifies

Errors:
- no class (`class-no-classes`), duplicate class ids (`duplicate-id`), a missing id (`missing-field`);
- an unknown `kind` of a class (`class-unknown-kind`) or of a relation (`class-unknown-relation-kind`);
- an unknown `visibility` (`class-unknown-visibility`);
- a relation whose `from` or `to` is not a class (`class-unknown-endpoint`);
- a generalization or realization with a multiplicity or a role (`class-inheritance-detail`), or from a class to itself (`class-inheritance-self`);
- a cycle of generalizations (`class-generalization-cycle`);
- `literals` on something that is not an enumeration (`class-literals-misplaced`); `attributes` or `operations` on an enumeration (`class-enumeration-members`);
- a realization that does not end at an interface (`class-realization-target`);
- a generalization between an interface and a class, in either direction (`class-interface-generalization`: use a realization);
- a value of the wrong type (`class-invalid`), unknown keys at any level (`unknown-key`), an unknown `use_case` (`unknown-use-case`).

Warnings:
- an enumeration with no literal (`class-enumeration-empty`);
- a class that takes part in no relation, when the diagram has more than one class (`class-isolated`);
- two relations of the same kind between the same two classes with the same label (`class-duplicate-relation`);
- `navigable` on a relation that is not an association (`class-navigable-kind`).

`sedocs render` may also report layout warnings, for example a text that found no free place or a diagram wider than a page.

## Example

```yaml
id: CD-01
type: class
title: Classes of the appointment booking
classes:
  - id: Client
    name: Client
    attributes:
      - {name: name, type: String, visibility: private}
      - {name: phone, type: String, visibility: private}
      - {name: nextClientNumber, type: int, visibility: private, static: true}
    operations:
      - {name: bookAppointment, params: "pet: Pet, slot: DateTime", returns: Appointment, visibility: public}
  - id: Pet
    name: Pet
    attributes:
      - {name: name, type: String, visibility: private}
      - {name: species, type: String, visibility: private}
      - {name: birthDate, type: Date, visibility: private}
    operations:
      - {name: age, returns: int, visibility: public}
  - id: Appointment
    name: Appointment
    attributes:
      - {name: slot, type: DateTime, visibility: private}
      - {name: status, type: AppointmentStatus, visibility: private}
    operations:
      - {name: cancel, visibility: public}
      - {name: reschedule, params: "slot: DateTime", visibility: public}
  - id: AppointmentStatus
    kind: enumeration
    literals: [requested, confirmed, cancelled, completed]
  - id: Staff
    name: Staff
    abstract: true
    attributes:
      - {name: fullName, type: String, visibility: protected}
    operations:
      - {name: hourlyCost, returns: Money, visibility: public, abstract: true}
  - id: Veterinarian
    name: Veterinarian
    attributes:
      - {name: licenceNumber, type: String, visibility: private}
  - id: Visit
    name: Visit
    attributes:
      - {name: findings, type: String, visibility: private}
    operations:
      - {name: close, returns: Invoice, visibility: public}
  - id: Prescription
    name: Prescription
    attributes:
      - {name: medicine, type: String, visibility: private}
      - {name: dose, type: String, visibility: private}
  - id: Notifier
    kind: interface
    operations:
      - {name: notify, params: "client: Client, text: String", visibility: public}
  - id: EmailNotifier
    name: EmailNotifier
    operations:
      - {name: notify, params: "client: Client, text: String", visibility: public}
relations:
  - {from: Client, to: Pet, kind: composition, from_mult: "1", to_mult: "1..*", to_role: pets}
  - {from: Pet, to: Appointment, from_mult: "1", to_mult: "0..*", label: attends}
  - {from: Appointment, to: Veterinarian, from_mult: "0..*", to_mult: "1", to_role: assignedTo}
  - {from: Appointment, to: AppointmentStatus, kind: dependency}
  - {from: Appointment, to: Visit, kind: aggregation, from_mult: "1", to_mult: "0..1"}
  - {from: Visit, to: Prescription, kind: composition, from_mult: "1", to_mult: "0..*"}
  - {from: Veterinarian, to: Staff, kind: generalization}
  - {from: EmailNotifier, to: Notifier, kind: realization}
  - {from: Appointment, to: Notifier, kind: association, navigable: true, label: confirms through}
```

Draw it with:

```
sedocs render class project.yaml --diagram-id CD-01 -o CD-01.svg
```

## Common modelling mistakes

- Classes named as actions ("BookAppointment"). A class is a kind of thing; the action is an operation of it.
- Using a generalization for "has a": a Veterinarian is a kind of Staff, but an Appointment has a Visit, so that is an aggregation or a composition.
- Composition everywhere. Use it only when the part cannot exist without the whole (a Prescription without its Visit makes no sense); otherwise use aggregation or a plain association.
- Associations with no multiplicity. Say how many on each end; the reader cannot guess `1` from `0..*`.
- A realization drawn to a class. The target of a realization is an interface; use `kind: interface` on it.
- Listing every getter and setter. Show the attributes and operations that carry meaning for the point the diagram makes.
- One diagram for the whole system. Keep to about ten classes; split by theme and use a second diagram.
