import unittest
from unittest.mock import patch

from cyber_pets.cli import _emit_test_notification


class CliNotificationTests(unittest.TestCase):
    def test_emit_test_notification_ok(self):
        with patch("cyber_pets.cli.subprocess.run", return_value=None):
            self.assertTrue(_emit_test_notification())

    def test_emit_test_notification_fail(self):
        with patch("cyber_pets.cli.subprocess.run", side_effect=OSError("boom")):
            self.assertFalse(_emit_test_notification())


if __name__ == "__main__":
    unittest.main()
