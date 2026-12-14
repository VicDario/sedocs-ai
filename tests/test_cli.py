import os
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


# ---------------------------------------------------------------------- use case diagrams saved in the model
def model_with_diagram(tmp_path, **options) -> Path:
    import yaml

    data = yaml.safe_load((EXAMPLE / "project.yaml").read_text(encoding="utf-8"))
    data["diagrams"] = list(data["diagrams"]) + [{"id": "U1", **options}]
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


@pytest.mark.parametrize("options, message", [
    ({"foo": 1}, "unknown option(s) foo (known: module, use_cases, title, positions, neighbors, show_ids)"),
    ({"use_cases": 5}, "'use_cases' is a list of use case ids"),
    ({"use_cases": "UC-1.01"}, "'use_cases' is a list of use case ids"),
    ({"use_cases": [["UC-1.01"]]}, "'use_cases' is a list of use case ids"),
    ({"module": ["M1"]}, "'module' is the id of a module"),
    ({"title": {"a": 1}}, "'title' is text"),
    ({"neighbors": "no"}, "'neighbors' is true or false"),
    ({"show_ids": 3}, "'show_ids' is true or false"),
    ({"positions": [1, 2]}, "'positions' maps the id of a use case or an actor to two numbers [x, y]"),
    ({"positions": {1: [0, 0]}}, "'positions' maps the id of a use case or an actor to two numbers [x, y]"),
    ({"positions": {"UC-1.01": [1]}}, "positions: 'UC-1.01' needs two numbers [x, y]"),
    ({"positions": {"UC-1.01": [float("nan"), 1]}}, "positions: 'UC-1.01' needs two numbers [x, y]"),
    ({"positions": {"UC-1.01": [float("inf"), 1]}}, "positions: 'UC-1.01' needs two numbers [x, y]"),
    ({"positions": {"UC-1.01": [1e308, 1e308]}}, "positions: 'UC-1.01' needs two numbers [x, y]"),
])
def test_wrong_options_of_a_saved_use_case_diagram_are_errors_of_check_and_of_render(tmp_path, capsys, options, message):
    model = model_with_diagram(tmp_path, **options)
    assert main(["check", str(model)]) == 1
    assert f"diagram 'U1': {message}" in capsys.readouterr().out
    assert main(["render", "usecase", str(model), "--diagram-id", "U1", "-o", str(tmp_path / "u.svg")]) == 1
    printed = capsys.readouterr()
    assert printed.err.startswith("error: ") and printed.err.count("\n") == 1 and not (tmp_path / "u.svg").exists()


def test_a_saved_use_case_diagram_with_every_option_still_draws(tmp_path, capsys):
    model = model_with_diagram(tmp_path, module="M1", title="Scheduling", positions={"UC-1.01": [640, 300]},
                               neighbors=False, show_ids=True)
    assert main(["check", str(model)]) == 0
    assert main(["render", "usecase", str(model), "--diagram-id", "U1", "-o", str(tmp_path / "u.svg")]) == 0
    assert "Scheduling" in (tmp_path / "u.svg").read_text(encoding="utf-8")


# ---------------------------------------------------------------------- init and render: paths and sizes
def test_init_ends_with_one_error_line_when_the_folder_cannot_be_used(tmp_path, capsys):
    (tmp_path / "afile").write_text("x", encoding="utf-8")
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "project.yaml").mkdir()
    for arguments in (["init", str(tmp_path / "afile")], ["init", str(tmp_path / "afile" / "sub")],
                      ["init", str(tmp_path / "taken"), "--force"]):
        assert main(arguments) == 1
        printed = capsys.readouterr()
        assert printed.out == "" and printed.err.startswith("error: cannot write ") and printed.err.count("\n") == 1


def test_init_writes_nothing_when_one_of_its_files_exists(tmp_path, capsys):
    (tmp_path / "document.yaml").write_text("mine", encoding="utf-8")
    assert main(["init", str(tmp_path)]) == 1
    assert capsys.readouterr().err == f"error: {tmp_path / 'document.yaml'} already exists (use --force to overwrite)\n"
    assert not (tmp_path / "project.yaml").exists() and (tmp_path / "document.yaml").read_text(encoding="utf-8") == "mine"


def test_init_in_another_language_changes_the_setting_and_not_its_comment(tmp_path):
    assert main(["init", str(tmp_path), "--lang", "es"]) == 0
    line = next(line for line in (tmp_path / "project.yaml").read_text(encoding="utf-8").splitlines() if "language:" in line)
    assert line.split("#")[0].strip() == "language: es" and line.split("#")[1].strip() == "output language: en or es"


@pytest.mark.parametrize("width", ["0", "-5"])
def test_render_refuses_a_width_that_is_not_positive(tmp_path, capsys, width):
    assert main(["render", "usecase", str(EXAMPLE / "project.yaml"), "-o", str(tmp_path / "u.png"), "--width", width]) == 1
    assert capsys.readouterr().err == "error: --width is a number of pixels, 1 or more\n"
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------- forms that 0.6.0 took and still mean the same
def test_a_saved_use_case_diagram_keeps_the_loose_forms_it_took(tmp_path, capsys):
    import datetime

    model = model_with_diagram(tmp_path, module="M1", title=datetime.date(2027, 1, 4), positions={"UC-1.01": ["640", "300"]},
                               neighbors=0, show_ids=1)
    assert main(["check", str(model)]) == 0
    assert main(["render", "usecase", str(model), "--diagram-id", "U1", "-o", str(tmp_path / "u.svg")]) == 0
    assert "2027-01-04" in (tmp_path / "u.svg").read_text(encoding="utf-8")
    exact = model_with_diagram(tmp_path, module="M1", title="2027-01-04", positions={"UC-1.01": [640, 300]}, neighbors=False, show_ids=True)
    assert main(["render", "usecase", str(exact), "--diagram-id", "U1", "-o", str(tmp_path / "v.svg")]) == 0
    assert (tmp_path / "u.svg").read_text(encoding="utf-8") == (tmp_path / "v.svg").read_text(encoding="utf-8")


def test_the_width_of_a_png_does_not_matter_for_an_svg(tmp_path, capsys):
    assert main(["render", "usecase", str(EXAMPLE / "project.yaml"), "-o", str(tmp_path / "u.svg"), "--width", "0"]) == 0
    assert (tmp_path / "u.svg").exists()


def test_init_writes_through_a_link_to_a_file_that_does_not_exist_yet(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "project.yaml").symlink_to(tmp_path / "elsewhere.yaml")
    assert main(["init", str(tmp_path / "docs")]) == 0
    assert "project:" in (tmp_path / "elsewhere.yaml").read_text(encoding="utf-8")


def test_check_ends_with_one_error_line_for_a_model_that_refers_to_itself(tmp_path, capsys):
    (tmp_path / "project.yaml").write_text("project: {name: P}\nnotes: &x [*x]\n", encoding="utf-8")
    assert main(["check", str(tmp_path / "project.yaml")]) == 1
    printed = capsys.readouterr()
    assert printed.err == f"error: {tmp_path / 'project.yaml'} is not valid YAML: a value refers to itself (an anchor is used inside its own value)\n"
    assert printed.out == ""


def test_init_with_force_puts_back_what_was_there_when_a_file_cannot_be_written(tmp_path, capsys):
    (tmp_path / "project.yaml").write_text("mine", encoding="utf-8")
    (tmp_path / "document.yaml").mkdir()
    assert main(["init", str(tmp_path), "--force"]) == 1
    printed = capsys.readouterr()
    assert printed.err.startswith(f"error: cannot write {tmp_path / 'document.yaml'}: ") and printed.err.count("\n") == 1
    assert printed.out == "" and (tmp_path / "project.yaml").read_text(encoding="utf-8") == "mine"
    (tmp_path / "fresh").mkdir()
    (tmp_path / "fresh" / "document.yaml").mkdir()
    assert main(["init", str(tmp_path / "fresh"), "--force"]) == 1
    assert not (tmp_path / "fresh" / "project.yaml").exists()


def test_init_with_force_still_overwrites_both_files(tmp_path):
    (tmp_path / "project.yaml").write_text("mine", encoding="utf-8")
    (tmp_path / "document.yaml").write_text("mine", encoding="utf-8")
    assert main(["init", str(tmp_path), "--force"]) == 0
    assert "project:" in (tmp_path / "project.yaml").read_text(encoding="utf-8")
    assert "mine" not in (tmp_path / "document.yaml").read_text(encoding="utf-8")


def test_a_saved_use_case_diagram_refuses_a_title_that_is_true_or_false_and_a_place_too_large(tmp_path, capsys):
    for options, problem in (({"title": True}, "'title' is text"),
                             ({"positions": {"UC-1.01": [10 ** 400, 1]}}, "positions: 'UC-1.01' needs two numbers [x, y]")):
        assert main(["check", str(model_with_diagram(tmp_path, module="M1", **options))]) == 1
        printed = capsys.readouterr()
        assert problem in printed.out + printed.err and "Traceback" not in printed.err


def test_init_with_force_still_overwrites_a_file_it_may_write_but_not_read(tmp_path):
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        pytest.skip("needs a user whose permissions are checked")
    (tmp_path / "project.yaml").write_text("mine", encoding="utf-8")
    (tmp_path / "project.yaml").chmod(0o200)
    assert main(["init", str(tmp_path), "--force"]) == 0
    (tmp_path / "project.yaml").chmod(0o600)
    assert "project:" in (tmp_path / "project.yaml").read_text(encoding="utf-8")


def test_init_with_force_removes_nothing_that_was_there_before_it_ran(tmp_path, capsys):
    (tmp_path / "project.yaml").symlink_to(os.devnull)        # exists, takes the text, and is not a file of ours
    (tmp_path / "document.yaml").mkdir()
    assert main(["init", str(tmp_path), "--force"]) == 1
    assert capsys.readouterr().err.count("\n") == 1
    assert (tmp_path / "project.yaml").is_symlink() and os.path.exists(os.devnull)


def test_init_says_so_when_a_file_cannot_be_put_back(tmp_path, capsys, monkeypatch):
    from pathlib import Path as RealPath

    (tmp_path / "project.yaml").write_text("mine", encoding="utf-8")
    (tmp_path / "document.yaml").mkdir()
    write_bytes = RealPath.write_bytes

    def failing(self, data):
        if self.name == "project.yaml":
            raise OSError(28, "No space left on device")
        return write_bytes(self, data)

    monkeypatch.setattr(RealPath, "write_bytes", failing)
    assert main(["init", str(tmp_path), "--force"]) == 1
    printed = capsys.readouterr().err
    assert printed.count("\n") == 1 and printed.startswith(f"error: cannot write {tmp_path / 'document.yaml'}: ")
    assert printed.rstrip().endswith(f"{tmp_path / 'project.yaml'} was overwritten and could not be put back")
