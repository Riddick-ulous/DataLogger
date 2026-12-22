from argparse import Namespace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ci.run_host import configure_command, summarize_junit
from ci.run_host_compatibility import REQUIRED, MDF_READER_CASE, validate_ctest, validate_mdf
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
        # Separate compatibility evidence is checked here, but never admitted
        # through the original qualified-host evidence validator.
        names = sorted(REQUIRED)
        registered = {'tests': [{'name': name} for name in names]}
        xml = '<testsuite tests="%d">' % len(names)
        xml += ''.join('<testcase name="%s"/>' % name for name in names) + '</testsuite>'
        self.junit.write_text(xml, encoding="utf-8")
        self.report["ctest"] = summarize_junit(self.junit)
        compat = self.report | {'target': 'host_compatibility',
                                'profile': 'LINUX_HOST_COMPATIBILITY',
                                'toolchain': {'profile': 'LINUX_HOST_COMPATIBILITY'}}
        self.assertEqual(validate_ctest(compat, self.junit, registered, COMMIT, 'native')['counts']['pass'],
                         len(names))
        with self.assertRaisesRegex(ValueError, 'missing, duplicate'):
            validate_ctest(compat, self.junit, {'tests': registered['tests'][1:]}, COMMIT, 'native')
        with self.assertRaisesRegex(ValueError, 'missing, duplicate'):
            validate_ctest(compat, self.junit, registered, COMMIT, 'engineering')
        with self.assertRaisesRegex(ValueError, 'not a host'):
            validate(compat, self.root, COMMIT)
        self.junit.write_text(xml.replace('<testcase name="host_smoke"/>',
                                          '<testcase name="host_smoke"><skipped/></testcase>'), encoding="utf-8")
        compat["ctest"] = summarize_junit(self.junit)
        with self.assertRaisesRegex(ValueError, 'failures or skips'):
            validate_ctest(compat, self.junit, registered, COMMIT, 'native')
        mdf = {'commit': COMMIT, 'working_tree_changes': [], 'outcome': 'pass',
               'cases': [{'id': MDF_READER_CASE, 'status': 'pass'},
                         {'id': 'test_xcp_scoped_network.Fixture.test_xcp', 'status': 'skip',
                          'reason': 'set VCLP_SCOPED_XCPLITE to the scoped shared library'}],
               'counts': {'pass': 1, 'fail': 0, 'error': 0, 'skip': 1}}
        self.assertEqual(validate_mdf(mdf, COMMIT), mdf['counts'])
        mdf['cases'][1]['reason'] = 'native build unavailable'
        with self.assertRaisesRegex(ValueError, 'unexpected MDF skip'):
            validate_mdf(mdf, COMMIT)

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
        for target in ('target', 'host_compatibility'):
            self.report['target'] = target
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'not a host'):
                self.check()
        args = Namespace(compatibility=False, native_library_integration=False,
                         function_library_integration=True, without_function_library=False)
        pinned = ['cmake', '--preset', 'host', '-DVCLP_FN_LINK_PROBES=ON',
                  '-DVCLP_FN_REG16_NATIVE_PREFIX=ON', '-DVCLP_FN_REG16_MDF=ON']
        self.assertEqual(configure_command(args), pinned)
        args.native_library_integration = True
        args.function_library_integration = False
        with self.assertRaisesRegex(ValueError, 'requires --compatibility'):
            configure_command(args)
        args.compatibility = True
        self.assertEqual(configure_command(args), pinned[:3] + ['-DVCLP_HOST_COMPATIBILITY=ON'] + pinned[3:-1])
        args.native_library_integration = False
        args.function_library_integration = True
        self.assertEqual(configure_command(args), pinned[:3] + ['-DVCLP_HOST_COMPATIBILITY=ON'] + pinned[3:])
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
