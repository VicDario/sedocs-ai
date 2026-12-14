"""Checks shared by every YAML file the tool reads: the project model, a spec and a profile."""
from __future__ import annotations

import re

import yaml

# Characters XML cannot hold, so neither can a .docx, a .pptx or an SVG: the control characters other than tab,
# line feed and carriage return, half of a surrogate pair, and the two code points Unicode never assigns.
_UNWRITABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")


# An anchor used through aliases counts once per use: a file of forty lines can stand for more values than a
# computer holds. No project comes near this many.
MOST_VALUES = 1_000_000
# Python refuses to write out an integer of more than 4300 digits, and every message and every title is written.
_TOO_LONG = 10 ** 4000


class UnusableYaml(yaml.YAMLError):
    """YAML that is well written but cannot become values."""


def parse(text: str):
    """`yaml.safe_load` whose every failure is a `yaml.YAMLError`, so one `except` of the caller covers them all.

    What it returns is a tree that ends: no value holds itself, and written out in full it has at most
    `MOST_VALUES` values. The code that reads it may walk it without looking back, and may write any number."""
    try:
        value = yaml.safe_load(text)
        _count(value, {}, set())
    except ValueError as exc:              # a date that does not exist, such as 2027-02-30
        raise UnusableYaml(f"a value cannot be read ({exc})") from exc
    except RecursionError as exc:
        raise UnusableYaml("the values are nested too deep") from exc
    return value


def _count(value, counted: dict[int, int], open_now: set[int]) -> int:
    """How many values `value` holds once every alias is written out. Each shared value is counted once and its
    count reused, so the work grows with the size of the file and not with what the file stands for."""
    if not isinstance(value, (dict, list, tuple)):
        if isinstance(value, int) and not -_TOO_LONG < value < _TOO_LONG:
            raise UnusableYaml("a number has more than 4000 digits")
        return 1
    key = id(value)
    if key in counted:
        return counted[key]
    if key in open_now:
        raise UnusableYaml("a value refers to itself (an anchor is used inside its own value)")
    open_now.add(key)
    total = 1
    if isinstance(value, dict):
        for name in value:                  # a key is a single value, or a few of them
            _count(name, counted, open_now)
    for item in (value.values() if isinstance(value, dict) else value):
        total += _count(item, counted, open_now)
        if total > MOST_VALUES:
            raise UnusableYaml(f"the values repeat one another too many times (more than {MOST_VALUES} values "
                               "once every alias is written out)")
    open_now.discard(key)
    counted[key] = total
    return total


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
