"""Tests for spancheck. Run: python -m unittest discover -s tests"""

import unittest

from spancheck import Verdict, extract_numbers, extract_quotes, normalize, verify, verify_all

LEASE = (
    "12. LATE CHARGES. If any installment of Rent is not received by Landlord "
    "within five (5) days after the due date, Tenant shall pay a late charge in "
    "the amount of five percent (5%) of the monthly rent, together with a fee of "
    "$35.00 for any check returned for insufficient funds."
)


class TestNormalize(unittest.TestCase):
    def test_collapses_whitespace_and_case(self):
        self.assertEqual(normalize("  A   B \n C "), "a b c")

    def test_curly_quotes_match_straight(self):
        self.assertEqual(normalize("“five percent”"), normalize('"five percent"'))

    def test_en_dash_matches_hyphen(self):
        self.assertEqual(normalize("30–60 days"), normalize("30-60 days"))


class TestExtraction(unittest.TestCase):
    def test_short_quotes_are_ignored(self):
        # "5%" appears verbatim in nearly any lease; it is not evidence.
        self.assertEqual(extract_quotes('The fee is "5%" of rent.'), [])

    def test_long_quotes_are_kept(self):
        quotes = extract_quotes('It says "a late charge in the amount of five percent".')
        self.assertEqual(quotes, ["a late charge in the amount of five percent"])

    def test_number_forms(self):
        self.assertEqual(extract_numbers("$1,200.00 and 5% and 30 days"), [1200.0, 5.0, 30.0])

    def test_percent_word_and_symbol_agree(self):
        self.assertEqual(extract_numbers("5 percent"), extract_numbers("5%"))


class TestVerify(unittest.TestCase):
    def test_verbatim_quote_passes(self):
        answer = 'Tenant pays "a late charge in the amount of five percent (5%) of the monthly rent."'
        self.assertIs(verify(answer, LEASE).verdict, Verdict.VERIFIED)

    def test_paraphrase_inside_quotes_fails(self):
        # Semantically right, textually invented. This is the case fuzzy matching passes.
        answer = 'Tenant pays "a late fee of 5 percent of the monthly rent."'
        result = verify(answer, LEASE)
        self.assertIs(result.verdict, Verdict.UNVERIFIED_QUOTE)
        self.assertEqual(len(result.unverified_quotes), 1)

    def test_right_quote_wrong_number(self):
        # The exact failure that survives a retrieval-only metric: correct passage
        # located, wrong figure asserted alongside it.
        answer = (
            'The returned check fee is $50.00, per "a fee of $35.00 for any check '
            'returned for insufficient funds."'
        )
        result = verify(answer, LEASE)
        self.assertIs(result.verdict, Verdict.UNGROUNDED_NUMBER)
        self.assertIn(50.0, result.ungrounded_numbers)

    def test_answer_without_quotes_is_not_evidence(self):
        self.assertIs(verify("The late fee is five percent.", LEASE).verdict, Verdict.NO_EVIDENCE)

    def test_abstention_when_source_is_silent(self):
        result = verify("Not specified in the document.", LEASE, expect_answer=False)
        self.assertIs(result.verdict, Verdict.ABSTAINED)

    def test_abstention_when_source_has_the_answer(self):
        result = verify("Not specified in the document.", LEASE, expect_answer=True)
        self.assertIs(result.verdict, Verdict.FALSE_ABSTAIN)

    def test_quote_spanning_line_breaks_still_matches(self):
        answer = 'It states "a late charge  in the\n amount of five percent".'
        self.assertIs(verify(answer, LEASE).verdict, Verdict.VERIFIED)

    def test_multiple_sources(self):
        answer = 'The fee is "$35.00 for any check returned for insufficient funds."'
        self.assertIs(verify(answer, ["unrelated text", LEASE]).verdict, Verdict.VERIFIED)

    def test_numbers_can_be_skipped(self):
        answer = 'It is $99.00, see "a fee of $35.00 for any check returned".'
        self.assertIs(verify(answer, LEASE, check_numbers=False).verdict, Verdict.VERIFIED)


class TestReport(unittest.TestCase):
    def setUp(self):
        self.report = verify_all([
            {"id": "a", "answer": 'See "a late charge in the amount of five percent".',
             "sources": LEASE},
            {"id": "b", "answer": 'See "a late fee of five percent".', "sources": LEASE},
            {"id": "c", "answer": "Not specified.", "sources": LEASE, "expect_answer": False},
        ])

    def test_rates(self):
        self.assertEqual(self.report.total, 3)
        self.assertAlmostEqual(self.report.verified_rate, 1 / 3)

    def test_abstention_excluded_from_fabrication(self):
        # One fabrication out of three, not two.
        self.assertAlmostEqual(self.report.fabrication_rate, 1 / 3)

    def test_serializable(self):
        self.assertEqual(self.report.to_dict()["by_verdict"]["verified"], 1)


if __name__ == "__main__":
    unittest.main()
