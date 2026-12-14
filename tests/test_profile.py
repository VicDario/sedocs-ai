"""Profile settings: every setting of the profile is checked in `load_profile`, so documents and decks share the checks."""
import copy
import re
import shutil
from pathlib import Path

import pytest
import yaml

from sedocs_ai.deck import build_deck
from sedocs_ai.document import BuildError, build_document
from sedocs_ai.profile import DEFAULT, ProfileError, load_profile

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "harbor-clinic"
PYTHON_DATA = re.compile(r"\[|\]|\{|\}|None|<")


def load(tmp_path, **sections):
    return load_profile(sections, tmp_path)


def said(tmp_path, **sections) -> str:
    with pytest.raises(ProfileError) as raised:
        load(tmp_path, **sections)
    return str(raised.value)


def spec_for_document(profile) -> dict:
    return {"document": {"title": "Notes", "project": "Harbor Clinic", "date": "2026-03-02", "responsible": ["Jane Doe"]},
            "profile": profile, "sections": [{"heading": "Scope", "content": ["A paragraph."]}]}


def spec_for_deck(profile) -> dict:
    return {"deck": {"title": "Kickoff", "date": "2027-01-04", "responsible": ["Jane Doe"]}, "profile": profile,
            "slides": [{"title": "Goals", "bullets": ["Book online"]}]}


def write(tmp_path, spec, name) -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    return path


# ---------------------------------------------------------------- numbers
BAD_NUMBERS = ["abc", None, [], {}, True, -1, float("inf"), float("nan"), 10 ** 400, 1e9]


@pytest.mark.parametrize("path", [
    ("page", "margin_cm"), ("fonts", "size"), ("paragraph", "line_spacing"), ("paragraph", "space_after"),
    ("captions", "size"), ("tables", "font_size"), ("tables", "wide_percent"), ("figures", "max_width_in"),
    ("figures", "max_height_in"), ("slides", "font_size"), ("slides", "min_font_size"), ("slides", "table_font_size"),
    ("slides", "min_table_font_size"),
])
@pytest.mark.parametrize("value", BAD_NUMBERS)
def test_a_number_that_is_not_a_usable_number_names_the_setting(tmp_path, path, value):
    message = said(tmp_path, **{path[0]: {path[1]: value}})
    assert message.startswith(f"{path[0]}.{path[1]} must be a ")
    assert "\n" not in message and not PYTHON_DATA.search(message.replace(f"{path[0]}.{path[1]}", ""))


@pytest.mark.parametrize("section, key, low, high", [
    ("page", "margin_cm", 0, 10), ("fonts", "size", 4, 72), ("paragraph", "line_spacing", 0.5, 5),
    ("paragraph", "space_after", 0, 200), ("captions", "size", 4, 72), ("tables", "font_size", 4, 72),
    ("tables", "wide_percent", 0, 100), ("figures", "max_width_in", 0.1, 100), ("figures", "max_height_in", 0.1, 100),
    ("slides", "font_size", 14, 120), ("slides", "table_font_size", 10, 120),
])
def test_the_ends_of_a_range_are_accepted_and_the_next_value_is_not(tmp_path, section, key, low, high):
    assert load(tmp_path, **{section: {key: low}})[section][key] == low
    assert load(tmp_path, **{section: {key: high}})[section][key] == high
    assert said(tmp_path, **{section: {key: high * 2}}).startswith(f"{section}.{key} must be a ")
    if low and section != "slides":      # below the largest minimum the other message of the slides applies
        assert said(tmp_path, **{section: {key: low / 2}}).startswith(f"{section}.{key} must be a ")


def test_a_number_message_shows_text_and_numbers_and_describes_the_rest(tmp_path):
    assert said(tmp_path, page={"margin_cm": "abc"}) == "page.margin_cm must be a number, 0 or more and 10 at most, found: 'abc'"
    assert said(tmp_path, page={"margin_cm": 50}) == "page.margin_cm must be a number, 0 or more and 10 at most, found: 50"
    assert said(tmp_path, page={"margin_cm": None}).endswith("found: nothing")
    assert said(tmp_path, page={"margin_cm": []}).endswith("found: a list")
    assert said(tmp_path, page={"margin_cm": {"a": 1}}).endswith("found: a mapping")
    assert said(tmp_path, page={"margin_cm": True}).endswith("found: true or false")
    assert said(tmp_path, tables={"font_size": -3}) == "tables.font_size must be a size in points, 4 or more and 72 at most, found: -3"


def test_a_slide_size_message_keeps_its_start_and_adds_the_top(tmp_path):
    assert said(tmp_path, slides={"font_size": 2}).startswith("slides.font_size must be a size in points, 6 or more")
    assert said(tmp_path, slides={"font_size": 1000000000}).startswith("slides.font_size must be a size in points, 6 or more")


# ---------------------------------------------------------------- colours
@pytest.mark.parametrize("name", list(DEFAULT["colors"]))
@pytest.mark.parametrize("value", ["red", "abc", "#abc", "37415", "3741511", "#", "", 37415, ["374151"], None, True, "37 415"])
def test_a_colour_that_is_not_six_hexadecimal_digits_names_the_setting(tmp_path, name, value):
    message = said(tmp_path, colors={name: value})
    assert message.startswith(f"colors.{name} must be six hexadecimal digits")
    assert "\n" not in message and not PYTHON_DATA.search(message)


def test_a_colour_may_start_with_a_hash_and_reaches_the_builders_without_it(tmp_path):
    colors = load(tmp_path, colors={"accent": "#374151", "muted": "6b7280", "border": "#9CA3af"})["colors"]
    assert colors["accent"] == "374151"
    assert colors["muted"] == "6b7280"
    assert colors["border"] == "9CA3af"
    assert load(tmp_path)["colors"] == DEFAULT["colors"]


# ---------------------------------------------------------------- text
@pytest.mark.parametrize("value", [[], {"a": 1}, 5, None, "", "   ", True])
def test_the_body_font_is_a_name(tmp_path, value):
    message = said(tmp_path, fonts={"body": value})
    assert message.startswith("fonts.body must be the name of a font")
    assert "\n" not in message and not PYTHON_DATA.search(message)


@pytest.mark.parametrize("settings, name", [
    ({"name": True}, "name"), ({"name": []}, "name"), ({"language": ["es"]}, "language"),
    ({"content_marker": {"a": 1}}, "content_marker"), ({"template": False}, "template"), ({"template": ["a.docx"]}, "template"),
    ({"cover": {"logo": True}}, "cover.logo"), ({"cover": {"logo": {}}}, "cover.logo"),
])
def test_a_setting_that_holds_text_must_hold_text(tmp_path, settings, name):
    message = said(tmp_path, **settings)
    assert message.startswith(f"{name} must be ")
    assert not PYTHON_DATA.search(message)


def test_text_settings_may_be_left_empty_where_they_are_empty_by_default(tmp_path):
    profile = load(tmp_path, language=None, content_marker=None, cover={"logo": None}, template=None)
    assert profile["language"] is None and profile["template"] is None


# ---------------------------------------------------------------- true or false
@pytest.mark.parametrize("section, key", [
    ("headings", "numbered"), ("tables", "justify_wide"), ("citations", "word_fields"),
])
@pytest.mark.parametrize("value", ["no", "yes", "false", 2, -1, 0.5, [], {}, "True"])
def test_a_true_or_false_setting_must_be_true_or_false(tmp_path, section, key, value):
    message = said(tmp_path, **{section: {key: value}})
    assert message.startswith(f"{section}.{key} must be true or false")
    assert not PYTHON_DATA.search(message)


@pytest.mark.parametrize("value", ["no", 2, []])
def test_the_table_of_contents_must_be_true_or_false(tmp_path, value):
    assert said(tmp_path, toc=value).startswith("toc must be true or false")


@pytest.mark.parametrize("value", ["yes", "Auto", 2, []])
def test_the_cover_switch_is_true_false_or_auto(tmp_path, value):
    assert said(tmp_path, cover={"enabled": value}).startswith("cover.enabled must be true, false or 'auto'")


def test_true_and_false_and_auto_are_accepted(tmp_path):
    profile = load(tmp_path, headings={"numbered": False}, toc=True, cover={"enabled": False},
                   captions={"source_line": True}, tables={"justify_wide": True}, citations={"word_fields": False})
    assert profile["headings"]["numbered"] is False and profile["toc"] is True and profile["cover"]["enabled"] is False
    assert load(tmp_path, cover={"enabled": True})["cover"]["enabled"] is True
    assert load(tmp_path)["cover"]["enabled"] is True              # auto, and no template


# ---------------------------------------------------------------- one of a list
@pytest.mark.parametrize("settings, start", [
    ({"captions": {"position": []}}, "captions.position must be 'above' or 'below'"),
    ({"captions": {"position": None}}, "captions.position must be 'above' or 'below'"),
    ({"paragraph": {"align": {}}}, "paragraph.align must be 'justify' or 'left'"),
    ({"page": {"size": ["a4"]}}, "page.size must be 'letter' or 'a4'"),
    ({"slides": {"size": 5}}, "slides.size must be '16:9' or '4:3'"),
])
def test_a_choice_of_the_wrong_kind_says_the_choices_without_python_data(tmp_path, settings, start):
    message = said(tmp_path, **settings)
    assert message.startswith(start) and not PYTHON_DATA.search(message)


def test_the_slide_sizes_message_that_exists_still_stands(tmp_path):
    assert said(tmp_path, slides={"size": "1:1"}) == "slides.size must be '16:9' or '4:3'"
    assert said(tmp_path, slides={"font_size": 12, "min_font_size": 14}) == \
        "slides.min_font_size cannot be larger than slides.font_size"
    assert said(tmp_path, captions="above").startswith("profile.captions must be a mapping")


# ---------------------------------------------------------------- names of files
def test_a_long_file_name_in_the_profile_is_one_message(tmp_path):
    for settings in ({"template": "a" * 300 + ".docx"}, {"cover": {"logo": "b" * 300 + ".png"}}):
        message = said(tmp_path, **settings)
        assert "File name too long" in message and len(message) < 200 and "\n" not in message


def test_a_null_character_in_a_file_name_of_the_profile_is_one_message(tmp_path):
    for settings, name in (({"template": "a\x00.docx"}, "template"), ({"cover": {"logo": "a\x00.png"}}, "cover.logo")):
        message = said(tmp_path, **settings)
        assert message.startswith(f"{name}: ") and "null character" in message and "\x00" not in message


@pytest.mark.parametrize("ref, reason", [("p" * 300 + ".yaml", "File name too long"), ("p\x00.yaml", "null character")])
def test_a_profile_path_that_cannot_exist_is_one_message(tmp_path, ref, reason):
    with pytest.raises(ProfileError) as raised:
        load_profile(ref, tmp_path)
    message = str(raised.value)
    assert reason in message and len(message) < 200 and "\x00" not in message and "\n" not in message


def test_a_profile_file_that_is_missing_still_says_where(tmp_path):
    with pytest.raises(ProfileError, match="profile not found: .*absent.yaml"):
        load_profile("absent.yaml", tmp_path)


# ---------------------------------------------------------------- what is accepted today stays accepted
def test_every_value_of_the_default_profile_is_accepted(tmp_path):
    profile = load_profile(copy.deepcopy(DEFAULT), tmp_path)
    expected = copy.deepcopy(DEFAULT)
    expected["cover"]["enabled"] = True
    assert profile == expected


def test_the_profile_of_the_examples_and_the_ones_the_tests_use_are_accepted(tmp_path):
    for name in ("document.yaml", "project-plan.yaml", "test-plan.yaml", "deck.yaml"):
        spec = yaml.safe_load((EXAMPLE / name).read_text(encoding="utf-8"))
        load_profile(spec.get("profile"), EXAMPLE)
    load(tmp_path, captions={"position": "below", "source_line": True}, headings={"numbered": False},
         slides={"size": "4:3", "font_size": 24, "min_font_size": 18, "table_font_size": 14}, fonts={"body": "Verdana"},
         colors={"accent": "1D4ED8"}, toc=True)


def test_a_number_may_be_a_whole_number_or_a_fraction(tmp_path):
    profile = load(tmp_path, page={"margin_cm": 2}, paragraph={"line_spacing": 1, "space_after": 6.5}, fonts={"size": 10.5})
    assert profile["page"]["margin_cm"] == 2 and profile["paragraph"]["space_after"] == 6.5


# ---------------------------------------------------------------- through the builders
@pytest.mark.parametrize("profile, message", [
    ({"page": {"margin_cm": 50}}, "page.margin_cm must be a number, 0 or more and 10 at most, found: 50"),
    ({"fonts": {"body": None}}, "fonts.body must be the name of a font"),
    ({"colors": {"accent": "red"}}, "colors.accent must be six hexadecimal digits"),
    ({"tables": {"font_size": -2}}, "tables.font_size must be a size in points, 4 or more and 72 at most, found: -2"),
    ({"headings": {"numbered": "no"}}, "headings.numbered must be true or false"),
])
def test_a_document_with_a_wrong_setting_ends_with_the_message_of_the_setting_and_writes_nothing(tmp_path, profile, message):
    out = tmp_path / "out.docx"
    with pytest.raises(BuildError) as raised:
        build_document(write(tmp_path, spec_for_document(profile), "doc.yaml"), out)
    assert str(raised.value).startswith(message)
    assert not out.exists()


@pytest.mark.parametrize("profile, message", [
    ({"colors": {"accent": 5}}, "colors.accent must be six hexadecimal digits"),
    ({"slides": {"font_size": 1000000000}}, "slides.font_size must be a size in points, 6 or more"),
    ({"slides": {"table_font_size": 1000000000}}, "slides.table_font_size must be a size in points, 6 or more"),
    ({"fonts": {"body": ["Arial"]}}, "fonts.body must be the name of a font"),
])
def test_a_deck_with_a_wrong_setting_ends_with_the_message_of_the_setting_and_writes_nothing(tmp_path, profile, message):
    out = tmp_path / "out.pptx"
    with pytest.raises(BuildError) as raised:
        build_deck(write(tmp_path, spec_for_deck(profile), "deck.yaml"), out)
    assert str(raised.value).startswith(message)
    assert not out.exists()


def test_a_colour_written_with_a_hash_builds_a_document_and_a_deck(tmp_path):
    profile = {"colors": {"accent": "#1D4ED8", "muted": "#6B7280"}}
    assert build_document(write(tmp_path, spec_for_document(profile), "doc.yaml"), tmp_path / "out.docx").output.is_file()
    assert build_deck(write(tmp_path, spec_for_deck(profile), "deck.yaml"), tmp_path / "out.pptx").output.is_file()


def test_the_examples_still_build_with_their_profile(tmp_path):
    for name in ("document.yaml", "deck.yaml"):
        shutil.copy(EXAMPLE / name, tmp_path / name)
    shutil.copy(EXAMPLE / "project.yaml", tmp_path / "project.yaml")
    for item in EXAMPLE.iterdir():
        if item.suffix in (".svg", ".png") and item.is_file():
            shutil.copy(item, tmp_path / item.name)
    assert build_document(tmp_path / "document.yaml", tmp_path / "out.docx").output.is_file()
    assert build_deck(tmp_path / "deck.yaml", tmp_path / "out.pptx").output.is_file()


# ---------------------------------------------------------------------- forms that 0.6.0 took and still mean the same
@pytest.mark.parametrize("line", [True, False, "own", "Source: Harbor Clinic"])
def test_the_source_line_of_captions_is_true_false_or_its_text(tmp_path, line):
    assert load_profile({"captions": {"source_line": line}}, tmp_path)["captions"]["source_line"] == line


@pytest.mark.parametrize("line", [["a"], {"a": 1}, 5, 2.5])
def test_a_source_line_of_another_kind_names_the_setting(tmp_path, line):
    with pytest.raises(ProfileError, match=r"^captions\.source_line must be true, false or the text of the line, found: "):
        load_profile({"captions": {"source_line": line}}, tmp_path)


def test_a_colour_of_six_decimal_digits_may_be_written_without_quotes(tmp_path):
    assert load_profile({"colors": {"accent": 374151}}, tmp_path)["colors"]["accent"] == "374151"
    for number in (37415, 3741510, 0, -374151):         # not six digits: the reader of the file has lost the zeros
        with pytest.raises(ProfileError, match=r"^colors\.accent must be six hexadecimal digits"):
            load_profile({"colors": {"accent": number}}, tmp_path)


@pytest.mark.parametrize("given, meant", [(0, False), (1, True), (None, False), (True, True), (False, False)])
def test_a_switch_written_as_zero_one_or_left_empty_keeps_its_meaning(tmp_path, given, meant):
    profile = load_profile({"headings": {"numbered": given}, "toc": given, "tables": {"justify_wide": given},
                            "cover": {"enabled": given}}, tmp_path)
    assert (profile["headings"]["numbered"], profile["toc"], profile["tables"]["justify_wide"], profile["cover"]["enabled"]) == (meant,) * 4
    for wrong in ("no", 2, [True]):
        with pytest.raises(ProfileError, match=r"^headings\.numbered must be true or false"):
            load_profile({"headings": {"numbered": wrong}}, tmp_path)


def test_a_text_setting_written_as_a_number_is_read_as_its_text(tmp_path):
    profile = load_profile({"name": 2026, "content_marker": 5}, tmp_path)
    assert (profile["name"], profile["content_marker"]) == ("2026", "5")
    with pytest.raises(ProfileError, match=r"^name must be text, found: true or false"):
        load_profile({"name": True}, tmp_path)


# ---------------------------------------------------------------------- numbers too large to write down
HUGE = int("f" * 5000, 16)              # more digits than Python turns into text


@pytest.mark.parametrize("sections, start", [
    ({"page": {"margin_cm": HUGE}}, "page.margin_cm must be a number"),
    ({"page": {"margin_cm": 10 ** 400}}, "page.margin_cm must be a number"),
    ({"slides": {"font_size": -HUGE}}, "slides.font_size must be a size in points"),
    ({"colors": {"accent": HUGE}}, "colors.accent must be six hexadecimal digits"),
    ({"fonts": {"body": HUGE}}, "fonts.body must be the name of a font"),
    ({"toc": HUGE}, "toc must be true or false"),
    ({"captions": {"source_line": HUGE}}, "captions.source_line must be true, false or the text of the line"),
])
def test_a_number_too_large_to_write_down_is_named_in_a_short_message(tmp_path, sections, start):
    message = said(tmp_path, **sections)
    assert message.startswith(start) and len(message) < 200 and "\n" not in message


def test_a_text_setting_written_as_a_number_too_large_to_write_down_is_refused(tmp_path):
    assert said(tmp_path, name=HUGE).startswith("name must be text") and len(said(tmp_path, name=HUGE)) < 200


@pytest.mark.parametrize("settings", [{"template": 5}, {"cover": {"logo": 5}}])
def test_a_file_written_as_a_number_is_looked_for_under_that_name(tmp_path, settings):
    assert said(tmp_path, **settings) == f"file named in the profile not found: {tmp_path / '5'}"
