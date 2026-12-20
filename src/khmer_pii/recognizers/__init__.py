from .address import KhmerAddressRecognizer
from .bank_account import KhmerBankAccountRecognizer
from .base import KhmerBaseRecognizer, KhmerRegexRecognizer, normalize_text, resolve_overlaps
from .national_id import KhmerNationalIdRecognizer
from .passport import KhmerPassportRecognizer
from .person import KhmerPersonRecognizer
from .phone import KhmerPhoneRecognizer

__all__ = [
    "KhmerAddressRecognizer",
    "KhmerBankAccountRecognizer",
    "KhmerBaseRecognizer",
    "KhmerNationalIdRecognizer",
    "KhmerPassportRecognizer",
    "KhmerPersonRecognizer",
    "KhmerPhoneRecognizer",
    "KhmerRegexRecognizer",
    "normalize_text",
    "resolve_overlaps",
]
