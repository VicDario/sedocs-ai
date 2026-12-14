# Document spec

`sedocs build document.yaml [-o file.docx]` builds a Word document. Paths in the spec are relative to the spec file. Without `-o` the result goes to `out/<spec name>.docx`.

A spec with `slides` instead of `sections` is a deck spec and builds a PowerPoint file; it is described in skill `sedocs-slides`.

```yaml
document:
  title: Use Case Specification          # required
  responsible:                           # required: who answers for the document
    - {name: Jane Doe, role: Business analyst}   # a single name as plain text also works
  date: 2026-03-02                       # required; a YAML date is written out in the output language
  project: Appointment Booking System    # default: project.name of the model
  organization: Harbor Vet Clinic        # optional; default: project.organization
  version: "1.0"                         # optional
  status: Draft                          # optional
  language: en                           # optional: en or es; default: the model's language
model: project.yaml                      # needed by model blocks and diagrams
profile: default                         # default | path to a profile YAML | inline mapping
sources: [...]                           # see Sources
sections:
  - heading: Introduction
    page_break: false                    # optional: start the section on a new page
    content: [...]                       # blocks, in order
    sections: [...]                      # nested sections, up to three levels
```

Text holds tabs and line breaks but no other control character (a form feed left by text copied from a PDF, a NUL): the build stops and names where it is, for example `sections[0].content[2]`.

YAML anchors and aliases (`&name`, `*name`) work in every file. A value that contains itself is refused, and so is a file of more than a million values, counting each use of an alias.

A value that is shown (a cover field, a heading, a paragraph, a list item, a table cell, a column heading, a title) is text, a number or a date; `true`, `false`, a list or a mapping there stops the build with the place of the value. An empty table cell stays empty and an optional cover field left empty is left out. `sources`, `authors`, `sections`, `content`, `bullets`, `numbered`, `columns` and `rows` are lists. A figure file is a picture Word can hold (PNG or JPEG), and `width_in` is 0.01 or more.

## Content blocks

A block is plain text (a paragraph) or a mapping with one key.

| Block | Value |
|-------|-------|
| `paragraph` | Text. Inline marks: `**bold**`, `*italic*`, `{cite:source-id}` or `{cite:a,b}` |
| `bullets`, `numbered` | List of texts |
| `table` | `title`, `columns`, `rows`; optional `widths` (one positive number per column, relative), `center` (column indexes), `source` |
| `figure` | `title` plus `path` (image file) or `diagram`; optional `width_in`, `source` |
| `page_break` | `true` |
| `references` | `true`, or `{include_uncited: true}`; lists the cited sources in APA 7 order |
| `actors_table` | Title text, or `{title, source}` |
| `requirements_table` | `functional` or `non_functional`, or `{kind, title, source}` |
| `business_rules_table` | Title text, or `{title, source}` |
| `use_case_table` | Module id, or `{module, title, source}`; without a module it lists every use case |
| `use_case_card` | Use case id, or `{id, title, source}` |
| `use_case_cards` | `{module: M1, source: ...}` or `{}` for all; one card per use case, each titled after its use case |
| `traceability_table` | Title text, or `{title, source}`; functional requirements against use cases and business rules |
| `data_dictionary` | Id of an `er` diagram of the model, or `{diagram, entities: [...], title, source}`; one table per entity with attribute, type, key, required and description |
| `test_case_table` | Title text, or `{title, source, use_case, module, level, priority}`; one row per test case of the model, filtered by the last four |
| `test_case_card` | Id of a test case, or `{id, title, source}`; one table with its fields and numbered steps |
| `test_case_cards` | Nothing, the id of a use case, or `{use_case, module, level, priority, source}`; one card per test case |
| `test_coverage_table` | Title text, or `{title, source, scope}`; each requirement (or each use case with `scope: use_cases`) against the test cases that cover it |
| `schedule_table` | Title text, or `{title, source}`; one row per task of `plan`: breakdown code, task, start, end, working days and the tasks it depends on |
| `responsibility_matrix` | Title text, or `{title, source}`; one row per task and one column per team member that has an `id`, with the letters R, A, C and I, and a line that explains them |

`diagram` is the id of an entry under `diagrams` in the model, or inline: `{type: usecase, module: M1, use_cases: [...], title: ..., positions: {...}, show_ids: true, neighbors: false}` or `{type: context, title: ...}`. An activity, state, sequence, class or er diagram is normally named by its id; written inline it takes `type` and the same content as its entry in the model. The plan of the model is drawn with `{type: gantt}` (Gantt chart) and `{type: wbs}` (work breakdown structure); both take only `title`.

An option a block does not know is an error, never ignored. The build also stops when the model has errors.

`source` on a table or figure overrides the profile: `true` or `own` writes the standard source line, text writes that text, `false` writes none.

A table cell can hold several lines: separate them with a line break inside the text.

## Sources

```yaml
sources:
  - id: sommerville
    type: book                 # book | report | standard | web | article | law | other
    authors:                   # or organization: Name of the body
      - {family: Sommerville, given: Ian}
    year: 2016
    title: Software engineering
    edition: 10
    publisher: Pearson
    # number: ISO/IEC 25010:2011   journal, volume, issue, pages   url, doi, site
    # cite: "ISO, 2011"            overrides the in-text form
    # apa: "Full entry as text."   overrides the reference entry
```

Citations become Word citation fields and the reference list becomes Word's bibliography, so both can be managed from Word's References tab. Sources that are never cited are left out and reported as a warning.

## Profile

Settings and their defaults. Give only what changes.

```yaml
language: null                 # en | es; overrides the model, is overridden by document.language
template: null                 # .docx of the organisation: its styles, header and footer are used
content_marker: "{{content}}"  # paragraph of the template that the content replaces
page: {size: letter, margin_cm: 2.5}          # letter | a4; ignored with a template
fonts: {body: Arial, size: 11}                # ignored with a template
paragraph: {align: justify, line_spacing: 1.15, space_after: 8}
colors: {accent: "374151", header_text: "FFFFFF", label_fill: "F3F4F6", border: "9CA3AF", muted: "6B7280"}
headings: {numbered: true}     # set false when the template numbers its own headings
captions: {position: above, source_line: false, size: 9}   # source_line: true | false | text
tables: {font_size: 9, justify_wide: false, wide_percent: 30}
figures: {max_width_in: 6.3, max_height_in: 7.5}
citations: {word_fields: true}
cover: {enabled: auto, logo: null}   # auto: built-in cover unless a template is used
toc: false
slides: {size: "16:9", font_size: 20, min_font_size: 14, table_font_size: 16, min_table_font_size: 10}   # read by decks only
```

Every setting is checked when the profile is read, and a wrong one stops the build with its name (`page.margin_cm`, `colors.accent`):

- Sizes in points: `fonts.size`, `captions.size` and `tables.font_size` from 4 to 72; the `slides` sizes from 6 to 120.
- Numbers: `page.margin_cm` 0 to 10, `paragraph.line_spacing` 0.5 to 5, `paragraph.space_after` 0 to 200, `tables.wide_percent` 0 to 100, `figures.max_width_in` and `max_height_in` 0.1 to 100.
- A colour is six hexadecimal digits in quotes, with or without a leading `#`.
- `headings.numbered`, `tables.justify_wide`, `citations.word_fields` and `toc` are `true` or `false`; `cover.enabled` also takes `auto`.
- `template` is a `.docx` file and `cover.logo` a PNG or JPEG file.

## Templates of an organisation

- Placeholders replaced anywhere in the template, including headers and footers: `{{title}}`, `{{project}}`, `{{organization}}`, `{{responsible}}`, `{{date}}`, `{{version}}`, `{{status}}`.
- A paragraph containing only `{{content}}` marks where the sections go. Without it they are appended at the end.
- Headings use the template's "Heading 1" to "Heading 3" styles.
- The built-in cover is off with a template; turn it on with `cover: {enabled: true}`.

## Checking the result

- `sedocs inspect file.docx` prints the outline, every caption with its position and any `PROBLEM` (unresolved marker, caption away from its object, citation without source). Exit code 1 when there is a problem.
- `sedocs preview file.docx` writes a PDF and one PNG per page. Pagination comes from LibreOffice and is close to Word's, not identical: do not tune page breaks to the last line.
