import copy

import pytest

from sedocs_ai.model import ModelError, Project, has_errors, load_project, validate


def codes(issues, level=None):
    return [i.code for i in issues if level is None or i.level == level]


def test_example_project_is_valid(example_project):
    issues = validate(example_project)
    assert not has_errors(issues), [str(i) for i in issues]
    assert codes(issues, "warning") == []


def test_duplicate_ids_are_errors(example_data):
    example_data["use_cases"].append(copy.deepcopy(example_data["use_cases"][0]))
    issues = validate(Project(example_data))
    assert "duplicate-id" in codes(issues, "error")


def test_unknown_references_are_errors(example_data):
    uc = example_data["use_cases"][0]
    uc["actors"] = ["ghost"]
    uc["requirements"] = ["FR-99"]
    uc["includes"] = ["UC-9.99"]
    uc["module"] = "M9"
    found = codes(validate(Project(example_data)), "error")
    assert {"unknown-actor", "unknown-requirement", "unknown-use-case", "unknown-module"} <= set(found)


def test_self_reference_and_include_cycle(example_data):
    first, second = example_data["use_cases"][0], example_data["use_cases"][1]
    first["includes"] = [second["id"]]
    second["includes"] = [first["id"]]
    second["extends"] = [{"target": second["id"]}]
    found = codes(validate(Project(example_data)), "error")
    assert "include-cycle" in found and "self-reference" in found


def test_gaps_are_warnings_not_errors(example_data):
    example_data["requirements"]["functional"].append({"id": "FR-77", "name": "Export data"})
    example_data["actors"].append({"id": "auditor", "name": "Auditor"})
    example_data["use_cases"].append({"id": "UC-9.01", "name": "Do something"})
    issues = validate(Project(example_data))
    assert not has_errors(issues)
    assert {"uncovered-requirement", "unused-actor", "orphan-use-case", "untraced-use-case"} <= set(codes(issues, "warning"))


def test_extends_accepts_plain_ids_and_conditions(example_data):
    uc = example_data["use_cases"][0]
    uc["extends"] = ["UC-1.02", {"target": "UC-1.03", "condition": "slot is taken"}]
    project = Project(example_data)
    assert project.use_cases[0]["extends"] == [
        {"target": "UC-1.02", "condition": ""},
        {"target": "UC-1.03", "condition": "slot is taken"},
    ]


def test_unreadable_models_raise(tmp_path):
    bad = tmp_path / "project.yaml"
    bad.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ModelError):
        load_project(bad)
    with pytest.raises(ModelError):
        load_project(tmp_path / "missing.yaml")
    with pytest.raises(ModelError):
        Project({"project": {"name": "X", "language": "fr"}})


def test_unreadable_files_and_loose_language_codes_are_model_errors(tmp_path):
    with pytest.raises(ModelError, match="cannot be read"):
        load_project(tmp_path)                              # a directory, not a file
    for code in ("english", "e", "fr-FR"):
        with pytest.raises(ModelError, match="unsupported language"):
            Project({"project": {"name": "X", "language": code}})
    assert Project({"project": {"name": "X", "language": "es-CL"}}).language == "es"


def test_context_flows_with_unknown_keys_are_errors(example_data):
    # An unquoted comma inside {...} splits the label and leaves a stray key behind.
    example_data["context"]["flows"].append({"actor": "receptionist", "direction": "in", "label": "Client",
                                             "pet and appointment data": None})
    assert "unknown-key" in codes(validate(Project(example_data)), "error")


# ---------------------------------------------------------------------- files the parser reads but cannot use
@pytest.mark.parametrize("text, reason", [
    ("project: {name: P}\nplan: {start: 2027-02-30, tasks: [{id: a, name: A, duration: 1}]}\n", "a value cannot be read"),
    ("project: {name: P}\nactors: [{id: a, name: A, description: 0000-01-01}]\n", "a value cannot be read"),
    ("project: {name: P}\nnotes: " + "[" * 3000 + "]" * 3000 + "\n", "the values are nested too deep"),
])
def test_yaml_that_cannot_become_values_is_a_model_error(tmp_path, text, reason):
    path = tmp_path / "project.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ModelError) as raised:
        load_project(path)
    assert str(raised.value).startswith(f"{path} is not valid YAML: {reason}")


@pytest.mark.parametrize("text, where, code", [
    ('project: {name: P}\nactors: [{id: a, name: "A\\0B"}]\n', "actors[0].name", "U+0000"),
    ('project: {name: "Clinic\\e"}\n', "project.name", "U+001B"),
    ('project: {name: P}\nuse_cases: [{id: U1, name: One, main_flow: ["ok", "second\\fpage"]}]\n', "use_cases[0].main_flow[1]", "U+000C"),
    ('project: {name: P}\nactors: [{id: a, name: "A\\ud800"}]\n', "actors[0].name", "U+D800"),
])
def test_a_character_no_output_can_hold_is_a_model_error_that_names_its_place(tmp_path, text, where, code):
    path = tmp_path / "project.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ModelError) as raised:
        load_project(path)
    assert str(raised.value) == f"{path}: the text at {where} holds {code}, a character a document cannot hold; remove it"


def test_tabs_and_line_breaks_in_a_model_are_kept(tmp_path):
    path = tmp_path / "project.yaml"
    path.write_text('project: {name: P}\nactors: [{id: a, name: "Front\\tdesk", description: "one\\ntwo"}]\n', encoding="utf-8")
    actor = load_project(path).actors[0]
    assert (actor["name"], actor["description"]) == ("Front\tdesk", "one\ntwo")


# ---------------------------------------------------------------------- anchors and aliases
LAYERS = "\n".join(["a0: &a0 [hi, hi]"] + [f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 40)]) + "\n"


@pytest.mark.parametrize("extra, reason", [
    ("notes: &x [*x]\n", "a value refers to itself"),
    ("notes: &x {again: {and_again: *x}}\n", "a value refers to itself"),
    (LAYERS, "the file holds too many values (more than 1000000, counting each use of an alias)"),
])
def test_values_that_refer_to_themselves_or_repeat_without_end_are_a_model_error(tmp_path, extra, reason):
    path = tmp_path / "project.yaml"
    path.write_text("project: {name: P}\n" + extra, encoding="utf-8")
    with pytest.raises(ModelError) as raised:
        load_project(path)
    assert str(raised.value).startswith(f"{path} is not valid YAML: {reason}")


def test_a_value_written_once_and_used_several_times_is_still_read(tmp_path):
    path = tmp_path / "project.yaml"
    path.write_text("project: {name: P}\nactors:\n  - &desk {id: desk, name: Front desk}\n  - {id: vet, name: Vet}\n"
                    "shared: [*desk, *desk, [*desk, *desk]]\n", encoding="utf-8")
    assert load_project(path).data["shared"][2][1]["name"] == "Front desk"


def test_the_most_values_a_file_may_hold_is_a_limit_with_or_without_aliases(tmp_path, monkeypatch):
    from sedocs_ai import yamlfile

    monkeypatch.setattr(yamlfile, "MOST_VALUES", 12)
    path = tmp_path / "project.yaml"
    path.write_text("project: {name: P}\nnotes: [1, 2, 3, 4, 5, 6, 7, 8]\n", encoding="utf-8")       # 12 values in all
    assert load_project(path).data["notes"][-1] == 8
    path.write_text("project: {name: P}\nnotes: [1, 2, 3, 4, 5, 6, 7, 8, 9]\n", encoding="utf-8")
    with pytest.raises(ModelError) as raised:
        load_project(path)
    assert str(raised.value) == f"{path} is not valid YAML: the file holds too many values (more than 12, counting each use of an alias)"
