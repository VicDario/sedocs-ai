"""Test cases in the project model and the document blocks of a test plan."""
import random

import docx
import pytest
import yaml

from sedocs_ai.cli import main
from sedocs_ai.docinfo import inspect_docx
from sedocs_ai.document import build_document
from sedocs_ai.model import ModelError, Project, validate

from conftest import EXAMPLE

TEST_CODES = {"test-no-steps", "test-no-expected", "untraced-test-case", "untested-requirement", "untested-use-case"}


def case(**changes) -> dict:
    base = {"id": "TC-01", "name": "Book a free slot", "use_case": "UC-1.01", "requirements": ["FR-01"],
            "steps": ["Open the calendar."], "expected": "The appointment is stored."}
    base.update(changes)
    return {key: value for key, value in base.items() if value is not None}


def issues_of(example_data, *cases, level=None):
    example_data["test_cases"] = list(cases)
    found = validate(Project(example_data))
    return [i for i in found if level is None or i.level == level]


def errors_of(example_data, *cases):
    return [(i.code, i.message) for i in issues_of(example_data, *cases, level="error")]


def codes(issues):
    return {i.code for i in issues}


# ---------------------------------------------------------------- normalised view
def test_a_model_without_test_cases_has_none_and_reports_nothing_new(example_data):
    example_data.pop("test_cases")
    example_project = Project(example_data)
    assert example_project.test_cases == [] and example_project.test_case("TC-01") is None
    assert not codes(validate(example_project)) & TEST_CODES


def test_a_test_case_is_normalised_with_its_defaults(example_data):
    example_data["test_cases"] = [{"id": "TC-01", "name": "Book", "steps": ["Open the calendar.", {"action": "Pick a slot", "expected": "Slot taken"}],
                                   "expected": "Stored", "preconditions": "Signed in", "data": None}]
    project = Project(example_data)
    found = project.test_case("TC-01")
    assert found is project.test_cases[0]
    assert (found["level"], found["type"], found["priority"], found["status"]) == ("system", "functional", "medium", "not_run")
    assert found["use_case"] == "" and found["requirements"] == [] and found["data"] == []
    assert found["preconditions"] == ["Signed in"]
    assert found["steps"][0]["action"] == "Open the calendar." and found["steps"][0]["expected"] == ""
    assert found["steps"][1]["expected"] == "Slot taken" and found["expected"] == "Stored"


# ---------------------------------------------------------------- errors
def test_a_valid_test_case_adds_no_error(example_data):
    assert errors_of(example_data, case()) == []


def test_a_test_case_without_id_or_name_is_reported(example_data):
    found = errors_of(example_data, case(id=None), case(id="TC-02", name=None))
    assert ("missing-field", "test case number 1 has no id") in found
    assert ("missing-field", "test case 'TC-02' has no name") in found


def test_duplicate_test_case_ids_are_reported(example_data):
    assert ("duplicate-id", "test case id 'TC-01' is used more than once") in errors_of(example_data, case(), case())


def test_an_unknown_use_case_or_requirement_is_reported(example_data):
    found = errors_of(example_data, case(use_case="UC-9.99", requirements=["FR-01", "FR-99"]))
    assert ("unknown-use-case", "test case 'TC-01' names use case 'UC-9.99', which is not defined") in found
    assert ("unknown-requirement", "test case 'TC-01' names requirement 'FR-99', which is not defined") in found
    assert len(found) == 2


def test_a_requirement_may_be_non_functional(example_data):
    assert errors_of(example_data, case(requirements=["NFR-01"])) == []


@pytest.mark.parametrize("key, value, allowed", [
    ("level", "smoke", "unit, integration, system, acceptance"),
    ("priority", "urgent", "high, medium, low"),
    ("status", "done", "not_run, passed, failed, blocked"),
])
def test_a_value_outside_its_list_is_reported_with_the_allowed_ones(key, value, allowed, example_data):
    found = errors_of(example_data, case(**{key: value}))
    assert found == [("invalid-value", f"test case 'TC-01': {key} must be one of {allowed}, not '{value}'")]


@pytest.mark.parametrize("key, value", [("level", "unit"), ("level", "acceptance"), ("priority", "low"), ("status", "blocked")])
def test_every_listed_value_is_accepted(key, value, example_data):
    assert errors_of(example_data, case(**{key: value})) == []


@pytest.mark.parametrize("steps, message", [
    (None, "test case 'TC-01' has no steps"),
    ([], "test case 'TC-01' has no steps"),
    (["Open", {"expected": "Seen"}], "step 2 of test case 'TC-01' has no action"),
    ([{"action": "  ", "expected": "Seen"}], "step 1 of test case 'TC-01' has no action"),
    ([None], "step 1 of test case 'TC-01' has no action"),
])
def test_a_test_case_needs_steps_and_every_step_an_action(steps, message, example_data):
    assert ("test-no-steps", message) in errors_of(example_data, case(steps=steps))


def test_a_test_case_needs_an_expected_result_somewhere(example_data):
    found = errors_of(example_data, case(expected=None))
    assert found == [("test-no-expected", "test case 'TC-01' has no expected result: set 'expected' or give every step its own")]
    assert errors_of(example_data, case(expected=None, steps=["Open", {"action": "Pick", "expected": "Seen"}])) == found
    assert errors_of(example_data, case(expected=None, steps=[{"action": "Open", "expected": "Seen"}, {"action": "Pick", "expected": "Done"}])) == []
    assert errors_of(example_data, case(steps=[{"action": "Open"}])) == []


def test_a_test_case_without_steps_and_without_expected_reports_both(example_data):
    assert {code for code, _ in errors_of(example_data, case(steps=None, expected=None))} == {"test-no-steps", "test-no-expected"}


def test_unknown_keys_of_a_test_case_or_of_a_step_are_reported(example_data):
    found = errors_of(example_data, case(colour="red", owner="x", steps=[{"action": "Open", "wait": 5}]))
    assert ("unknown-key", "test case 'TC-01' has unknown key(s) colour, owner") in found
    assert ("unknown-key", "step 1 of test case 'TC-01' has unknown key(s) wait") in found


def test_a_step_with_a_colon_that_was_not_quoted_is_explained(example_data):
    found = errors_of(example_data, case(steps=[{"Click": "the button"}]))
    assert ("test-no-steps", "step 1 of test case 'TC-01' has no action") in found
    unknown = [message for code, message in found if code == "unknown-key"]
    assert unknown == ["step 1 of test case 'TC-01' has unknown key(s) Click; quote a step that contains a colon"]


def test_an_entry_that_is_not_a_mapping_is_a_model_error(example_data):
    example_data["test_cases"] = ["TC-01"]
    with pytest.raises(ModelError, match="every entry of 'test_cases' must be a mapping"):
        Project(example_data)


# ---------------------------------------------------------------- warnings
def covering_all(example_data):
    """Test cases that cover every use case and requirement of the example model."""
    cases = [case(id=f"TC-{n:02d}", use_case=uc["id"], requirements=None) for n, uc in enumerate(example_data["use_cases"], 1)]
    cases.append(case(id="TC-90", use_case=None, requirements=["NFR-01", "NFR-02", "NFR-03", "FR-06"]))
    return cases


def test_a_complete_set_of_test_cases_ends_without_issues(example_data):
    assert issues_of(example_data, *covering_all(example_data)) == []


def test_a_model_without_test_cases_gets_no_test_warnings(example_data):
    example_data.pop("test_cases")                                   # the example has them; this model has none
    assert not codes(validate(Project(example_data))) & TEST_CODES


def test_two_test_cases_without_an_id_are_told_apart_by_their_position(example_data):
    nameless = case(id=None, use_case="UC-9.99")
    messages = [i.message for i in issues_of(example_data, case(id="TC-01"), nameless, dict(nameless), level="error")]
    assert "test case number 2 names use case 'UC-9.99', which is not defined" in messages
    assert "test case number 3 names use case 'UC-9.99', which is not defined" in messages
    assert not any("'number" in message for message in messages)


def test_a_test_case_without_use_case_and_requirements_is_untraced(example_data):
    found = issues_of(example_data, *covering_all(example_data), case(id="TC-99", use_case=None, requirements=None), level="warning")
    assert [(i.code, i.message) for i in found] == [("untraced-test-case", "test case 'TC-99' is not linked to any use case or requirement")]


def test_requirements_and_use_cases_without_a_test_case_are_reported(example_data):
    found = {(i.code, i.message) for i in issues_of(example_data, case(), level="warning")}
    assert ("untested-requirement", "requirement 'FR-02' is not covered by any test case") in found
    assert ("untested-requirement", "requirement 'NFR-02' is not covered by any test case") in found
    assert ("untested-use-case", "use case 'UC-1.02' is not named by any test case") in found
    assert not any("'FR-01'" in message or "'UC-1.01'" in message for _, message in found)
    assert {code for code, _ in found} == {"untested-requirement", "untested-use-case"}


def test_a_test_case_covers_the_requirements_of_its_use_case(example_data):
    found = issues_of(example_data, case(use_case="UC-1.02", requirements=None), level="warning")
    messages = {i.message for i in found}
    assert "requirement 'FR-02' is not covered by any test case" not in messages
    assert "use case 'UC-1.02' is not named by any test case" not in messages


# ---------------------------------------------------------------- malformed values
POOL = [None, 0, 3.5, True, "", "text", "UC-1.01", "FR-01", [], ["a", "b"], [None], [[1, 2], {"a": 1}], {}, {"action": "x"},
        {"action": None, "expected": [1]}, {"a": {"b": [1]}}, ["x", {"action": "y", "expected": "z"}, 4, None]]
KEYS = ["id", "name", "use_case", "requirements", "level", "type", "priority", "preconditions", "data", "steps", "expected",
        "status", "extra"]


def test_malformed_test_cases_never_end_in_a_traceback():
    rng = random.Random(20260412)
    for _ in range(400):
        entries = []
        for _ in range(rng.randint(0, 3)):
            entries.append({key: rng.choice(POOL) for key in rng.sample(KEYS, rng.randint(0, len(KEYS)))})
        value = rng.choice([entries, entries, entries, None, 5, "text", {"id": "TC-1"}, [1, "a"], [entries]])
        data = {"project": {"name": "Fuzz"}, "use_cases": [{"id": "UC-1", "name": "A"}], "test_cases": value}
        try:
            project = Project(data)
        except ModelError as exc:
            assert str(exc).startswith("every entry of 'test_cases' must be a mapping")
            continue
        found = validate(project)
        assert all(i.level in ("error", "warning") and i.message for i in found)


# ---------------------------------------------------------------- document blocks
PLAN = [
    case(id="TC-01", name="Book a free slot", use_case="UC-1.01", requirements=["FR-01", "NFR-03"], priority="high",
         preconditions=["Signed in.", "Pet registered."], data=["Pet: Rex"], type="functional",
         steps=["Search the pet.", {"action": "Pick a slot.", "expected": "The slot is shown as taken."}, "Confirm."],
         expected="The appointment is stored.", status="passed"),
    case(id="TC-02", name="Reschedule", use_case="UC-1.02", requirements=None, level="integration", priority="low",
         steps=[{"action": "Move it.", "expected": "Moved."}], expected=None),
    case(id="TC-03", name="Record a visit", use_case="UC-2.01", requirements=["FR-05"], level="acceptance",
         steps=["Record."], expected="Stored.", status="failed"),
    case(id="TC-04", name="Response time", use_case=None, requirements=["NFR-01"], level="system", priority="high",
         steps=["Load a screen with 20 users."], expected="Under 2 seconds.", type="performance"),
]


def _model(tmp_path, example_data, cases=PLAN):
    example_data["test_cases"] = yaml.safe_load(yaml.safe_dump(cases))
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(example_data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def _spec(tmp_path, content: list, model, language=None) -> str:
    spec = {"model": str(model), "document": {"title": "Test plan", "responsible": "Jane Doe", "date": "2026-01-15"},
            "sections": [{"heading": "Cases", "content": content}]}
    if language:
        spec["document"]["language"] = language
    path = tmp_path / "document.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(path)


def _tables(path) -> list[list[list[str]]]:
    return [[[cell.text for cell in row.cells] for row in table.rows] for table in docx.Document(str(path)).tables]


def _build(tmp_path, example_data, content, language=None, cases=PLAN):
    spec = _spec(tmp_path, content, _model(tmp_path, example_data, cases), language)
    return build_document(spec, str(tmp_path / "out.docx"))


def _captions(report) -> list[str]:
    return [c["text"].rstrip(".") for c in inspect_docx(report.output)["captions"]]


def test_the_summary_table_has_a_row_per_test_case(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_table": None}])
    assert report.tables == 1 and report.warnings == []
    assert _captions(report) == ["Table 1. Test cases"]
    assert _tables(report.output)[0] == [
        ["ID", "Name", "Covers", "Level", "Priority"],
        ["TC-01", "Book a free slot", "UC-1.01\nFR-01, NFR-03", "System", "High"],
        ["TC-02", "Reschedule", "UC-1.02", "Integration", "Low"],
        ["TC-03", "Record a visit", "UC-2.01\nFR-05", "Acceptance", "Medium"],
        ["TC-04", "Response time", "NFR-01", "System", "High"],
    ]


def test_the_summary_table_takes_a_title_bare_or_in_a_mapping(tmp_path, example_data):
    bare = _build(tmp_path, example_data, [{"test_case_table": "All cases"}])
    assert _captions(bare) == ["Table 1. All cases"]
    mapped = _build(tmp_path, example_data, [{"test_case_table": {"title": "Cases", "source": "Own work"}}])
    assert _captions(mapped) == ["Table 1. Cases"]
    assert any("Own work" in p.text for p in docx.Document(str(mapped.output)).paragraphs)


@pytest.mark.parametrize("filters, ids", [
    ({"use_case": "UC-1.01"}, ["TC-01"]),
    ({"module": "M1"}, ["TC-01", "TC-02"]),
    ({"module": "M2"}, ["TC-03"]),
    ({"level": "system"}, ["TC-01", "TC-04"]),
    ({"priority": "high"}, ["TC-01", "TC-04"]),
    ({"module": "M1", "priority": "low"}, ["TC-02"]),
])
def test_the_summary_table_filters_its_rows(filters, ids, tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_table": filters}])
    assert [row[0] for row in _tables(report.output)[0][1:]] == ids and report.warnings == []


def test_a_filter_that_selects_nothing_writes_no_table_and_warns(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_table": {"use_case": "UC-2.03"}}])
    assert report.tables == 0 and _tables(report.output) == []
    assert report.warnings == ["section 'Cases', block 'test_case_table': no test case matches the filter; no table was written"]
    report = _build(tmp_path, example_data, [{"test_case_table": "Cases"}], cases=[])
    assert report.tables == 0
    assert report.warnings == ["section 'Cases', block 'test_case_table': the model has no test cases; no table was written"]
    report = _build(tmp_path, example_data, [{"test_case_cards": {"level": "unit"}}])
    assert report.tables == 0 and len(report.warnings) == 1 and "block 'test_case_cards'" in report.warnings[0]


def test_a_card_has_a_row_for_each_field_with_content(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_card": "TC-01"}])
    assert report.tables == 1 and _captions(report) == ["Table 1. Test case TC-01: Book a free slot"]
    assert _tables(report.output)[0] == [
        ["ID", "TC-01"], ["Name", "Book a free slot"], ["Use case", "UC-1.01 Book appointment"],
        ["Requirements", "FR-01, NFR-03"], ["Level", "System"], ["Type", "functional"], ["Priority", "High"],
        ["Preconditions", "Signed in.\nPet registered."], ["Test data", "Pet: Rex"],
        ["Steps", "1. Search the pet.\n2. Pick a slot.\nExpected result: The slot is shown as taken.\n3. Confirm."],
        ["Expected result", "The appointment is stored."], ["Status", "Passed"],
    ]


def test_a_card_leaves_out_the_fields_without_content(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_card": {"id": "TC-04", "title": "Load test"}}])
    assert _captions(report) == ["Table 1. Load test"]
    assert [row[0] for row in _tables(report.output)[0]] == ["ID", "Name", "Requirements", "Level", "Type", "Priority", "Steps",
                                                             "Expected result", "Status"]


def test_a_card_whose_steps_all_have_an_expected_result_has_no_overall_row(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_card": "TC-02"}])
    rows = dict(row for row in _tables(report.output)[0])
    assert rows["Steps"] == "1. Move it.\nExpected result: Moved." and "Expected result" not in rows and rows["Status"] == "Not run"


def test_the_cards_come_one_per_test_case_with_filters(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_cards": None}])
    assert report.tables == 4 and _captions(report)[3] == "Table 4. Test case TC-04: Response time"
    report = _build(tmp_path, example_data, [{"test_case_cards": {"module": "M1", "source": "Own work"}}])
    assert [t[0][1] for t in _tables(report.output)] == ["TC-01", "TC-02"]
    report = _build(tmp_path, example_data, [{"test_case_cards": {"priority": "high"}}])
    assert [t[0][1] for t in _tables(report.output)] == ["TC-01", "TC-04"]


def test_the_coverage_table_lists_every_requirement_with_its_test_cases(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_coverage_table": None}])
    assert _captions(report) == ["Table 1. Test coverage"]
    rows = _tables(report.output)[0]
    assert rows[0] == ["ID", "Requirement", "Test cases"]
    assert [r[0] for r in rows[1:]] == ["FR-01", "FR-02", "FR-03", "FR-04", "FR-05", "FR-06", "NFR-01", "NFR-02", "NFR-03"]
    by_id = {r[0]: r for r in rows[1:]}
    assert by_id["FR-01"] == ["FR-01", "Book appointment", "TC-01"]
    assert by_id["FR-02"] == ["FR-02", "Manage appointment", "TC-02"]      # covered through the use case
    assert by_id["NFR-03"] == ["NFR-03", "Booking in one screen", "TC-01"]
    assert by_id["FR-03"][2] == "—" and by_id["NFR-02"][2] == "—"
    assert by_id["FR-05"][2] == "TC-03"


def test_the_coverage_table_by_use_case(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_coverage_table": {"scope": "use_cases", "title": "By use case"}}])
    assert _captions(report) == ["Table 1. By use case"]
    rows = _tables(report.output)[0]
    assert rows[0] == ["ID", "Use case", "Test cases"] and len(rows) == 9
    assert rows[1] == ["UC-1.01", "Book appointment", "TC-01"] and rows[2] == ["UC-1.02", "Reschedule appointment", "TC-02"]
    assert rows[3][2] == "—" and rows[6] == ["UC-2.01", "Record visit", "TC-03"]


def test_the_coverage_table_takes_a_title_alone(tmp_path, example_data):
    assert _captions(_build(tmp_path, example_data, [{"test_coverage_table": "Traceability of tests"}])) == ["Table 1. Traceability of tests"]


def test_the_blocks_follow_the_language_of_the_document(tmp_path, example_data):
    report = _build(tmp_path, example_data, [{"test_case_table": None}, {"test_case_card": "TC-01"}, {"test_coverage_table": None},
                                             {"test_coverage_table": {"scope": "use_cases"}}], language="es")
    tables = _tables(report.output)
    assert tables[0][0] == ["ID", "Nombre", "Cubre", "Nivel", "Prioridad"] and tables[0][1][3:] == ["Sistema", "Alta"]
    labels = [row[0] for row in tables[1]]
    assert labels == ["ID", "Nombre", "Caso de uso", "Requerimientos", "Nivel", "Tipo", "Prioridad", "Precondiciones",
                      "Datos de prueba", "Pasos", "Resultado esperado", "Estado"]
    assert dict(tables[1])["Estado"] == "Aprobada"
    assert "Resultado esperado: The slot is shown as taken." in dict(tables[1])["Pasos"]
    assert tables[2][0] == ["ID", "Requerimiento", "Casos de prueba"] and tables[2][4][2] == "—"
    assert tables[3][0] == ["ID", "Caso de uso", "Casos de prueba"]
    assert [c.split(".")[0] for c in _captions(report)] == ["Tabla 1", "Tabla 2", "Tabla 3", "Tabla 4"]
    assert _captions(report)[0].endswith("Casos de prueba") and _captions(report)[2].endswith("Cobertura de pruebas")


@pytest.mark.parametrize("block, message", [
    ({"test_case_card": "TC-404"}, "test case 'TC-404' is not defined in the model"),
    ({"test_case_card": {"id": "TC-01", "colour": "blue"}}, "unknown option(s) colour"),
    ({"test_case_card": {"title": "No id"}}, "the id of a test case is required"),
    ({"test_case_table": {"use_case": "UC-9.99"}}, "use case 'UC-9.99' is not defined in the model"),
    ({"test_case_table": {"module": "M9"}}, "module 'M9' is not defined in the model"),
    ({"test_case_table": {"level": "smoke"}}, "unknown level 'smoke' (use unit, integration, system or acceptance)"),
    ({"test_case_table": {"priority": "urgent"}}, "unknown priority 'urgent' (use high, medium or low)"),
    ({"test_case_table": {"colour": "blue"}}, "unknown option(s) colour"),
    ({"test_case_cards": {"module": "M9"}}, "module 'M9' is not defined in the model"),
    ({"test_case_cards": {"level": "smoke"}}, "unknown level 'smoke'"),
    ({"test_case_cards": {"priority": "urgent"}}, "unknown priority 'urgent'"),
    ({"test_case_cards": {"use_case": "UC-9.99"}}, "use case 'UC-9.99' is not defined in the model"),
    ({"test_case_cards": {"title": "x"}}, "unknown option(s) title"),
    ({"test_coverage_table": {"scope": "modules"}}, "unknown scope 'modules' (use requirements or use_cases)"),
    ({"test_coverage_table": {"colour": "blue"}}, "unknown option(s) colour"),
])
def test_a_wrong_reference_or_option_stops_the_build_naming_section_and_block(block, message, tmp_path, example_data, capsys):
    spec = _spec(tmp_path, [block], _model(tmp_path, example_data))
    assert main(["build", spec, "-o", str(tmp_path / "out.docx")]) == 1
    err = capsys.readouterr().err
    name = next(iter(block))
    assert message in err and "section 'Cases'" in err and f"block '{name}'" in err
    assert err.count(name) == 1 and not (tmp_path / "out.docx").exists()


def test_the_blocks_need_a_project_model(tmp_path, capsys):
    spec = tmp_path / "document.yaml"
    spec.write_text(yaml.safe_dump({"document": {"title": "T", "project": "P", "responsible": "Jane Doe", "date": "2026-01-15"}, "sections": [{"heading": "S", "content": [{"test_case_table": None}]}]}),
                    encoding="utf-8")
    assert main(["build", str(spec), "-o", str(tmp_path / "out.docx")]) == 1
    assert "block 'test_case_table' needs a project model" in capsys.readouterr().err


def test_a_build_with_an_invalid_test_case_stops_at_the_model(tmp_path, example_data, capsys):
    bad = [case(use_case="UC-9.99")]
    spec = _spec(tmp_path, [{"test_case_table": None}], _model(tmp_path, example_data, bad))
    assert main(["build", spec, "-o", str(tmp_path / "out.docx")]) == 1
    assert "the project model has 1 error(s)" in capsys.readouterr().err and not (tmp_path / "out.docx").exists()


def test_check_prints_the_test_case_issues(tmp_path, example_data, capsys):
    model = _model(tmp_path, example_data, [case(use_case="UC-9.99")])
    assert main(["check", str(model)]) == 1
    assert "unknown-use-case: test case 'TC-01' names use case 'UC-9.99'" in capsys.readouterr().out


# ---------------------------------------------------------------- the example
def test_the_example_test_cases_cover_the_whole_model(example_project):
    assert len(example_project.test_cases) >= 8
    assert validate(example_project) == []


def test_the_example_test_plan_builds_with_the_four_blocks(tmp_path):
    report = build_document(EXAMPLE / "test-plan.yaml", tmp_path / "plan.docx")
    assert report.warnings == [] and report.tables > 10
    captions = _captions(report)
    assert "Table 3. Summary of the test cases" in captions
    assert sum("Test case TC-" in c for c in captions) == 15
    assert captions[-2:] == ["Table 22. Test cases that cover each requirement", "Table 23. Test cases of each use case"]
    assert main(["inspect", str(report.output)]) == 0


# ---------------------------------------------------------------- the summary line of `sedocs check`
def test_check_counts_the_test_cases_of_a_model_that_has_them(tmp_path, example_data, capsys):
    example_data.pop("plan")                                             # the plan adds its own count
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(example_data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    summary = capsys.readouterr().out.strip().splitlines()[-1]
    assert summary == ("Appointment Booking System: 8 use cases, 6 functional and 3 non-functional requirements, "
                       "15 test cases; 0 errors, 0 warnings")


def test_check_keeps_its_summary_for_a_model_without_test_cases(tmp_path, example_data, capsys):
    example_data.pop("plan")
    path = _model(tmp_path, example_data, cases=None)
    assert main(["check", str(path)]) == 0
    summary = capsys.readouterr().out.strip().splitlines()[-1]
    assert summary == "Appointment Booking System: 8 use cases, 6 functional and 3 non-functional requirements; 0 errors, 0 warnings"
