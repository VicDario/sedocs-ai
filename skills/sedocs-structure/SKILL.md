---
name: sedocs-structure
description: "Trigger: class diagram, domain model, data model, entity-relationship diagram, ER diagram, relational model, database tables, data dictionary. Model structure diagrams in the project model and draw them."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.3.0"
---

## Activation Contract

Load to describe what a system is made of in a project that has a `project.yaml` model: the classes of the domain or of the design and how they relate (class diagram), or the tables of the database with their keys (entity-relationship diagram and data dictionary).

## Hard Rules

- Edit the model, never the drawing: each diagram is one entry of `diagrams` with `id`, `type` and its content. Layout is automatic; an entry holds no coordinates.
- Pick the diagram by the question it answers. Which concepts exist, what they know and do, how they relate: `class`. Which tables are stored, with which columns, keys and cardinalities: `er`.
- Keep the two consistent: a class that is stored has its entity, with the same name and the same attributes that persist. Say so when they differ on purpose.
- Take names from the model and the user's material: actors, use cases, requirements and business rules name the concepts. Never invent classes, attributes or tables to fill the picture.
- Every entity has a primary key, and every foreign key has its relationship. Resolve a many-to-many relationship with an associative entity before calling a relational model done.
- `sedocs check` must end with 0 errors before rendering. Resolve or report every warning.
- Look at the rendered PNG before reporting a diagram as done.

## Decision Gates

| Situation | Action |
|-----------|--------|
| Concepts of the business and their relations, no technology | `type: class` with attributes only; read `references/class-diagram.md` |
| Design classes with operations, interfaces or inheritance | `type: class` with operations, `kind: interface` and `generalization` or `realization` |
| A fixed list of values (statuses, kinds) | `kind: enumeration` with `literals` in a class diagram; a typed column in the entity |
| One class is made of parts that do not outlive it | `composition`; parts that exist on their own: `aggregation` |
| Tables, columns and keys of a relational database | `type: er`; read `references/er-diagram.md` |
| The user needs the column-by-column description | `data_dictionary` block in the document; load skill `sedocs-document` |
| More than about 12 classes or 10 entities | Split by module; a figure must stay readable on one page |
| Render prints a layout warning | Simplify or reorder the entry, render again; report what remains |
| User asks for the diagram inside a document | Use a `figure` block with `diagram: <id>`; load skill `sedocs-document` |

## Execution Steps

1. Read the reference of the diagram type before writing the entry.
2. Add the entry under `diagrams` in the model, with a unique `id`.
3. Run `sedocs check <model>`; fix every error the entry reports, then resolve or report each warning.
4. Render: `sedocs render class <model> --diagram-id CD-01 -o diagrams/cd-01.png` (the same form for `er`).
5. Open the PNG. Check every relation end: diamond on the whole, triangle on the parent, the cardinality symbol on the side it counts.
6. Compare with the related artefacts: each class or entity serves at least one use case or requirement, and the statuses of a state diagram match the enumeration or column that stores them.

## Output Contract

Return: diagrams added or changed (id, type and subject), the `sedocs check` summary line, paths of the images rendered, remaining warnings, and any assumption made about the structure.

## References

- `references/class-diagram.md` — classes, members, relation kinds and the rules checked.
- `references/er-diagram.md` — entities, attributes, keys, cardinalities and the rules checked.
