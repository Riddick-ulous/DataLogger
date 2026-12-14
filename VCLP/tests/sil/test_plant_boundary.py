import unittest

from simulation.fmi.plant import PlantProfile, PlantStepper, Port


class PlantBoundary(unittest.TestCase):
    def test_exact_time_units_and_parameter_identity(self):
        parameters = 'a' * 64
        profile = PlantProfile((Port('torque', 'Nm'),), (Port('voltage', 'V'),), 10, parameters)
        calls = []

        def fixture(start, end, digest, inputs):
            calls.append((start, end, digest))
            return {'voltage': ('V', 400 - inputs['torque'][1])}

        for _ in range(2):
            stepper = PlantStepper(profile, fixture)
            with self.assertRaises(ValueError):
                stepper.step(10, parameters, {'torque': ('W', 1)})
            with self.assertRaises(ValueError):
                stepper.step(20, parameters, {'torque': ('Nm', 1)})
            with self.assertRaises(ValueError):
                stepper.step(10, 'b' * 64, {'torque': ('Nm', 1)})
            self.assertEqual(stepper.now_ns, 0)
            self.assertEqual(stepper.step(10, parameters, {'torque': ('Nm', 1)}), {'voltage': ('V', 399)})
        self.assertEqual(calls, [(0, 10, parameters)] * 2)

    def test_backend_invalid_output_requires_restart(self):
        profile = PlantProfile((), (Port('voltage', 'V'),), 5, 'a' * 64)
        stepper = PlantStepper(profile, lambda *_: {'voltage': ('A', 1)})
        with self.assertRaises(ValueError):
            stepper.step(5, profile.parameter_sha256, {})
        with self.assertRaises(RuntimeError):
            stepper.step(5, profile.parameter_sha256, {})
