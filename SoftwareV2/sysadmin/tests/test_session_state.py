import tempfile
import unittest
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sysadmin.scripts.session_state import (  # type: ignore  # noqa: E402
    set_session,
    load_sessions,
    touch_session,
    decrement_session,
    clear_session,
    load_foreign_slots,
    store_foreign_slots,
    SESSION_TIMEOUT_SECONDS,
)


class SessionStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.sessions_path = Path(self.tmp.name) / "sessions.toml"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_set_and_load_host_port(self) -> None:
        session_payload = {"slot": 1, "client_id": "SysInspect", "session_token": "abc"}
        set_session(
            "local-sim",
            session_payload,
            self.sessions_path,
            host="127.0.0.5",
            port=9999,
            alias="LocalSim",
        )
        sessions = load_sessions(self.sessions_path)
        entry = sessions["local-sim"]
        self.assertEqual(entry["host"], "127.0.0.5")
        self.assertEqual(entry["port"], 9999)
        self.assertEqual(entry["alias"], "LocalSim")

    def test_touch_keeps_metadata(self) -> None:
        session_payload = {"slot": 2, "client_id": "DiagA", "session_token": "def"}
        set_session(
            "local-sim",
            session_payload,
            self.sessions_path,
            host="10.0.0.1",
            port=9040,
        )
        touch_session("local-sim", self.sessions_path)
        sessions = load_sessions(self.sessions_path)
        entry = sessions["local-sim"]
        self.assertEqual(entry["host"], "10.0.0.1")
        self.assertEqual(entry["port"], 9040)

    def test_decrement_and_clear(self) -> None:
        session_payload = {"slot": 3, "client_id": "DiagB", "session_token": "tok"}
        set_session("dev", session_payload, self.sessions_path, host="1.1.1.1", port=9050)
        remaining = decrement_session("dev", self.sessions_path, amount=5)
        self.assertEqual(remaining, SESSION_TIMEOUT_SECONDS - 5)
        clear_session("dev", self.sessions_path)
        sessions = load_sessions(self.sessions_path)
        self.assertNotIn("dev", sessions)

    def test_store_foreign_slots(self) -> None:
        entries = [
            {
                "device_id": "local-sim",
                "alias": "LocalSim",
                "slots": [
                    {"id": 0, "occupied": True, "client_id": "SysAdmin"},
                    {"id": 1, "occupied": False},
                ],
                "last_seen": "2025-12-20T20:00:00Z",
            }
        ]
        store_foreign_slots(entries, self.sessions_path)
        foreign = load_foreign_slots(self.sessions_path)
        self.assertIn("local-sim", foreign)
        self.assertEqual(int(foreign["local-sim"][0]["slot"]), 0)
        self.assertEqual(foreign["local-sim"][0]["client_id"], "SysAdmin")


if __name__ == "__main__":
    unittest.main()
