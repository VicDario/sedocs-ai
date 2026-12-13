"""Reading a deck back from the command line: inspect, text and preview of a .pptx."""
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml
from pptx import Presentation

from sedocs_ai.cli import main
from sedocs_ai.deckinfo import inspect_deck

HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))
HAS_OFFICE = bool(shutil.which("soffice") or shutil.which("libreoffice")) and bool(shutil.which("pdftoppm"))
DECK = {"title": "Project Kickoff", "responsible": [{"name": "Jane Doe", "role": "Business analyst"}], "date": date(2027, 1, 4)}
SLIDES = [
    {"title": "Goals", "text": "Why we are here.", "bullets": ["Book online", {"Fewer calls": ["Faster reception"]}],
     "notes": "Start with the reception story."},
    {"section": "Plan"},
    {"title": "Risks", "table": {"columns": ["Risk", "Response"], "rows": [["Late requirements", "Weekly review"]]}},
]


def built(tmp_path, slides=SLIDES, model=None, **top):
    spec = {"deck": DECK, "slides": slides, **top}
    if model is not None:
        (tmp_path / "project.yaml").write_text(yaml.safe_dump(model, sort_keys=False, allow_unicode=True), encoding="utf-8")
        spec["model"] = "project.yaml"
    (tmp_path / "deck.yaml").write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    assert main(["build", str(tmp_path / "deck.yaml"), "-o", str(tmp_path / "kickoff.pptx")]) == 0
    return tmp_path / "kickoff.pptx"


def test_inspect_shows_the_slides_of_a_deck(tmp_path, capsys):
    deck = built(tmp_path)
    capsys.readouterr()
    assert main(["inspect", str(deck)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "title: Project Kickoff", "author: Jane Doe", "size: 16:9  slides: 4  pictures: 0  tables: 1", "slides:",
        "   1  Project Kickoff (9 words)", "   2  Goals (11 words, notes)", "   3  Plan (1 word)", "   4  Risks (7 words, 1 table)"]


def test_inspect_reports_the_problems_of_a_deck_and_fails(tmp_path, capsys):
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text_frame.text = "Fine"
    deck.slides.add_slide(deck.slide_layouts[6])
    long_slide = deck.slides.add_slide(deck.slide_layouts[1])
    long_slide.shapes.title.text_frame.text = "Long"
    long_slide.placeholders[1].text_frame.text = " ".join(["word"] * 100)
    deck.save(str(tmp_path / "other.pptx"))
    assert main(["inspect", str(tmp_path / "other.pptx")]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert "   2  (no title) (0 words)" in lines
    assert lines[-2:] == ["PROBLEM slide 2: no title", "NOTE slide 3 'Long': 101 words is a lot to read on one slide"]


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
@pytest.mark.parametrize("size", ["16:9", "4:3"])
def test_a_deck_built_from_the_example_has_no_problems(size, tmp_path, example_data, capsys):
    slides = [{"title": "Use cases", "bullets": ["Scheduling first"], "figure": {"diagram": {"type": "usecase", "module": "M1"}}},
              {"title": "Schedule", "figure": {"diagram": {"type": "gantt"}, "caption": "Gantt chart"}},
              {"title": "Requirements", "requirements_table": {"kind": "functional"}},
              {"title": "Cards", "use_case_cards": "M1"}, {"title": "Who does what", "responsibility_matrix": None},
              {"title": "Tasks", "schedule_table": None}, {"section": "Questions"}]
    deck = built(tmp_path, slides, example_data, profile={"slides": {"size": size}})
    info = inspect_deck(deck)
    assert info["problems"] == [] and info["dense"] == [] and info["size"] == size
    assert main(["inspect", str(deck)]) == 0


def test_text_prints_a_deck_in_reading_order_without_its_footers(tmp_path, capsys):
    deck = built(tmp_path)
    capsys.readouterr()
    assert main(["text", str(deck)]) == 0
    assert capsys.readouterr().out == (
        "## Slide 1: Project Kickoff\nJane Doe (Business analyst)\nJanuary 4, 2027\n\n"
        "## Slide 2: Goals\nWhy we are here.\n- Book online\n- Fewer calls\n  - Faster reception\n\nNotes: Start with the reception story.\n\n"
        "## Slide 3: Plan\n\n"
        "## Slide 4: Risks\nRisk | Response\nLate requirements | Weekly review\n")


def test_text_writes_a_deck_to_a_file(tmp_path, capsys):
    deck = built(tmp_path)
    capsys.readouterr()
    assert main(["text", str(deck), "-o", str(tmp_path / "notes" / "deck.txt")]) == 0
    assert capsys.readouterr().out == f"wrote {tmp_path / 'notes' / 'deck.txt'}\n"
    assert (tmp_path / "notes" / "deck.txt").read_text(encoding="utf-8").startswith("## Slide 1: Project Kickoff\n")


@pytest.mark.parametrize("command", ["inspect", "text"])
def test_a_file_that_is_not_a_deck_ends_with_one_error_line(command, tmp_path, capsys):
    (tmp_path / "notes.pptx").write_text("plain text, not a presentation\n", encoding="utf-8")
    for name, expected in (("missing.pptx", "error: presentation not found: "), ("notes.pptx", " cannot be read as a PowerPoint presentation")):
        assert main([command, str(tmp_path / name)]) == 1
        captured = capsys.readouterr()
        assert captured.out == "" and len(captured.err.strip().splitlines()) == 1 and "Traceback" not in captured.err
        assert expected in captured.err and str(tmp_path / name) in captured.err


@pytest.mark.skipif(not HAS_OFFICE, reason="LibreOffice or poppler not installed")
def test_preview_renders_one_image_per_slide(tmp_path, capsys):
    deck = built(tmp_path)
    capsys.readouterr()
    assert main(["preview", str(deck), "--out-dir", str(tmp_path / "preview")]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"wrote {tmp_path / 'preview' / 'kickoff.pdf'}" and len(lines) == 5
    assert len(list((tmp_path / "preview").glob("kickoff-page-*.png"))) == 4


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_the_example_deck_builds_without_warnings_or_problems(tmp_path, capsys):
    example = Path(__file__).resolve().parent.parent / "examples" / "harbor-clinic" / "deck.yaml"
    assert main(["build", str(example), "-o", str(tmp_path / "deck.pptx")]) == 0
    assert capsys.readouterr().out.strip() == f"wrote {tmp_path / 'deck.pptx'}: 12 slides, 3 figures, 2 tables"
    info = inspect_deck(tmp_path / "deck.pptx")
    assert info["problems"] == [] and info["dense"] == []
