"""Admission separation for native development compatibility builds."""
from argparse import Namespace
import unittest

from ci.run_host import configure_command


def options(**overrides):
    defaults = dict(compatibility=False, native_library_integration=False,
                    function_library_integration=False, without_function_library=False)
    return Namespace(**(defaults | overrides))


class HostCompatibilityCommands(unittest.TestCase):
    def test_existing_qualified_commands_unchanged(self):
        for args, flags in (
            (options(), []),
            (options(without_function_library=True), ["-DVCLP_ENABLE_FUNCTION_LIBRARY=OFF"]),
            (options(function_library_integration=True),
             ["-DVCLP_FN_LINK_PROBES=ON", "-DVCLP_FN_REG16_NATIVE_PREFIX=ON", "-DVCLP_FN_REG16_MDF=ON"]),
        ):
            with self.subTest(flags=flags):
                self.assertEqual(configure_command(args), ["cmake", "--preset", "host", *flags])

    def test_explicit_native_and_engineering_modes(self):
        native = configure_command(options(compatibility=True, native_library_integration=True))
        self.assertEqual(native, ["cmake", "--preset", "host", "-DVCLP_HOST_COMPATIBILITY=ON",
                                  "-DVCLP_FN_LINK_PROBES=ON", "-DVCLP_FN_REG16_NATIVE_PREFIX=ON"])
        engineering = configure_command(options(compatibility=True, function_library_integration=True))
        self.assertEqual(engineering, native + ["-DVCLP_FN_REG16_MDF=ON"])

    def test_native_subset_never_admitted_to_pinned_path(self):
        with self.assertRaisesRegex(ValueError, "requires --compatibility"):
            configure_command(options(native_library_integration=True))
