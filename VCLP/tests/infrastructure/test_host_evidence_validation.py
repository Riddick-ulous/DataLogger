from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ci.run_host import summarize_junit
from ci.validate_host_evidence import JUNIT, validate

COMMIT = '732e1794c3ba795148841adc1a26a1762ca47123'


class HostReportTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.junit = self.root / JUNIT
        self.junit.parent.mkdir(parents=True)
        self.report = dict(commit=COMMIT, target='host', platform='Linux', machine='x86_64',
                           working_tree_changes=[], toolchain={'compiler': 'fixture'}, outcome='pass',
                           artifacts={}, steps=[
                               dict(command=['cmake', '--preset', 'host'], exit_code=0),
                               dict(command=['cmake', '--build', '--preset', 'host'], exit_code=0),
                               dict(command=['ctest', '--preset', 'host', '--output-junit', str(self.junit)], exit_code=0)])
        self.write_junit('<testcase name="one"/><testcase name="two"><skipped/></testcase>')

    def write_junit(self, content):
        self.junit.write_text('<testsuite tests="2">' + content + '</testsuite>', encoding='utf-8')
        self.report['artifacts'][JUNIT] = sha256(self.junit.read_bytes()).hexdigest()
        self.report['ctest'] = summarize_junit(self.junit)

    def check(self):
        return validate(self.report, self.root, COMMIT)

    def test_pass_is_not_qualification(self):
        result = self.check()
        self.assertEqual(result['reported_counts'], {'pass': 1, 'fail': 0, 'skip': 1})
        self.assertEqual(result['qualification_decision'], 'NOT_EVALUATED')

    def test_all_skipped_cannot_be_pass(self):
        self.write_junit('<testcase name="one"><skipped/></testcase><testcase name="two"><skipped/></testcase>')
        with self.assertRaisesRegex(ValueError, 'lacks passing tests'):
            self.check()

    def test_failure_retains_test_results(self):
        self.write_junit('<testcase name="one"><failure/></testcase><testcase name="two"><skipped/></testcase>')
        self.report['steps'][-1]['exit_code'] = 1
        self.report['outcome'] = 'fail'
        self.assertEqual(self.check()['reported_counts'], {'pass': 0, 'fail': 1, 'skip': 1})

    def test_tampered_summary_and_bool_count(self):
        for value in (True, 2):
            self.report['ctest']['counts']['pass'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'JUnit results'):
                self.check()

    def test_missing_or_changed_artifact(self):
        self.junit.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            self.check()
        self.junit.unlink()
        with self.assertRaisesRegex(ValueError, 'missing'):
            self.check()

    def test_nonhost_and_wrong_revision(self):
        self.report['target'] = 'target'
        with self.assertRaisesRegex(ValueError, 'not a host'):
            self.check()
        self.report['target'] = 'host'
        self.report['commit'] = '0' * 40
        with self.assertRaisesRegex(ValueError, 'commit'):
            self.check()

    def test_failed_configure_without_junit(self):
        self.report['steps'] = [dict(command=['cmake', '--preset', 'host'], exit_code=1)]
        self.report['outcome'] = 'fail'
        self.report['artifacts'] = {}
        del self.report['ctest']
        self.assertIsNone(self.check()['reported_counts'])
        self.report['outcome'] = 'pass'
        with self.assertRaisesRegex(ValueError, 'completed execution'):
            self.check()

    def test_reject_steps_after_failure(self):
        self.report['steps'][0]['exit_code'] = 1
        with self.assertRaisesRegex(ValueError, 'after nonzero'):
            self.check()

    def test_unhashed_junit(self):
        self.report['artifacts'] = {}
        with self.assertRaisesRegex(ValueError, 'unbound JUnit'):
            self.check()
