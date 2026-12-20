import subprocess
import unittest
from unittest.mock import patch

from retry import should_build


class Retry(unittest.TestCase):
    @patch("retry.subprocess.run")
    def test_mapped_addin(self, diff):
        failed = dict(displayTitle="Release 8.0.3", headSha="a" * 40,
                      databaseId=1, status="completed", conclusion="failure")
        diff.side_effect = lambda args: subprocess.CompletedProcess(args, int("addins/8.1.sh" in args))
        self.assertTrue(should_build("8.0.3", [failed]))
        self.assertIn("addins/8.0.sh", diff.call_args.args[0])

    @patch("retry.subprocess.run")
    def test_retry(self, diff):
        failed = dict(displayTitle="Release 9.0.2", headSha="a" * 40,
                      databaseId=1, status="completed", conclusion="failure")
        self.assertTrue(should_build("9.0.1", [failed]))
        for change in (dict(status="queued"), dict(status="in_progress"),
                       dict(conclusion="success"), dict(conclusion="cancelled")):
            self.assertFalse(should_build("9.0.2", [failed, dict(failed, databaseId=2, **change)]))
        diff.assert_not_called()
        diff.return_value = subprocess.CompletedProcess([], 0)
        self.assertFalse(should_build("9.0.2", [failed]))
        diff.return_value = subprocess.CompletedProcess([], 1)
        self.assertTrue(should_build("9.0.2", [failed]))
        paths = diff.call_args.args[0]
        self.assertIn("patches/ffmpeg/9.0.2", paths)
        self.assertIn("addins/9.0.sh", paths)
        error = subprocess.CompletedProcess([], 128)
        diff.side_effect = [error, subprocess.CompletedProcess([], 0)]
        with self.assertRaises(subprocess.CalledProcessError):
            should_build("9.0.2", [failed])
        diff.side_effect = [error, error, subprocess.CompletedProcess([], 1)]
        with patch("retry.sys.stderr") as stderr:
            self.assertFalse(should_build("9.0.2", [failed]))
            self.assertIn("9.0.2", str(stderr.write.call_args_list))
        self.assertTrue(should_build("9.0.1", [dict(failed, displayTitle="Release 9.0.1")]))
