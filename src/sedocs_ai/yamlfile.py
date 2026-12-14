"""Checks shared by every YAML file the tool reads: the project model, a spec and a profile."""
from __future__ import annotations

import re

import yaml

# Characters XML cannot hold, so neither can a .docx, a .pptx or an SVG: the control characters other than tab,
# line feed and carriage return, half of a surrogate pair, and the two code points Unicode never assigns.
_UNWRITABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")


class UnusableYaml(yaml.YAMLError):
    """YAML that is well written but cannot become values."""


def parse(text: str):
    """`yaml.safe_load` whose every failure is a `yaml.YAMLError`, so one `except` of the caller covers them all."""
    try:
        return yaml.safe_load(text)
    except ValueError as exc:              # a date that does not exist, such as 2027-02-30
        raise UnusableYaml(f"a value cannot be read ({exc})") from exc
    except RecursionError as exc:
        raise UnusableYaml("the values are nested too deep") from exc


def why_unreadable(exc: Exception) -> str:
    """The reason a file could not be read as text, for an error message."""
    return getattr(exc, "strerror", None) or "it is not a text file"


def unwritable(value, where: str = "") -> str | None:
    """The first text of a YAML value that holds a character a document cannot hold, as a sentence that names
    its place (`sections[0].heading`) and the character (`U+000C`); None when there is none."""
    if isinstance(value, str):
        found = _UNWRITABLE.search(value)
        if found:
            return (f"the text at {where or 'the top'} holds U+{ord(found.group()):04X}, "
                    "a character a document cannot hold; remove it")
    elif isinstance(value, dict):
        for key, item in value.items():
            said = unwritable(key, f"a key of {where or 'the top'}") if isinstance(key, str) else None
            said = said or unwritable(item, f"{where}.{key}" if where else str(key))
            if said:
                return said
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            said = unwritable(item, f"{where}[{index}]")
            if said:
                return said
    return None
