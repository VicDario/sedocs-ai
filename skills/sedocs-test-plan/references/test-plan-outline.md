# Test plan outline

A test plan says what will be tested, how, by whom and when, and which test cases are run. These are the sections in a typical order; drop one that has nothing to say rather than filling it.

| Section | What it says |
| --- | --- |
| Introduction | Purpose of the plan and the system it covers. |
| Scope: items under test | What is tested; the requirements and use cases, often as tables built from the model. |
| Scope: items not under test | What is left out and why. |
| Approach | Levels (unit, integration, system, acceptance), types (functional, performance, security, usability), how test cases are derived, and the tools. |
| Entry and exit criteria | When testing may start and when it may stop. |
| Environment | Where the tests run and which data they use. |
| Roles | Who writes, runs and reviews the tests. |
| Schedule | Activities and when they happen. |
| Risks | What could disturb the testing and how it is reduced. |
| Test cases | The summary table and the cards. |
| Traceability | Which test cases cover each requirement and each use case. |

Write the prose from what the user tells you. Do not invent dates, names, tools or criteria: ask, or mark them as assumptions to confirm.

## Document spec

Save it next to the model, for example as `test-plan.yaml`, and build it with `sedocs build test-plan.yaml -o test-plan.docx`.

```yaml
document:
  title: Test Plan
  responsible:
    - {name: Jane Doe, role: QA lead}
  date: 2026-03-16
  version: "1.0"
  status: Draft

model: project.yaml

sections:
  - heading: Introduction
    content:
      - This plan describes how the system is tested before its first release.
  - heading: Scope
    sections:
      - heading: Items under test
        content:
          - requirements_table: {kind: functional, title: Functional requirements under test}
      - heading: Items not under test
        content:
          - bullets:
              - The delivery of the external email service.
  - heading: Approach
    content:
      - Test cases are derived from the use cases and the requirements of the model.
      - test_case_table: Summary of the test cases
  - heading: Entry and exit criteria
    content:
      - bullets:
          - "Entry: the build passes the automated tests."
          - "Exit: every test case of priority High has passed."
  - heading: Environment
    content:
      - Tests run on a copy of the system with invented data.
  - heading: Roles and schedule
    content:
      - table:
          title: Roles in the test effort
          columns: [Role, Person, Responsibility]
          rows:
            - [QA lead, Jane Doe, Runs the tests and reports the results]
  - heading: Risks
    content:
      - table:
          title: Risks of the test effort
          columns: [Risk, Mitigation]
          rows:
            - [The simulator hides a real delivery problem., Run one test with the real service.]
  - heading: Test cases
    content:
      - test_case_cards: {module: M1}
  - heading: Traceability
    content:
      - test_coverage_table: Test cases that cover each requirement
      - test_coverage_table: {scope: use_cases, title: Test cases of each use case}
```

`sections` nest up to three levels, and `table` needs a `title`, `columns` and `rows`. See the skill `sedocs-document` for the rest of the spec, and `examples/harbor-clinic/test-plan.yaml` for a complete plan.
