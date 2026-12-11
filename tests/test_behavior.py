"""Behavior diagrams as a whole: the shared contract of the three types and how the model checks,
the command line and the document builder reach them."""
import shutil

import pytest
import yaml

from sedocs_ai.cli import main
from sedocs_ai.diagrams import ALL_TYPES, BEHAVIOR_TYPES, check_entry, find, render_entry
from sedocs_ai.document import build_document
from sedocs_ai.model import Issue, Project, has_errors, validate
from sedocs_ai.usecase import DiagramError

from conftest import EXAMPLE

HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))
EXAMPLE_IDS = {"activity": "AD-01", "state": "SD-01", "sequence": "SQ-01"}


def codes(issues, level="error"):
    return {issue.code for issue in issues if issue.level == level}


# ---------------------------------------------------------------- shared contract
@pytest.mark.parametrize("kind", BEHAVIOR_TYPES)
def test_every_type_checks_and_draws_its_example(kind, example_project):
    entry = find(example_project, EXAMPLE_IDS[kind])
    assert entry["type"] == kind
    assert check_entry(entry, example_project) == []
    svg, warnings = render_entry(entry, example_project)
    assert svg.startswith("<?xml") and svg.rstrip().endswith("</svg>") and warnings == []
    assert render_entry(entry, example_project)[0] == svg, "the same entry must give the same drawing"


@pytest.mark.parametrize("kind", BEHAVIOR_TYPES)
def test_an_empty_entry_is_reported_with_its_id_and_never_drawn(kind, example_project):
    entry = {"id": "X-1", "type": kind}
    issues = check_entry(entry, example_project)
    assert issues and all(isinstance(issue, Issue) for issue in issues) and has_errors(issues)
    assert all(issue.message.startswith("diagram 'X-1':") for issue in issues), [str(i) for i in issues]
    with pytest.raises(DiagramError, match="diagram 'X-1':"):
        render_entry(entry, example_project)


@pytest.mark.parametrize("kind", BEHAVIOR_TYPES)
def test_unknown_keys_and_unknown_use_cases_are_errors_in_every_type(kind, example_project):
    entry = find(example_project, EXAMPLE_IDS[kind])
    entry["colour"] = "blue"
    entry["use_case"] = "UC-9.99"
    assert {"unknown-key", "unknown-use-case"} <= codes(check_entry(entry, example_project))


# ---------------------------------------------------------------- model checks
def test_the_model_check_reports_the_problems_of_its_diagrams(example_data):
    example_data["diagrams"][0]["nodes"] = []
    issues = validate(Project(example_data))
    assert any(issue.level == "error" and issue.message.startswith("diagram 'AD-01':") for issue in issues)


def test_diagram_ids_and_types_are_checked(example_data):
    example_data["diagrams"][1]["id"] = "AD-01"                      # same id as the first one
    example_data["diagrams"].append({"id": "DP-01", "type": "deployment"})
    example_data["diagrams"].append({"type": "sequence", "participants": [], "steps": []})
    found = validate(Project(example_data))
    assert {"duplicate-id", "unknown-diagram-type", "missing-field"} <= codes(found)
    unknown = next(issue for issue in found if issue.code == "unknown-diagram-type")
    assert "diagram 'DP-01'" in unknown.message and all(kind in unknown.message for kind in ALL_TYPES)


def test_saved_use_case_diagram_settings_are_still_accepted(example_data):
    example_data["diagrams"].append({"id": "uc-scheduling", "type": "usecase", "module": "M1"})
    example_data["diagrams"].append({"id": "uc-all"})                # no type: a use case diagram, as before
    assert not has_errors(validate(Project(example_data)))


def test_saved_use_case_settings_that_share_an_id_are_accepted_as_in_version_0_1(example_data):
    example_data["diagrams"] = [{"id": "D1", "type": "usecase", "module": "M1"}, {"id": "D1", "type": "usecase", "module": "M2"},
                                {"id": "D1"}, {"type": "context"}, {"type": "context"}]
    assert validate(Project(example_data)) == []


def test_a_behavior_diagram_cannot_share_its_id_with_any_other_entry(example_data):
    example_data["diagrams"].insert(0, {"id": "SQ-01", "type": "usecase", "module": "M1"})
    found = [issue for issue in validate(Project(example_data)) if issue.code == "duplicate-id"]
    assert len(found) == 1 and "diagram 'SQ-01'" in found[0].message


# ---------------------------------------------------------------- command line
@pytest.mark.parametrize("kind", BEHAVIOR_TYPES)
def test_render_draws_a_behavior_diagram_by_its_id(kind, tmp_path, capsys):
    target = tmp_path / f"{kind}.svg"
    assert main(["render", kind, str(EXAMPLE / "project.yaml"), "--diagram-id", EXAMPLE_IDS[kind], "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8").rstrip().endswith("</svg>")
    out = capsys.readouterr().out
    assert f"wrote {target}" in out and "WARNING" not in out and "hint:" not in out


def test_render_explains_a_missing_or_wrong_diagram_id(tmp_path, capsys):
    model, target = str(EXAMPLE / "project.yaml"), str(tmp_path / "x.svg")
    assert main(["render", "activity", model, "-o", target]) == 1
    assert "name it with --diagram-id" in capsys.readouterr().err
    assert main(["render", "activity", model, "--diagram-id", "AD-99", "-o", target]) == 1
    assert "diagram 'AD-99' is not defined under 'diagrams'" in capsys.readouterr().err
    assert main(["render", "state", model, "--diagram-id", "AD-01", "-o", target]) == 1
    assert "diagram 'AD-01' is of type 'activity', not 'state'" in capsys.readouterr().err
    assert not (tmp_path / "x.svg").exists()


@pytest.mark.parametrize("option", [["--title", "X"], ["--module", "M1"], ["--use-cases", "UC-1.01"], ["--show-ids"],
                                    ["--no-neighbors"]])
def test_render_refuses_use_case_options_for_a_behavior_diagram(option, tmp_path, capsys):
    target = tmp_path / "x.svg"
    args = ["render", "state", str(EXAMPLE / "project.yaml"), "--diagram-id", "SD-01", "-o", str(target)]
    assert main(args + option) == 1
    err = capsys.readouterr().err
    assert f"{option[0]} does not apply to a diagram of type state" in err and not target.exists()


def test_render_names_every_option_that_does_not_apply(tmp_path, capsys):
    args = ["render", "activity", str(EXAMPLE / "project.yaml"), "--diagram-id", "AD-01", "-o", str(tmp_path / "x.svg")]
    assert main(args + ["--title", "X", "--show-ids"]) == 1
    assert "--title, --show-ids do not apply to a diagram of type activity" in capsys.readouterr().err


def test_render_use_case_refuses_the_id_of_a_behavior_diagram(tmp_path, capsys):
    target = tmp_path / "x.svg"
    assert main(["render", "usecase", str(EXAMPLE / "project.yaml"), "--diagram-id", "AD-01", "-o", str(target)]) == 1
    assert "diagram 'AD-01' is of type 'activity', not 'usecase'" in capsys.readouterr().err and not target.exists()


def test_render_use_case_by_saved_settings_still_works(tmp_path, capsys):
    data = yaml.safe_load((EXAMPLE / "project.yaml").read_text(encoding="utf-8"))
    data["diagrams"].append({"id": "uc-scheduling", "type": "usecase", "module": "M1"})
    model = tmp_path / "project.yaml"
    model.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert main(["render", "usecase", str(model), "--diagram-id", "uc-scheduling", "-o", str(tmp_path / "uc.svg")]) == 0
    assert "Book appointment" in (tmp_path / "uc.svg").read_text(encoding="utf-8")


def test_a_broken_diagram_stops_check_and_render(tmp_path, capsys):
    data = yaml.safe_load((EXAMPLE / "project.yaml").read_text(encoding="utf-8"))
    data["diagrams"][1]["transitions"] = []
    model = tmp_path / "project.yaml"
    model.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert main(["check", str(model)]) == 1
    assert "diagram 'SD-01':" in capsys.readouterr().out
    assert main(["render", "state", str(model), "--diagram-id", "SD-01", "-o", str(tmp_path / "s.svg")]) == 1
    assert "run 'sedocs check' first" in capsys.readouterr().err


# ---------------------------------------------------------------- documents
def _spec(tmp_path, figure: dict) -> str:
    spec = {"model": str(EXAMPLE / "project.yaml"),
            "document": {"title": "Behavior", "responsible": "Jane Doe", "date": "2026-01-15"},
            "sections": [{"heading": "Behavior", "content": [{"figure": figure}]}]}
    path = tmp_path / "document.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    return str(path)


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
@pytest.mark.parametrize("kind", BEHAVIOR_TYPES)
def test_a_figure_draws_a_behavior_diagram_by_its_id(kind, tmp_path):
    report = build_document(_spec(tmp_path, {"title": f"A {kind} diagram", "diagram": EXAMPLE_IDS[kind]}),
                            str(tmp_path / "out.docx"))
    assert report.figures == 1 and report.warnings == []
    assert (tmp_path / ".sedocs" / "out-figure1.png").is_file()


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_a_figure_draws_an_inline_behavior_diagram(tmp_path):
    inline = {"type": "state", "states": [{"id": "open", "name": "Open"}],
              "transitions": [{"from": "initial", "to": "open"}, {"from": "open", "to": "final", "event": "close"}]}
    report = build_document(_spec(tmp_path, {"title": "Life cycle of a ticket", "diagram": inline}), str(tmp_path / "out.docx"))
    assert report.figures == 1


def test_an_invalid_inline_diagram_stops_the_build_and_names_its_figure(tmp_path, capsys):
    spec = _spec(tmp_path, {"title": "Broken figure", "diagram": {"type": "sequence", "participants": []}})
    assert main(["build", spec, "-o", str(tmp_path / "out.docx")]) == 1
    assert "diagram 'Broken figure':" in capsys.readouterr().err
    assert not (tmp_path / "out.docx").exists()


def test_an_unknown_diagram_type_in_a_figure_lists_the_types(tmp_path, capsys):
    spec = _spec(tmp_path, {"title": "Nodes", "diagram": {"type": "deployment"}})
    assert main(["build", spec, "-o", str(tmp_path / "out.docx")]) == 1
    err = capsys.readouterr().err
    assert "unknown diagram type 'deployment'" in err and all(kind in err for kind in ALL_TYPES)


# ---------------------------------------------------------------- scaffold
def test_the_starter_model_mentions_behavior_diagrams_and_stays_valid(tmp_path, capsys):
    assert main(["init", str(tmp_path)]) == 0
    text = (tmp_path / "project.yaml").read_text(encoding="utf-8")
    assert "# diagrams:" in text and all(f"type: {kind}" in text for kind in BEHAVIOR_TYPES)
    assert main(["check", str(tmp_path / "project.yaml")]) in (0, 1)   # warnings only: the starter is a sketch
    assert "0 errors" in capsys.readouterr().out
