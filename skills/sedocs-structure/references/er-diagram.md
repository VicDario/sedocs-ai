# Entity-relationship diagram

Crow's foot notation. One entry of `diagrams:` in the project model with `type: er`. It draws the entities of a data model, their attributes and how many rows of one entity relate to rows of another. A `data_dictionary` block of a document prints the same entry as one table per entity.

## When to use it

Use it to design or document the data a system stores: which things it keeps (clients, pets, appointments), which attributes each one has, and how they refer to each other. Do not use it for the classes of a program (use a class diagram) or for how an object changes over time (use a state diagram).

## Keys of an entry

- `id`, `type: er`: required. `title` and `use_case` (id of a use case of the model) are optional.
- `entities`: list of `{id, name, description, attributes}`.
  - `name` defaults to the id. `description` says what one row of the entity is; it is not drawn, the data dictionary prints it.
  - `attributes`: list of `{name, type, pk, fk, required, unique, description}`.
    - `name`: required, unique inside the entity.
    - `type`: a text such as `integer` or `varchar(80)`, drawn as written.
    - `pk: true` marks the primary key. Several attributes with `pk: true` form a composite key.
    - `fk`: the id of the entity this attribute references.
    - `required`, `unique`: `true` or `false`. A primary key attribute is required and unique whatever they say.
    - `description`: not drawn, the data dictionary prints it.
- `relationships`: list of `{from, to, from_card, to_card, label, identifying}`.
  - `from`, `to`: entity ids. `from` and `to` may be the same entity (the line is drawn as a loop beside the box).
  - `from_card`, `to_card`: required. They say how many rows of that side take part for one row of the other side, and the symbol is drawn at the end of that side. Write `1`, `0..1`, `1..*` or `0..*`.
  - `label`: a short verb phrase written beside the middle of the line.
  - `identifying: true` draws a solid line (the child cannot exist or be identified without the parent); otherwise the line is dashed.

The box of an entity shows its name in bold, then one row per attribute in three columns: key marker (`PK`, `FK` or `PK, FK`), name (underlined for a primary key) and type.

## The four cardinalities

Read each symbol at the end of an entity as "how many rows of this entity belong to one row of the other entity".

| Value | Symbol at the end | Meaning |
| --- | --- | --- |
| `1` | two bars | exactly one |
| `0..1` | circle and a bar | zero or one |
| `1..*` | crow's foot and a bar | one or many (at least one) |
| `0..*` | crow's foot and a circle | zero or many |

Example: `from: client, to: pet, from_card: 1, to_card: 0..*` reads "one client has zero or many pets, and each pet has exactly one client".

## What `sedocs check` verifies

Errors:
- no entity (`er-no-entities`); duplicate entity ids (`duplicate-id`);
- an attribute with no `name` (`missing-field`); two attributes of one entity with the same name (`er-duplicate-attribute`);
- an `fk` that is not the id of an entity (`er-unknown-fk`);
- a relationship whose `from` or `to` is not an entity (`er-unknown-entity`);
- a missing `from_card` or `to_card` (`missing-field`) or one that is not `1`, `0..1`, `1..*` or `0..*` (`er-unknown-cardinality`);
- `pk`, `required`, `unique` or `identifying` that is not `true` or `false` (`er-not-boolean`);
- a value of the wrong shape, such as a `description` that is not text or `entities` that is not a list (`er-invalid`);
- unknown keys at any level (`unknown-key`), an unknown `use_case` (`unknown-use-case`).

Warnings:
- an entity with no attribute (`er-empty-entity`);
- an entity with attributes and no primary key (`er-no-primary-key`);
- an entity that takes part in no relationship, when the diagram has more than one entity (`er-isolated-entity`);
- an `fk` attribute with no relationship between its entity and the referenced one (`er-fk-without-relationship`);
- a relationship that is many on both sides (`er-many-to-many`): a relational model resolves it with an associative entity that holds a key of each side.

## Example

```yaml
id: ER-01
type: er
title: Data model of the Harbor Vet Clinic
entities:
  - id: client
    name: Client
    description: A person who owns one or more pets and is registered at the clinic.
    attributes:
      - {name: client_id, type: integer, pk: true, description: Unique number given to the client.}
      - {name: full_name, type: varchar(80), required: true, description: Full name of the client.}
      - {name: email, type: varchar(120), unique: true, description: "Contact address, one client per address."}
      - {name: phone, type: varchar(20), description: Contact phone number.}
  - id: pet
    name: Pet
    description: An animal registered at the clinic under one owner.
    attributes:
      - {name: pet_id, type: integer, pk: true, description: Unique number given to the pet.}
      - {name: client_id, type: integer, fk: client, required: true, description: Owner of the pet.}
      - {name: name, type: varchar(40), required: true, description: Name the owner uses for the pet.}
      - {name: species, type: varchar(30), required: true, description: "Dog, cat or other species."}
      - {name: birth_date, type: date, description: "Date of birth, when known."}
  - id: veterinarian
    name: Veterinarian
    description: A professional who attends appointments.
    attributes:
      - {name: vet_id, type: integer, pk: true, description: Unique number given to the veterinarian.}
      - {name: full_name, type: varchar(80), required: true, description: Full name of the veterinarian.}
      - {name: license_no, type: varchar(20), required: true, unique: true, description: Professional license number.}
  - id: appointment
    name: Appointment
    description: A time slot booked for a pet with a veterinarian.
    attributes:
      - {name: appointment_id, type: integer, pk: true, description: Unique number given to the appointment.}
      - {name: pet_id, type: integer, fk: pet, required: true, description: Pet that will be attended.}
      - {name: vet_id, type: integer, fk: veterinarian, required: true, description: Veterinarian who will attend.}
      - {name: scheduled_at, type: timestamp, required: true, description: Date and time of the appointment.}
  - id: visit
    name: Visit
    description: The consultation that took place for an appointment.
    attributes:
      - {name: visit_id, type: integer, pk: true, description: Unique number given to the visit.}
      - {name: appointment_id, type: integer, fk: appointment, required: true, unique: true, description: Appointment that led to the visit.}
      - {name: diagnosis, type: varchar(200), description: Diagnosis written by the veterinarian.}
  - id: prescription
    name: Prescription
    description: One medication line written during a visit.
    attributes:
      - {name: visit_id, type: integer, pk: true, fk: visit, description: Visit where the medication was prescribed.}
      - {name: line_no, type: smallint, pk: true, description: Position of the line inside the visit.}
      - {name: medication, type: varchar(80), required: true, description: Name of the medication.}
      - {name: dosage, type: varchar(60), description: Amount and frequency to give.}
relationships:
  - {from: client, to: pet, from_card: "1", to_card: "1..*", label: owns}
  - {from: pet, to: appointment, from_card: "1", to_card: "0..*", label: is booked for}
  - {from: veterinarian, to: appointment, from_card: "1", to_card: "0..*", label: attends}
  - {from: appointment, to: visit, from_card: "1", to_card: "0..1", label: results in}
  - {from: visit, to: prescription, from_card: "1", to_card: "0..*", label: includes, identifying: true}
```

Draw it with `sedocs render er project.yaml --diagram-id ER-01 -o er-01.svg`.

## Common modelling mistakes

- Entities with no primary key: every row must be identifiable. Mark it with `pk: true`, or several attributes for a composite key.
- A foreign key written as a plain attribute: use `fk` with the referenced entity id and draw the relationship; the tool warns when they do not match.
- Many to many left as it is (`0..*` on both sides): a relational model needs an associative entity between the two, with a foreign key to each.
- Cardinalities written from the wrong side: the symbol at an entity says how many rows of that entity belong to one row of the other, so "one client has many pets" is `1` at the client and `0..*` at the pet.
- Mixing tables and screens: an entity is something the system stores, not a form or a report.
- Solid and dashed lines used at random: use `identifying: true` only when the child's key includes the parent's key, as the prescription lines include the visit.
