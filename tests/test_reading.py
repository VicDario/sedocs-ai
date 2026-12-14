"""Reading a file that opens but is damaged inside, and the paths of the command line (an output that is an input)."""
import os
import io
import shutil
import zipfile
from pathlib import Path

import docx
import pytest
import yaml
from pptx import Presentation

from sedocs_ai.cli import main
from sedocs_ai.deckinfo import deck_text, inspect_deck
from sedocs_ai.docinfo import DocumentError, inspect_docx
from sedocs_ai.preview import PreviewError, preview
from sedocs_ai.review import ReviewError, document_text

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "harbor-clinic"
HAS_OFFICE = bool(shutil.which("soffice") or shutil.which("libreoffice")) and bool(shutil.which("pdftoppm"))


def rewrite(path: Path, member: str, change) -> Path:
    """Replace one XML member of a zip file with `change(text)`, leaving the rest as it was."""
    data = {}
    with zipfile.ZipFile(path) as source:
        for info in source.infolist():
            data[info.filename] = source.read(info.filename)
    data[member] = change(data[member].decode("utf-8")).encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in data.items():
            target.writestr(name, content)
    path.write_bytes(buffer.getvalue())
    return path


def healthy_docx(tmp_path, name="healthy.docx") -> Path:
    document = docx.Document()
    document.core_properties.title = "Clinic notes"
    document.add_heading("Scope", level=1)
    document.add_paragraph("The clinic books appointments.")
    path = tmp_path / name
    document.save(str(path))
    return path


def healthy_deck(tmp_path, name="healthy.pptx") -> Path:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text_frame.text = "Goals"
    slide.placeholders[1].text_frame.text = "Book online"
    path = tmp_path / name
    deck.save(str(path))
    return path


# Each kind of damage the tester found: a slide shape without its non-visual properties, a placeholder type that
# does not exist, an offset that is not a number, a slide without its tree, a text run without text, a document
# without its body.
def _no_shape_properties(text):
    start = text.index("<p:nvSpPr>")
    return text[:start] + text[text.index("</p:nvSpPr>", start) + len("</p:nvSpPr>"):]


def _bad_placeholder(text):
    return text.replace('<p:ph type="title"/>', '<p:ph type="nonsense"/>', 1)


def _bad_offset(text):
    return text.replace("<p:spPr/>", '<p:spPr><a:xfrm><a:off x="abc" y="0"/><a:ext cx="10" cy="10"/></a:xfrm></p:spPr>', 1)


def _no_shape_tree(text):
    start = text.index("<p:spTree>")
    return text[:start] + text[text.index("</p:spTree>") + len("</p:spTree>"):]


def _text_run_without_text(text):
    return text.replace("<a:t>Goals</a:t>", "", 1)


DECK_DAMAGE = {
    "shape without properties": _no_shape_properties,
    "placeholder of a type that does not exist": _bad_placeholder,
    "offset that is not a number": _bad_offset,
    "slide without its shape tree": _no_shape_tree,
    "run without text": _text_run_without_text,
}


def damaged_deck(tmp_path, kind) -> Path:
    path = healthy_deck(tmp_path)
    return rewrite(path, "ppt/slides/slide1.xml", DECK_DAMAGE[kind])


def damaged_docx_without_body(tmp_path) -> Path:
    path = healthy_docx(tmp_path)

    def strip(text):
        start = text.index("<w:body>")
        return text[:start] + text[text.index("</w:body>") + len("</w:body>"):]
    return rewrite(path, "word/document.xml", strip)


def one_error_line(capsys, path) -> str:
    captured = capsys.readouterr()
    lines = captured.err.splitlines()
    assert captured.out == "" and len(lines) == 1 and "Traceback" not in captured.err
    assert lines[0].startswith("error: ") and str(path) in lines[0] and "damaged" in lines[0]
    return lines[0]


# ------------------------------------------------------------------------------------- damaged files, as a library
@pytest.mark.parametrize("kind", sorted(DECK_DAMAGE))
def test_inspecting_a_damaged_deck_is_a_document_error_that_names_the_file(kind, tmp_path):
    path = damaged_deck(tmp_path, kind)
    with pytest.raises(DocumentError) as raised:
        inspect_deck(path)
    assert str(path) in str(raised.value) and "damaged" in str(raised.value)


@pytest.mark.parametrize("kind", sorted(DECK_DAMAGE))
def test_the_text_of_a_damaged_deck_is_a_document_error_that_names_the_file(kind, tmp_path):
    path = damaged_deck(tmp_path, kind)
    with pytest.raises(DocumentError) as raised:
        deck_text(path)
    assert str(path) in str(raised.value) and "damaged" in str(raised.value)


def test_inspecting_a_document_without_a_body_is_a_document_error(tmp_path):
    path = damaged_docx_without_body(tmp_path)
    with pytest.raises(DocumentError) as raised:
        inspect_docx(path)
    assert str(path) in str(raised.value) and "damaged" in str(raised.value)


def test_the_text_of_a_document_without_a_body_is_a_review_error(tmp_path):
    path = damaged_docx_without_body(tmp_path)
    with pytest.raises(ReviewError) as raised:
        document_text(path)
    assert str(path) in str(raised.value) and "damaged" in str(raised.value)


# ------------------------------------------------------------------------------------- damaged files, on the command line
@pytest.mark.parametrize("command", ["inspect", "text"])
@pytest.mark.parametrize("kind", sorted(DECK_DAMAGE))
def test_a_damaged_deck_ends_with_one_error_line(command, kind, tmp_path, capsys):
    path = damaged_deck(tmp_path, kind)
    assert main([command, str(path)]) == 1
    one_error_line(capsys, path)


@pytest.mark.parametrize("command", ["inspect", "text"])
def test_a_document_without_a_body_ends_with_one_error_line(command, tmp_path, capsys):
    path = damaged_docx_without_body(tmp_path)
    assert main([command, str(path)]) == 1
    one_error_line(capsys, path)


def test_review_of_a_document_without_a_body_ends_with_one_error_line_and_writes_nothing(tmp_path, capsys):
    path = damaged_docx_without_body(tmp_path)
    out = tmp_path / "report.md"
    assert main(["review", str(path), "--rubric", str(EXAMPLE / "rubric.yaml"), "-o", str(out)]) == 1
    one_error_line(capsys, path)
    assert not out.exists()


def test_text_of_a_damaged_file_writes_no_output_file(tmp_path, capsys):
    path = damaged_deck(tmp_path, "shape without properties")
    out = tmp_path / "deck.txt"
    assert main(["text", str(path), "-o", str(out)]) == 1
    one_error_line(capsys, path)
    assert not out.exists()


def test_a_healthy_deck_and_a_healthy_document_still_read_the_same(tmp_path, capsys):
    deck = healthy_deck(tmp_path)
    assert deck_text(deck) == "## Slide 1: Goals\n- Book online\n"
    assert [s["title"] for s in inspect_deck(deck)["slides"]] == ["Goals"]
    document = healthy_docx(tmp_path)
    assert document_text(document) == "# Scope\nThe clinic books appointments.\n"
    info = inspect_docx(document)
    assert info["title"] == "Clinic notes" and info["headings"] == [(1, "Scope")] and info["problems"] == []
    assert main(["text", str(document)]) == 0
    assert capsys.readouterr().out == "# Scope\nThe clinic books appointments.\n"


# ------------------------------------------------------------------------------------- an output that is an input
def write_yaml(path: Path, data) -> Path:
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def document_spec(tmp_path, **top) -> Path:
    spec = {"document": {"title": "Notes", "project": "Clinic", "date": "2026-03-02", "responsible": ["Jane Doe"]},
            "sections": [{"heading": "Scope", "content": ["The clinic books appointments."]}], **top}
    return write_yaml(tmp_path / "spec.yaml", spec)


def deck_spec(tmp_path, **top) -> Path:
    spec = {"deck": {"title": "Kickoff", "responsible": [{"name": "Jane Doe", "role": "Analyst"}], "date": "2027-01-04"},
            "slides": [{"title": "Goals", "text": "Why we are here."}], **top}
    return write_yaml(tmp_path / "deck.yaml", spec)


def refused(capsys, output: Path, original: bytes | None = None) -> str:
    captured = capsys.readouterr()
    lines = captured.err.splitlines()
    assert captured.out == "" and len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err
    if original is not None:
        assert output.read_bytes() == original
    return lines[0]


def test_build_refuses_an_output_that_is_the_spec_and_leaves_it_alone(tmp_path, capsys, monkeypatch):
    spec = document_spec(tmp_path)
    original = spec.read_bytes()
    assert main(["build", str(spec), "-o", str(spec)]) == 1
    assert refused(capsys, spec, original) == f"error: the output file is also an input: {spec}"
    monkeypatch.chdir(tmp_path)         # the same file written another way
    assert main(["build", "spec.yaml", "-o", "./spec.yaml"]) == 1
    assert "also an input" in refused(capsys, spec, original)


def test_build_refuses_an_output_that_is_the_spec_of_a_deck(tmp_path, capsys):
    spec = deck_spec(tmp_path)
    original = spec.read_bytes()
    assert main(["build", str(spec), "-o", str(spec)]) == 1
    assert "also an input" in refused(capsys, spec, original)


def test_build_refuses_an_output_that_is_the_model_or_the_profile_the_spec_names(tmp_path, capsys):
    (tmp_path / "project.yaml").write_bytes((EXAMPLE / "project.yaml").read_bytes())
    write_yaml(tmp_path / "house.yaml", {"fonts": {"body": "Calibri"}})
    spec = document_spec(tmp_path, model="project.yaml", profile="house.yaml")
    for name in ("project.yaml", "house.yaml"):
        original = (tmp_path / name).read_bytes()
        written = tmp_path / "sub" / ".." / name        # another way to write the same file
        assert main(["build", str(spec), "-o", str(written)]) == 1
        assert refused(capsys, tmp_path / name, original) == f"error: the output file is also an input: {written}"
        assert not (tmp_path / "out").exists()


def test_build_still_builds_when_the_output_is_none_of_the_inputs(tmp_path, capsys):
    (tmp_path / "project.yaml").write_bytes((EXAMPLE / "project.yaml").read_bytes())
    write_yaml(tmp_path / "house.yaml", {"fonts": {"body": "Calibri"}})
    spec = document_spec(tmp_path, model="project.yaml", profile="house.yaml")
    assert main(["build", str(spec), "-o", str(tmp_path / "notes.docx")]) == 0
    assert (tmp_path / "notes.docx").is_file() and capsys.readouterr().err == ""


def test_build_refuses_an_output_that_exists_and_is_not_a_regular_file(tmp_path, capsys):
    spec = document_spec(tmp_path)
    folder = tmp_path / "folder.docx"
    folder.mkdir()
    for target in (Path("/dev/null"), folder):
        assert main(["build", str(spec), "-o", str(target)]) == 1
        assert f"error: the output is not a regular file: {target}" == refused(capsys, target)
    assert list(folder.iterdir()) == [] and not (tmp_path / "out").exists()


def test_build_of_a_deck_refuses_an_output_that_is_not_a_regular_file(tmp_path, capsys):
    spec = deck_spec(tmp_path)
    assert main(["build", str(spec), "-o", "/dev/null"]) == 1
    assert "not a regular file" in refused(capsys, Path("/dev/null"))


def test_text_refuses_an_output_that_is_the_document(tmp_path, capsys, monkeypatch):
    path = healthy_docx(tmp_path)
    original = path.read_bytes()
    assert main(["text", str(path), "-o", str(path)]) == 1
    assert refused(capsys, path, original) == f"error: the output file is also an input: {path}"
    monkeypatch.chdir(tmp_path)
    assert main(["text", "healthy.docx", "-o", "./healthy.docx"]) == 1
    assert "also an input" in refused(capsys, path, original)
    deck = healthy_deck(tmp_path)
    original = deck.read_bytes()
    assert main(["text", str(deck), "-o", str(deck)]) == 1
    assert "also an input" in refused(capsys, deck, original)


def test_text_refuses_an_output_that_is_a_folder(tmp_path, capsys):
    path = healthy_docx(tmp_path)
    folder = tmp_path / "folder"
    folder.mkdir()
    assert main(["text", str(path), "-o", str(folder)]) == 1
    refused(capsys, folder)


def test_text_and_review_still_write_to_a_device(tmp_path, capsys):
    path = healthy_docx(tmp_path)
    assert main(["text", str(path), "-o", "/dev/null"]) == 0
    assert capsys.readouterr().out == "wrote /dev/null\n"
    assert main(["review", str(path), "--rubric", str(EXAMPLE / "rubric.yaml"), "-o", "/dev/null"]) in (0, 1)
    printed = capsys.readouterr()
    assert "wrote /dev/null" in printed.out and printed.err == ""


def test_review_refuses_an_output_that_is_the_document_the_rubric_or_the_judgments(tmp_path, capsys):
    document = healthy_docx(tmp_path)
    rubric = tmp_path / "rubric.yaml"
    judgments = tmp_path / "judgments.yaml"
    rubric.write_bytes((EXAMPLE / "rubric.yaml").read_bytes())
    judgments.write_bytes((EXAMPLE / "judgments.yaml").read_bytes())
    for target in (document, rubric, judgments):
        original = target.read_bytes()
        assert main(["review", str(document), "--rubric", str(rubric), "--judgments", str(judgments),
                     "-o", str(target)]) == 1
        assert refused(capsys, target, original) == f"error: the output file is also an input: {target}"


def test_review_and_text_still_write_to_a_file_that_is_none_of_the_inputs(tmp_path, capsys):
    document = healthy_docx(tmp_path)
    assert main(["text", str(document), "-o", str(tmp_path / "doc.txt")]) == 0
    assert (tmp_path / "doc.txt").read_text(encoding="utf-8") == "# Scope\nThe clinic books appointments.\n"
    assert main(["review", str(document), "--rubric", str(EXAMPLE / "rubric.yaml"), "-o", str(tmp_path / "r.md")]) == 0
    assert (tmp_path / "r.md").is_file()


# ------------------------------------------------------------------------------------- preview --out-dir
def test_preview_out_dir_that_is_an_existing_file_is_a_preview_error(tmp_path, capsys):
    document = healthy_docx(tmp_path)
    target = tmp_path / "taken"
    target.write_text("not a folder", encoding="utf-8")
    with pytest.raises(PreviewError, match="taken"):
        preview(document, target)
    assert main(["preview", str(document), "--out-dir", str(target)]) == 1
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: ") and str(target) in lines[0]
    assert target.read_text(encoding="utf-8") == "not a folder"


def test_preview_out_dir_that_cannot_be_created_is_a_preview_error(tmp_path, capsys):
    document = healthy_docx(tmp_path)
    target = tmp_path / "taken" / "inside"
    (tmp_path / "taken").write_text("not a folder", encoding="utf-8")
    assert main(["preview", str(document), "--out-dir", str(target)]) == 1
    captured = capsys.readouterr()
    lines = captured.err.splitlines()
    assert captured.out == "" and len(lines) == 1 and lines[0].startswith("error: ") and "Traceback" not in captured.err
    assert str(target) in lines[0]


@pytest.mark.skipif(not HAS_OFFICE, reason="LibreOffice or poppler not installed")
def test_preview_out_dir_that_is_a_new_folder_still_works(tmp_path, capsys):
    document = healthy_docx(tmp_path)
    assert main(["preview", str(document), "--out-dir", str(tmp_path / "new" / "pages")]) == 0
    assert (tmp_path / "new" / "pages" / "healthy.pdf").is_file()


def test_preview_out_dir_with_a_name_the_system_cannot_hold_is_a_preview_error(tmp_path, capsys):
    path = healthy_docx(tmp_path)
    assert main(["preview", str(path), "--out-dir", str(tmp_path / ("n" * 300))]) == 1
    printed = capsys.readouterr()
    assert printed.err.startswith("error: cannot use ") and printed.err.count("\n") == 1


@pytest.mark.parametrize("make, name", [(document_spec, "long.docx"), (deck_spec, "long.pptx")])
def test_build_to_a_name_the_system_cannot_hold_ends_with_one_error_line(tmp_path, capsys, make, name):
    output = tmp_path / ("n" * 300 + name)
    assert main(["build", str(make(tmp_path)), "-o", str(output)]) == 1
    assert refused(capsys, output).startswith("error: cannot write ")


@pytest.mark.parametrize("make", [document_spec, deck_spec])
def test_build_refuses_an_output_that_is_the_same_file_as_an_input_under_another_name(tmp_path, capsys, make):
    spec = make(tmp_path)
    original = spec.read_bytes()
    linked = tmp_path / "other-name.out"
    os.link(spec, linked)
    assert main(["build", str(spec), "-o", str(linked)]) == 1
    assert refused(capsys, spec, original) == f"error: the output file is also an input: {linked}"


def test_build_refuses_an_output_that_is_the_model_or_the_profile_a_deck_names(tmp_path, capsys):
    (tmp_path / "project.yaml").write_bytes((EXAMPLE / "project.yaml").read_bytes())
    write_yaml(tmp_path / "house.yaml", {"fonts": {"body": "Calibri"}})
    spec = deck_spec(tmp_path, model="project.yaml", profile="house.yaml")
    for name in ("project.yaml", "house.yaml"):
        original = (tmp_path / name).read_bytes()
        assert main(["build", str(spec), "-o", str(tmp_path / name)]) == 1
        assert refused(capsys, tmp_path / name, original) == f"error: the output file is also an input: {tmp_path / name}"
