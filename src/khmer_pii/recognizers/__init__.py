from .address import KhmerAddressRecognizer
from .bank_account import KhmerBankAccountRecognizer
from .base import KhmerBaseRecognizer, KhmerRegexRecognizer, normalize_text, resolve_overlaps
from .date_of_birth import KhmerDateOfBirthRecognizer
from .email import KhmerEmailRecognizer
from .national_id import KhmerNationalIdRecognizer
from .passport import KhmerPassportRecognizer
from .person import KhmerPersonRecognizer
from .phone import KhmerPhoneRecognizer
from .spacy_ner import SpacyNerRecognizer

__all__ = [
    "KhmerAddressRecognizer",
    "KhmerBankAccountRecognizer",
    "KhmerBaseRecognizer",
    "KhmerDateOfBirthRecognizer",
    "KhmerEmailRecognizer",
    "KhmerNationalIdRecognizer",
    "KhmerPassportRecognizer",
    "KhmerPersonRecognizer",
    "KhmerPhoneRecognizer",
    "KhmerRegexRecognizer",
    "SpacyNerRecognizer",
    "normalize_text",
    "resolve_overlaps",
]
