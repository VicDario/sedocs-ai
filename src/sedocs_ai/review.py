"""Review a Word document against a rubric and read it back as plain text."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import docx
import yaml
from docx.oxml.ns import qn

from . import i18n
from .docinfo import DocumentError, inspect_docx, open_docx, reading
from .yamlfile import parse, why_unreadable

HEADING = re.compile(r"(Heading|Ttulo|Titre|berschrift)\s?(\d)")


class ReviewError(Exception):
    """A wrong input of the review: a file, a rubric, a judgment or a document."""


# ---------------------------------------------------------------------------------------------- the document
def _open(path) -> docx.document.Document:
    target = Path(str(path))
    if target.suffix.lower() != ".docx":
        raise ReviewError(f"{target} is not a Word document: the file must end in .docx")
    try:
        return open_docx(target)
    except DocumentError as exc:
        raise ReviewError(str(exc)) from exc


def _plain(paragraph) -> str:
    parts = []
    for node in paragraph.iter():
        if node.tag == qn("w:t"):
            parts.append(node.text or "")
        elif node.tag == qn("w:tab"):
            parts.append(" ")
        elif node.tag in (qn("w:br"), qn("w:cr")):
            parts.append(" ")
    return "".join(parts).strip()


def _style(paragraph) -> str:
    properties = paragraph.find(qn("w:pPr"))
    style = properties.find(qn("w:pStyle")) if properties is not None else None
    return (style.get(qn("w:val")) or "") if style is not None else ""


def _blocks(doc) -> list[tuple[str, str, int]]:
    """The body as (kind, text, level) in reading order; kind is heading, item, paragraph or row."""
    blocks: list[tuple[str, str, int]] = []

    def walk(container) -> None:
        for element in container:
            if element.tag == qn("w:p"):
                text = _plain(element)
                if not text:
                    continue
                style = _style(element)
                match = HEADING.fullmatch(style)
                if match:
                    blocks.append(("heading", text, int(match.group(2))))
                elif style.startswith("List"):
                    blocks.append(("item", text, 0))
                else:
                    blocks.append(("paragraph", text, 0))
            elif element.tag == qn("w:tbl"):
                for row in element.findall(qn("w:tr")):
                    cells = [" ".join(t for t in (_plain(p) for p in cell.findall(qn("w:p"))) if t)
                             for cell in row.findall(qn("w:tc"))]
                    blocks.append(("row", " | ".join(cells), 0))
            elif element.tag == qn("w:sdt"):        # bibliography blocks sit inside a content control
                content = element.find(qn("w:sdtContent"))
                if content is not None:
                    walk(content)

    walk(doc.element.body)
    return blocks


TABLE_WORDS = {"table", "tabla", "cuadro"}
FIGURE_WORDS = {"figure", "figura", "fig.", "ilustracion"}
TYPED_CAPTION = re.compile(r"(table|tabla|cuadro|figure|figura|fig\.|ilustracion)\s*(\d+)(?:$|\s*(?:\.(?!\d)|[:\-\u2013\u2014])\s*\S)")


def _typed_captions(doc) -> list[dict]:
    """Paragraphs of the body that are captions typed by hand: no SEQ field, 'Table 2: text', at most 200 characters."""
    found: list[dict] = []

    def walk(container) -> None:
        for element in container:
            if element.tag == qn("w:sdt"):
                content = element.find(qn("w:sdtContent"))
                if content is not None:
                    walk(content)
            elif element.tag == qn("w:p"):
                style = _style(element)
                text = _plain(element)
                if not text or len(text) > 200 or HEADING.fullmatch(style) or style.startswith("List"):
                    continue
                if any("SEQ" in (i.text or "") for i in element.iter(qn("w:instrText"))):
                    continue
                match = TYPED_CAPTION.match(fold(text))
                if match:
                    found.append({"label": match.group(1), "text": text})

    walk(doc.element.body)
    return found


def document_text(docx_path) -> str:
    """The document as plain text in reading order: Markdown headings, list items, rows with cells split by ' | '."""
    document = _open(docx_path)
    try:
        with reading(docx_path, "a Word document"):
            blocks = _blocks(document)
    except DocumentError as exc:
        raise ReviewError(str(exc)) from exc
    lines: list[str] = []
    previous = ""
    for kind, text, level in blocks:
        if kind == "heading":
            if lines:
                lines.append("")
            lines.append("#" * level + " " + text)
        elif kind == "item":
            lines.append("- " + text)
        else:
            if previous == "row" and kind != "row":
                lines.append("")
            lines.append(text)
        previous = kind
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------- rubric and judgments
CHECK_KINDS = ("heading", "text", "figures", "tables", "citations", "sources", "no_problems")
COUNT_KINDS = ("figures", "tables", "citations", "sources")
STATUSES = ("met", "partial", "missing", "pending")


def _read_yaml(path, what: str):
    target = Path(str(path))
    if not target.is_file():
        raise ReviewError(f"{what} file not found: {target}")
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReviewError(f"cannot read the {what} file {target}: {why_unreadable(exc)}") from exc
    try:
        return parse(text)
    except yaml.YAMLError as exc:
        raise ReviewError(f"{what} file {target} is not valid YAML") from exc


MAX_POINTS = 1000000        # a larger value is a mistake, and one too large for a float cannot be printed


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float("inf")


def _text(value) -> str | None:
    """A non-empty text, or None when the value is not one."""
    return value.strip() if isinstance(value, str) and value.strip() else None


def _check(raw, where: str) -> dict:
    if not isinstance(raw, dict):
        raise ReviewError(f"{where}: a check is a mapping such as {{heading: Scope}}, not {type(raw).__name__}")
    kinds = [key for key in raw if key in CHECK_KINDS]
    unknown = [str(key) for key in raw if key not in CHECK_KINDS and key != "caption"]
    if unknown or len(kinds) != 1:
        found = ", ".join(unknown + kinds) or "nothing"
        raise ReviewError(f"{where}: a check has exactly one kind of {', '.join(CHECK_KINDS)}; found {found}")
    kind, value = kinds[0], raw[kinds[0]]
    check = {kind: value}
    if "caption" in raw:
        if kind not in ("figures", "tables"):
            raise ReviewError(f"{where}: 'caption' only goes with 'figures' or 'tables'")
        if _text(raw["caption"]) is None:
            raise ReviewError(f"{where}: 'caption' is a non-empty text")
        check["caption"] = raw["caption"].strip()
    if kind in ("heading", "text"):
        if _text(value) is None:
            raise ReviewError(f"{where}: '{kind}' is a non-empty text (quote it in YAML when it is a number)")
        check[kind] = value.strip()
    elif kind in COUNT_KINDS:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ReviewError(f"{where}: '{kind}' is a whole number of at least 0")
    elif value is not True:
        raise ReviewError(f"{where}: 'no_problems' is true or the check is left out")
    return check


def _normalise_rubric(raw, source: str) -> dict:
    if not isinstance(raw, dict):
        raise ReviewError(f"rubric {source}: it must be a mapping with 'rubric' and 'criteria'")
    unknown = [str(key) for key in raw if key not in ("rubric", "criteria")]
    if unknown:
        raise ReviewError(f"rubric {source}: unknown key(s) {', '.join(unknown)} (known: rubric, criteria)")
    head = raw.get("rubric")
    if head is None:
        head = {}
    if not isinstance(head, dict):
        raise ReviewError(f"rubric {source}: 'rubric' is a mapping with 'name' and 'language'")
    unknown = [str(key) for key in head if key not in ("name", "language")]
    if unknown:
        raise ReviewError(f"rubric {source}: unknown key(s) {', '.join(unknown)} under 'rubric' (known: name, language)")
    name = head.get("name")
    if name is None:
        name = Path(source).stem
    if _text(name) is None:
        raise ReviewError(f"rubric {source}: 'rubric.name' is a non-empty text")
    try:
        lang = i18n.language(head.get("language")) if not isinstance(head.get("language"), (dict, list)) else None
    except ValueError as exc:
        raise ReviewError(f"rubric {source}: 'rubric.language' is en or es, found {head.get('language')!r}") from exc
    if lang is None:
        raise ReviewError(f"rubric {source}: 'rubric.language' is a code such as en or es")
    criteria = raw.get("criteria")
    if not isinstance(criteria, list) or not criteria:
        raise ReviewError(f"rubric {source}: 'criteria' is a non-empty list of {{id, name, description, points, checks}}")
    result, seen = [], set()
    for index, item in enumerate(criteria, 1):
        if not isinstance(item, dict):
            raise ReviewError(f"rubric {source}: criterion {index} is not a mapping")
        identifier = item.get("id")
        if isinstance(identifier, bool) or not isinstance(identifier, (str, int)) or not str(identifier).strip():
            raise ReviewError(f"rubric {source}: criterion {index} needs an 'id'")
        identifier = str(identifier).strip()
        where = f"rubric {source}, criterion '{identifier}'"
        unknown = [str(key) for key in item if key not in ("id", "name", "description", "points", "checks")]
        if unknown:
            raise ReviewError(f"{where}: unknown key(s) {', '.join(unknown)} (known: id, name, description, points, checks)")
        if identifier in seen:
            raise ReviewError(f"{where}: the id is used more than once")
        seen.add(identifier)
        if _text(item.get("name")) is None:
            raise ReviewError(f"{where}: 'name' is required")
        points = 1 if item.get("points") is None else item["points"]
        if isinstance(points, (int, float)) and not isinstance(points, bool) and points > MAX_POINTS:
            raise ReviewError(f"{where}: 'points' is at most {MAX_POINTS}")
        if not _number(points) or points < 0:
            raise ReviewError(f"{where}: 'points' is a number of at least 0")
        description = item.get("description")
        if description is not None and not isinstance(description, str):
            raise ReviewError(f"{where}: 'description' is a text")
        checks = item.get("checks")
        if checks is None:
            checks = []
        if not isinstance(checks, list):
            raise ReviewError(f"{where}: 'checks' is a list")
        result.append({"id": identifier, "name": item["name"].strip(), "description": (description or "").strip(),
                       "points": points, "checks": [_check(check, where) for check in checks]})
    return {"rubric": {"name": name.strip(), "language": lang}, "criteria": result}


def load_rubric(path) -> dict:
    """Read and validate a rubric file; every wrong input is a ReviewError."""
    return _normalise_rubric(_read_yaml(path, "rubric"), str(path))


def _normalise_judgments(raw, source: str) -> dict:
    if not isinstance(raw, dict):
        raise ReviewError(f"judgments {source}: it must be a mapping from criterion id to {{status, evidence, points}}")
    result = {}
    for key, item in raw.items():
        if isinstance(key, bool) or not isinstance(key, (str, int)) or not str(key).strip():
            raise ReviewError(f"judgments {source}: a criterion id is a text")
        identifier = str(key).strip()
        where = f"judgments {source}, criterion '{identifier}'"
        if identifier in result:
            raise ReviewError(f"{where}: the id is written more than once")
        if not isinstance(item, dict):
            raise ReviewError(f"{where}: a judgment is a mapping with 'status', 'evidence' and optionally 'points'")
        unknown = [str(k) for k in item if k not in ("status", "evidence", "points", "missing")]
        if unknown:
            raise ReviewError(f"{where}: unknown key(s) {', '.join(unknown)} (known: status, evidence, points, missing)")
        if item.get("status") not in ("met", "partial", "missing"):
            raise ReviewError(f"{where}: 'status' is met, partial or missing")
        if _text(item.get("evidence")) is None:
            raise ReviewError(f"{where}: 'evidence' is required: quote what the document says and where")
        points = item.get("points")
        if points is not None and item["status"] != "partial":
            raise ReviewError(f"{where}: 'points' goes only with a partial judgment; "
                              f"a {item['status']} one gets {'all' if item['status'] == 'met' else 'none'} of the points")
        if points is not None and (not _number(points) or points < 0):
            raise ReviewError(f"{where}: 'points' is a number of at least 0")
        lacking = item.get("missing")
        if item["status"] == "met" and lacking is not None:
            raise ReviewError(f"{where}: 'missing' does not go with a met judgment: nothing is lacking")
        if item["status"] != "met" and _text(lacking) is None:
            raise ReviewError(f"{where}: 'missing' is required for a {item['status']} judgment: "
                              "say what the document lacks, written as an action")
        result[identifier] = {"status": item["status"], "evidence": item["evidence"].strip(), "points": points,
                              "missing": lacking.strip() if lacking is not None else None}
    return result


def load_judgments(path) -> dict:
    """Read and validate a judgments file; every wrong input is a ReviewError."""
    return _normalise_judgments(_read_yaml(path, "judgments"), str(path))


# ---------------------------------------------------------------------------------------------- automatic checks
def fold(text: str) -> str:
    """Compare form of a text: no accents, no case, single spaces."""
    stripped = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())


def _noun(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else plural or singular + 's'}"


class _Facts:
    """What the automatic checks read from one document, read once."""

    def __init__(self, path):
        document = _open(path)
        try:
            self.info = inspect_docx(path)
            with reading(path, "a Word document"):
                self.typed = _typed_captions(document)
                blocks = _blocks(document)
        except DocumentError as exc:
            raise ReviewError(str(exc)) from exc
        self.plain = fold("\n".join(text for _, text, _ in blocks))
        self.name = Path(str(path)).name


def _run_check(check: dict, facts: _Facts) -> tuple[bool, str]:
    """Whether one check holds, and what was found, in one sentence."""
    info = facts.info
    kind = next(key for key in CHECK_KINDS if key in check)
    value = check[kind]
    if kind == "heading":
        wanted = fold(value)
        for _, text in info["headings"]:
            if wanted in fold(text):
                return True, f"heading '{text}' found"
        return False, f"no heading contains '{value}'"
    if kind == "text":
        found = fold(value) in facts.plain
        return found, f"text '{value}' {'found' if found else 'not found'}"
    if kind in ("figures", "tables"):
        singular = kind[:-1]
        labels = TABLE_WORDS if kind == "tables" else FIGURE_WORDS
        narrowed = fold(check["caption"]) if "caption" in check else None

        def counts(captions) -> int:
            return sum(1 for caption in captions if fold(caption["label"]).rstrip("0123456789 ") in labels
                       and (narrowed is None or narrowed in fold(caption["text"])))
        by_hand = counts(facts.typed)
        count = counts(info["captions"]) + by_hand
        counted = _noun(count, f"{singular} caption")
        if narrowed is not None:
            counted += f" containing '{check['caption']}'"
        typed = f" ({by_hand} typed by hand)" if by_hand else ""
        return count >= value, f"{counted} found{typed}, at least {value} needed"
    if kind == "citations":
        cited = info["cited"]
        listed = f" ({', '.join(cited)})" if cited else ""
        return len(cited) >= value, f"{_noun(len(cited), 'source')} cited{listed}, at least {value} needed"
    if kind == "sources":
        count = len(info["sources"])
        return count >= value, f"{_noun(count, 'source')} in the reference list, at least {value} needed"
    problems = info["problems"]
    if not problems:
        return True, "no loose ends found"
    return False, f"{_noun(len(problems), 'loose end')}: " + "; ".join(problems)


def _automatic(criterion: dict, facts: _Facts) -> dict | None:
    """Status, points and evidence a criterion earns from its checks; None when it has no checks."""
    if not criterion["checks"]:
        return None
    outcomes = [_run_check(check, facts) for check in criterion["checks"]]
    held = all(ok for ok, _ in outcomes)
    return {"status": "met" if held else "missing", "points": criterion["points"] if held else 0,
            "evidence": "; ".join(text for _, text in outcomes), "missing": [text for ok, text in outcomes if not ok]}


def _judged(judgment: dict, criterion: dict) -> dict:
    """The outcome a judgment gives: all points, none, or the points it names (half when it names none)."""
    status, given = judgment["status"], judgment["points"]
    if given is not None and given > criterion["points"]:
        raise ReviewError(f"judgments, criterion '{criterion['id']}': 'points' lies between 0 and {criterion['points']:g}")
    points = {"met": criterion["points"], "missing": 0}.get(status)
    if points is None:
        points = criterion["points"] / 2 if given is None else given
    return {"status": status, "points": points, "evidence": judgment["evidence"],
            "missing": [] if status == "met" else [judgment["missing"]]}


def review_document(docx_path, rubric, judgments=None) -> dict:
    """Review a document against a rubric (as returned by load_rubric) and the judgments of the criteria no check decides."""
    rubric = _normalise_rubric(rubric, "given")
    judgments = _normalise_judgments(judgments, "given") if judgments is not None else {}
    unknown = [key for key in judgments if key not in {c["id"] for c in rubric["criteria"]}]
    if unknown:
        raise ReviewError(f"judgments, criterion '{unknown[0]}': it is not a criterion of the rubric")
    facts = _Facts(docx_path)
    results = []
    for criterion in rubric["criteria"]:
        outcome = (_judged(judgments[criterion["id"]], criterion) if criterion["id"] in judgments
                   else _automatic(criterion, facts)
                   or {"status": "pending", "points": 0, "evidence": "waiting for a judgment", "missing": []})
        results.append({"id": criterion["id"], "name": criterion["name"], "status": outcome["status"],
                        "description": criterion["description"], "points": outcome["points"], "possible": criterion["points"],
                        "evidence": outcome["evidence"], "missing": outcome["missing"]})
    counts = {status: sum(r["status"] == status for r in results) for status in STATUSES}
    return {"rubric": rubric["rubric"]["name"], "language": rubric["rubric"]["language"], "document": facts.name,
            "awarded": sum(r["points"] for r in results), "possible": sum(r["possible"] for r in results),
            "counts": counts, "criteria": results}


# ---------------------------------------------------------------------------------------------- the report
REPORT = {
    "en": {"title": "Review", "rubric": "Rubric", "document": "Document", "total": "Total", "of": "of",
           "point": "point", "points": "points", "criteria": "Criteria", "id": "ID", "criterion": "Criterion",
           "status": "Status", "points_col": "Points", "evidence": "Evidence", "missing_title": "What is missing",
           "nothing": "Nothing is missing.", "pending_title": "Pending judgment",
           "met": "Met", "partial": "Partial", "missing": "Missing", "pending": "Pending",
           "met_n": "met", "partial_n": "partial", "missing_n": "missing", "pending_n": "pending"},
    "es": {"title": "Revisión", "rubric": "Rúbrica", "document": "Documento", "total": "Total", "of": "de",
           "point": "punto", "points": "puntos", "criteria": "Criterios", "id": "ID", "criterion": "Criterio",
           "status": "Estado", "points_col": "Puntos", "evidence": "Evidencia", "missing_title": "Qué falta",
           "nothing": "No falta nada.", "pending_title": "Pendiente de juicio",
           "met": "Cumplido", "partial": "Parcial", "missing": "Faltante", "pending": "Pendiente",
           "met_n": "cumplidos", "partial_n": "parciales", "missing_n": "faltantes", "pending_n": "pendientes"},
}
# The labels of the report follow the language of the rubric. Evidence is written once, in English, by the checks.
STATUS_SINGULAR = {"en": {"met": "met", "partial": "partial", "missing": "missing", "pending": "pending"},
                   "es": {"met": "cumplido", "partial": "parcial", "missing": "faltante", "pending": "pendiente"}}


def _points(value) -> str:
    return f"{value:g}"


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def render_markdown(result) -> str:
    """The report of review_document as Markdown, in the language of the rubric."""
    words = REPORT[result["language"]]
    singular = STATUS_SINGULAR[result["language"]]

    def unit(value) -> str:
        return words["point"] if value == 1 else words["points"]

    counts = result["counts"]
    tally = ", ".join(f"{words[status + '_n']} {counts[status]}" for status in STATUSES)
    lines = [f"# {words['title']}: {result['rubric']}", "",
             f"- {words['rubric']}: {result['rubric']}", f"- {words['document']}: {result['document']}",
             f"- {words['total']}: {_points(result['awarded'])} {words['of']} {_points(result['possible'])} "
             f"{unit(result['possible'])} ({tally})", "",
             f"## {words['criteria']}", "",
             f"| {words['id']} | {words['criterion']} | {words['status']} | {words['points_col']} "
             f"| {words['evidence']} |", "| --- | --- | --- | --- | --- |"]
    for item in result["criteria"]:
        lines.append(f"| {_cell(item['id'])} | {_cell(item['name'])} | {words[item['status']]} | "
                     f"{_points(item['points'])} / {_points(item['possible'])} | {_cell(item['evidence'])} |")
    lines += ["", f"## {words['missing_title']}", ""]
    lacking = [item for item in result["criteria"] if item["status"] in ("missing", "partial")]
    if not lacking:
        lines.append(words["nothing"])
    for item in lacking:
        lines.append(f"- {item['id']} {item['name']} ({singular[item['status']]}, {_points(item['points'])} {words['of']} "
                     f"{_points(item['possible'])} {unit(item['possible'])}): {'; '.join(item['missing'])}")
    pending = [item for item in result["criteria"] if item["status"] == "pending"]
    if pending:
        lines += ["", f"## {words['pending_title']}", ""]
        for item in pending:
            line = f"- {item['id']} {item['name']} ({_points(item['possible'])} {unit(item['possible'])})"
            lines.append(line + (f": {item['description']}" if item["description"] else ""))
    return "\n".join(lines) + "\n"
