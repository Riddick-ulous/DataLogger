import tempfile
from pathlib import Path
import unittest

from ci.run_host import summarize_junit


class HostEvidenceParsing(unittest.TestCase):
    def test_pass_fail_and_skip_remain_distinct(self):
        xml = '''<testsuite tests="3"><testcase name="ok"/>
        <testcase name="bad"><failure message="failed"/></testcase>
        <testcase name="unavailable"><skipped message="no target"/></testcase></testsuite>'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ctest.xml"
            path.write_text(xml, encoding="utf-8")
            summary = summarize_junit(path)
            self.assertEqual(summary["counts"], {"pass": 1, "fail": 1, "skip": 1})
            self.assertEqual([case["name"] for case in summary["cases"]],
                             ["ok", "bad", "unavailable"])

    def test_mismatched_case_count_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ctest.xml"
            path.write_text('<testsuite tests="2"><testcase name="only"/></testsuite>',
                            encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "count differs"):
                summarize_junit(path)
