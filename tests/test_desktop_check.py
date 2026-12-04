import subprocess
import unittest
from xne.desktop_check import check_tool


class DesktopCheckTests(unittest.TestCase):
    def test_missing_tool_does_not_run(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("missing tool must not execute")
        result = check_tool("cmake", which=lambda _: None, run=forbidden)
        self.assertEqual(result["status"], "missing")

    def test_installed_but_unusable_is_reported(self):
        def run(command, **kwargs):
            self.assertEqual(command, ["/usr/bin/clang", "--version"])
            self.assertEqual(kwargs["timeout"], 10)
            return subprocess.CompletedProcess(command, 69, "", "license required")
        result = check_tool("clang", which=lambda _: "/usr/bin/clang", run=run)
        self.assertEqual(result["status"], "unusable")
        self.assertEqual(result["exit_code"], 69)
        self.assertEqual(result["detail"], "license required")

    def test_probe_is_bounded(self):
        def run(command, **kwargs):
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        result = check_tool("rustc", which=lambda _: "/bin/rustc", run=run)
        self.assertEqual(result["status"], "timeout")

    def test_executable_error_does_not_abort_inventory(self):
        def run(*args, **kwargs):
            raise PermissionError("not executable")
        result = check_tool("ninja", which=lambda _: "/bin/ninja", run=run)
        self.assertEqual(result["status"], "unusable")
