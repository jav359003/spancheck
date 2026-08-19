"""spancheck: strict citation verification for document AI answers."""

from .verify import (
    Report,
    Result,
    Verdict,
    extract_numbers,
    extract_quotes,
    is_abstention,
    quote_is_grounded,
    normalize,
    verify,
    verify_all,
)

__version__ = "0.1.0"

__all__ = [
    "Report",
    "Result",
    "Verdict",
    "extract_numbers",
    "extract_quotes",
    "is_abstention",
    "quote_is_grounded",
    "normalize",
    "verify",
    "verify_all",
]
