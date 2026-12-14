# Deck spec

`sedocs build deck.yaml [-o file.pptx]` builds a PowerPoint deck. A spec with `slides` is a deck; a spec with `sections` is a document; a spec with both is an error. Paths in the spec are relative to the spec file. Without `-o` the result goes to `out/<spec name>.pptx`.

```yaml
deck:
  title: Project Kickoff                 # required
  subtitle: What we build and when       # optional
  responsible:                           # required: who presents or answers for the deck
    - {name: Jane Doe, role: Business analyst}   # a single name as plain text also works
  date: 2027-01-04                       # required; a YAML date is written out in the output language
  project: Appointment Booking System    # optional; default: project.name of the model
  organization: Harbor Vet Clinic        # optional; default: project.organization
  language: en                           # optional: en or es; default: the model's language
model: project.yaml                      # needed by model tables and diagrams
profile: default                         # default | path to a profile YAML | inline mapping
slides:
  - title: Why this project
    text: One sentence that sets the scene.
    bullets:
      - A point
      - A point with detail:
          - A sub-point
    notes: What the presenter says on this slide.
  - section: Plan                        # a divider slide
  - title: Schedule
    figure: {diagram: {type: gantt}, caption: Gantt chart of the project}
  - title: Functional requirements
    requirements_table: {kind: functional}
```

The first slide is the cover: title, subtitle, project, organization, responsible people and date. Nothing else is added. The project is not repeated when it is the title.

## Slides

Every entry of `slides` is a divider (`section`) or a content slide (`title`).

| Key | Content |
|-----|---------|
| `title` | Title of the slide. Required on a content slide. |
| `section` | Text of a divider slide. A divider takes only `section` and `notes`. |
| `text` | A paragraph, or a list of paragraphs. It goes before the list of the slide. |
| `bullets` | A list of points. An item is text, or `text: [sub-points]` for one level of detail. |
| `numbered` | The same, numbered. A slide has `bullets` or `numbered`, not both. |
| `figure` | `{path: screen.png}` for a PNG or JPEG file, or `{diagram: ...}` for a diagram of the model; optional `caption`. |
| `table` | `{columns: [...], rows: [[...], ...]}`; optional `widths` (one positive number per column, relative) and `center` (column numbers from 0). |
| a model table | One of the blocks below, with the options it has in a document. |
| `notes` | Speaker notes: text or a list of paragraphs. They are not shown on the slide. |

`**bold**` and `*italic*` work in every text. Citations (`{cite:...}`) are not supported in a deck: write the reference as text. Text holds tabs and line breaks but no other control character (a form feed left by text copied from a PDF, a NUL): the build stops and names where it is, for example `slides[3].bullets[0]`. A value that is shown (a cover field, a heading, a paragraph, a list item, a table cell, a column heading, a title) is text, a number or a date; `true`, `false`, a list or a mapping there stops the build with the place of the value. An empty table cell stays empty.

A slide holds one figure or one table. Text and a list go with a figure, on its left. A slide with a table holds only the table.

### Figures

`diagram` is the id of an entry under `diagrams` in the model, or a mapping with `type`: `usecase` (`module`, `use_cases`, `show_ids`), `context`, `gantt`, `wbs`, or any entry type written inline, as in a document. The figure is scaled to fill the room of the slide and keeps its proportions; without a caption its description for screen readers is the slide title.

A wide diagram suits a slide; a tall one comes out small. Give a figure the whole slide when its text must be read.

### Tables of the model

`actors_table`, `requirements_table`, `business_rules_table`, `use_case_table`, `use_case_card`, `use_case_cards`, `data_dictionary`, `traceability_table`, `test_case_table`, `test_case_card`, `test_case_cards`, `test_coverage_table`, `schedule_table`, `responsibility_matrix`. They show what they show in a document and take the same options; see the document spec in skill `sedocs-document`.

- The slide title is the title of the table. The `source` option does nothing on a slide.
- A block with several tables (`use_case_cards`, `test_case_cards`, `data_dictionary`) gives each table its own slides, titled with the title of the table.
- `data_dictionary` leaves out the descriptions of the entities; `responsibility_matrix` keeps the line that explains its letters.
- A block that selects nothing stops the build: a slide cannot be empty.

## How content is fitted

| Content | Rule |
|---------|------|
| Text and lists | Set at `font_size`; shrink in steps of 2 pt down to `min_font_size`. Sub-points are 2 pt smaller. Text that still does not fit is kept whole and the build warns: shorten it or split the slide. |
| Tables | Set at `table_font_size`; shrink down to `min_table_font_size`. A table that still does not fit continues on the following slides, with its header repeated and the title numbered `(2/3)`. A single row taller than the slide is a warning. |
| Figures | As large as the room allows, centred. |
| Titles | A title longer than two lines is set smaller. Keep titles short. |

Warnings are printed before the last line and do not stop the build:

```
WARNING slide 4 'Scope': the text does not fit: it needs about 6.1 in of height at 14 pt and the slide has 5.2 in; shorten it or split the slide
wrote out/deck.pptx: 12 slides, 3 figures, 2 tables
```

Errors name the slide by its number in the deck and its title: `error: slide 5 'Schedule': a diagram needs a project model; set 'model:' in the spec`.

## Profile

A deck reads these settings of the profile; the others belong to documents and do nothing here. A `.pptx` template is not supported.

```yaml
language: null                 # en | es; overrides the model, is overridden by deck.language
fonts: {body: Arial}
colors: {accent: "374151", header_text: "FFFFFF", label_fill: "F3F4F6", border: "9CA3AF", muted: "6B7280"}
slides:
  size: "16:9"                 # or "4:3"
  font_size: 20                # text and lists
  min_font_size: 14
  table_font_size: 16
  min_table_font_size: 10
```

Sizes are in points, from 6 to 120, and a smallest size cannot be larger than its size. A colour is six hexadecimal digits in quotes, with or without a leading `#`. `accent` colours the titles, the text, the divider slides and the header of the tables; `muted` the subtitle, the captions and the footer. Content slides carry the deck title and the slide number at the bottom.

## Reading a deck

| Command | Result |
|---------|--------|
| `sedocs inspect deck.pptx` | Title, author, slide size and one line per slide with its words, pictures, tables and notes. Ends with 1 when it finds a problem: a slide without title, a shape beyond the slide, an empty placeholder, text below 10 pt. A slide with more than 80 words outside its tables is noted as a lot to read. |
| `sedocs text deck.pptx [-o FILE]` | The deck as plain text: `## Slide N: Title`, its text, list items with `- `, table rows with ` | `, and `Notes:`. |
| `sedocs preview deck.pptx` | A PDF and one image per slide in `.sedocs/preview` next to the deck. Needs LibreOffice with Impress, and poppler. |

These commands read any `.pptx`, not only the ones built here. `sedocs review` does not read decks.
