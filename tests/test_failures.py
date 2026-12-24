import unittest

from baton.failures import Failure, last_message


class FailureTest(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(Failure.classify(0, "").kind, "ok")

    def test_quota_keeps_the_line(self):
        failure = Failure.classify(1, "[acpx] error: usage limit reached for this account")
        self.assertEqual(failure.kind, "quota")
        self.assertIn("usage limit", failure.reason)

    def test_auth_wins_over_quota_words(self):
        self.assertEqual(Failure.classify(1, "RUNTIME AUTH_REQUIRED Authentication required").kind, "auth")

    def test_quota_wins_over_auth_phrases(self):
        msg = "You hit your limit on this api key; please log in with another account"
        failure = Failure.classify(1, msg)
        self.assertEqual(failure.kind, "quota")
        self.assertIn("hit your limit", failure.reason or "")

    def test_expanded_quota_tokens(self):
        for sample in (
            "RESOURCE_EXHAUSTED: try again later",
            "Error: resource exhausted",
            "HTTP 429 Too Many Requests",
            "status 429 from upstream",
            "code 429 rate limited",
            "monthly spend limit reached",
        ):
            with self.subTest(sample=sample):
                self.assertEqual(Failure.classify(1, sample).kind, "quota")

    def test_tightened_auth_tokens(self):
        for sample in (
            "invalid api key provided",
            "missing api key",
            "401 unauthorized",
            "not logged in",
            "please log in to continue",
            "login required",
        ):
            with self.subTest(sample=sample):
                self.assertEqual(Failure.classify(1, sample).kind, "auth")
        self.assertEqual(Failure.classify(1, "loading api key from env failed").kind, "error")

    def test_timeout(self):
        self.assertEqual(Failure.classify(3, "").kind, "timeout")

    def test_unknown_exit_is_an_error(self):
        self.assertEqual(Failure.classify(1, "boom").kind, "error")

    def test_the_last_message_prefers_a_protocol_error(self):
        line = '{"error": {"code": -32000, "message": "This client is no longer supported"}}'
        self.assertEqual(last_message(f"{line}\nnoise"), "This client is no longer supported")
        self.assertEqual(last_message("one\n two \n"), "two")
        self.assertIsNone(last_message(""))
        limited = '{"error": {"code": -32603, "message": "You\'ve hit your limit"}}'
        self.assertEqual(Failure.classify(1, limited).reason, "You've hit your limit")


if __name__ == "__main__":
    unittest.main()
