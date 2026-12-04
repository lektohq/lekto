"""The vision language model's numbers checked against Tesseract's reading and the IBAN check
sum, and the numbers of Tesseract's it left out counted (`vision_check`)."""

import pytest

from lekto.core.domain.locations import Box
from lekto.core.domain.reading import PageWords, ReadWord
from lekto.core.domain.vision_check import CONFIDENT, DISPUTED, checked


def word(text: str, x: float, *, confidence: int = 100, y: float = 0.5) -> ReadWord:
    return ReadWord(text, confidence, Box(x, y, 0.08, 0.02), 0.02)


def model_words(*words: ReadWord) -> PageWords:
    return PageWords(1, words)


def disputed(model: PageWords, *tesseract: ReadWord) -> list[str]:
    """The texts of the model's words the check disputed."""
    (page,) = checked([model], [PageWords(1, tesseract)])
    found = [w.text for w in page.words.words if w.confidence == DISPUTED]
    assert page.disputed == len(found)
    return found


def omitted(model: PageWords, *tesseract: ReadWord) -> int:
    """How many numbers Tesseract read the model left out."""
    (page,) = checked([model], [PageWords(1, tesseract)])
    return page.omitted


def test_a_number_tesseract_read_alike_stands() -> None:
    assert disputed(model_words(word("4711", 0.1)), word("4711", 0.1, confidence=93)) == []


def test_a_number_tesseract_read_otherwise_confidently_is_unsure() -> None:
    model = model_words(word("Rechnung", 0.0), word("4741", 0.1))
    assert disputed(model, word("Rechnung", 0.0), word("4711", 0.1, confidence=93)) == ["4741"]


def test_where_tesseract_was_unsure_itself_nothing_speaks_against_the_model() -> None:
    unsure = word("4711", 0.1, confidence=CONFIDENT - 1)
    assert disputed(model_words(word("4741", 0.1)), unsure) == []


def test_only_numbers_are_compared() -> None:
    # A word without a digit, and Tesseract's word there without one.
    assert disputed(model_words(word("Rechnung", 0.1)), word("Rcchnung", 0.1)) == []
    assert disputed(model_words(word("4711", 0.1)), word("Nummer", 0.1)) == []


def test_punctuation_and_case_do_not_count() -> None:
    assert disputed(model_words(word("12.345,00", 0.1)), word("12345,00", 0.1)) == []
    assert disputed(model_words(word("AB-12", 0.1)), word("ab12", 0.1)) == []


def test_tesseract_s_words_at_the_place_make_up_what_it_read() -> None:
    """Tesseract split what the model read as one word; the model's box is an estimate."""
    model = model_words(word("123,45EUR", 0.1))
    assert disputed(model, word("123,45", 0.1), word("EUR", 0.16)) == []


def test_the_same_number_elsewhere_on_the_page_agrees() -> None:
    """The model's box of a word may lie a word apart."""
    model = model_words(word("4711", 0.1))
    assert disputed(model, word("4711", 0.5), word("0815", 0.1)) == []


def test_another_line_is_no_place_of_the_word() -> None:
    model = model_words(word("4741", 0.1))
    assert disputed(model, word("4711", 0.1, y=0.6)) == []


def test_an_iban_whose_check_sum_fails_is_unsure_whatever_tesseract_read() -> None:
    valid = ("DE89", "3704", "0044", "0532", "0130", "00")
    wrong = ("DE89", "3704", "0044", "0532", "0130", "01")
    words = [word(text, 0.1 * index) for index, text in enumerate(("IBAN:", *wrong))]
    assert disputed(model_words(*words)) == list(wrong)
    words = [word(text, 0.1 * index) for index, text in enumerate(("IBAN:", *valid))]
    assert disputed(model_words(*words)) == []
    # In one piece, and with a zero read as the letter O, as an IBAN is found in a text.
    assert disputed(model_words(word("DE89370400440532013000", 0.1))) == []
    with_o = ("DE89", "37O4", *valid[2:])
    words = [word(text, 0.1 * index) for index, text in enumerate(with_o)]
    assert disputed(model_words(*words)) == []
    # A creditor reference is no IBAN.
    assert disputed(model_words(word("RF18", 0.1), word("5390", 0.2), word("0754", 0.3))) == []


@pytest.mark.parametrize(
    "line",
    [
        # A VAT id, then the IBAN of the same footer line, both read right.
        "USt-IdNr.: DE123456789, IBAN: DE89 3704 0044 0532 0130 00",
        "USt-IdNr. DE123456789 Tel 0123 4567 89",
        "Invoice No.12345 of 12 May 2026",
    ],
)
def test_only_what_is_written_as_an_iban_is_checked_as_one(line: str) -> None:
    """A VAT id or a number after "No." begins as an IBAN does, and short words follow it: it
    is none, as none is found there in a text (`Iban.find`), and nothing of it is unsure."""
    texts = line.split()
    words = [word(text, 0.9 * index / len(texts)) for index, text in enumerate(texts)]
    assert disputed(model_words(*words)) == []


def test_an_iban_within_a_word_is_checked_too() -> None:
    wrong = ("IBAN:DE89", "3704", "0044", "0532", "0130", "01", "Bank")
    words = [word(text, 0.1 * index) for index, text in enumerate(wrong)]
    assert disputed(model_words(*words)) == list(wrong[:-1])


def test_a_word_the_model_could_not_read_stays_as_it_is() -> None:
    model = model_words(word("[unreadable]", 0.1, confidence=0))
    (page,) = checked([model], [PageWords(1, (word("4711", 0.1),))])
    assert page.disputed == 0
    assert page.words == model


def test_pages_tesseract_did_not_read_are_checked_by_their_check_sums_alone() -> None:
    model = model_words(word("4741", 0.1))
    (page,) = checked([model], [])
    assert page.disputed == 0


def test_a_number_the_model_left_out_is_counted() -> None:
    # Tesseract read the total; the model's text has the line's label alone.
    model = model_words(word("Gesamt", 0.1))
    tesseract = (word("Gesamt", 0.1), word("1.234,56", 0.6))
    assert omitted(model, *tesseract) == 1
    # No word of the model's is made unsure for it.
    assert disputed(model, *tesseract) == []


def test_a_page_the_model_read_nothing_on_lacks_every_number_tesseract_read() -> None:
    assert omitted(model_words(), word("4711", 0.1), word("12,50", 0.3), word("Summe", 0.5)) == 2


def test_a_number_the_model_wrote_elsewhere_or_split_otherwise_is_not_left_out() -> None:
    model = model_words(word("1.234,56", 0.1, y=0.2), word("12345", 0.1), word("67", 0.2))
    assert omitted(model, word("1234,56", 0.6, y=0.8), word("1234567", 0.6, y=0.9)) == 0


def test_a_number_the_model_read_otherwise_is_disputed_not_left_out() -> None:
    model = model_words(word("4741", 0.1))
    assert disputed(model, word("4711", 0.1)) == ["4741"]
    assert omitted(model, word("4711", 0.1)) == 0


def test_where_the_model_could_not_read_no_number_counts_as_left_out() -> None:
    # The place is unsure already.
    model = model_words(word("[unreadable]", 0.1, confidence=0))
    assert omitted(model, word("4711", 0.1)) == 0


def test_only_a_number_tesseract_read_confidently_is_missed() -> None:
    model = model_words(word("Gesamt", 0.1))
    assert omitted(model, word("4711", 0.6, confidence=CONFIDENT - 1)) == 0
    assert omitted(model, word("4711", 0.6, confidence=CONFIDENT)) == 1
    assert omitted(model, word("Summe", 0.6)) == 0  # no number
