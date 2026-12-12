"""Structure diagrams as a whole: how the registry, the model check, the command line and the document
builder reach the class and entity-relationship types, and the data dictionary block built from an
entity-relationship entry."""
import shutil

import docx
import pytest
import yaml

from sedocs_ai.cli import main
from sedocs_ai.diagrams import ENTRY_TYPES, STRUCTURE_TYPES, check_entry, find, render_entry
from sedocs_ai.docinfo import inspect_docx
from sedocs_ai.document import build_document
from sedocs_ai.model import Project, has_errors, validate
from sedocs_ai.usecase import DiagramError

from conftest import EXAMPLE

HAS_CONVERTER = any(shutil.which(tool) for tool in ("rsvg-convert", "inkscape", "magick"))
EXAMPLE_IDS = {"class": "CD-01", "er": "ER-01"}

SHELTER = {"id": "ER-9", "type": "er",
           "entities": [
               {"id": "owner", "name": "Owner", "description": "A person who owns pets.",
                "attributes": [{"name": "id", "type": "integer", "pk": True, "description": "Surrogate key."},
                               {"name": "email", "type": "varchar(120)", "required": True, "unique": True}]},
               {"id": "pet", "name": "Pet",
                "attributes": [{"name": "id", "type": "integer", "pk": True},
                               {"name": "owner_id", "type": "integer", "fk": "owner", "required": True,
                                "description": "Who owns the pet."},
                               {"name": "nickname", "type": "varchar(40)"}]}],
           "relationships": [{"from": "owner", "to": "pet", "from_card": "1", "to_card": "0..*", "label": "owns"}]}


def codes(issues, level="error"):
    return {issue.code for issue in issues if issue.level == level}


# ---------------------------------------------------------------- registry, check, command line, figures
def test_the_structure_types_are_entry_types():
    assert STRUCTURE_TYPES == ("class", "er") and set(STRUCTURE_TYPES) < set(ENTRY_TYPES)


@pytest.mark.parametrize("kind", STRUCTURE_TYPES)
def test_every_type_checks_and_draws_its_example(kind, example_project):
    entry = find(example_project, EXAMPLE_IDS[kind])
    assert entry["type"] == kind
    assert check_entry(entry, example_project) == []
    svg, warnings = render_entry(entry, example_project)
    assert svg.startswith("<?xml") and svg.rstrip().endswith("</svg>") and warnings == []


@pytest.mark.parametrize("kind", STRUCTURE_TYPES)
def test_an_empty_entry_is_reported_with_its_id_and_never_drawn(kind, example_project):
    entry = {"id": "X-1", "type": kind}
    issues = check_entry(entry, example_project)
    assert has_errors(issues) and all(issue.message.startswith("diagram 'X-1':") for issue in issues)
    with pytest.raises(DiagramError, match="diagram 'X-1':"):
        render_entry(entry, example_project)


def test_the_model_check_reports_structure_entries_and_keeps_their_ids_unique(example_data):
    example_data["diagrams"].append({"id": "ER-01", "type": "class", "classes": []})
    found = validate(Project(example_data))
    assert "duplicate-id" in codes(found)
    assert any(issue.level == "error" and issue.message.startswith("diagram 'ER-01':") and issue.code != "duplicate-id"
               for issue in found)


@pytest.mark.parametrize("kind", STRUCTURE_TYPES)
def test_render_draws_a_structure_diagram_by_its_id(kind, tmp_path, capsys):
    target = tmp_path / f"{kind}.svg"
    model = str(EXAMPLE / "project.yaml")
    assert main(["render", kind, model, "--diagram-id", EXAMPLE_IDS[kind], "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8").rstrip().endswith("</svg>")
    assert "WARNING" not in capsys.readouterr().out
    assert main(["render", kind, model, "--diagram-id", EXAMPLE_IDS[kind], "--title", "X", "-o", str(target)]) == 1
    assert f"--title does not apply to a diagram of type {kind}" in capsys.readouterr().err
    assert main(["render", kind, model, "-o", str(target)]) == 1
    assert "name it with --diagram-id" in capsys.readouterr().err


def test_render_refuses_an_id_of_another_type(tmp_path, capsys):
    model, target = str(EXAMPLE / "project.yaml"), str(tmp_path / "x.svg")
    assert main(["render", "er", model, "--diagram-id", "CD-01", "-o", target]) == 1
    assert "diagram 'CD-01' is of type 'class', not 'er'" in capsys.readouterr().err
    assert main(["render", "usecase", model, "--diagram-id", "ER-01", "-o", target]) == 1
    assert "diagram 'ER-01' is of type 'er', not 'usecase'" in capsys.readouterr().err


def _spec(tmp_path, content: list, model=None, language=None) -> str:
    spec = {"model": str(model or EXAMPLE / "project.yaml"),
            "document": {"title": "Structure", "responsible": "Jane Doe", "date": "2026-01-15"},
            "sections": [{"heading": "Data", "content": content}]}
    if language:
        spec["document"]["language"] = language
    path = tmp_path / "document.yaml"
    path.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(path)


@pytest.mark.skipif(not HAS_CONVERTER, reason="no SVG converter installed")
@pytest.mark.parametrize("kind", STRUCTURE_TYPES)
def test_a_figure_draws_a_structure_diagram_by_its_id(kind, tmp_path):
    spec = _spec(tmp_path, [{"figure": {"title": f"A {kind} diagram", "diagram": EXAMPLE_IDS[kind]}}])
    report = build_document(spec, str(tmp_path / "out.docx"))
    assert report.figures == 1 and report.warnings == []


# ---------------------------------------------------------------- data dictionary
def _model(tmp_path, example_data, entry=SHELTER):
    example_data["diagrams"] = [entry]
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(example_data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def _tables(path) -> list[list[list[str]]]:
    return [[[cell.text for cell in row.cells] for row in table.rows] for table in docx.Document(str(path)).tables]


def test_data_dictionary_writes_one_captioned_table_per_entity(tmp_path, example_data):
    spec = _spec(tmp_path, [{"data_dictionary": "ER-9"}], _model(tmp_path, example_data))
    report = build_document(spec, str(tmp_path / "out.docx"))
    assert report.tables == 2 and report.warnings == []
    info = inspect_docx(report.output)
    assert [c["text"].rstrip(".") for c in info["captions"]] == ["Table 1. Data dictionary: Owner", "Table 2. Data dictionary: Pet"]
    owner, pet = _tables(report.output)
    assert owner[0] == ["Attribute", "Type", "Key", "Required", "Description"]
    assert owner[1] == ["id", "integer", "PK", "Yes", "Surrogate key."]
    assert owner[2] == ["email", "varchar(120)", "—", "Yes", "—"]
    assert pet[2] == ["owner_id", "integer", "FK → Owner", "Yes", "Who owns the pet."]
    assert pet[3] == ["nickname", "varchar(40)", "—", "No", "—"]
    text = "\n".join(p.text for p in docx.Document(str(report.output)).paragraphs)
    assert "A person who owns pets." in text


def test_data_dictionary_marks_a_column_that_is_both_keys(tmp_path, example_data):
    entry = yaml.safe_load(yaml.safe_dump(SHELTER))
    entry["entities"][1]["attributes"][1]["pk"] = True
    report = build_document(_spec(tmp_path, [{"data_dictionary": "ER-9"}], _model(tmp_path, example_data, entry)),
                            str(tmp_path / "out.docx"))
    assert _tables(report.output)[1][2][2] == "PK, FK → Owner"


def test_data_dictionary_takes_a_title_and_a_choice_of_entities(tmp_path, example_data):
    block = {"data_dictionary": {"diagram": "ER-9", "entities": ["pet"], "title": "Columns"}}
    report = build_document(_spec(tmp_path, [block], _model(tmp_path, example_data)), str(tmp_path / "out.docx"))
    assert report.tables == 1
    assert [c["text"].rstrip(".") for c in inspect_docx(report.output)["captions"]] == ["Table 1. Columns: Pet"]


def test_data_dictionary_headers_follow_the_language_of_the_document(tmp_path, example_data):
    spec = _spec(tmp_path, [{"data_dictionary": "ER-9"}], _model(tmp_path, example_data), language="es")
    report = build_document(spec, str(tmp_path / "out.docx"))
    owner = _tables(report.output)[0]
    assert owner[0] == ["Atributo", "Tipo", "Clave", "Obligatorio", "Descripción"] and owner[1][3] == "Sí"
    assert inspect_docx(report.output)["captions"][0]["text"].startswith("Tabla 1. Diccionario de datos: Owner")


@pytest.mark.parametrize("block, message", [
    ("ER-404", "diagram 'ER-404' is not defined under 'diagrams' in the model"),
    ("AD-01", "diagram 'AD-01' is of type 'activity'; a data dictionary needs a diagram of type 'er'"),
    ({"diagram": "ER-01", "entities": ["nobody"]}, "entity 'nobody' is not defined in diagram 'ER-01'"),
    ({"diagram": "ER-01", "colour": "blue"}, "unknown option(s) colour"),
    ({"title": "No diagram"}, "data_dictionary needs the id of a diagram of type 'er'"),
])
def test_data_dictionary_stops_the_build_on_a_wrong_reference(block, message, tmp_path, capsys):
    spec = _spec(tmp_path, [{"data_dictionary": block}])
    assert main(["build", spec, "-o", str(tmp_path / "out.docx")]) == 1
    err = capsys.readouterr().err
    assert message in err and "section 'Data'" in err and not (tmp_path / "out.docx").exists()


@pytest.mark.parametrize("block, message", [
    ({"diagram": "ER-01", "colour": "blue"}, "block 'data_dictionary': unknown option(s) colour"),
    ({"diagram": "ER-01", "entities": "pet"}, "block 'data_dictionary': 'entities' is a list of entity ids"),
])
def test_data_dictionary_names_its_block_once_in_an_error(block, message, tmp_path, capsys):
    spec = _spec(tmp_path, [{"data_dictionary": block}])
    assert main(["build", spec, "-o", str(tmp_path / "out.docx")]) == 1
    err = capsys.readouterr().err
    assert message in err and err.count("data_dictionary") == 1 and not (tmp_path / "out.docx").exists()


def test_the_example_document_has_a_data_dictionary(tmp_path):
    report = build_document(EXAMPLE / "document.yaml", tmp_path / "example.docx")
    captions = [c["text"] for c in inspect_docx(report.output)["captions"]]
    assert sum("Data dictionary: " in text for text in captions) == 6


def test_the_starter_model_mentions_structure_diagrams(tmp_path):
    assert main(["init", str(tmp_path)]) == 0
    text = (tmp_path / "project.yaml").read_text(encoding="utf-8")
    assert all(f"type: {kind}" in text for kind in STRUCTURE_TYPES)


def test_the_commented_diagrams_of_the_starter_model_are_valid_once_uncommented(tmp_path, capsys):
    assert main(["init", str(tmp_path)]) == 0
    path = tmp_path / "project.yaml"
    text = path.read_text(encoding="utf-8")
    start = text.index("# diagrams:")
    block = "\n".join(line[2:] if line.startswith("# ") else line.lstrip("#") for line in text[start:].splitlines())
    path.write_text(text[:start] + block + "\n", encoding="utf-8")
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["diagrams"]
    assert {entry["type"] for entry in entries} == set(ENTRY_TYPES)
    capsys.readouterr()
    assert main(["check", str(path)]) == 0
    assert "0 errors, 0 warnings" in capsys.readouterr().out
    for entry in entries:
        assert main(["render", entry["type"], str(path), "--diagram-id", entry["id"],
                     "-o", str(tmp_path / f"{entry['id']}.svg")]) == 0


@pytest.mark.parametrize("change", [
    lambda entry: entry["entities"][0].update(description=["not", "text"]),
    lambda entry: entry.update(entities="owner"),
])
def test_a_value_of_the_wrong_shape_in_an_er_entry_is_reported_as_er_invalid(change, example_project):
    entry = yaml.safe_load(yaml.safe_dump(SHELTER))
    change(entry)
    assert "er-invalid" in codes(check_entry(entry, example_project))
