import unittest
from unittest.mock import patch

from services.mdf.native_core import LinuxNodeMetrics


class LinuxNodeMetricsTest(unittest.TestCase):
    def test_cpu_requires_two_real_counter_snapshots_and_ram_is_node_local(self):
        provider = LinuxNodeMetrics()
        with patch.object(provider, "_read_cpu", side_effect=((100, 40), (200, 80))), \
             patch.object(provider, "_read_ram", side_effect=(4096, 6144)), \
             patch("services.mdf.native_core.monotonic_ns", side_effect=(10, 1_000_000_010)):
            first = provider.observe()
            second = provider.observe()
        self.assertEqual(first, {"System.Node.0.RamUsed": (4096, 10)})
        self.assertEqual(second["System.Node.0.RamUsed"], (6144, 1_000_000_010))
        self.assertEqual(second["System.Node.0.CpuBusy"], (600_000, 1_000_000_010))
        self.assertNotIn("System.Node.1.RamUsed", second)

    def test_cpu_provider_failure_does_not_invalidate_real_ram_observation(self):
        provider = LinuxNodeMetrics()
        with patch.object(provider, "_read_cpu", side_effect=OSError("cpu unavailable")), \
             patch.object(provider, "_read_ram", return_value=8192), \
             patch("services.mdf.native_core.monotonic_ns", return_value=100):
            result = provider.observe()
        self.assertEqual(result, {"System.Node.0.RamUsed": (8192, 100)})
        self.assertIn("System.Node.0.CpuBusy", provider.last_errors)


if __name__ == "__main__":
    unittest.main()
