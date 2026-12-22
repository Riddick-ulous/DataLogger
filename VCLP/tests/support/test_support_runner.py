import json
from pathlib import Path
import tempfile
import unittest
from ci.run_support import worker, run, ROOT


class SupportRunnerTests(unittest.TestCase):
    def check_worker(self, source, status, counts):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'test_example.py').write_text(source)
            result = root / 'result.json'
            code = worker(str(root), 'test_*.py', result)
            report = json.loads(result.read_text())
            self.assertEqual(report['status'], status)
            self.assertEqual(tuple(report['counts'][s] for s in ('PASS', 'FAIL', 'SKIP')), counts)
            self.assertEqual(code, {'PASS': 0, 'FAIL': 1, 'SKIP': 2}[status])
            import sys
            sys.modules.pop('test_example', None)

    def test_pass(self):
        self.check_worker('import unittest\nclass Test(unittest.TestCase):\n def test_ok(self): pass\n', 'PASS', (1, 0, 0))

    def test_zero(self):
        self.check_worker('# no tests\n', 'FAIL', (0, 0, 0))

    def test_skip(self):
        self.check_worker('import unittest\nclass Test(unittest.TestCase):\n @unittest.skip("fixture")\n def test_skip(self): pass\n', 'SKIP', (0, 0, 1))

    def test_failure(self):
        self.check_worker('import unittest\nclass Test(unittest.TestCase):\n def test_bad(self): self.fail("fixture")\n', 'FAIL', (0, 1, 0))

    def test_import_error(self):
        self.check_worker('raise ImportError("fixture")\n', 'FAIL', (0, 1, 0))

    def test_end_to_end(self):
        import shutil
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'ci').mkdir()
            shutil.copyfile(ROOT / 'ci/run_support.py', root / 'ci/run_support.py')
            for path, name in (('tests/support', 'test_sample.py'), ('tests/infrastructure', 'test_evidence_sample.py')):
                (root / path).mkdir(parents=True)
                (root / path / name).write_text('import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass\n')
            out = root / 'result'
            self.assertEqual(run(root, out, 'fixture'), 2)
            report = json.loads((out / 'report.json').read_text())
            self.assertEqual(report['counts']['PASS'], 2)
            self.assertEqual(report['observed_suite_status'], 'PASS')
            self.assertEqual(report['status'], 'BLOCKED')
            self.assertEqual(report['qualification_decision'], 'NOT_EVALUATED')
            self.assertEqual(report['source']['mode'], 'materialized_files')
            for step in report['steps']:
                from ci.run_support import digest
                self.assertEqual(step['log_sha256'], digest(out / step['log']))
                self.assertGreaterEqual(step['duration_seconds'], 0)
