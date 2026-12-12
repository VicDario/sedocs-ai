---
name: sedocs-test-plan
description: "Trigger: test plan, test case, test cases, test coverage, requirement-to-test traceability, QA plan, acceptance tests. Derive test cases from the project model and write them into a test plan document."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.4.0"
---

## Activation Contract

Load to plan how a system is tested in a project that has a `project.yaml` model: derive test cases from its use cases and requirements, keep them in the model under `test_cases`, and write the test plan document with the summary, the cards and the coverage tables.

## Hard Rules

- Edit the model, never the document: test cases are entries of `test_cases`; the tables and cards of the document are built from them.
- Derive, never invent. Each test case traces to a use case or to requirements of the model, and takes names, data and expected results from the use case text and the user's material. Mark an assumption as one.
- Write steps as actions a tester performs and expected results as observable facts. A vague result ("works correctly") is not a result.
- Cover every use case and every requirement, functional and non-functional. A gap is a warning of `sedocs check`: close it with a test case or report it with its reason.
- Cover more than the main flow: each alternative flow, each exception and each unmet precondition of a use case gets a test case.
- Never record a status other than `not_run` unless the user reports a result.
- `sedocs check` must end with 0 errors before building. Quote a step that contains a colon.

## Decision Gates

| Situation | Action |
|-----------|--------|
| Test cases from a use case | One for the main flow, one per alternative flow, one per exception; read `references/test-cases.md` |
| Test case for a non-functional requirement | Give it a measurable expected result; set `type` (performance, security, usability) |
| Requirement without a use case | Name it in `requirements` and leave out `use_case` |
| `sedocs check` warns `untested-requirement` or `untested-use-case` | Add the test case, or tell the user why none applies |
| The user wants a test plan document | Follow `references/test-plan-outline.md`; load skill `sedocs-document` for the spec format |
| The user wants a table of results | Update `status` in the model and build again |
| A cell or card reads badly | Shorten the step text; split a long case into two |

## Execution Steps

1. Read the model: use cases with their flows, and every requirement.
2. Derive the test cases and add them under `test_cases` with unique ids.
3. Run `sedocs check <model>`; fix every error and resolve or report each warning.
4. Write the document spec from `references/test-plan-outline.md`: prose sections, then `test_case_table`, `test_case_cards` and `test_coverage_table`.
5. Build: `sedocs build <spec> -o <file>.docx`. Run `sedocs inspect <file>.docx`; with the preview of `sedocs preview <file>.docx`, open the pages of a card and of the coverage table.
6. Check that no step is cut off and that every requirement shows at least one test case in the coverage table.

## Output Contract

Return: test cases added (id, name, what each covers), the `sedocs check` summary line, the path of the document built, remaining warnings with their reasons, and every assumption made about data or expected results.

## References

- `references/test-cases.md` — the `test_cases` format, the rules checked, the four blocks and how to derive test cases.
- `references/test-plan-outline.md` — sections of a test plan and a complete document spec.
