# Test cases

Test cases live in the project model under `test_cases`, next to the use cases and requirements they verify. The document blocks read them; nothing is copied by hand.

## Format

```yaml
test_cases:
  - id: TC-01
    name: Book an appointment in a free slot
    use_case: UC-1.01
    requirements: [FR-01]
    level: system
    priority: high
    preconditions:
      - The receptionist is signed in.
    data:
      - "Pet: Luna"
    steps:
      - action: Search for the pet Luna by name.
        expected: The system shows Luna and the free slots of the week.
      - Confirm the booking.
    expected: The appointment is stored and the owner receives a confirmation.
```

| Key | Meaning |
| --- | --- |
| `id`, `name` | Required. The id is unique among test cases. |
| `use_case` | Optional. Id of a use case of the model. |
| `requirements` | Optional list of requirement ids, functional or non-functional. |
| `level` | `unit`, `integration`, `system` or `acceptance`. Default `system`. |
| `type` | Free text, for example `functional`, `performance`, `security`, `usability`. Default `functional`. |
| `priority` | `high`, `medium` or `low`. Default `medium`. |
| `preconditions`, `data` | Lists of text: the state required before the test and the data it uses. |
| `steps` | Required, at least one. A step is text or `{action, expected}`; `action` is required in the mapping form. |
| `expected` | The overall expected result. Required unless every step has its own `expected`. |
| `status` | `not_run`, `passed`, `failed` or `blocked`. Default `not_run`. |

A step that contains a colon must be quoted, or YAML reads it as a mapping.

A test case covers the requirements it lists and the requirements of its use case.

## What `sedocs check` verifies

Errors:
- a missing `id` or `name` (`missing-field`) and duplicate ids (`duplicate-id`);
- a `use_case` or a requirement that is not defined (`unknown-use-case`, `unknown-requirement`);
- a `level`, `priority` or `status` outside its list (`invalid-value`);
- no steps, or a step without `action` (`test-no-steps`);
- no expected result anywhere (`test-no-expected`);
- an unknown key in a test case or in a step (`unknown-key`).

Warnings, only when the model has at least one test case:
- a test case with neither `use_case` nor `requirements` (`untraced-test-case`);
- a requirement that no test case covers (`untested-requirement`);
- a use case that no test case names (`untested-use-case`).

## Document blocks

Each block goes in the `content` of a section of a document spec whose `model:` is the project model.

- `test_case_table`: one summary table, a row per test case with id, name, what it covers, level and priority. Value: a title, or `{title, source, use_case, module, level, priority}`; the last four keep only the matching test cases.
- `test_case_card`: one captioned table for one test case, with a row for each field that has content. Steps are numbered; a step with its own expected result is followed by a line starting with "Expected result". Value: an id, or `{id, title, source}`.
- `test_case_cards`: one card per test case. Value: nothing, the id of a use case (only its test cases), or `{use_case, module, level, priority, source}`.
- `test_coverage_table`: traceability. Value: a title, or `{title, source, scope}`. `scope: requirements` (default) has a row per requirement, functional then non-functional, with the test cases that cover it; `scope: use_cases` has a row per use case with the test cases that name it. A requirement without test cases shows a dash.

A wrong reference or option stops the build with a message that names the section and the block, and no file is written. A filter that selects no test case writes no table and adds a warning to the build report.

## Deriving test cases

From a use case:
1. Main flow: one test case that follows it from the preconditions to the postconditions. Its steps are the flow steps, its expected results the system responses.
2. Each alternative flow: one test case that starts the flow where it branches off and checks where it ends.
3. Each exception: one test case that provokes the failure and checks the message and that nothing was stored by mistake.
4. Each precondition that can fail: one test case that attempts the use case without it and expects a refusal.
5. Business rules named by the requirements: one test case for the rule being obeyed and one for it being broken.

From a non-functional requirement: turn its statement into a measurable check. State the load, the role or the task, and the limit that must hold (a time, a count, a permission). Use `type` to say which kind it is and leave out `use_case` when no use case owns it.

Pick the `level` by what is exercised: one unit of code (`unit`), several parts together (`integration`), the whole system through its interface (`system`), the users' acceptance of it (`acceptance`). Give `high` priority to the paths whose failure stops the business.
