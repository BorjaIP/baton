import unittest

from baton.failures import Failure


class FailureTest(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(Failure.classify(0, "").kind, "ok")

    def test_quota_keeps_the_line(self):
        failure = Failure.classify(1, "[acpx] error: usage limit reached for this account")
        self.assertEqual(failure.kind, "quota")
        self.assertIn("usage limit", failure.reason)

    def test_auth_wins_over_quota_words(self):
        self.assertEqual(Failure.classify(1, "RUNTIME AUTH_REQUIRED Authentication required").kind, "auth")

    def test_timeout(self):
        self.assertEqual(Failure.classify(3, "").kind, "timeout")

    def test_unknown_exit_is_an_error(self):
        self.assertEqual(Failure.classify(1, "boom").kind, "error")


if __name__ == "__main__":
    unittest.main()
