"""Hidden requirements check for the AH-09 session-reuse experiment. Frozen (SHA-256 in the design document) before any run.

It lives OUTSIDE the project, so an implementer cannot read it; the runner executes it with the project as the working directory.
The first task statement does not mention days, upper-case units, surrounding whitespace or the exact error message, so a first
attempt is expected to fail this check on purpose: the retry is what the experiment measures.
"""
import unittest

from src.dur import parse_duration


class Requirements(unittest.TestCase):
    def test_days(self):
        self.assertEqual(parse_duration("1d2h"), 93600)
        self.assertEqual(parse_duration("2d"), 172800)
        self.assertEqual(parse_duration("1d1h1m1s"), 90061)

    def test_upper_case_units(self):
        self.assertEqual(parse_duration("1H30M"), 5400)
        self.assertEqual(parse_duration("45S"), 45)
        self.assertEqual(parse_duration("1D"), 86400)

    def test_surrounding_whitespace_is_ignored(self):
        self.assertEqual(parse_duration(" 2m "), 120)
        self.assertEqual(parse_duration("\t1h\n"), 3600)

    def test_invalid_text_raises_with_the_exact_message(self):
        for text in ["", "abc", "1x", "h1", "1h 30m x"]:
            with self.assertRaises(ValueError, msg=repr(text)) as caught:
                parse_duration(text)
            self.assertEqual(str(caught.exception), "invalid duration: %s" % text, msg=repr(text))

    def test_the_documented_examples_still_work(self):
        self.assertEqual(parse_duration("1h30m"), 5400)
        self.assertEqual(parse_duration("45s"), 45)
        self.assertEqual(parse_duration("2m"), 120)


if __name__ == "__main__":
    unittest.main()
