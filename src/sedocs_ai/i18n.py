"""Labels of the generated artefacts in the supported output languages."""
from __future__ import annotations

import datetime as _dt
import re

LANGUAGES = ("en", "es")

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "table": "Table",
        "figure": "Figure",
        "source_own": "Source: prepared by the authors ({year}).",
        "responsible": "Responsible",
        "date": "Date",
        "version": "Version",
        "status": "Status",
        "references": "References",
        "contents": "Contents",
        "toc_hint": "Update this table of contents in Word (right-click, Update field).",
        "system_stereotype": "«system»",
        "id": "ID",
        "name": "Name",
        "description": "Description",
        "actors": "Actors",
        "actor": "Actor",
        "kind": "Kind",
        "category": "Category",
        "requirement": "Requirement",
        "requirements": "Requirements",
        "rule": "Business rule",
        "use_case": "Use case",
        "use_cases": "Use cases",
        "relations": "Relations",
        "module": "Module",
        "purpose": "Purpose",
        "preconditions": "Preconditions",
        "postconditions": "Postconditions",
        "main_flow": "Main flow",
        "alternative_flows": "Alternative flows",
        "exceptions": "Exceptions",
        "business_rules": "Business rules",
        "use_case_card": "Use case card",
        "traceability": "Requirement traceability",
        "none": "—",
        "data_dictionary": "Data dictionary",
        "attribute": "Attribute",
        "data_type": "Type",
        "key": "Key",
        "required": "Required",
        "yes": "Yes",
        "no": "No",
        "human": "Person",
        "system": "System",
        "generalizes": "Specializes",
        "test_cases": "Test cases",
        "test_case": "Test case",
        "covers": "Covers",
        "level": "Level",
        "test_type": "Type",
        "priority": "Priority",
        "test_data": "Test data",
        "steps": "Steps",
        "expected_result": "Expected result",
        "test_coverage": "Test coverage",
        "schedule": "Schedule",
        "responsibility_matrix": "Responsibility matrix",
        "wbs_code": "WBS",
        "task": "Task",
        "start": "Start",
        "end": "End",
        "working_days": "Days",
        "depends_on": "Depends on",
        "raci_legend": "R: responsible. A: accountable. C: consulted. I: informed.",
        "level_unit": "Unit",
        "level_integration": "Integration",
        "level_system": "System",
        "level_acceptance": "Acceptance",
        "priority_high": "High",
        "priority_medium": "Medium",
        "priority_low": "Low",
        "status_not_run": "Not run",
        "status_passed": "Passed",
        "status_failed": "Failed",
        "status_blocked": "Blocked",
        "lcid": "1033",
    },
    "es": {
        "table": "Tabla",
        "figure": "Figura",
        "source_own": "Fuente: elaboración propia ({year}).",
        "responsible": "Responsable",
        "date": "Fecha",
        "version": "Versión",
        "status": "Estado",
        "references": "Referencias",
        "contents": "Contenido",
        "toc_hint": "Actualice esta tabla de contenido en Word (clic derecho, Actualizar campo).",
        "system_stereotype": "«sistema»",
        "id": "ID",
        "name": "Nombre",
        "description": "Descripción",
        "actors": "Actores",
        "actor": "Actor",
        "kind": "Tipo",
        "category": "Categoría",
        "requirement": "Requerimiento",
        "requirements": "Requerimientos",
        "rule": "Regla de negocio",
        "use_case": "Caso de uso",
        "use_cases": "Casos de uso",
        "relations": "Relaciones",
        "module": "Módulo",
        "purpose": "Propósito",
        "preconditions": "Precondiciones",
        "postconditions": "Postcondiciones",
        "main_flow": "Flujo básico",
        "alternative_flows": "Flujos alternativos",
        "exceptions": "Excepciones",
        "business_rules": "Reglas de negocio",
        "use_case_card": "Ficha del caso de uso",
        "traceability": "Trazabilidad de requerimientos",
        "none": "—",
        "data_dictionary": "Diccionario de datos",
        "attribute": "Atributo",
        "data_type": "Tipo",
        "key": "Clave",
        "required": "Obligatorio",
        "yes": "Sí",
        "no": "No",
        "human": "Persona",
        "system": "Sistema",
        "generalizes": "Especializa a",
        "test_cases": "Casos de prueba",
        "test_case": "Caso de prueba",
        "covers": "Cubre",
        "level": "Nivel",
        "test_type": "Tipo",
        "priority": "Prioridad",
        "test_data": "Datos de prueba",
        "steps": "Pasos",
        "expected_result": "Resultado esperado",
        "test_coverage": "Cobertura de pruebas",
        "schedule": "Cronograma",
        "responsibility_matrix": "Matriz de responsabilidades",
        "wbs_code": "EDT",
        "task": "Tarea",
        "start": "Inicio",
        "end": "Fin",
        "working_days": "Días",
        "depends_on": "Depende de",
        "raci_legend": "R: responsable. A: aprobador. C: consultado. I: informado.",
        "level_unit": "Unitaria",
        "level_integration": "Integración",
        "level_system": "Sistema",
        "level_acceptance": "Aceptación",
        "priority_high": "Alta",
        "priority_medium": "Media",
        "priority_low": "Baja",
        "status_not_run": "No ejecutada",
        "status_passed": "Aprobada",
        "status_failed": "Fallida",
        "status_blocked": "Bloqueada",
        "lcid": "3082",
    },
}

_MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"],
    "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
           "octubre", "noviembre", "diciembre"],
}

_MONTHS_SHORT = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
}


def language(code: str | None) -> str:
    """'en', 'es' or a locale such as 'es-CL'; anything else is an error rather than a guess."""
    text = str(code or "en").strip().lower()
    base = text.replace("_", "-").split("-")[0]
    if base not in LANGUAGES or not re.fullmatch(r"[a-z]{2}(-[a-z0-9]{2,4})?", text.replace("_", "-")):
        raise ValueError(f"unsupported language '{code}': use one of {', '.join(LANGUAGES)}")
    return base


def t(lang: str, key: str, **values) -> str:
    text = LABELS[language(lang)][key]
    return text.format(**values) if values else text


def format_date(value, lang: str, short: bool = False) -> str:
    """Dates given as YAML dates are written out in the output language; text is kept as given.

    `short` gives the form for a table cell: 'Jan 4, 2027' and '4 ene 2027'.
    """
    if isinstance(value, _dt.datetime):
        value = value.date()
    if not isinstance(value, _dt.date):
        return str(value)
    if short:
        name = _MONTHS_SHORT[language(lang)][value.month - 1]
        return f"{value.day} {name.lower()} {value.year}" if language(lang) == "es" else f"{name} {value.day}, {value.year}"
    month = _MONTHS[language(lang)][value.month - 1]
    if language(lang) == "es":
        return f"{value.day} de {month} de {value.year}"
    return f"{month} {value.day}, {value.year}"


def month_names(lang: str, short: bool = False) -> list[str]:
    """The twelve month names of a language, January first; `short` gives the three-letter forms."""
    return list((_MONTHS_SHORT if short else _MONTHS)[language(lang)])


def ordinal_edition(edition, lang: str) -> str:
    """'2' becomes '2nd ed.' in English and '2.ª ed.' in Spanish; other text is kept as given."""
    text = str(edition).strip()
    if not text.isdigit():
        return text
    n = int(text)
    if language(lang) == "es":
        return f"{n}.ª ed."
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix} ed."
