"""Input normalisation: the most common real-life failures are typo'd emails and messy phone numbers."""
import pytest

from astra.validation import clean_name, normalize_email, normalize_phone, suggest_email


@pytest.mark.parametrize("raw", ["09171234567", "+639171234567", "0917 123 4567", "0917-123-4567",
                                 "639171234567", "9171234567", "(0917) 123.4567", " 0917 123 4567 "])
def test_ph_mobile_formats_normalize_to_e164(raw):
    assert normalize_phone(raw) == "+639171234567"


def test_ph_landline_and_international_are_kept():
    assert normalize_phone("(02) 8123 4567") == "+63281234567"
    assert normalize_phone("+1 415 555 0100") == "+14155550100"


@pytest.mark.parametrize("junk", ["", "12345", "abc", "0917123", "091712345678901", "+63 917", "1234567890123456",
                                  "0000000000", "09171234567 ext 2"])
def test_junk_phone_numbers_rejected(junk):
    assert normalize_phone(junk) is None


def test_email_normalized():
    assert normalize_email("  Juan.Dela.Cruz@GMAIL.com ") == "juan.dela.cruz@gmail.com"


@pytest.mark.parametrize("bad", ["", "juan", "juan@", "@gmail.com", "juan@gmail", "ju an@gmail.com",
                                 "juan@@gmail.com", "juan@gmail..com", "juan@gmail.com\nBcc: x@y.com", "a" * 250 + "@x.com"])
def test_invalid_emails_rejected(bad):
    assert normalize_email(bad) is None


@pytest.mark.parametrize("typo,fixed", [
    ("juan@gmial.com", "juan@gmail.com"), ("juan@gmal.com", "juan@gmail.com"), ("juan@gamil.com", "juan@gmail.com"),
    ("juan@gmail.con", "juan@gmail.com"), ("juan@gmail.co", "juan@gmail.com"), ("juan@yahoo.con", "juan@yahoo.com"),
    ("juan@yaho.com", "juan@yahoo.com"), ("juan@hotmial.com", "juan@hotmail.com"), ("juan@outlok.com", "juan@outlook.com"),
    ("juan@icloud.co", "juan@icloud.com"), ("juan@up.edu.ph.com", None),
])
def test_email_typo_suggestions(typo, fixed):
    assert suggest_email(typo) == fixed


@pytest.mark.parametrize("ok", ["juan@gmail.com", "juan@yahoo.com", "a@up.edu.ph", "x@company.ph", "y@ymail.com"])
def test_no_suggestion_for_correct_addresses(ok):
    assert suggest_email(ok) is None


@pytest.mark.parametrize("raw,clean", [("José Ñuñez Jr.", "José Ñuñez Jr."), ("Madonna", "Madonna"),
                                        ("  Seán   O'Brien-Smith III ", "Seán O'Brien-Smith III"),
                                        ("María\tClara", "María Clara")])
def test_names_cleaned_not_mangled(raw, clean):
    assert clean_name(raw) == clean


@pytest.mark.parametrize("bad", ["", "   ", "1234", "A", "x\x00y", "<>"])
def test_bad_names_rejected(bad):
    assert clean_name(bad) is None
