"""Simulate MOK checks, signature rejection and desktop notices without EFI writes."""

import contextlib
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


def load(name, file):
    path = Path(__file__).resolve().parents[1] / "v4l2" / file
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


assistant = load("assistant", "sony-rx100-secure-boot")
with patch.dict(sys.modules, {"pyudev": types.ModuleType("pyudev")}):
    bridge = load("bridge", "sony-rx100-v4l2")


class SecureBootTest(unittest.TestCase):
    def simulate(self, *outputs):
        with patch.object(Path, "is_dir", return_value=True), patch.object(Path, "is_file", return_value=True), \
             patch.object(assistant, "probe", side_effect=outputs):
            return assistant.state()

    def test_disabled_shim_and_firmware(self):
        for result in ((1, "SecureBoot disabled"), (0, "SecureBoot enabled\nSecureBoot validation is disabled in shim")):
            self.assertEqual(self.simulate(result), "disabled")

    def test_status_uses_mokutil_key_status(self):
        enabled = (0, "SecureBoot enabled")
        for ending, state in (("is already in db", "trusted"), ("is already enrolled", "trusted"),
                              ("is already in the built-in trusted keyring", "trusted"),
                              ("is already in the enrollment request", "pending")):
            self.assertEqual(self.simulate(enabled, (0, f"{assistant.CERT} {ending}")), state)
        with self.assertRaises(ValueError):
            self.simulate(enabled, (1, "EFI variables are not supported"))

    def test_enrollment_matches_module_and_preserves_existing_request(self):
        missing = (0, "SecureBoot enabled"), (0, f"{assistant.CERT} is not enrolled")
        self.assertEqual(self.simulate(*missing, (0, "[key 1]")), "other-pending")
        self.assertEqual(self.simulate(*missing, (0, ""), (1, "not found")), "no-module")
        for signer, state in (("ab:01", "available"), ("fe:01", "different-signer"), ("", "different-signer")):
            self.assertEqual(self.simulate(*missing, (0, ""), (0, signer), (0, "serial=00AB01")), state)

    def test_import_only_runs_after_confirmation_and_recheck(self):
        for answer, states, expect_import in (("n", ["available"], False), ("y", ["available", "pending"], False),
                                               ("y", ["available", "available", "pending"], True)):
            with self.subTest(answer=answer, states=states), patch.object(assistant, "state", side_effect=states), \
                 patch.object(Path, "read_bytes", return_value=b"synthetic"), patch("builtins.input", return_value=answer), \
                 patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run, \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(assistant.assist(False), 0)
                if expect_import:
                    run.assert_called_once_with([assistant.MOKUTIL, "--import", str(assistant.CERT)])
                else:
                    run.assert_not_called()

    def test_status_never_imports_and_headless_assistant_refuses(self):
        with patch.object(assistant, "state", return_value="available"), patch.object(subprocess, "run") as run, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(assistant.assist(True), 0)
            run.assert_not_called()
        with patch.object(sys, "argv", ["setup"]), patch.object(sys.stdin, "isatty", return_value=False), \
             patch.object(subprocess, "call") as call, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(assistant.main(), 2)
            call.assert_not_called()

    def test_rejection_and_notification_are_specific_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, XDG_RUNTIME_DIR=work), \
             patch.object(bridge, "KEY_REJECTED", Path(work) / "key-rejected"), \
             patch.object(bridge, "owned_node", return_value=None), patch.object(subprocess, "run") as run:
            for reason, show in (("Key was rejected by service", True), ("Required key not available", True),
                                 ("module not found", False)):
                bridge.KEY_REJECTED.unlink(missing_ok=True)
                run.return_value = subprocess.CompletedProcess([], 1, stderr=reason)
                with self.assertRaises(ValueError):
                    bridge.Node().update(True)
                self.assertEqual(bridge.KEY_REJECTED.exists(), show)
                if show:
                    self.assertEqual(bridge.Node().update(True), 30)
            run.reset_mock()
            run.return_value = subprocess.CompletedProcess([], 0)
            bridge.KEY_REJECTED.touch()
            relay = bridge.Relay()
            relay.update(True)
            relay.update(True)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][-2:], [assistant.PROGRAM, "--notify"])
            self.assertIn("--no-block", run.call_args.args[0])
            (Path(work) / "sony-rx100-secure-boot-notified").touch()
            bridge.Relay().update(True)
            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
