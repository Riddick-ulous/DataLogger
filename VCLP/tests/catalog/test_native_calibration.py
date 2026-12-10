from struct import unpack
import unittest
from uuid import UUID

from core.datasets.native_image import encode_native_image
from services.calibration.local import LocalCalibration
from test_cdf import fixture, MAP, CURVE


class CalibrationNativeImage(unittest.TestCase):
    def test_map_layout_and_candidate_cell(self):
        catalog, active = fixture()

        class Bank:
            def revision(self):
                return active.identity

        control = LocalCalibration(catalog, active, Bank(), authorize=lambda actor, *_: actor == "eng",
                                   journal=lambda _: None)
        with self.assertRaises(PermissionError):
            control.stage_cell(UUID(int=1), "viewer", active.identity, MAP, (1, 0), 6., 1)
        transaction = control.stage_cell(UUID(int=1), "eng", active.identity, MAP, (1, 0), 6., 1)
        retry = control.stage_cell(UUID(int=1), "eng", active.identity, MAP, (1, 0), 6., 2)
        self.assertEqual(transaction, retry)
        self.assertEqual(active.read(MAP)["values"][1][0], 5.)
        image = encode_native_image(catalog, transaction.target, MAP, max_x=2, max_y=2)
        self.assertEqual(unpack("<HBB7I", image[:32]), (1, 2, 0, 2, 2, 32, 48, 64, 96, 0))
        self.assertEqual(unpack("<8d", image[32:]), (1., 2., 2., 4., 2., 3., 6., 7.))
        with self.assertRaises(ValueError):
            encode_native_image(catalog, active, CURVE, max_x=1)
        with self.assertRaises(ValueError):
            control.stage_cell(UUID(int=1), "eng", active.identity, MAP, (1, 0), 9., 3)

    def test_explicit_structured_binding_admission(self):
        import json
        from core.config_compiler.runtime_bindings import compile_task_bindings

        catalog, _ = fixture()
        args = dict(inputs=(), outputs=(), parameters=(MAP,))
        with self.assertRaises(ValueError):
            compile_task_bindings(catalog, 1, 3, "Task", **args)
        compiled = compile_task_bindings(catalog, 1, 3, "Task", **args, structured={
            MAP: {"max_x": 2, "max_y": 2, "fixed": True, "full_copy": False}})
        [binding] = json.loads(compiled)["bindings"]
        self.assertEqual(binding["type"], 10)
        self.assertEqual(binding["structured"]["kind"], 2)
