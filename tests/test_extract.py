"""Reflow: a PDF hard-wraps every line, and a citation must not inherit the wrap."""
from __future__ import annotations

from ada.extract import _reflow


def test_a_sentence_wrapped_across_a_blank_line_is_joined() -> None:
    lines = [
        "يجب الإبلاغ عن أي حادث أمني أو اشتباه في تسريب بيانات إلى فريق أمن المعلومات خلال أربع",
        "",
        "وعشرين (٢٤) ساعة من اكتشافه.",
    ]
    joined = _reflow(lines)
    assert len(joined) == 1
    assert joined[0].endswith("خلال أربع وعشرين (٢٤) ساعة من اكتشافه.")


def test_a_finished_line_starts_a_new_block() -> None:
    lines = ["Official working hours are 9am to 5pm, Sunday to Thursday.", "Friday is the weekly day off."]
    assert _reflow(lines) == lines


def test_a_short_heading_keeps_its_own_line() -> None:
    lines = ["Information security", "Any security incident must be reported within twenty-four (24) hours of discovery."]
    assert _reflow(lines) == lines


def test_a_hyphenated_wrap_is_joined_without_adding_a_space() -> None:
    """The hyphen stays: every source character is kept, so offsets still line up."""
    lines = ["An employee may request external training after approval from their direct mana-", "ger and from HR."]
    assert _reflow(lines) == [
        "An employee may request external training after approval from their direct mana-ger and from HR."
    ]
