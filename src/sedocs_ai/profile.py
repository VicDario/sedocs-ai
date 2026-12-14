"""Document profiles: the look and the rules of a family of documents.

A profile is a YAML mapping merged over DEFAULT. It can point to a Word template of the
organisation, set the output language, the caption position, the table look and so on.
"""
from __future__ import annotations

import copy
import math
import os
import re
import stat
from pathlib import Path

import yaml

from .yamlfile import parse, unwritable, why_unreadable

DEFAULT: dict = {
    "name": "default",
    "language": None,                  # falls back to the document, then to the project model
    "template": None,                  # path to a .docx whose styles, header and footer are reused
    "content_marker": "{{content}}",   # paragraph of the template that the content replaces
    "page": {"size": "letter", "margin_cm": 2.5},
    "fonts": {"body": "Arial", "size": 11},
    "paragraph": {"align": "justify", "line_spacing": 1.15, "space_after": 8},
    "colors": {"accent": "374151", "header_text": "FFFFFF", "label_fill": "F3F4F6", "border": "9CA3AF",
               "muted": "6B7280"},
    "headings": {"numbered": True},
    "captions": {"position": "above", "source_line": False, "size": 9},
    "tables": {"font_size": 9, "justify_wide": False, "wide_percent": 30},
    "figures": {"max_width_in": 6.3, "max_height_in": 7.5},
    "citations": {"word_fields": True},
    "cover": {"enabled": "auto", "logo": None},   # auto: built-in cover unless a template is used
    "toc": False,
    # A deck reads language, fonts.body, colors and this section; a document ignores it.
    "slides": {"size": "16:9", "font_size": 20, "min_font_size": 14, "table_font_size": 16, "min_table_font_size": 10},
}


class ProfileError(Exception):
    pass


# Ranges of the numeric settings: (lowest, highest, what it is). The highest value is a size nobody would print; it also
# keeps the loops that fit text into a slide bounded. A size is a size in points, anything else a plain number.
SIZE, NUMBER = "a size in points", "a number"
RANGES = {
    ("page", "margin_cm"): (0, 10, NUMBER),
    ("fonts", "size"): (4, 72, SIZE),
    ("paragraph", "line_spacing"): (0.5, 5, NUMBER),
    ("paragraph", "space_after"): (0, 200, NUMBER),
    ("captions", "size"): (4, 72, SIZE),
    ("tables", "font_size"): (4, 72, SIZE),
    ("tables", "wide_percent"): (0, 100, NUMBER),
    ("figures", "max_width_in"): (0.1, 100, NUMBER),
    ("figures", "max_height_in"): (0.1, 100, NUMBER),
    ("slides", "font_size"): (6, 120, SIZE),
    ("slides", "min_font_size"): (6, 120, SIZE),
    ("slides", "table_font_size"): (6, 120, SIZE),
    ("slides", "min_table_font_size"): (6, 120, SIZE),
}
COLORS = ("accent", "header_text", "label_fill", "border", "muted")
TEXTS = (("name",), ("language",), ("content_marker",), ("template",), ("cover", "logo"))
SWITCHES = (("headings", "numbered"), ("tables", "justify_wide"), ("citations", "word_fields"), ("toc",))
HEX_COLOR = re.compile(r"#?([0-9A-Fa-f]{6})")


def _found(value) -> str:
    """What a wrong value was, for a message: text and numbers as written, anything else by its kind."""
    if isinstance(value, bool):
        return "true or false"
    if value is None:
        return "nothing"
    if isinstance(value, (int, float)):
        try:
            text = str(value)
        except ValueError:                  # Python does not write out an integer of thousands of digits
            return "a number too large to write down"
        return text if len(text) <= 40 else f"a number of {len(text.lstrip('-'))} digits"
    if isinstance(value, str):
        text = value if len(value) <= 40 else value[:37] + "..."
        return f"'{text}'" if text.isprintable() else "text with a character that cannot be shown"
    if isinstance(value, dict):
        return "a mapping"
    if isinstance(value, (list, tuple)):
        return "a list"
    return "a value of another kind"


def _usable_number(value, low, high) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return low <= value <= high


def _is_switch(value) -> bool:
    """True or false, also in the forms that have always been read as one: 0, 1 and a setting left empty."""
    return isinstance(value, bool) or value is None or (isinstance(value, int) and value in (0, 1))


def _check_values(profile: dict) -> None:
    """Every setting of DEFAULT has the kind of value the builders need; the colours are normalised."""
    for (section, key), (low, high, what) in RANGES.items():
        value = profile[section][key]
        if not _usable_number(value, low, high):
            raise ProfileError(f"{section}.{key} must be {what}, {low} or more and {high} at most, found: {_found(value)}")
    for key in COLORS:
        value = profile["colors"][key]
        if isinstance(value, int) and not isinstance(value, bool) and 100000 <= value <= 999999:
            value = str(value)              # six decimal digits written without quotes: the digits are all there
        found = HEX_COLOR.fullmatch(value) if isinstance(value, str) else None
        if not found:
            raise ProfileError(f"colors.{key} must be six hexadecimal digits such as 374151 "
                               f"(a leading # is accepted, a number must be written in quotes), found: {_found(value)}")
        profile["colors"][key] = found.group(1)
    body = profile["fonts"]["body"]
    if not isinstance(body, str) or not body.strip():
        raise ProfileError(f"fonts.body must be the name of a font, found: {_found(body)}")
    for path in TEXTS:
        holder, key = (profile, path[0]) if len(path) == 1 else (profile[path[0]], path[1])
        value = holder[key]
        if isinstance(value, float) or (isinstance(value, int) and not isinstance(value, bool) and abs(value) < 10 ** 40):
            holder[key] = str(value)        # a name that is a number, written without quotes
        elif value is not None and not isinstance(value, str):
            raise ProfileError(f"{'.'.join(path)} must be text, found: {_found(value)}")
    for path in SWITCHES:
        holder, key = (profile, path[0]) if len(path) == 1 else (profile[path[0]], path[1])
        if not _is_switch(holder[key]):
            raise ProfileError(f"{'.'.join(path)} must be true or false, found: {_found(holder[key])}")
        holder[key] = bool(holder[key])
    line = profile["captions"]["source_line"]
    if _is_switch(line):
        profile["captions"]["source_line"] = bool(line)
    elif not isinstance(line, str):
        raise ProfileError(f"captions.source_line must be true, false or the text of the line, found: {_found(line)}")
    enabled = profile["cover"]["enabled"]
    if _is_switch(enabled):
        profile["cover"]["enabled"] = bool(enabled)
    elif enabled != "auto":
        raise ProfileError(f"cover.enabled must be true, false or 'auto', found: {_found(enabled)}")


def _merge(base: dict, extra: dict, where: str = "profile") -> dict:
    for key, value in extra.items():
        if key not in base:
            raise ProfileError(f"unknown {where} setting '{key}' (known: {', '.join(sorted(base))})")
        if isinstance(base[key], dict):
            if not isinstance(value, dict):
                raise ProfileError(f"{where}.{key} must be a mapping of settings, not {_found(value)}")
            _merge(base[key], value, f"{where}.{key}")
        else:
            base[key] = value
    return base


def _why_unusable(exc: Exception) -> str:
    """Why a file name cannot be looked up, in a few words and without the name."""
    if isinstance(exc, ValueError):
        return "the name holds a null character"
    return (exc.strerror or "the name cannot be looked up") if isinstance(exc, OSError) else str(exc)


def _is_file(path: Path) -> bool:
    """Whether `path` is a file. A path the system cannot look at (a name too long, for one) raises `OSError` on
    every version of Python; `Path.is_file` only does so before 3.14."""
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def load_profile(ref, base_dir: Path) -> dict:
    """`ref` is None or 'default', a path to a profile YAML file, or an inline mapping."""
    profile = copy.deepcopy(DEFAULT)
    anchor = Path(base_dir)
    if ref in (None, "default"):
        extra: dict = {}
    elif isinstance(ref, dict):
        extra = ref
    else:
        try:
            path = (anchor / str(ref)).resolve()
            found = _is_file(path)
        except (OSError, ValueError) as exc:
            raise ProfileError(f"the profile path cannot be used: {_why_unusable(exc)}") from exc
        if not found:
            raise ProfileError(f"profile not found: {path}")
        try:
            extra = parse(path.read_text(encoding="utf-8")) or {}
        except (OSError, UnicodeDecodeError) as exc:
            raise ProfileError(f"cannot read {path}: {why_unreadable(exc)}") from exc
        except yaml.YAMLError as exc:
            raise ProfileError(f"{path} is not valid YAML: {exc}") from exc
        if not isinstance(extra, dict):
            raise ProfileError(f"{path} must contain a YAML mapping")
        said = unwritable(extra)
        if said:
            raise ProfileError(f"{path}: {said}")
        anchor = path.parent
    _merge(profile, extra)
    _check_values(profile)
    for section, key in (("template", None), ("cover", "logo")):
        value = profile[section] if key is None else profile[section][key]
        if value:
            try:
                resolved = (anchor / value).resolve()
                found = _is_file(resolved)
            except (OSError, ValueError) as exc:
                raise ProfileError(f"{section if key is None else f'{section}.{key}'}: {_why_unusable(exc)}") from exc
            if not found:
                raise ProfileError(f"file named in the profile not found: {resolved}")
            if key is None:
                profile[section] = resolved
            else:
                profile[section][key] = resolved
    if profile["captions"]["position"] not in ("above", "below"):
        raise ProfileError("captions.position must be 'above' or 'below'")
    if profile["paragraph"]["align"] not in ("justify", "left"):
        raise ProfileError("paragraph.align must be 'justify' or 'left'")
    if profile["page"]["size"] not in ("letter", "a4"):
        raise ProfileError("page.size must be 'letter' or 'a4'")
    slides = profile["slides"]
    if slides["size"] not in ("16:9", "4:3"):
        raise ProfileError("slides.size must be '16:9' or '4:3'")
    for small, large in (("min_font_size", "font_size"), ("min_table_font_size", "table_font_size")):
        if slides[small] > slides[large]:
            raise ProfileError(f"slides.{small} cannot be larger than slides.{large}")
    if profile["cover"]["enabled"] == "auto":
        profile["cover"]["enabled"] = profile["template"] is None
    return profile
