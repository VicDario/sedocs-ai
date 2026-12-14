import shutil
from pathlib import Path

import pytest

from sedocs_ai.cli import main

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "harbor-clinic"
HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))
HAS_OFFICE = bool(shutil.which("soffice") or shutil.which("libreoffice")) and bool(shutil.which("pdftoppm"))


def test_check_reports_and_sets_the_exit_code(tmp_path, capsys):
    assert main(["check", str(EXAMPLE / "project.yaml")]) == 0
    assert "8 use cases, 6 functional and 3 non-functional requirements, 15 test cases, 16 tasks; 0 errors, 0 warnings" in capsys.readouterr().out
    broken = tmp_path / "project.yaml"
    broken.write_text((EXAMPLE / "project.yaml").read_text(encoding="utf-8").replace("actors: [veterinarian]", "actors: [nobody]"),
                      encoding="utf-8")
    assert main(["check", str(broken)]) == 1
    assert "unknown-actor" in capsys.readouterr().out
    assert main(["check", str(tmp_path / "missing.yaml")]) == 1
    assert "project model not found" in capsys.readouterr().err


def test_strict_check_fails_on_warnings(tmp_path):
    model = tmp_path / "project.yaml"
    model.write_text((EXAMPLE / "project.yaml").read_text(encoding="utf-8").replace("requirements: [FR-06]", "requirements: []"),
                     encoding="utf-8")
    assert main(["check", str(model)]) == 0
    assert main(["check", str(model), "--strict"]) == 1


def test_init_scaffolds_a_valid_project(tmp_path, capsys):
    assert main(["init", str(tmp_path / "docs"), "--lang", "es"]) == 0
    assert "language: es" in (tmp_path / "docs" / "project.yaml").read_text(encoding="utf-8")
    assert main(["check", str(tmp_path / "docs" / "project.yaml")]) == 0
    assert main(["init", str(tmp_path / "docs")]) == 1          # never overwrites silently
    assert "already exists" in capsys.readouterr().err
    assert main(["init", str(tmp_path / "docs"), "--force"]) == 0


def test_render_writes_svg_and_rejects_bad_requests(tmp_path, capsys):
    out = tmp_path / "m1.svg"
    assert main(["render", "usecase", str(EXAMPLE / "project.yaml"), "--module", "M1", "-o", str(out)]) == 0
    assert "Send confirmation" in out.read_text(encoding="utf-8")
    assert main(["render", "context", str(EXAMPLE / "project.yaml"), "-o", str(tmp_path / "context.svg")]) == 0
    assert main(["render", "usecase", str(EXAMPLE / "project.yaml"), "--module", "M9", "-o", str(out)]) == 1
    assert "module 'M9' is not defined" in capsys.readouterr().err
    assert main(["render", "usecase", str(EXAMPLE / "project.yaml"), "-o", str(tmp_path / "x.jpg")]) == 1


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_build_the_scaffold_and_inspect_it(tmp_path, capsys):
    assert main(["init", str(tmp_path)]) == 0
    assert main(["build", str(tmp_path / "document.yaml")]) == 0
    built = tmp_path / "out" / "document.docx"
    assert built.is_file()
    capsys.readouterr()
    assert main(["inspect", str(built)]) == 0
    shown = capsys.readouterr().out
    assert "tables: 4  figures: 1" in shown and "1. Introduction" in shown and "[above] Figure 1. Use case diagram." in shown


@pytest.mark.skipif(not (HAS_CONVERTER and HAS_OFFICE), reason="LibreOffice or poppler not installed")
def test_preview_renders_pages(tmp_path, capsys):
    assert main(["build", str(EXAMPLE / "document.yaml"), "-o", str(tmp_path / "example.docx")]) == 0
    assert main(["preview", str(tmp_path / "example.docx"), "--out-dir", str(tmp_path / "preview")]) == 0
    assert len(list((tmp_path / "preview").glob("example-page-*.png"))) >= 5
    assert (tmp_path / "preview" / "example.pdf").is_file()


def test_doctor_lists_the_tools(capsys):
    assert main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "python-docx" in out and "PyYAML" in out


# ---------------------------------------------------------------- inspect: a file that is not a readable document
def _not_documents(tmp_path) -> dict:
    (tmp_path / "empty.docx").write_bytes(b"")
    (tmp_path / "folder.docx").mkdir()
    (tmp_path / "notes.docx").write_text("plain text, not a Word document\n", encoding="utf-8")
    (tmp_path / "broken.docx").write_bytes(b"PK\x03\x04 not really a package")
    return {
        "missing.docx": "document not found: ",
        "folder.docx": "document not found: ",
        "empty.docx": " cannot be read as a Word document",
        "notes.docx": " cannot be read as a Word document",
        "broken.docx": " cannot be read as a Word document",
    }


@pytest.mark.parametrize("name", ["missing.docx", "folder.docx", "empty.docx", "notes.docx", "broken.docx"])
def test_inspect_of_a_file_that_is_not_a_document_ends_with_one_error_line(name, tmp_path, capsys):
    expected = _not_documents(tmp_path)[name]
    assert main(["inspect", str(tmp_path / name)]) == 1
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert captured.out == "" and len(lines) == 1 and "Traceback" not in captured.err
    assert lines[0].startswith("error: ") and expected in lines[0] and str(tmp_path / name) in lines[0]


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_inspect_reads_a_document_whatever_its_file_name(tmp_path, capsys):
    built = tmp_path / "report.docx"
    assert main(["build", str(EXAMPLE / "document.yaml"), "-o", str(built)]) == 0
    renamed = tmp_path / "report.bak"
    built.rename(renamed)
    capsys.readouterr()
    assert main(["inspect", str(renamed)]) == 0
    assert "tables: 14  figures: 8" in capsys.readouterr().out


# ---------------------------------------------------------------- render context: options of other diagram types
@pytest.mark.parametrize("extra, named", [
    (["--diagram-id", "NO-SUCH"], "--diagram-id does not apply"),
    (["--diagram-id", "AD-01"], "--diagram-id does not apply"),
    (["--module", "M1"], "--module does not apply"),
    (["--use-cases", "UC-1.01"], "--use-cases does not apply"),
    (["--show-ids"], "--show-ids does not apply"),
    (["--no-neighbors"], "--no-neighbors does not apply"),
    (["--module", "M1", "--show-ids"], "--module, --show-ids do not apply"),
])
def test_render_context_refuses_an_option_it_would_ignore(extra, named, tmp_path, capsys):
    out = tmp_path / "context.svg"
    assert main(["render", "context", str(EXAMPLE / "project.yaml"), *extra, "-o", str(out)]) == 1
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert captured.out == "" and len(lines) == 1 and not out.exists()
    assert lines[0] == f"error: {named} to a context diagram: its content comes from 'context.flows' in the model"


def test_render_context_keeps_its_own_options(tmp_path, capsys):
    plain, titled = tmp_path / "plain.svg", tmp_path / "titled.svg"
    assert main(["render", "context", str(EXAMPLE / "project.yaml"), "-o", str(plain)]) == 0
    assert main(["render", "context", str(EXAMPLE / "project.yaml"), "--title", "Booking service", "--width", "1200",
                 "-o", str(titled)]) == 0
    assert "Booking service" in titled.read_text(encoding="utf-8") and "Booking service" not in plain.read_text(encoding="utf-8")
    assert capsys.readouterr().out.count("wrote ") == 2


@pytest.mark.parametrize("command, reason", [("render", "File exists"), ("build", "File exists"), ("build-figures", "Not a directory"),
                                             ("text", "File exists")])
def test_an_output_path_under_a_file_ends_with_one_error_line(command, reason, tmp_path, capsys):
    (tmp_path / "afile").write_text("not a folder", encoding="utf-8")
    target = tmp_path / "afile" / "out"
    if command == "render":
        output, args = f"{target}.svg", ["render", "usecase", str(EXAMPLE / "project.yaml")]
    elif command == "build":
        output, args = f"{target}.docx", ["build", str(EXAMPLE / "test-plan.yaml")]
    elif command == "build-figures":                        # the images of the figures are written before the document
        output, args = f"{target}.docx", ["build", str(EXAMPLE / "document.yaml")]
    else:                                                   # text already answered this way
        assert main(["build", str(EXAMPLE / "test-plan.yaml"), "-o", str(tmp_path / "plan.docx")]) == 0
        output, args = f"{target}.txt", ["text", str(tmp_path / "plan.docx")]
    capsys.readouterr()
    assert main([*args, "-o", output]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "Traceback" not in captured.err
    assert captured.err.strip().splitlines() == [f"error: cannot write {output}: {reason}"]


COVER = "document: {title: T, project: P, responsible: Jane Doe, date: 2027-01-04}\n"
BODY = "sections:\n  - {heading: H, content: [x]}\n"


@pytest.mark.parametrize("files", [
    {"doc.yaml": None},                                                                        # a folder given as the spec
    {"doc.yaml": b"\x89PNG\r\n\x1a\n\xff\xfe\x00"},
    {"doc.yaml": (COVER + "profile: house.yaml\n" + BODY).encode(), "house.yaml": b"\x89PNG\xff\xfe\x00"},
    {"doc.yaml": (COVER + "sections:\n  - heading: H\n    content:\n"
                  "      - table: {title: T, columns: [A, B], rows: [[x, y]], widths: [0, 0]}\n").encode()},
    {"doc.yaml": (COVER + 'sections:\n  - {heading: H, content: ["first page\\fsecond page"]}\n').encode()},
])
def test_build_ends_with_one_error_line_for_input_it_cannot_use(tmp_path, capsys, files):
    for name, content in files.items():
        (tmp_path / name).mkdir() if content is None else (tmp_path / name).write_bytes(content)
    assert main(["build", str(tmp_path / "doc.yaml"), "-o", str(tmp_path / "out.docx")]) == 1
    printed = capsys.readouterr()
    assert printed.out == "" and printed.err.startswith("error: ") and printed.err.count("\n") == 1
    assert not (tmp_path / "out.docx").exists()
