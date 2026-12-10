from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from services.calibration.journal import FileJournal
from services.calibration.local import Transition


class CalibrationRestart(unittest.TestCase):
    def test_interrupted_activation_is_uncertain(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = FileJournal(Path(directory) / "audit.jsonl")
            identity = UUID(int=1)
            for phase, outcome in (("STAGE", "SUCCEEDED"), ("PREPARE", "SUCCEEDED"),
                                   ("ACTIVATE", "STARTED")):
                journal(Transition(identity, "operator", "initial", "replacement", 1,
                                   phase, outcome))
            reopened = FileJournal(journal.path)
            self.assertEqual(reopened.recovered_requests()[identity],
                             ("operator", "replacement", "IN_DOUBT"))
            reopened(Transition(identity, "operator", "initial", "replacement", 2,
                                "COMMIT", "SUCCEEDED"))
            self.assertEqual(reopened.recovered_requests()[identity][2], "APPLIED")
