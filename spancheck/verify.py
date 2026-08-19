"""Verify that an answer's quoted spans and numbers actually appear in its sources.

The check is deliberately strict. A quote counts as grounded only if the exact
character sequence survives in the source after whitespace and punctuation
normalization -- not if it is merely similar. Fuzzy matching is what lets a
wrong answer score as correct.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

# Curly quotes, dashes and non-breaking spaces differ between a PDF and a model's
# echo of it. Normalizing them is not leniency -- the characters carry no meaning.
_TRANSLATIONS = {
    0x2018: "'", 0x2019: "'", 0x201A: "'", 0x201B: "'",
    0x201C: '"', 0x201D: '"', 0x201E: '"', 0x201F: '"',
    0x2010: "-", 0x2011: "-", 0x2012: "-", 0x2013: "-", 0x2014: "-", 0x2015: "-",
    0x00A0: " ", 0x2007: " ", 0x202F: " ", 0x2009: " ",
}

# Minimum length for a quoted span to be worth checking. Shorter fragments
# ("5%", "the") appear verbatim in almost any document by chance, so treating
# them as evidence would inflate the pass rate.
MIN_QUOTE_LEN = 12

_QUOTE_RE = re.compile(r'"([^"]+)"')

# $1,200.00 | 1,200 | 5% | 5.5 percent | 30 days
_NUMBER_RE = re.compile(
    r"""
    (?P<currency>\$\s?\d[\d,]*(?:\.\d+)?)
    | (?P<percent>\d[\d,]*(?:\.\d+)?\s?(?:%|percent))
    | (?P<plain>\b\d[\d,]*(?:\.\d+)?\b)
    """,
    re.VERBOSE | re.IGNORECASE,
)

_ABSTAIN_PATTERNS = (
    "not found", "not specified", "not stated", "does not specify",
    "does not state", "no information", "cannot determine", "unable to determine",
    "i don't know", "i do not know", "not mentioned", "insufficient information",
)


class Verdict(str, Enum):
    """Outcome for a single answer. Ordered from best to worst."""

    VERIFIED = "verified"
    UNGROUNDED_NUMBER = "ungrounded_number"
    UNVERIFIED_QUOTE = "unverified_quote"
    NO_EVIDENCE = "no_evidence"
    ABSTAINED = "abstained"
    FALSE_ABSTAIN = "false_abstain"


def normalize(text: str) -> str:
    """Collapse the differences that carry no meaning, keep every one that does."""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.translate(_TRANSLATIONS)
    return " ".join(text.lower().split())


def parse_number(raw: str) -> float | None:
    """'$1,200.00' -> 1200.0, '5 percent' -> 5.0. None if it will not parse."""
    cleaned = raw.strip().lower().replace("$", "").replace(",", "")
    cleaned = cleaned.replace("percent", "").replace("%", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def extract_quotes(answer: str) -> list[str]:
    """Quoted spans long enough to function as evidence.

    Curly quotation marks are folded to straight ones before extraction --
    models emit both, often in the same answer, and a quote missed here would
    be scored as an answer with no evidence at all.
    """
    found = _QUOTE_RE.findall((answer or "").translate(_TRANSLATIONS))
    return [q for q in found if len(q.strip()) >= MIN_QUOTE_LEN]


def extract_numbers(text: str) -> list[float]:
    """Every number in the text, normalized to floats and deduped."""
    values: list[float] = []
    for match in _NUMBER_RE.finditer(text or ""):
        value = parse_number(match.group(0))
        if value is not None and value not in values:
            values.append(value)
    return values


def is_abstention(answer: str) -> bool:
    normalized = normalize(answer)
    return any(pattern in normalized for pattern in _ABSTAIN_PATTERNS)


def quote_is_grounded(quote: str, haystack: str) -> bool:
    """Exact containment, with one allowance.

    American quoting convention puts the closing period inside the quotation
    mark, so a model quoting mid-sentence source text routinely emits
    '"...of the monthly rent."' where the document reads '...of the monthly
    rent, together with'. Stripping trailing sentence punctuation before the
    retry costs no strictness: everything before it must still match verbatim.
    """
    needle = normalize(quote)
    if needle and needle in haystack:
        return True
    trimmed = needle.rstrip(".,;:")
    return bool(trimmed) and trimmed in haystack


@dataclass
class Result:
    """What the checker concluded about one answer, and why."""

    id: str
    verdict: Verdict
    quotes_checked: int = 0
    quotes_grounded: int = 0
    unverified_quotes: list[str] = field(default_factory=list)
    numbers_checked: int = 0
    ungrounded_numbers: list[float] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.verdict is Verdict.VERIFIED

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "verdict": self.verdict.value,
            "quotes_checked": self.quotes_checked,
            "quotes_grounded": self.quotes_grounded,
            "unverified_quotes": self.unverified_quotes,
            "numbers_checked": self.numbers_checked,
            "ungrounded_numbers": self.ungrounded_numbers,
        }


def verify(
    answer: str,
    sources: list[str] | str,
    *,
    id: str = "",
    expect_answer: bool = True,
    check_numbers: bool = True,
) -> Result:
    """Check one answer against the sources it claims to draw from.

    Args:
        answer: the model's answer, with evidence in double quotes.
        sources: the retrieved chunks or full documents the answer may cite.
        id: identifier carried through to the report.
        expect_answer: True if the source really does contain an answer. Lets an
            abstention be scored as a miss (FALSE_ABSTAIN) rather than a pass.
        check_numbers: verify every number in the answer appears in the sources.

    A refusal is never counted as correct, but it is also never counted as a
    fabrication. Collapsing those two into one number hides which failure you have.
    """
    if isinstance(sources, str):
        sources = [sources]
    haystack = " || ".join(normalize(s) for s in sources)

    if is_abstention(answer):
        verdict = Verdict.FALSE_ABSTAIN if expect_answer else Verdict.ABSTAINED
        return Result(id=id, verdict=verdict)

    quotes = extract_quotes(answer)
    result = Result(id=id, verdict=Verdict.VERIFIED, quotes_checked=len(quotes))

    if not quotes:
        result.verdict = Verdict.NO_EVIDENCE
        return result

    for quote in quotes:
        if quote_is_grounded(quote, haystack):
            result.quotes_grounded += 1
        else:
            result.unverified_quotes.append(quote.strip())

    if result.unverified_quotes:
        result.verdict = Verdict.UNVERIFIED_QUOTE
        return result

    if check_numbers:
        source_numbers = set(extract_numbers(" ".join(sources)))
        answer_numbers = extract_numbers(answer)
        result.numbers_checked = len(answer_numbers)
        result.ungrounded_numbers = [n for n in answer_numbers if n not in source_numbers]
        if result.ungrounded_numbers:
            result.verdict = Verdict.UNGROUNDED_NUMBER

    return result


@dataclass
class Report:
    """Aggregate over a run. The rates are the point; the counts explain them."""

    results: list[Result]

    @property
    def total(self) -> int:
        return len(self.results)

    def count(self, verdict: Verdict) -> int:
        return sum(1 for r in self.results if r.verdict is verdict)

    @property
    def verified_rate(self) -> float:
        return self.count(Verdict.VERIFIED) / self.total if self.total else 0.0

    @property
    def fabrication_rate(self) -> float:
        """Answers that asserted something the source does not support.

        Abstentions are excluded on purpose: a refusal is a different failure
        from a confident invention, and averaging them together hides both.
        """
        if not self.total:
            return 0.0
        bad = (
            self.count(Verdict.UNVERIFIED_QUOTE)
            + self.count(Verdict.UNGROUNDED_NUMBER)
            + self.count(Verdict.NO_EVIDENCE)
        )
        return bad / self.total

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "verified_rate": round(self.verified_rate, 4),
            "fabrication_rate": round(self.fabrication_rate, 4),
            "by_verdict": {v.value: self.count(v) for v in Verdict},
            "results": [r.to_dict() for r in self.results],
        }


def verify_all(items: list[dict], *, check_numbers: bool = True) -> Report:
    """Run `verify` over a list of {id, answer, sources, expect_answer} dicts."""
    results = [
        verify(
            item["answer"],
            item["sources"],
            id=str(item.get("id", index)),
            expect_answer=item.get("expect_answer", True),
            check_numbers=check_numbers,
        )
        for index, item in enumerate(items)
    ]
    return Report(results)
