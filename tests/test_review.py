"""Review of a document against a rubric (`sedocs review`) and the plain text of a document (`sedocs text`)."""
import copy
import json
import random
import struct
import zlib

import docx
import pytest
import yaml

from sedocs_ai import review
from sedocs_ai.cli import main
from sedocs_ai.docinfo import inspect_docx
from sedocs_ai.document import build_document
from sedocs_ai.review import ReviewError

SOURCES = [{"id": "cockburn", "type": "book", "authors": [{"family": "Cockburn", "given": "Alistair"}], "year": 2001,
            "title": "Writing effective use cases", "publisher": "Addison-Wesley"},
           {"id": "omg", "type": "standard", "organization": "Object Management Group", "year": 2017,
            "title": "OMG Unified Modeling Language", "number": "Version 2.5.1", "url": "https://www.omg.org/spec/UML/2.5.1"}]


def png(path):
    """A 1x1 PNG, so a figure needs no SVG converter."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    raw = b"\x00\xff\xff\xff"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def make(tmp_path, sections, sources=(), name="doc", lang="en"):
    """Build a document from a small spec and return its path."""
    png(tmp_path / "pic.png")
    spec = {"document": {"title": "Specification", "project": "Appointment System", "date": "2026-03-02",
                         "responsible": ["Jane Doe"], "language": lang},
            "sources": list(sources), "sections": sections}
    path = tmp_path / f"{name}.yaml"
    path.write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return build_document(path, tmp_path / f"{name}.docx").output


def table(title, rows=(("a", "b"),)):
    return {"table": {"title": title, "columns": ["First", "Second"], "rows": [list(r) for r in rows]}}


def figure(title):
    return {"figure": {"title": title, "path": "pic.png"}}


@pytest.fixture
def spec_doc(tmp_path):
    """A requirements-style document: headings, text, two tables, one figure, two citations and a reference list."""
    return make(tmp_path, [
        {"heading": "Introduction", "content": ["The clinic books appointments {cite:cockburn} and follows UML {cite:omg}.",
                                                {"bullets": ["Owners book online.", "Vets see the agenda."]}]},
        {"heading": "Requirements", "content": [table("Functional requirements", [("FR-01", "Book"), ("FR-02", "Cancel")]),
                                                table("Interfaces of the system"), figure("Context of the system")]},
        {"heading": "References", "content": [{"references": True}]}], SOURCES)


def rubric(*criteria, name="Checklist", language=None):
    head = {"name": name} if language is None else {"name": name, "language": language}
    return {"rubric": head, "criteria": list(criteria)}


def by_id(result):
    return {c["id"]: c for c in result["criteria"]}


def write_yaml(tmp_path, name, data):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


# ---------------------------------------------------------------- S7: sedocs text
def test_text_reads_a_document_in_order(spec_doc):
    lines = review.document_text(spec_doc).splitlines()
    plain = [line for line in lines if line]
    at = {text: plain.index(text) for text in (
        "# 1. Introduction", "- Owners book online.", "- Vets see the agenda.", "# 2. Requirements",
        "Table 1. Functional requirements.", "First | Second", "FR-01 | Book", "FR-02 | Cancel",
        "Table 2. Interfaces of the system.", "Figure 1. Context of the system.", "# 3. References")}
    assert list(at.values()) == sorted(at.values())            # reading order
    assert "The clinic books appointments (Cockburn, 2001) and follows UML (Object Management Group, 2017)." in plain
    assert "Specification" in plain[0:3]                         # the cover is part of the document


def test_text_marks_the_level_of_every_heading(tmp_path):
    path = make(tmp_path, [{"heading": "One", "sections": [{"heading": "Two", "sections": [{"heading": "Three"}]}]}])
    lines = review.document_text(path).splitlines()
    assert "# 1. One" in lines and "## 1.1 Two" in lines and "### 1.1.1 Three" in lines


def test_text_cells_of_a_row_are_separated_and_an_empty_cell_is_kept(tmp_path):
    path = make(tmp_path, [{"heading": "Data", "content": [table("Pairs", [("x", ""), ("", "y")])]}])
    lines = review.document_text(path).splitlines()
    assert "x | " in lines and " | y" in lines


def test_text_reads_a_document_not_made_by_sedocs(tmp_path):
    doc = docx.Document()
    doc.add_heading("Plain", level=1)
    doc.add_paragraph("A paragraph.")
    doc.add_paragraph("An item", style="List Bullet")
    grid = doc.add_table(rows=1, cols=2)
    grid.rows[0].cells[0].text = "left"
    grid.rows[0].cells[1].text = "right"
    path = tmp_path / "plain.docx"
    doc.save(path)
    lines = [line for line in review.document_text(path).splitlines() if line]
    assert lines == ["# Plain", "A paragraph.", "- An item", "left | right"]


def test_text_command_prints_or_writes(spec_doc, tmp_path, capsys):
    assert main(["text", str(spec_doc)]) == 0
    captured = capsys.readouterr()
    assert captured.out.rstrip("\n") == review.document_text(spec_doc).rstrip("\n") and captured.err == ""
    out = tmp_path / "sub" / "doc.txt"
    assert main(["text", str(spec_doc), "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").rstrip("\n") == review.document_text(spec_doc).rstrip("\n")
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("make_input", ["missing", "not-docx", "fake-docx", "folder"])
def test_text_wrong_input_is_one_clean_error(tmp_path, capsys, make_input):
    target = tmp_path / ("input.docx" if make_input in ("missing", "fake-docx") else "input.txt")
    if make_input == "fake-docx":
        target.write_text("not a zip", encoding="utf-8")
    elif make_input == "not-docx":
        target.write_text("plain", encoding="utf-8")
    elif make_input == "folder":
        target = tmp_path / "folder.docx"
        target.mkdir()
    out = tmp_path / "out.txt"
    assert main(["text", str(target), "-o", str(out)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and not out.exists()
    lines = captured.err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err


# ---------------------------------------------------------------- S6: the rubric file
def test_load_rubric_normalises_names_and_defaults(tmp_path):
    path = write_yaml(tmp_path, "r.yaml", {"rubric": {"name": "Spec", "language": "es"}, "criteria": [
        {"id": "C1", "name": "Has scope", "checks": [{"heading": "Scope"}]},
        {"id": 2, "name": "Judged", "description": "Reads well", "points": 2.5}]})
    loaded = review.load_rubric(path)
    assert loaded["rubric"] == {"name": "Spec", "language": "es"}
    first, second = loaded["criteria"]
    assert first == {"id": "C1", "name": "Has scope", "description": "", "points": 1, "checks": [{"heading": "Scope"}]}
    assert second == {"id": "2", "name": "Judged", "description": "Reads well", "points": 2.5, "checks": []}


def test_load_rubric_defaults_the_name_to_the_file_and_the_language_to_english(tmp_path):
    path = write_yaml(tmp_path, "my-checklist.yaml", {"criteria": [{"id": "C1", "name": "One"}]})
    assert review.load_rubric(path)["rubric"] == {"name": "my-checklist", "language": "en"}


BAD_RUBRICS = {
    "not a mapping": ["criteria"],
    "no criteria": {"rubric": {"name": "x"}},
    "criteria not a list": {"criteria": {"id": "C1", "name": "One"}},
    "empty criteria": {"criteria": []},
    "criterion not a mapping": {"criteria": ["C1"]},
    "no id": {"criteria": [{"name": "One"}]},
    "no name": {"criteria": [{"id": "C1"}]},
    "empty id": {"criteria": [{"id": " ", "name": "One"}]},
    "duplicate ids": {"criteria": [{"id": "C1", "name": "One"}, {"id": "C1", "name": "Two"}]},
    "negative points": {"criteria": [{"id": "C1", "name": "One", "points": -1}]},
    "points not a number": {"criteria": [{"id": "C1", "name": "One", "points": "many"}]},
    "points is a boolean": {"criteria": [{"id": "C1", "name": "One", "points": True}]},
    "unknown criterion key": {"criteria": [{"id": "C1", "name": "One", "check": [{"heading": "x"}]}]},
    "unknown rubric key": {"rubric": {"name": "x", "author": "me"}, "criteria": [{"id": "C1", "name": "One"}]},
    "rubric not a mapping": {"rubric": "x", "criteria": [{"id": "C1", "name": "One"}]},
    "unknown language": {"rubric": {"language": "fr"}, "criteria": [{"id": "C1", "name": "One"}]},
    "checks not a list": {"criteria": [{"id": "C1", "name": "One", "checks": {"heading": "x"}}]},
    "check not a mapping": {"criteria": [{"id": "C1", "name": "One", "checks": ["heading"]}]},
    "unknown check kind": {"criteria": [{"id": "C1", "name": "One", "checks": [{"paragraphs": 3}]}]},
    "empty check": {"criteria": [{"id": "C1", "name": "One", "checks": [{}]}]},
    "two kinds in a check": {"criteria": [{"id": "C1", "name": "One", "checks": [{"heading": "x", "text": "y"}]}]},
    "heading not text": {"criteria": [{"id": "C1", "name": "One", "checks": [{"heading": ["x"]}]}]},
    "empty text": {"criteria": [{"id": "C1", "name": "One", "checks": [{"text": ""}]}]},
    "figures not a count": {"criteria": [{"id": "C1", "name": "One", "checks": [{"figures": "two"}]}]},
    "negative count": {"criteria": [{"id": "C1", "name": "One", "checks": [{"tables": -1}]}]},
    "fractional count": {"criteria": [{"id": "C1", "name": "One", "checks": [{"citations": 1.5}]}]},
    "caption on a heading check": {"criteria": [{"id": "C1", "name": "One", "checks": [{"heading": "x", "caption": "y"}]}]},
    "caption alone": {"criteria": [{"id": "C1", "name": "One", "checks": [{"caption": "y"}]}]},
    "no_problems false": {"criteria": [{"id": "C1", "name": "One", "checks": [{"no_problems": False}]}]},
}


@pytest.mark.parametrize("data", BAD_RUBRICS.values(), ids=BAD_RUBRICS.keys())
def test_an_invalid_rubric_is_a_review_error_and_a_clean_cli_error(data, tmp_path, spec_doc, capsys):
    path = write_yaml(tmp_path, "bad.yaml", data)
    with pytest.raises(ReviewError):
        review.load_rubric(path)
    out = tmp_path / "report.md"
    assert main(["review", str(spec_doc), "--rubric", str(path), "-o", str(out)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and not out.exists()
    lines = captured.err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err


def test_unreadable_rubric_files_are_review_errors(tmp_path):
    with pytest.raises(ReviewError, match="not found"):
        review.load_rubric(tmp_path / "missing.yaml")
    broken = tmp_path / "broken.yaml"
    broken.write_text("criteria: [unclosed", encoding="utf-8")
    with pytest.raises(ReviewError, match="not valid YAML"):
        review.load_rubric(broken)
    empty = tmp_path / "empty.yaml"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ReviewError):
        review.load_rubric(empty)
    with pytest.raises(ReviewError):
        review.load_rubric(tmp_path)


def test_the_error_names_the_criterion_and_the_problem(tmp_path):
    path = write_yaml(tmp_path, "r.yaml", {"criteria": [{"id": "C1", "name": "One"},
                                                         {"id": "C2", "name": "Two", "checks": [{"paragraphs": 3}]}]})
    with pytest.raises(ReviewError) as caught:
        review.load_rubric(path)
    message = str(caught.value)
    assert "C2" in message and "paragraphs" in message and "heading" in message      # names the kinds that exist


# ---------------------------------------------------------------- S6: automatic checks
def run(doc, *criteria, judgments=None, language=None):
    return review.review_document(doc, review.load_rubric(_dump(doc.parent, rubric(*criteria, language=language))), judgments)


def _dump(folder, data):
    return write_yaml(folder, "rubric-under-test.yaml", data)


def crit(identifier, *checks, points=1, name=None):
    return {"id": identifier, "name": name or f"Criterion {identifier}", "points": points, "checks": list(checks)}


def test_a_result_carries_the_data_of_the_report(spec_doc):
    result = run(spec_doc, crit("C1", {"heading": "introduction"}, points=2), crit("C2", {"heading": "glossary"}, points=3),
                 crit("C3", points=4))
    assert result["rubric"] == "Checklist" and result["document"] == "doc.docx" and result["language"] == "en"
    assert (result["awarded"], result["possible"]) == (2, 9)
    assert result["counts"] == {"met": 1, "partial": 0, "missing": 1, "pending": 1}
    assert [c["id"] for c in result["criteria"]] == ["C1", "C2", "C3"]
    assert set(result["criteria"][0]) == {"id", "name", "description", "status", "points", "possible", "evidence", "missing"}


def test_heading_check_ignores_case_and_accents(tmp_path):
    doc = make(tmp_path, [{"heading": "Introducción y ALCANCE", "content": ["text"]}])
    found = by_id(run(doc, crit("A", {"heading": "introduccion"}), crit("B", {"heading": "alcance"}),
                      crit("C", {"heading": "Introducción Y alcance"}), crit("D", {"heading": "scope"})))
    assert [found[k]["status"] for k in "ABCD"] == ["met", "met", "met", "missing"]
    assert [found[k]["points"] for k in "ABCD"] == [1, 1, 1, 0]
    assert "1. Introducción y ALCANCE" in found["A"]["evidence"]
    assert found["D"]["evidence"] == "no heading contains 'scope'" and found["D"]["missing"] == ["no heading contains 'scope'"]
    assert found["A"]["missing"] == []


def test_text_check_reads_the_body_and_the_tables(spec_doc):
    found = by_id(run(spec_doc, crit("A", {"text": "BOOKS appointments"}), crit("B", {"text": "fr-02 | cancel"}),
                      crit("C", {"text": "telepathy"})))
    assert [found[k]["status"] for k in "ABC"] == ["met", "met", "missing"]
    assert found["A"]["evidence"] == "text 'BOOKS appointments' found"
    assert found["C"]["evidence"] == "text 'telepathy' not found"


def test_figures_and_tables_count_captions(spec_doc):
    found = by_id(run(spec_doc, crit("F1", {"figures": 1}), crit("F2", {"figures": 2}), crit("T2", {"tables": 2}),
                      crit("T3", {"tables": 3}), crit("T0", {"tables": 0})))
    assert [found[k]["status"] for k in ("F1", "F2", "T2", "T3", "T0")] == ["met", "missing", "met", "missing", "met"]
    assert found["F2"]["evidence"] == "1 figure caption found, at least 2 needed"
    assert found["T2"]["evidence"] == "2 table captions found, at least 2 needed"
    assert found["T3"]["missing"] == ["2 table captions found, at least 3 needed"]


def test_captions_can_be_narrowed_by_their_text(spec_doc):
    found = by_id(run(spec_doc, crit("A", {"tables": 1, "caption": "FUNCTIONAL"}), crit("B", {"tables": 2, "caption": "requirements"}),
                      crit("C", {"figures": 1, "caption": "context"}), crit("D", {"figures": 1, "caption": "deployment"})))
    assert [found[k]["status"] for k in "ABCD"] == ["met", "missing", "met", "missing"]
    assert found["B"]["evidence"] == "1 table caption containing 'requirements' found, at least 2 needed"
    assert found["D"]["evidence"] == "0 figure captions containing 'deployment' found, at least 1 needed"


def test_spanish_captions_count_too(tmp_path):
    doc = make(tmp_path, [{"heading": "Datos", "content": [table("Actores"), figure("Contexto")]}], lang="es")
    assert [c["label"] for c in inspect_docx(doc)["captions"]] == ["Figura", "Tabla"] or inspect_docx(doc)["captions"]
    found = by_id(run(doc, crit("T", {"tables": 1}), crit("F", {"figures": 1})))
    assert found["T"]["status"] == "met" and found["F"]["status"] == "met"


def test_citations_and_sources(spec_doc, tmp_path):
    found = by_id(run(spec_doc, crit("A", {"citations": 2}), crit("B", {"citations": 3}), crit("C", {"sources": 2}),
                      crit("D", {"sources": 3})))
    assert [found[k]["status"] for k in "ABCD"] == ["met", "missing", "met", "missing"]
    assert found["A"]["evidence"] == "2 sources cited (cockburn, omg), at least 2 needed"
    assert found["B"]["evidence"] == "2 sources cited (cockburn, omg), at least 3 needed"
    assert found["D"]["evidence"] == "2 sources in the reference list, at least 3 needed"
    bare = make(tmp_path, [{"heading": "Only", "content": ["no citations here"]}], name="bare")
    assert run(bare, crit("A", {"citations": 1}))["criteria"][0]["evidence"] == "0 sources cited, at least 1 needed"


def test_no_problems_reports_the_loose_ends(spec_doc, tmp_path):
    assert run(spec_doc, crit("A", {"no_problems": True}))["criteria"][0]["evidence"] == "no loose ends found"
    broken = docx.Document(str(spec_doc))
    broken.add_paragraph("Fill in {{owner}} later")
    path = tmp_path / "broken.docx"
    broken.save(path)
    item = run(path, crit("A", {"no_problems": True}))["criteria"][0]
    assert item["status"] == "missing" and item["points"] == 0
    assert item["evidence"] == "1 loose end: unresolved marker in: 'Fill in {{owner}} later'"
    assert item["missing"] == [item["evidence"]]


def test_all_the_checks_of_a_criterion_must_hold(spec_doc):
    item = run(spec_doc, crit("A", {"heading": "introduction"}, {"tables": 5}, {"figures": 9}, points=3))["criteria"][0]
    assert item["status"] == "missing" and item["points"] == 0 and item["possible"] == 3
    assert item["missing"] == ["2 table captions found, at least 5 needed", "1 figure caption found, at least 9 needed"]
    assert item["evidence"].startswith("heading '1. Introduction' found; 2 table captions found")
    ok = run(spec_doc, crit("A", {"heading": "introduction"}, {"tables": 2}, points=3))["criteria"][0]
    assert ok["status"] == "met" and ok["points"] == 3 and ok["missing"] == []
    assert ok["evidence"] == "heading '1. Introduction' found; 2 table captions found, at least 2 needed"


def test_a_criterion_without_checks_or_judgment_is_pending(spec_doc):
    result = run(spec_doc, crit("J", points=4, name="Reads well"))
    item = result["criteria"][0]
    assert (item["status"], item["points"], item["possible"]) == ("pending", 0, 4)
    assert item["evidence"] == "waiting for a judgment" and item["missing"] == []
    assert result["counts"]["pending"] == 1 and result["awarded"] == 0 and result["possible"] == 4


def test_zero_point_criteria_count_in_the_statuses(spec_doc):
    result = run(spec_doc, crit("A", {"heading": "introduction"}, points=0), crit("B", {"heading": "zzz"}, points=0))
    assert (result["awarded"], result["possible"]) == (0, 0)
    assert result["counts"]["met"] == 1 and result["counts"]["missing"] == 1


def test_a_document_that_is_not_there_or_not_a_document_is_a_review_error(tmp_path):
    data = review.load_rubric(_dump(tmp_path, rubric(crit("A", {"heading": "x"}))))
    with pytest.raises(ReviewError, match="not found"):
        review.review_document(tmp_path / "missing.docx", data)
    plain = tmp_path / "doc.txt"
    plain.write_text("x", encoding="utf-8")
    with pytest.raises(ReviewError, match=".docx"):
        review.review_document(plain, data)
    fake = tmp_path / "fake.docx"
    fake.write_text("x", encoding="utf-8")
    with pytest.raises(ReviewError, match="cannot be read"):
        review.review_document(fake, data)


# ---------------------------------------------------------------- S6: judgments
def judged(tmp_path, doc, data, *criteria):
    path = write_yaml(tmp_path, "judgments.yaml", data)
    return review.review_document(doc, review.load_rubric(_dump(tmp_path, rubric(*criteria))), review.load_judgments(path))


def test_a_judgment_settles_a_pending_criterion(spec_doc, tmp_path):
    result = judged(tmp_path, spec_doc, {"J1": {"status": "met", "evidence": "Section 1 states the scope"},
                                         "J2": {"status": "missing", "evidence": "No glossary section", "missing": "Add a glossary"},
                                         "J3": {"status": "partial", "evidence": "Two of four actors", "points": 1.5,
                                                "missing": "Describe the other two actors"}},
                    crit("J1", points=2), crit("J2", points=2), crit("J3", points=3))
    got = by_id(result)
    assert [(got[k]["status"], got[k]["points"]) for k in ("J1", "J2", "J3")] == [("met", 2), ("missing", 0), ("partial", 1.5)]
    assert got["J1"]["evidence"] == "Section 1 states the scope"
    assert got["J2"]["evidence"] == "No glossary section" and got["J2"]["missing"] == ["Add a glossary"]
    assert got["J3"]["evidence"] == "Two of four actors" and got["J3"]["missing"] == ["Describe the other two actors"]
    assert got["J1"]["missing"] == []
    assert (result["awarded"], result["possible"]) == (3.5, 7)
    assert result["counts"] == {"met": 1, "partial": 1, "missing": 1, "pending": 0}


def test_partial_without_points_earns_half(spec_doc, tmp_path):
    got = by_id(judged(tmp_path, spec_doc, {"J": {"status": "partial", "evidence": "Half of it", "missing": "Do the other half"}}, crit("J", points=3)))
    assert got["J"]["points"] == 1.5 and got["J"]["possible"] == 3 and got["J"]["status"] == "partial"


def test_a_judgment_overrides_the_automatic_result(spec_doc, tmp_path):
    got = by_id(judged(tmp_path, spec_doc, {"A": {"status": "missing", "evidence": "The heading is a placeholder", "missing": "Write the section"},
                                            "B": {"status": "met", "evidence": "Covered by an annex"}},
                       crit("A", {"heading": "introduction"}), crit("B", {"heading": "glossary"})))
    assert (got["A"]["status"], got["A"]["points"], got["A"]["evidence"]) == ("missing", 0, "The heading is a placeholder")
    assert (got["B"]["status"], got["B"]["points"], got["B"]["evidence"]) == ("met", 1, "Covered by an annex")


def test_criteria_without_a_judgment_keep_their_result(spec_doc, tmp_path):
    got = by_id(judged(tmp_path, spec_doc, {"A": {"status": "met", "evidence": "ok"}},
                       crit("A"), crit("B", {"heading": "introduction"}), crit("C")))
    assert [got[k]["status"] for k in "ABC"] == ["met", "met", "pending"]


def test_load_judgments_normalises(tmp_path):
    path = write_yaml(tmp_path, "j.yaml", {7: {"status": "partial", "evidence": " Seen on page 2 ", "points": 1, "missing": " Add more "}, "K": {
        "status": "met", "evidence": "ok"}})
    assert review.load_judgments(path) == {"7": {"status": "partial", "evidence": "Seen on page 2", "points": 1, "missing": "Add more"},
                                           "K": {"status": "met", "evidence": "ok", "points": None, "missing": None}}


BAD_JUDGMENTS = {
    "not a mapping": ["J1"],
    "empty file": None,
    "judgment not a mapping": {"J1": "met"},
    "no status": {"J1": {"evidence": "x"}},
    "unknown status": {"J1": {"status": "done", "evidence": "x", "missing": "y"}},
    "pending is not a judgment": {"J1": {"status": "pending", "evidence": "x", "missing": "y"}},
    "no evidence": {"J1": {"status": "met"}},
    "empty evidence": {"J1": {"status": "met", "evidence": "  "}},
    "evidence not text": {"J1": {"status": "met", "evidence": ["x"]}},
    "points not a number": {"J1": {"status": "partial", "evidence": "x", "missing": "y", "points": "half"}},
    "negative points": {"J1": {"status": "partial", "evidence": "x", "missing": "y", "points": -1}},
    "points over the criterion": {"J1": {"status": "partial", "evidence": "x", "missing": "y", "points": 3.5}},
    "unknown key": {"J1": {"status": "met", "evidence": "x", "note": "y"}},
    "partial without missing": {"J1": {"status": "partial", "evidence": "x"}},
    "missing status without missing": {"J1": {"status": "missing", "evidence": "x"}},
    "empty missing": {"J1": {"status": "missing", "evidence": "x", "missing": "  "}},
    "missing not text": {"J1": {"status": "partial", "evidence": "x", "missing": ["y"]}},
    "missing on a met judgment": {"J1": {"status": "met", "evidence": "x", "missing": "y"}},
    "unknown criterion": {"ZZ": {"status": "met", "evidence": "x"}},
}


@pytest.mark.parametrize("data", BAD_JUDGMENTS.values(), ids=BAD_JUDGMENTS.keys())
def test_an_invalid_judgment_is_a_clean_cli_error(data, tmp_path, spec_doc, capsys):
    rubric_path = _dump(tmp_path, rubric(crit("J1", points=3)))
    path = write_yaml(tmp_path, "bad-judgments.yaml", data)
    out = tmp_path / "report.md"
    assert main(["review", str(spec_doc), "--rubric", str(rubric_path), "--judgments", str(path), "-o", str(out)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and not out.exists()
    lines = captured.err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err


def test_the_judgment_error_names_the_criterion(tmp_path, spec_doc):
    rubric_data = review.load_rubric(_dump(tmp_path, rubric(crit("J1", points=3))))
    with pytest.raises(ReviewError, match="'ZZ'.*not a criterion of the rubric"):
        review.review_document(spec_doc, rubric_data, {"ZZ": {"status": "met", "evidence": "x"}})
    with pytest.raises(ReviewError, match="'J1'.*between 0 and 3"):
        review.review_document(spec_doc, rubric_data, {"J1": {"status": "partial", "evidence": "x", "missing": "y", "points": 4}})


def test_a_missing_or_broken_judgments_file_is_a_review_error(tmp_path):
    with pytest.raises(ReviewError, match="not found"):
        review.load_judgments(tmp_path / "none.yaml")
    broken = tmp_path / "broken.yaml"
    broken.write_text("J1: {status: met", encoding="utf-8")
    with pytest.raises(ReviewError, match="not valid YAML"):
        review.load_judgments(broken)


# ---------------------------------------------------------------- S6: the report and the command
@pytest.fixture
def case(tmp_path, spec_doc):
    """A rubric with one criterion of every status once judged, and its files."""
    rubric_path = _dump(tmp_path, rubric(
        crit("C1", {"heading": "introduction"}, points=2, name="Has an introduction"),
        crit("C2", {"heading": "glossary"}, points=2, name="Has a glossary"),
        crit("C3", points=4, name="Requirements are testable"),
        crit("C4", points=2, name="Actors | roles are named"),
        crit("C5", points=3, name="Scope is bounded")))
    judgments = write_yaml(tmp_path, "judgments.yaml", {
        "C3": {"status": "partial", "evidence": "FR-01 and FR-02 have criteria, FR-03 does not", "points": 3,
               "missing": "Add acceptance criteria to FR-03"}})
    return spec_doc, rubric_path, judgments


def test_the_markdown_report(case, tmp_path):
    doc, rubric_path, judgments = case
    result = review.review_document(doc, review.load_rubric(rubric_path), review.load_judgments(judgments))
    assert review.render_markdown(result) == "\n".join([
        "# Review: Checklist",
        "",
        "- Rubric: Checklist",
        "- Document: doc.docx",
        "- Total: 5 of 13 points (met 1, partial 1, missing 1, pending 2)",
        "",
        "## Criteria",
        "",
        "| ID | Criterion | Status | Points | Evidence |",
        "| --- | --- | --- | --- | --- |",
        "| C1 | Has an introduction | Met | 2 / 2 | heading '1. Introduction' found |",
        "| C2 | Has a glossary | Missing | 0 / 2 | no heading contains 'glossary' |",
        "| C3 | Requirements are testable | Partial | 3 / 4 | FR-01 and FR-02 have criteria, FR-03 does not |",
        "| C4 | Actors \\| roles are named | Pending | 0 / 2 | waiting for a judgment |",
        "| C5 | Scope is bounded | Pending | 0 / 3 | waiting for a judgment |",
        "",
        "## What is missing",
        "",
        "- C2 Has a glossary (missing, 0 of 2 points): no heading contains 'glossary'",
        "- C3 Requirements are testable (partial, 3 of 4 points): Add acceptance criteria to FR-03",
        "",
        "## Pending judgment",
        "",
        "- C4 Actors | roles are named (2 points)",
        "- C5 Scope is bounded (3 points)",
        ""])


def test_the_report_says_when_nothing_is_missing_or_pending(spec_doc, tmp_path):
    text = review.render_markdown(run(spec_doc, crit("C1", {"heading": "introduction"})))
    assert "## What is missing\n\nNothing is missing.\n" in text and "Pending judgment" not in text


def test_pending_criteria_show_their_description(spec_doc, tmp_path):
    data = rubric({"id": "J", "name": "Reads well", "description": "Short sentences, one idea each", "points": 2})
    text = review.render_markdown(review.review_document(spec_doc, review.load_rubric(_dump(tmp_path, data))))
    assert "- J Reads well (2 points): Short sentences, one idea each" in text


def test_the_spanish_report(case, tmp_path):
    doc, rubric_path, judgments = case
    data = review.load_rubric(rubric_path)
    data["rubric"]["language"] = "es"
    text = review.render_markdown(review.review_document(doc, data, review.load_judgments(judgments)))
    assert text.splitlines()[:5] == ["# Revisión: Checklist", "", "- Rúbrica: Checklist", "- Documento: doc.docx",
                                     "- Total: 5 de 13 puntos (cumplidos 1, parciales 1, faltantes 1, pendientes 2)"]
    assert "| ID | Criterio | Estado | Puntos | Evidencia |" in text
    assert "| C1 | Has an introduction | Cumplido | 2 / 2 |" in text
    assert "| C3 | Requirements are testable | Parcial | 3 / 4 |" in text
    assert "| C2 | Has a glossary | Faltante | 0 / 2 |" in text
    assert "| C4 | Actors \\| roles are named | Pendiente | 0 / 2 |" in text
    assert "## Qué falta" in text and "(faltante, 0 de 2 puntos)" in text and "(parcial, 3 de 4 puntos)" in text
    assert "## Pendiente de juicio" in text and "- C5 Scope is bounded (3 puntos)" in text
    assert "What is missing" not in text and "Pending" not in text
    clean = review.render_markdown(run(doc, crit("C1", {"heading": "introduction"}), language="es"))
    assert "## Qué falta\n\nNo falta nada.\n" in clean


def test_review_prints_the_report_and_exits_zero(case, capsys):
    doc, rubric_path, judgments = case
    assert main(["review", str(doc), "--rubric", str(rubric_path), "--judgments", str(judgments)]) == 0
    captured = capsys.readouterr()
    expected = review.render_markdown(review.review_document(
        doc, review.load_rubric(rubric_path), review.load_judgments(judgments)))
    assert captured.out == expected and captured.err == ""


def test_review_without_judgments_leaves_those_criteria_pending(case, capsys):
    doc, rubric_path, _ = case
    assert main(["review", str(doc), "--rubric", str(rubric_path)]) == 0
    out = capsys.readouterr().out
    assert "- Total: 2 of 13 points (met 1, partial 0, missing 1, pending 3)" in out and "| C3 | Requirements are testable | Pending" in out


def test_review_writes_the_report_to_a_file(case, tmp_path, capsys):
    doc, rubric_path, judgments = case
    out = tmp_path / "reports" / "report.md"
    assert main(["review", str(doc), "--rubric", str(rubric_path), "--judgments", str(judgments), "-o", str(out)]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"wrote {out}\n" and captured.err == ""
    assert out.read_text(encoding="utf-8").startswith("# Review: Checklist\n") and "| C1 |" in out.read_text(encoding="utf-8")


def test_review_json_has_the_data_of_the_report(case, tmp_path, capsys):
    doc, rubric_path, judgments = case
    assert main(["review", str(doc), "--rubric", str(rubric_path), "--judgments", str(judgments), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data == review.review_document(doc, review.load_rubric(rubric_path), review.load_judgments(judgments))
    assert data["counts"] == {"met": 1, "partial": 1, "missing": 1, "pending": 2} and data["awarded"] == 5
    out = tmp_path / "report.json"
    assert main(["review", str(doc), "--rubric", str(rubric_path), "--json", "-o", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["rubric"] == "Checklist"
    assert "# Review" not in out.read_text(encoding="utf-8")


def test_strict_fails_on_missing_or_pending_only(spec_doc, tmp_path, capsys):
    ok = write_yaml(tmp_path, "ok.yaml", rubric(crit("A", {"heading": "introduction"})))
    partial = write_yaml(tmp_path, "j.yaml", {"B": {"status": "partial", "evidence": "some", "missing": "the rest"}})
    with_partial = write_yaml(tmp_path, "with-partial.yaml", rubric(crit("B")))
    missing = write_yaml(tmp_path, "missing.yaml", rubric(crit("A", {"heading": "zzz"})))
    pending = write_yaml(tmp_path, "pending.yaml", rubric(crit("A", {"heading": "introduction"}), crit("B")))
    assert main(["review", str(spec_doc), "--rubric", str(ok), "--strict"]) == 0
    assert main(["review", str(spec_doc), "--rubric", str(with_partial), "--judgments", str(partial), "--strict"]) == 0
    capsys.readouterr()
    for failing in (missing, pending):
        assert main(["review", str(spec_doc), "--rubric", str(failing)]) == 0           # a report is still written
        assert capsys.readouterr().out.startswith("# Review")
        assert main(["review", str(spec_doc), "--rubric", str(failing), "--strict"]) == 1
        captured = capsys.readouterr()
        assert captured.out.startswith("# Review") and captured.err == ""            # the report, then the exit code


def test_strict_still_writes_the_file(spec_doc, tmp_path, capsys):
    failing = _dump(tmp_path, rubric(crit("A", {"heading": "zzz"})))
    out = tmp_path / "report.md"
    assert main(["review", str(spec_doc), "--rubric", str(failing), "--strict", "-o", str(out)]) == 1
    assert out.is_file() and "Missing" in out.read_text(encoding="utf-8")


@pytest.mark.parametrize("which", ["no-document", "not-docx", "broken-docx", "no-rubric", "no-judgments", "unwritable"])
def test_review_wrong_input_is_one_clean_error(which, case, tmp_path, capsys):
    doc, rubric_path, judgments = case
    out = tmp_path / "report.md"
    args = {"no-document": [str(tmp_path / "gone.docx"), "--rubric", str(rubric_path)],
            "not-docx": [str(rubric_path), "--rubric", str(rubric_path)],
            "broken-docx": [str(tmp_path / "broken.docx"), "--rubric", str(rubric_path)],
            "no-rubric": [str(doc), "--rubric", str(tmp_path / "gone.yaml")],
            "no-judgments": [str(doc), "--rubric", str(rubric_path), "--judgments", str(tmp_path / "gone.yaml")],
            "unwritable": [str(doc), "--rubric", str(rubric_path), "-o", str(tmp_path / "doc.docx" / "report.md")]}[which]
    (tmp_path / "broken.docx").write_text("not a zip", encoding="utf-8")
    if which != "unwritable":
        args += ["-o", str(out)]
    assert main(["review", *args]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and not out.exists()
    lines = captured.err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err


def test_review_requires_a_rubric(spec_doc, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["review", str(spec_doc)])
    assert stop.value.code == 2 and "--rubric" in capsys.readouterr().err


# ---------------------------------------------------------------- malformed values never escape as other exceptions
def _paths(node, prefix=()):
    yield prefix
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _paths(value, prefix + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _paths(value, prefix + (index,))


def _replace(root, path, value):
    if not path:
        return value
    node = root
    for step in path[:-1]:
        node = node[step]
    node[path[-1]] = value
    return root


JUNK = [None, 0, -3, 2.5, float("nan"), float("inf"), True, False, "", " ", "x", "met", "es", [], [None], [[1, [2]]], {}, {"a": [1]},
        {"heading": None}, {"figures": [1]}, ("t",), b"bytes", 10 ** 30, {1: 2}, [{"id": "C1"}]]


def test_malformed_values_at_every_level_only_raise_review_error(spec_doc):
    valid_rubric = rubric({"id": "C1", "name": "One", "description": "d", "points": 2,
                           "checks": [{"heading": "intro"}, {"tables": 1, "caption": "req"}, {"no_problems": True}]},
                          {"id": "C2", "name": "Two"}, language="es")
    valid_judgments = {"C2": {"status": "partial", "evidence": "seen", "points": 0.5, "missing": "more"}}
    generator = random.Random(20260312)
    rejected = accepted = 0
    for _ in range(600):
        data, judged_data = copy.deepcopy(valid_rubric), copy.deepcopy(valid_judgments)
        target = generator.choice(("rubric", "judgments", "both"))
        for name, root in (("rubric", data), ("judgments", judged_data)):
            if target in (name, "both"):
                for _ in range(generator.randint(1, 3)):
                    path = generator.choice(list(_paths(root)))
                    root = _replace(root, path, copy.deepcopy(generator.choice(JUNK)))
                if name == "rubric":
                    data = root
                else:
                    judged_data = root
        try:
            result = review.review_document(spec_doc, data, judged_data)
        except ReviewError:
            rejected += 1
        else:
            accepted += 1
            review.render_markdown(result)           # whatever is accepted can be reported
    assert rejected > 100 and accepted >= 5           # the sample exercises both outcomes


@pytest.mark.parametrize("text", ["- a\n- b", "[1, 2]", "42", "null", "{criteria: 3}", "criteria:\n  - [x]", "!!python/object:os.system {}",
                                  "﻿criteria: []", "a: &x [*x]", "criteria: [{id: a, due: 2027-02-30}]",
                                  "criteria: " + "[" * 3000 + "]" * 3000])
def test_rubric_and_judgment_files_with_odd_yaml_only_raise_review_error(text, tmp_path):
    path = tmp_path / "odd.yaml"
    path.write_text(text, encoding="utf-8")
    for load in (review.load_rubric, review.load_judgments):
        try:
            load(path)
        except ReviewError:
            pass


def test_a_file_that_is_not_text_is_a_review_error(tmp_path):
    path = tmp_path / "binary.yaml"
    path.write_bytes(b"\xff\xfe\x00\x01criteria")
    with pytest.raises(ReviewError):
        review.load_rubric(path)


def test_the_missing_list_shows_the_action_and_the_table_keeps_the_evidence(case):
    doc, rubric_path, judgments = case
    result = review.review_document(doc, review.load_rubric(rubric_path), review.load_judgments(judgments))
    text = review.render_markdown(result)
    table_row = next(line for line in text.splitlines() if line.startswith("| C3 |"))
    assert "FR-01 and FR-02 have criteria, FR-03 does not" in table_row
    listed = text.split("## What is missing")[1]
    assert "Add acceptance criteria to FR-03" in listed and "FR-01 and FR-02 have criteria" not in listed
    assert by_id(result)["C3"]["missing"] == ["Add acceptance criteria to FR-03"]


def test_the_judgment_error_names_the_criterion_that_lacks_its_missing_text(tmp_path, spec_doc):
    data = review.load_rubric(_dump(tmp_path, rubric(crit("J1", points=3))))
    with pytest.raises(ReviewError, match="'J1'.*'missing'"):
        review.review_document(spec_doc, data, {"J1": {"status": "partial", "evidence": "x"}})
    with pytest.raises(ReviewError, match="'J1'.*'missing'.*met"):
        review.review_document(spec_doc, data, {"J1": {"status": "met", "evidence": "x", "missing": "y"}})


# ---------------------------------------------------------------- S6: captions typed by hand
def typed(tmp_path, paragraphs, name="typed"):
    doc = docx.Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    path = tmp_path / f"{name}.docx"
    doc.save(path)
    return path


def test_captions_typed_by_hand_count_in_english(tmp_path):
    path = typed(tmp_path, ["Table 1. Actors of the system", "Figure 2: Context of the system", "Fig. 3 - State machine",
                            "TABLE 4 – Interfaces", "figure 5 — Deployment", "Table 6"])
    assert inspect_docx(path)["captions"] == []                    # docinfo does not see them
    found = by_id(run(path, crit("T", {"tables": 3}), crit("T4", {"tables": 4}), crit("F", {"figures": 3}), crit("F4", {"figures": 4})))
    assert [found[k]["status"] for k in ("T", "T4", "F", "F4")] == ["met", "missing", "met", "missing"]
    assert found["T"]["evidence"] == "3 table captions found (3 typed by hand), at least 3 needed"
    assert found["T4"]["missing"] == ["3 table captions found (3 typed by hand), at least 4 needed"]
    assert found["F"]["evidence"] == "3 figure captions found (3 typed by hand), at least 3 needed"


def test_captions_typed_by_hand_count_in_spanish(tmp_path):
    path = typed(tmp_path, ["Tabla 1: Requisitos", "Cuadro 2. Resumen de costos", "Figura 3. Diagrama de contexto",
                            "Ilustración 4 - Arquitectura", "ILUSTRACION 5: Sin tilde"])
    found = by_id(run(path, crit("T", {"tables": 2}), crit("F", {"figures": 3})))
    assert found["T"]["status"] == "met" and found["F"]["status"] == "met"
    assert found["T"]["evidence"] == "2 table captions found (2 typed by hand), at least 2 needed"
    assert found["F"]["evidence"] == "3 figure captions found (3 typed by hand), at least 3 needed"


def test_a_sentence_that_mentions_a_table_is_not_a_caption(tmp_path):
    path = typed(tmp_path, ["Table 2 shows the requirements.", "Figure 3 is explained below.", "Table 2.1 lists the actors.",
                            "Tabla 2 muestra los requisitos", "Table 7: " + "long " * 50, "Tables 3 and 4 are alike.",
                            "Table", "Table 1.", "Table two: words"])
    found = by_id(run(path, crit("T", {"tables": 1}), crit("F", {"figures": 1})))
    assert found["T"]["status"] == "missing" and found["F"]["status"] == "missing"
    assert found["T"]["evidence"] == "0 table captions found, at least 1 needed"       # no mention of hand-typed ones


def test_headings_and_cells_are_not_typed_captions(tmp_path):
    doc = docx.Document()
    doc.add_heading("Table 1: a heading", level=1)
    grid = doc.add_table(rows=1, cols=1)
    grid.rows[0].cells[0].text = "Table 2: inside a cell"
    path = tmp_path / "x.docx"
    doc.save(path)
    assert run(path, crit("T", {"tables": 1}))["criteria"][0]["status"] == "missing"


def test_typed_and_automatic_captions_are_not_counted_twice(spec_doc, tmp_path):
    document = docx.Document(str(spec_doc))
    document.add_paragraph("Table 3: Typed after the others")
    document.add_paragraph("Figure 2. Typed figure")
    path = tmp_path / "both.docx"
    document.save(path)
    found = by_id(run(path, crit("T3", {"tables": 3}), crit("T4", {"tables": 4}), crit("F2", {"figures": 2}), crit("F3", {"figures": 3})))
    assert [found[k]["status"] for k in ("T3", "T4", "F2", "F3")] == ["met", "missing", "met", "missing"]
    assert found["T3"]["evidence"] == "3 table captions found (1 typed by hand), at least 3 needed"
    assert found["F2"]["evidence"] == "2 figure captions found (1 typed by hand), at least 2 needed"
    assert run(spec_doc, crit("T", {"tables": 2}))["criteria"][0]["evidence"] == "2 table captions found, at least 2 needed"


def test_the_caption_filter_applies_to_typed_captions(tmp_path):
    path = typed(tmp_path, ["Tabla 1: Requisitos funcionales", "Tabla 2: Actores", "Figure 1. Requisitos en un diagrama"])
    found = by_id(run(path, crit("A", {"tables": 1, "caption": "REQUISITOS"}), crit("B", {"tables": 2, "caption": "requisitos"}),
                      crit("C", {"figures": 1, "caption": "diagrama"})))
    assert [found[k]["status"] for k in "ABC"] == ["met", "missing", "met"]
    assert found["A"]["evidence"] == "1 table caption containing 'REQUISITOS' found (1 typed by hand), at least 1 needed"
    assert found["B"]["evidence"] == "1 table caption containing 'requisitos' found (1 typed by hand), at least 2 needed"


# ---------------------------------------------------------------- values that used to slip through
def _files(tmp_path, rubric: dict, judgments: dict | None = None) -> list[str]:
    document = docx.Document()
    document.add_heading("Introduction", level=1)
    document.save(str(tmp_path / "doc.docx"))
    (tmp_path / "rubric.yaml").write_text(yaml.safe_dump(rubric, sort_keys=False), encoding="utf-8")
    args = ["review", str(tmp_path / "doc.docx"), "--rubric", str(tmp_path / "rubric.yaml")]
    if judgments is not None:
        (tmp_path / "judgments.yaml").write_text(yaml.safe_dump(judgments, sort_keys=False), encoding="utf-8")
        args += ["--judgments", str(tmp_path / "judgments.yaml")]
    return args


def _one_error_line(capsys) -> str:
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert captured.out == "" and len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err
    return lines[0]


@pytest.mark.parametrize("judgment", [
    {"status": "met", "evidence": "It is there.", "points": 1},
    {"status": "missing", "evidence": "Not found.", "missing": "Add it.", "points": 2},
])
def test_points_in_a_judgment_that_is_not_partial_are_refused_instead_of_dropped(judgment, tmp_path, capsys):
    rubric = {"rubric": {"name": "R"}, "criteria": [{"id": "A", "name": "A criterion", "points": 3}]}
    assert main(_files(tmp_path, rubric, {"A": judgment})) == 1
    assert "criterion 'A': 'points' goes only with a partial judgment" in _one_error_line(capsys)


@pytest.mark.parametrize("points", [10 ** 400, float("inf"), 1_000_001])
def test_points_of_a_criterion_have_an_upper_limit(points, tmp_path, capsys):
    rubric = {"rubric": {"name": "R"}, "criteria": [{"id": "A", "name": "A criterion", "points": points}]}
    assert main(_files(tmp_path, rubric)) == 1
    assert "'points' is at most 1000000" in _one_error_line(capsys)


def test_an_unknown_language_with_a_line_break_is_reported_on_one_line(tmp_path, capsys):
    rubric = {"rubric": {"name": "R", "language": "x\ny"}, "criteria": [{"id": "A", "name": "A criterion"}]}
    assert main(_files(tmp_path, rubric)) == 1
    assert "'rubric.language' is en or es, found 'x\\ny'" in _one_error_line(capsys)


@pytest.mark.parametrize("load, what", [(review.load_rubric, "rubric"), (review.load_judgments, "judgments")])
def test_a_rubric_or_judgment_file_that_cannot_be_read_says_so(tmp_path, load, what):
    path = tmp_path / "odd.yaml"
    path.write_bytes(b"\xff\xfe\x00criteria")
    with pytest.raises(ReviewError) as raised:
        load(path)
    assert str(raised.value) == f"cannot read the {what} file {path}: it is not a text file"
    path.write_text("criteria: [unclosed\n", encoding="utf-8")
    with pytest.raises(ReviewError, match=" is not valid YAML$"):
        load(path)
