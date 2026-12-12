# Rubric and judgments format

`sedocs review DOCUMENT.docx --rubric RUBRIC.yaml [--judgments FILE.yaml] [-o REPORT.md] [--json] [--strict]` checks a Word document against a rubric. `sedocs text DOCUMENT.docx` prints the document as plain text so that it can be read and judged.

## Rubric file

```yaml
rubric:
  name: Requirements specification checklist   # default: the file name
  language: en                                 # en or es: language of the report; default en
criteria:
  - id: RS-01              # required, unique
    name: States its purpose in an introduction   # required
    description: The document opens with an introduction.   # optional, shown for pending criteria
    points: 1              # number from 0 to 1000000; default 1
    checks:                # optional
      - heading: introduction
```

- A criterion with `checks` is decided by them: it is `met` when all of them hold, `missing` otherwise. A criterion without checks is `pending` until a judgment settles it.
- Unknown keys are errors, so a typo such as `check:` is reported instead of ignored.

## Checks

Each check is a mapping with exactly one of these keys.

| Key | Holds when | Example |
|-----|-----------|---------|
| `heading: TEXT` | a heading contains the text, ignoring case and accents | `- heading: traceability` |
| `text: TEXT` | the body text, tables included, contains it (same comparison) | `- text: FR-01` |
| `figures: N` | at least N figure captions | `- figures: 3` |
| `tables: N` | at least N table captions | `- tables: 2` |
| `citations: N` | at least N distinct sources are cited | `- citations: 2` |
| `sources: N` | the reference list has at least N entries | `- sources: 2` |
| `no_problems: true` | `sedocs inspect` reports no loose ends | `- no_problems: true` |

`figures` and `tables` take an extra `caption: TEXT` that keeps only the captions containing the text:

```yaml
- tables: 1
  caption: non-functional requirements
```

Captions that `sedocs build` writes (a numbered `Table 1.` or `Figure 1.`, with a sequence field) count. So do captions typed by hand in Word, when a body paragraph (not a heading, list item or table cell) of at most 200 characters has no sequence field and starts with `Table`, `Figure`, `Fig.`, `Tabla`, `Figura`, `Cuadro` or `Ilustración` (case and accents ignored), then a number, then the end of the paragraph or one of `.` `:` `-` `–` `—` followed by text: `Figure 3. Context diagram`, `Tabla 2: Requisitos`. A sentence such as `Table 2 shows the requirements.` does not count. A caption is never counted twice, and when some were typed by hand the evidence says how many ("3 table captions found (1 typed by hand), ..."). Quote a YAML value that looks like a number (`text: "2024"`).

## Judgments file

For what a check cannot decide. A mapping from criterion id to a judgment:

```yaml
RS-11:
  status: partial          # met, partial or missing
  evidence: >-
    Table 2 writes FR-01 "The system shall let the receptionist book an appointment ...".
    FR-06 has no condition that says when it is done.
  missing: Add a condition to FR-06 that says when the visit history is shown correctly.
  points: 2                # only with partial; between 0 and the points of the criterion
```

- `evidence` is required: what the document says, quoted, and where. The report table shows it.
- `missing` is required for `partial` and `missing`, and is an error on `met`: what the document lacks for this criterion, written as an action. The list "What is missing" shows it instead of the evidence.
- `partial` earns `points`, or half of the criterion when `points` is left out. `met` earns all, `missing` none; `points` on a `met` or `missing` judgment is an error.
- A judgment overrides the automatic result of its criterion. An id that is not in the rubric is an error.

## Turning the user's checklist into a rubric

1. One criterion per item, in the user's order, with the user's wording in `name` and their number as `id` (or `C1`, `C2` ... when there is none).
2. Copy the points as given. If the user gives levels instead of points, ask how many points each is worth; do not invent a scale.
3. Add `checks` only when the item states something findable ("has a glossary" is `heading: glossary`). "Is clear", "is complete" and "is consistent" stay without checks.
4. If a check would only approximate the criterion, leave it out and judge the criterion instead.

## Judging a criterion

1. Read the relevant part with `sedocs text`; do not judge from the headings alone.
2. Quote the sentence or row that decides it and say where it is (section, table or figure number).
3. Choose `met` only when nothing the criterion asks for is missing; otherwise `partial` with the points that the evidence supports, or `missing`.
4. For `partial` and `missing`, keep the evidence to what is there and put what is lacking in `missing`, written as something to add.
5. If the text is not enough to decide, leave the criterion `pending` and say what is needed.

## Reading the report

The report lists every criterion with status, points and evidence, then "What is missing" (the `missing` and `partial` ones) and "Pending judgment". `--strict` exits with 1 when any criterion is `missing` or `pending`; `partial` does not fail. Report gaps as actions: "Add a glossary section (RS-04, 1 point)", not "RS-04 failed".
