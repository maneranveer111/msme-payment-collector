from datetime import date
from decimal import Decimal

import pytest

from app.domain.reminders import Tone
from app.domain.templates import (
    Channel,
    Language,
    ReminderParams,
    find_forbidden_words,
    format_inr,
    render_reminder,
)

_FORBIDDEN_WORDS = [
    "arrest",
    "police",
    "jail",
    "criminal",
    "fir",
    "blacklist",
    "defame",
    "shame",
    "harass",
    "threat",
    # Hindi equivalents
    "गिरफ्तार",
    "पुलिस",
    "जेल",
    "आपराधिक",
    "बदनाम",
    "धमकी",
    # Gujarati equivalents
    "ધરપકડ",
    "પોલીસ",
    "જેલ",
    "ગુનાહિત",
    "બદનામ",
    "ધમકી",
]


def _params(**overrides) -> ReminderParams:
    defaults = dict(
        business_name="Ramesh Engineering Works",
        buyer_name="ABC Industries",
        invoice_number="INV-2026-001",
        invoice_date=date(2026, 8, 1),
        appointed_day=date(2026, 9, 15),
        amount_due=Decimal("200000.00"),
        interest_to_date=Decimal("3149.41"),
        days_overdue=15,
        disputed_amount=None,
        deadline_date=date(2026, 10, 10),
        buyer_type="company",
        contact_name="Ramesh Patel",
        contact_phone="+919876543210",
    )
    defaults.update(overrides)
    return ReminderParams(**defaults)


def test_format_inr_indian_grouping() -> None:
    assert format_inr(Decimal("200000.00")) == "2,00,000.00"
    assert format_inr(Decimal("1234567.50")) == "12,34,567.50"
    assert format_inr(Decimal("500.00")) == "500.00"


@pytest.mark.parametrize("tone", list(Tone))
@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("channel", list(Channel))
def test_all_18_templates_render_no_placeholders_no_forbidden_words(
    tone: Tone, lang: Language, channel: Channel
) -> None:
    p = _params()
    msg1 = render_reminder(tone, lang, channel, p)
    msg2 = render_reminder(tone, lang, channel, p)
    assert msg1 == msg2
    assert msg1.text.strip()
    assert "{" not in msg1.text and "}" not in msg1.text

    combined = f"{msg1.subject}\n{msg1.text}\n{msg1.html}"
    assert not find_forbidden_words(combined), (
        f"Forbidden words found in {tone}/{lang}/{channel}: {find_forbidden_words(combined)}"
    )
    assert "principal/total amount due" not in msg1.text
    if lang == Language.EN:
        assert "already made this payment" in msg1.text
    elif lang == Language.HI:
        assert "पहले ही कर दिया है" in msg1.text
    elif lang == Language.GU:
        assert "પહેલેથી જ કરી દીધી હોય" in msg1.text

    if channel == Channel.WHATSAPP:
        assert len(msg1.text) <= 900
        assert "| --- |" not in msg1.text


def test_formal_msme1_only_for_company_and_disputed_note() -> None:
    comp = render_reminder(
        Tone.FORMAL,
        Language.EN,
        Channel.EMAIL,
        _params(buyer_type="company", disputed_amount=Decimal("25000.00")),
    )
    assert "MSME-1" in comp.text
    assert "37(2)(g)" in comp.text
    assert "25,000.00" in comp.text

    prop = render_reminder(
        Tone.FORMAL,
        Language.EN,
        Channel.EMAIL,
        _params(buyer_type="proprietorship"),
    )
    assert "MSME-1" not in prop.text


def test_html_output_escapes_script_and_quotes() -> None:
    xss = _params(
        buyer_name='<script>alert("xss")</script>',
        business_name='O\'Reilly & "Sons"',
    )
    msg = render_reminder(Tone.POLITE, Language.EN, Channel.EMAIL, xss)
    assert "<script>" not in msg.html
    assert "&lt;script&gt;" in msg.html
    assert "&quot;" in msg.html


@pytest.mark.parametrize(
    "sentence",
    [
        "we will start blacklisting you",
        "this is harassment",
        "a threatening notice",
        "defamation case",
        "you should be ashamed",
        "I will call the police",
    ],
)
def test_forbidden_word_stem_checker_flags_abusive_sentences(sentence: str) -> None:
    assert find_forbidden_words(sentence), f"Expected '{sentence}' to be flagged"


def test_forbidden_word_stem_checker_allows_confirm() -> None:
    assert find_forbidden_words("please confirm the payment date") == []


def test_marathi_templates_ddmmyyyy_inr_escaping_and_signature() -> None:
    from app.domain.reminders import Tone
    from app.domain.templates import Channel, Language, ReminderParams, render_reminder

    p = ReminderParams(
        business_name="Shree <Enterprises>",
        buyer_name="Buyer & Sons",
        invoice_number="INV-MR-1",
        invoice_date=date(2026, 10, 20),
        appointed_day=date(2026, 12, 4),
        amount_due=Decimal("103149.41"),
        interest_to_date=Decimal("3149.41"),
        days_overdue=22,
        deadline_date=date(2027, 1, 2),
        contact_name="",
        contact_phone="",
    )
    for tone in (Tone.POLITE, Tone.FIRM, Tone.FORMAL):
        for ch in (Channel.EMAIL, Channel.WHATSAPP):
            msg = render_reminder(tone, Language.MR, ch, p)
            assert "{" not in msg.text and "}" not in msg.text
            assert "1,03,149.41" in msg.text
            assert "04/12/2026" in msg.text
            assert "2026-12-04" not in msg.text
            assert find_forbidden_words(msg.text) == []
            assert "&lt;Enterprises&gt;" in msg.html
            if ch == Channel.WHATSAPP:
                assert len(msg.text) <= 900
    # No duplicate business name in signature when contact_name and contact_phone are empty
    formal_email = render_reminder(Tone.FORMAL, Language.MR, Channel.EMAIL, p)
    assert formal_email.text.endswith("आपला विश्वासू,\nShree <Enterprises>")


def test_marathi_forbidden_words() -> None:
    for w in ("अटक", "पोलीस", "तुरुंग", "गुन्हेगार", "काळी यादी", "बदनामी", "लाज", "छळ", "धमकी"):
        assert find_forbidden_words(f"आम्ही {w} करू") != []
