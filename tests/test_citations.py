import xml.etree.ElementTree as ET

import pytest

from sedocs_ai import citations as C


def text(source, lang="en"):
    return "".join(run for run, _ in C.reference_runs(C.normalise(source), lang))


BOOK = {"id": "som11", "type": "book", "authors": [{"family": "Sommerville", "given": "Ian"}], "year": 2011,
        "title": "Software engineering", "edition": 9, "publisher": "Pearson"}
TWO = {"id": "pm", "type": "book", "authors": ["Pressman, Roger S.", "Maxim, Bruce R."], "year": 2020,
       "title": "Software engineering: A practitioner's approach", "edition": 9, "publisher": "McGraw-Hill"}
STANDARD = {"id": "iso-25010", "type": "standard", "organization": "International Organization for Standardization",
            "year": 2011, "title": "Systems and software quality models", "number": "ISO/IEC 25010:2011"}
ARTICLE = {"id": "a1", "type": "article", "authors": ["Boehm, Barry", "Basili, Victor R.", "Rombach, Dieter"],
           "year": 2001, "title": "Software defect reduction top 10 list", "journal": "Computer", "volume": 34,
           "issue": 1, "pages": "135-137", "doi": "10.1109/2.962984"}


def test_reference_entries_follow_apa_7():
    assert text(BOOK) == "Sommerville, I. (2011). Software engineering (9th ed.). Pearson."
    assert text(BOOK, "es") == "Sommerville, I. (2011). Software engineering (9.ª ed.). Pearson."
    assert text(TWO) == ("Pressman, R. S., & Maxim, B. R. (2020). Software engineering: A practitioner's approach "
                         "(9th ed.). McGraw-Hill.")
    assert text(STANDARD) == ("International Organization for Standardization. (2011). Systems and software quality "
                              "models (ISO/IEC 25010:2011).")
    assert text(ARTICLE) == ("Boehm, B., Basili, V. R., & Rombach, D. (2001). Software defect reduction top 10 list. "
                             "Computer, 34(1), 135-137. https://doi.org/10.1109/2.962984")


def test_titles_are_italic_where_apa_asks_for_it():
    assert [run for run, italic in C.reference_runs(C.normalise(BOOK), "en") if italic] == ["Software engineering"]
    assert [run for run, italic in C.reference_runs(C.normalise(ARTICLE), "en") if italic] == ["Computer, 34"]


def test_in_text_citations():
    assert C.in_text(C.normalise(BOOK)) == "Sommerville, 2011"
    assert C.in_text(C.normalise(TWO)) == "Pressman & Maxim, 2020"
    assert C.in_text(C.normalise(ARTICLE)) == "Boehm et al., 2001"
    assert C.in_text(C.normalise(STANDARD)) == "International Organization for Standardization, 2011"
    assert C.in_text(C.normalise({**STANDARD, "cite": "ISO, 2011"})) == "ISO, 2011"


def test_raw_overrides_and_sorting():
    assert text({**BOOK, "apa": "Custom entry."}) == "Custom entry."
    ordered = sorted((C.normalise(s) for s in (TWO, BOOK, STANDARD, ARTICLE)), key=C.sort_key)
    assert [s["id"] for s in ordered] == ["a1", "iso-25010", "pm", "som11"]


def test_invalid_sources_are_rejected():
    for bad in ({"title": "No id"}, {"id": "x", "title": "No author"}, {"id": "x", "organization": "Org"},
                {"id": "x", "organization": "Org", "title": "T", "type": "podcast"}):
        with pytest.raises(C.CitationError):
            C.normalise(bad)


def test_word_source_list_is_valid_xml():
    xml = C.sources_xml([C.normalise(s) for s in (BOOK, STANDARD, ARTICLE)])
    root = ET.fromstring(xml)
    tags = [el.text for el in root.iter(f"{{{C.B_NS}}}Tag")]
    assert tags == ["som11", "iso25010", "a1"]


# ---------------------------------------------------------------- what a source may hold (unit D)
@pytest.mark.parametrize("authors, found", [(5, "a number"), (1.5, "a number"), (True, "true or false"),
                                            ("Cockburn, Alistair", "text"), ({"family": "Cockburn"}, "a mapping")])
def test_the_authors_of_a_source_are_a_list(authors, found):
    with pytest.raises(C.CitationError) as raised:
        C.normalise({**BOOK, "authors": authors})
    assert str(raised.value) == f"source 'som11': 'authors' must be a list, found {found}"


@pytest.mark.parametrize("change, message", [
    ({"title": ["a", "b"]}, "source 'som11': 'title' must be text, a number or a date, found a list"),
    ({"year": {"a": 1}}, "source 'som11': 'year' must be text, a number or a date, found a mapping"),
    ({"publisher": ["Pearson"]}, "source 'som11': 'publisher' must be text, a number or a date, found a list"),
    ({"edition": True}, "source 'som11': 'edition' must be text, a number or a date, found true or false"),
    ({"authors": [["Sommerville", "Ian"]]}, "source 'som11': author 1 must be text or a mapping with 'family' and 'given', found a list"),
    ({"authors": [{"family": ["Sommerville"]}]}, "source 'som11': 'family' of author 1 must be text, a number or a date, found a list"),
    ({"id": ["a"]}, "a source 'id' must be text, a number or a date, found a list"),
])
def test_the_text_of_a_source_is_text_or_a_number(change, message):
    with pytest.raises(C.CitationError) as raised:
        C.normalise({**BOOK, **change})
    assert str(raised.value) == message


def test_a_source_with_numbers_and_empty_optional_fields_is_unchanged():
    source = {**BOOK, "year": 2011, "edition": 9, "publisher": None, "journal": "", "url": None, "authors": [{"family": "Roe"}]}
    assert text(source) == "Roe. (2011). Software engineering (9th ed.)."
    assert C.normalise({**BOOK, "authors": None, "organization": "Harbor Press"})["authors"] == []
