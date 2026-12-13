"""The plan on the command line and in documents: Gantt chart, breakdown diagram, schedule table, responsibility matrix."""
import shutil

import docx
import pytest
import yaml

from sedocs_ai.cli import main
from sedocs_ai.document import BuildError, build_document

HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))
TEAM = [{"id": "analyst", "name": "Jane Doe", "role": "Business analyst"}, {"id": "qa", "name": "John Roe"},
        {"name": "No Id", "role": "Sponsor"}]
PLAN = {
    "start": "2027-01-04",
    "tasks": [
        {"id": "INC", "name": "Inception", "tasks": [
            {"id": "INT", "name": "Interviews", "duration": 5, "responsible": "analyst", "accountable": "analyst"},
            {"id": "REQ", "name": "Requirements", "duration": 8, "depends_on": "INT", "responsible": ["analyst", "qa"],
             "accountable": "analyst", "consulted": "qa"},
            {"id": "APP", "name": "Approval", "milestone": True, "depends_on": "REQ"}]},
        {"id": "TST", "name": "Testing", "duration": 10, "depends_on": ["INC"], "responsible": "qa", "accountable": "qa",
         "informed": "analyst"},
    ],
}


def _model(tmp_path, example_data, plan=PLAN, team=TEAM):
    example_data.pop("plan", None)
    if plan is not None:
        example_data["plan"] = yaml.safe_load(yaml.safe_dump(plan))
    if team is not None:
        example_data["team"] = team
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(example_data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def _build(tmp_path, model, content: list, language=None):
    spec = {"model": str(model), "document": {"title": "Project plan", "responsible": "Jane Doe", "date": "2026-01-15"},
            "sections": [{"heading": "Plan", "content": content}]}
    if language:
        spec["document"]["language"] = language
    path = tmp_path / "document.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return build_document(str(path), str(tmp_path / "out.docx"))


def _tables(path) -> list[list[list[str]]]:
    return [[[cell.text for cell in row.cells] for row in table.rows] for table in docx.Document(str(path)).tables]


def _one_error_line(capsys) -> str:
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert captured.out == "" and len(lines) == 1 and lines[0].startswith("error: ")
    return lines[0]


# ---------------------------------------------------------------- command line
def test_check_counts_the_tasks_of_a_plan(tmp_path, example_data, capsys):
    assert main(["check", str(_model(tmp_path, example_data))]) == 0
    assert "15 test cases, 5 tasks; 0 errors, 0 warnings" in capsys.readouterr().out


def test_check_of_a_model_without_a_plan_keeps_its_summary(tmp_path, example_data, capsys):
    assert main(["check", str(_model(tmp_path, example_data, plan=None, team=None))]) == 0
    assert "3 non-functional requirements, 15 test cases; 0 errors, 0 warnings" in capsys.readouterr().out


@pytest.mark.parametrize("kind, shown", [("gantt", "January 2027"), ("wbs", "Appointment")])     # the root holds the project name
def test_render_draws_the_plan(kind, shown, tmp_path, example_data, capsys):
    out = tmp_path / f"{kind}.svg"
    assert main(["render", kind, str(_model(tmp_path, example_data)), "-o", str(out)]) == 0
    svg = out.read_text(encoding="utf-8")
    assert shown in svg and "Interviews" in svg and "Testing" in svg and f"wrote {out}" in capsys.readouterr().out
    titled = tmp_path / "titled.svg"
    assert main(["render", kind, str(tmp_path / "project.yaml"), "--title", "Clinic rollout", "-o", str(titled)]) == 0
    assert "Clinic rollout" in titled.read_text(encoding="utf-8")


def test_the_gantt_chart_follows_the_language_of_the_model(tmp_path, example_data):
    example_data["project"]["language"] = "es"
    out = tmp_path / "gantt.svg"
    assert main(["render", "gantt", str(_model(tmp_path, example_data)), "-o", str(out)]) == 0
    assert "Enero 2027" in out.read_text(encoding="utf-8") or "enero 2027" in out.read_text(encoding="utf-8")


@pytest.mark.parametrize("kind, noun", [("gantt", "a Gantt chart"), ("wbs", "a work breakdown structure diagram")])
@pytest.mark.parametrize("extra, named", [
    (["--diagram-id", "AD-01"], "--diagram-id does not apply"),
    (["--module", "M1"], "--module does not apply"),
    (["--use-cases", "UC-1.01", "--show-ids"], "--use-cases, --show-ids do not apply"),
    (["--no-neighbors"], "--no-neighbors does not apply"),
])
def test_render_of_the_plan_refuses_an_option_it_would_ignore(kind, noun, extra, named, tmp_path, example_data, capsys):
    out = tmp_path / "x.svg"
    assert main(["render", kind, str(_model(tmp_path, example_data)), *extra, "-o", str(out)]) == 1
    assert _one_error_line(capsys) == f"error: {named} to {noun}: its content comes from 'plan' in the model"
    assert not out.exists()


@pytest.mark.parametrize("kind", ["gantt", "wbs"])
def test_render_of_a_model_without_a_plan_is_one_error(kind, tmp_path, example_data, capsys):
    out = tmp_path / "x.svg"
    assert main(["render", kind, str(_model(tmp_path, example_data, plan=None)), "-o", str(out)]) == 1
    assert _one_error_line(capsys) == "error: the model has no plan: add 'plan' with its tasks" and not out.exists()


def test_a_diagrams_entry_cannot_be_a_plan_diagram(tmp_path, example_data, capsys):
    example_data["diagrams"] = [{"id": "G1", "type": "gantt"}]
    assert main(["check", str(_model(tmp_path, example_data))]) == 1
    assert "unknown-diagram-type" in capsys.readouterr().out


# ---------------------------------------------------------------- document blocks
def test_the_schedule_table_lists_every_task_with_its_dates(tmp_path, example_data):
    report = _build(tmp_path, _model(tmp_path, example_data), [{"schedule_table": None}])
    (table,) = _tables(report.output)
    assert table[0] == ["WBS", "Task", "Start", "End", "Days", "Depends on"]
    assert [row[0] for row in table[1:]] == ["1", "1.1", "1.2", "1.3", "2"]
    assert [row[1].strip() for row in table[1:]] == ["Inception", "Interviews", "Requirements", "Approval", "Testing"]
    assert table[2][1] != table[2][1].strip() and table[1][1] == "Inception"            # subtasks are indented
    assert table[1][2:] == ["Jan 4, 2027", "Jan 20, 2027", "13", "—"]
    assert table[3][2:] == ["Jan 11, 2027", "Jan 20, 2027", "8", "1.1"]
    assert table[4][2:] == ["Jan 20, 2027", "Jan 20, 2027", "0", "1.2"]
    assert table[5][2:] == ["Jan 21, 2027", "Feb 3, 2027", "10", "1"]
    assert report.tables == 1 and "Table 1. Schedule" in "\n".join(p.text for p in docx.Document(str(report.output)).paragraphs)


def test_the_schedule_table_in_spanish_and_with_a_title(tmp_path, example_data):
    report = _build(tmp_path, _model(tmp_path, example_data), [{"schedule_table": "Calendario del proyecto"}], language="es")
    (table,) = _tables(report.output)
    assert table[0] == ["EDT", "Tarea", "Inicio", "Fin", "Días", "Depende de"]
    assert table[1][2:4] == ["4 ene 2027", "20 ene 2027"]
    assert "Calendario del proyecto" in "\n".join(p.text for p in docx.Document(str(report.output)).paragraphs)


def test_the_responsibility_matrix_has_a_column_per_member_with_an_id(tmp_path, example_data):
    report = _build(tmp_path, _model(tmp_path, example_data), [{"responsibility_matrix": None}])
    (table,) = _tables(report.output)
    assert table[0] == ["WBS", "Task", "Business analyst", "John Roe"]                  # the role, or the name without one
    assert [[row[0], row[1].strip(), *row[2:]] for row in table[1:]] == [
        ["1", "Inception", "", ""],
        ["1.1", "Interviews", "R/A", ""],
        ["1.2", "Requirements", "R/A", "R/C"],
        ["1.3", "Approval", "", ""],
        ["2", "Testing", "I", "R/A"],
    ]
    text = "\n".join(p.text for p in docx.Document(str(report.output)).paragraphs)
    assert "Table 1. Responsibility matrix" in text and "R: responsible. A: accountable. C: consulted. I: informed." in text


def test_members_with_the_same_role_are_told_apart_in_the_matrix_headings(tmp_path, example_data):
    team = [{"id": "dev1", "name": "Sam Loe", "role": "Developer"}, {"id": "dev2", "name": "Kim Roe", "role": "Developer"},
            {"id": "qa", "name": "John Roe", "role": "QA lead"}, {"id": "dev3", "role": "Developer"}]
    plan = {"start": "2027-01-04", "tasks": [{"id": "A", "name": "Build", "duration": 2, "responsible": "dev1", "accountable": "dev2"}]}
    report = _build(tmp_path, _model(tmp_path, example_data, plan=plan, team=team), [{"responsibility_matrix": None}])
    (table,) = _tables(report.output)
    assert table[0] == ["WBS", "Task", "Developer (Sam Loe)", "Developer (Kim Roe)", "QA lead", "Developer (dev3)"]
    assert table[1][2:] == ["R", "A", "", ""]


def test_the_responsibility_matrix_in_spanish(tmp_path, example_data):
    report = _build(tmp_path, _model(tmp_path, example_data), [{"responsibility_matrix": {"title": "Matriz RACI"}}], language="es")
    text = "\n".join(p.text for p in docx.Document(str(report.output)).paragraphs)
    assert "Matriz RACI" in text and "R: responsable. A: aprobador. C: consultado. I: informado." in text


@pytest.mark.parametrize("block, plan, message", [
    ({"schedule_table": None}, None, "the model has no plan: add 'plan' with its tasks"),
    ({"responsibility_matrix": None}, None, "the model has no plan: add 'plan' with its tasks"),
    ({"responsibility_matrix": None}, {"start": "2027-01-04", "tasks": [{"id": "A", "name": "A", "duration": 1}]},
     "no task of the plan names a team member: add 'responsible' and 'accountable' to the tasks"),
    ({"schedule_table": {"colour": "blue"}}, PLAN, "unknown option(s) colour (known: title, source)"),
    ({"responsibility_matrix": {"levels": 2}}, PLAN, "unknown option(s) levels (known: title, source)"),
])
def test_a_plan_block_that_cannot_be_written_stops_the_build(block, plan, message, tmp_path, example_data):
    kind = next(iter(block))
    with pytest.raises(BuildError) as raised:
        _build(tmp_path, _model(tmp_path, example_data, plan=plan), [block])
    assert str(raised.value) == f"section 'Plan', block '{kind}': {message}"
    assert not (tmp_path / "out.docx").exists()


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_figures_place_the_gantt_chart_and_the_breakdown(tmp_path, example_data):
    report = _build(tmp_path, _model(tmp_path, example_data), [
        {"figure": {"title": "Work breakdown structure", "diagram": {"type": "wbs"}}},
        {"figure": {"title": "Gantt chart", "diagram": {"type": "gantt", "title": "Rollout"}}}])
    assert report.figures == 2
    assert "Rollout" in (tmp_path / ".sedocs" / "out-figure2.svg").read_text(encoding="utf-8")
    assert "Appointment" in (tmp_path / ".sedocs" / "out-figure1.svg").read_text(encoding="utf-8")    # the project name


@pytest.mark.parametrize("diagram, message", [
    ({"type": "gantt", "module": "M1"}, "figure 'F': unknown diagram option(s) module"),
    ({"type": "wbs"}, "section 'Plan', block 'figure': figure 'F': the model has no plan: add 'plan' with its tasks"),
])
def test_a_plan_figure_that_cannot_be_drawn_stops_the_build(diagram, message, tmp_path, example_data):
    plan = None if diagram["type"] == "wbs" else PLAN
    with pytest.raises(BuildError) as raised:
        _build(tmp_path, _model(tmp_path, example_data, plan=plan), [{"figure": {"title": "F", "diagram": diagram}}])
    assert message in str(raised.value)


# ---------------------------------------------------------------- the example
def test_the_example_plan_checks_clean_and_ends_on_its_go_live(example_project):
    from sedocs_ai.model import validate
    from sedocs_ai.planning import schedule

    assert [str(issue) for issue in validate(example_project)] == []
    plan = schedule(example_project)
    assert (str(plan["start"]), str(plan["end"]), len(plan["tasks"])) == ("2027-01-04", "2027-03-31", 16)
    assert [t["code"] for t in plan["tasks"] if t["milestone"]] == ["1.3", "4.3"]


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
def test_the_example_project_plan_builds(tmp_path):
    from pathlib import Path

    example = Path(__file__).resolve().parent.parent / "examples" / "harbor-clinic"
    report = build_document(example / "project-plan.yaml", tmp_path / "plan.docx")
    assert (report.tables, report.figures, report.warnings) == (4, 2, [])
    tables = _tables(report.output)
    assert tables[0][-1][:4] == ["4.3", "   Go-live", "Mar 31, 2027", "Mar 31, 2027"]
    assert tables[1][2][:2] == ["Go-live", "March 31, 2027"]               # the hand-written milestone agrees with the schedule
    assert tables[2][0] == ["WBS", "Task", "Project manager", "Business analyst", "Developer", "QA lead"]
