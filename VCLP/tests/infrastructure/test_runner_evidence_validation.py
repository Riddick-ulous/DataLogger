import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ci.validate_runner_evidence import load_json, validate

ROOT = Path(__file__).resolve().parents[2]
COMMIT = '732e1794c3ba795148841adc1a26a1762ca47123'
RUNNER = runpy.run_path(str(ROOT / 'tests/runner/run.py'))


class RunnerEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / 'manifest.json'
        self.out = self.root / 'out'
        cases = [dict(id=name, target=target, command=[sys.executable, '-c', cmd], **extra)
                 for name, target, cmd, extra in (
                     ('ok', 'host', 'print(42)', {}),
                     ('bad', 'sil', 'raise SystemExit(7)', {}),
                     ('skip', 'host', 'raise SystemExit(99)', {'skip_reason': 'disabled'}),
                     ('bench', 'hil', 'raise SystemExit(99)', {}))]
        self.manifest.write_text(json.dumps({'schema_version': 1, 'cases': cases}), encoding='utf-8')
        # Only revision lookup is substituted; the real runner launches the commands.
        with patch.object(subprocess, 'check_output', return_value=COMMIT + '\n'):
            self.assertEqual(RUNNER['run_manifest'](self.manifest, self.out, 42), 1)
        self.report = load_json(self.out / 'report.json')

    def check(self):
        return validate(self.report, self.out, COMMIT, self.manifest)

    def test_real_runner_mixed_outcomes(self):
        self.assertEqual(self.check(), {"pass": 1, "fail": 1, "skip": 1, "blocked": 1})

    def test_tampered_count(self):
        self.report['counts']['pass'] = 2
        with self.assertRaisesRegex(ValueError, 'counts'):
            self.check()

    def test_bool_count(self):
        self.report['counts']['pass'] = True
        with self.assertRaisesRegex(ValueError, 'counts'):
            self.check()

    def test_false_target_pass(self):
        self.report['results'][3].update(status='pass', exit_code=0)
        with self.assertRaisesRegex(ValueError, 'HiL'):
            self.check()

    def test_wrong_commit(self):
        self.report['runner_commit'] = '0' * 40
        with self.assertRaisesRegex(ValueError, 'commit'):
            self.check()

    def test_changed_log(self):
        (self.out / 'ok/output.log').write_text('tampered', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            self.check()

    def test_missing_log(self):
        (self.out / 'ok/output.log').unlink()
        with self.assertRaisesRegex(ValueError, 'missing'):
            self.check()

    def test_traversal(self):
        self.report['results'][0]['artifacts']['ok/../outside'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'unsafe'):
            self.check()

    def test_wrong_manifest(self):
        self.manifest.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'manifest hash'):
            self.check()

    def test_duplicate_json_key(self):
        self.manifest.write_text('{"seed": 1, "seed": 2}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            load_json(self.manifest)

    def test_status_exit_mismatch(self):
        self.report['results'][0]['exit_code'] = 7
        with self.assertRaisesRegex(ValueError, 'status/exit'):
            self.check()

    def test_wrong_case_identity(self):
        self.report['results'][0]['id'] = 'other'
        with self.assertRaisesRegex(ValueError, 'id mismatch'):
            self.check()

    def test_report_exit_mismatch(self):
        self.report['exit_code'] = 0
        with self.assertRaisesRegex(ValueError, 'report exit'):
            self.check()
