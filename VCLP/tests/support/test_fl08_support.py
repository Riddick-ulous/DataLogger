from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ci.run_fl08 import SUITES, require_suite_execution


class CentralSupportIntegration(unittest.TestCase):
    def test_support_registered(self):
        self.assertEqual(SUITES.count('support'), 1)

    def test_outer_summary_controls_gate(self):
        with TemporaryDirectory() as folder:
            log = Path(folder) / 'support.log'
            log.write_text('Ran 0 tests in 0s\nNO TESTS RAN\nRan 6 tests in 1s\n\nOK\n')
            require_suite_execution(log, 'support')
            for text in ('Ran 0 tests in 0s\n\nNO TESTS RAN\n',
                         'Ran 1 test in 0s\n\nOK (skipped=1)\n',
                         'Ran 1 test in 0s\n\nOK (expected failures=1)\n',
                         'Ran 2 tests in 0s\n\nOK (skipped=1, expected failures=1)\n',
                         'Ran 1 test in 0s\n\nFAILED (failures=1)\n',
                         'Ran 1 test in 0s\n', 'no summary'):
                log.write_text(text)
                with self.subTest(text=text), self.assertRaises(ValueError):
                    require_suite_execution(log, 'support')
