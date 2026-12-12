---
name: sedocs-review
description: "Trigger: review a document, rubric, checklist, grading criteria, what is missing, audit a .docx. Check a Word document against a rubric or checklist and report the gaps as actions."
license: Apache-2.0
metadata:
  author: "VicDario"
  version: "0.4.0"
---

## Activation Contract

Load when the user wants a Word document (`.docx`, built by `sedocs` or not) checked against a rubric, a checklist or a list of criteria, and a report of what is missing.

## Hard Rules

- Never change the criteria, the wording or the points the user gives. Translate them into the rubric file as they are; ask when one is unclear.
- Never award points without evidence. Quote what the document says and where (section or table number); a criterion with no evidence stays `pending`.
- Let checks decide only what a program can decide: headings, text, captions, citations, loose ends. Judge the rest by reading `sedocs text`.
- A judgment overrides a check. Use that only with evidence that the check is wrong, and say so.
- Do not edit the document to improve its score. Report the gaps; fix the document only when asked.
- Privacy: rubric and judgments files hold the user's criteria; keep them out of the repository unless the user says otherwise.

## Decision Gates

| Situation | Action |
|-----------|--------|
| User gives a rubric or checklist as text or table | Write `rubric.yaml`; read `references/rubric-format.md` |
| A criterion names something a check can find | Add `checks`; the criterion is then decided by the document |
| A criterion needs reading and judgment (clarity, consistency, scope) | No `checks`; judge it in `judgments.yaml` |
| Criterion unclear or points missing | Ask one question; do not guess a weight |
| Output must match the user's language | Set `rubric.language` to `en` or `es` |
| Result goes to a person or a pipeline | `-o report.md` for people, `--json` for tools, `--strict` to fail on gaps |

## Execution Steps

1. Build the rubric from the user's criteria, one entry each, keeping ids, order and points. Add `checks` where a check can decide.
2. Run `sedocs review DOC.docx --rubric rubric.yaml`. Read the table: every `pending` criterion needs a judgment.
3. Read the document with `sedocs text DOC.docx` and judge each pending criterion. Write `judgments.yaml` with status, quoted evidence, the action that closes the gap (`missing`) and, for `partial`, points.
4. Run `sedocs review DOC.docx --rubric rubric.yaml --judgments judgments.yaml -o report.md`. Add `--strict` when gaps must fail the run.
5. Check the report: every `missing` or `partial` criterion says what lacks; no `pending` is left unless the user wanted it.
6. Turn the gaps into actions, one per criterion, in the order of the points at stake.

## Output Contract

Return: total points of the possible, the count of each status, the gaps as actions (criterion id, what to add and where), the criteria that stay pending and why, the paths of the rubric, judgments and report, and every assumption made when translating the criteria.

## References

- `references/rubric-format.md` — rubric and judgments files, every check kind with an example, how to judge and how to report.
