import json
import unittest
from uuid import UUID, uuid5

from core.catalog.catalog import Catalog
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.diagnostics.profiles import logging_plan


class RuntimeContracts(unittest.TestCase):
    def test_owner_generation_and_deterministic_binding(self):
        identities = [str(UUID(int=n)) for n in (1, 2)]
        declarations = [{
            "object_id": identity, "name": f"Signal.{n}", "kind": "signal",
            "source_key": f"test:{n}", "owner": "TaskA", "type": {"kind": "u32"},
            "unit": "1", "dimension": "scalar",
        } for n, identity in enumerate(identities)]
        catalog = Catalog(declarations, {"1": "scalar"}, 3)
        def compile(owner, generation=3, order=identities):
            return compile_task_bindings(catalog, generation, 7, owner,
                                         inputs=order, outputs=order)
        artifact = compile("TaskA")
        self.assertEqual(artifact, compile("TaskA", order=identities[::-1]))
        self.assertEqual(json.loads(artifact)["bindings"][0]["token"], 7 << 16)
        with self.assertRaises(PermissionError):
            compile("TaskB")
        with self.assertRaises(ValueError):
            compile("TaskA", 4)

    def test_core_applies_to_empty_selection_and_optional_budget_is_separate(self):
        plan = logging_plan([])
        core = plan["system_core"]
        self.assertEqual(len(plan["recorded_channels"]), 76)
        self.assertEqual(len(core["events"]), 19)
        ns = UUID("2f10016e-3c29-47e7-9fc9-d21caef09a4b")
        for record in core["periodic"] + core["events"]:
            self.assertEqual(record["uuid"], str(uuid5(ns, record["name"])))
        with self.assertRaises(ValueError):
            logging_plan([], optional=("DevelopmentTrace",), optional_bytes_per_s=24575)
        combined = logging_plan(range(32768), optional=("ExtendedDiagnostics",),
                                optional_bytes_per_s=1088)
        self.assertEqual(len(combined["recorded_channels"]), 32768 + 76 + 17)
        self.assertEqual(combined["system_core"], core)
