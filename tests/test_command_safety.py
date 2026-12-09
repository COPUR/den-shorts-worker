"""Unit + guard: no command injection paths (CWE-78). Hooks are allow-listed, inputs validated, argv lists only."""
import ast
import importlib
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from media_pipeline.stages import reference_cleanup as rc
from media_pipeline.stages.dispatch import dispatch

dispatch_mod = importlib.import_module("media_pipeline.stages.dispatch")

PKG = Path(__file__).resolve().parent.parent / "media_pipeline"


def _script(path: Path, body: str, mode: int = 0o700) -> str:
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(mode)
    return str(path)


class HookAllowList(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.tmp = Path(tempfile.mkdtemp())

    def run_tts(self, **env):
        with mock.patch.dict(os.environ, env):
            return dispatch("tts_two_speaker", run_id="s1", work=self.work, settings={}, seed="tesla-fsd-eu")

    def test_relative_hook_path_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "absolute path"):
            self.run_tts(MEDIA_PIPELINE_TTS_HOOK="hook.sh")

    def test_missing_or_non_executable_hook_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "executable file"):
            self.run_tts(MEDIA_PIPELINE_TTS_HOOK=str(self.tmp / "absent.sh"))
        plain = _script(self.tmp / "plain.sh", "echo '{}'", 0o600)
        with self.assertRaisesRegex(ValueError, "executable file"):
            self.run_tts(MEDIA_PIPELINE_TTS_HOOK=plain)

    def test_group_or_world_writable_hook_is_rejected(self):
        hook = _script(self.tmp / "loose.sh", "echo '{}'", 0o777)
        os.chmod(hook, 0o777)
        with self.assertRaisesRegex(ValueError, "writable by group or others"):
            self.run_tts(MEDIA_PIPELINE_TTS_HOOK=hook)

    def test_hook_outside_the_allow_listed_directory_is_rejected(self):
        allowed = Path(tempfile.mkdtemp())
        hook = _script(self.tmp / "tts.sh", "echo '{\"ok\": true}'")
        with self.assertRaisesRegex(ValueError, "MEDIA_PIPELINE_HOOK_DIR"):
            self.run_tts(MEDIA_PIPELINE_TTS_HOOK=hook, MEDIA_PIPELINE_HOOK_DIR=str(allowed))
        inside = _script(allowed / "tts.sh", "echo '{\"ok\": true, \"inside\": 1}'")
        self.assertEqual(self.run_tts(MEDIA_PIPELINE_TTS_HOOK=inside, MEDIA_PIPELINE_HOOK_DIR=str(allowed)), {"ok": True, "inside": 1})

    def test_hook_receives_arguments_verbatim_without_shell_expansion(self):
        probe = self.tmp / "probe.txt"
        hook = _script(self.tmp / "echo.sh", f'printf "%s|%s" "$1" "$2" > "{probe}"; echo \'{{"ok": true}}\'')
        self.run_tts(MEDIA_PIPELINE_TTS_HOOK=hook)
        self.assertEqual(probe.read_text(), f"{self.work}|s1")


class InputValidation(unittest.TestCase):
    def test_dispatch_rejects_unsafe_run_ids_before_any_command(self):
        work = Path(tempfile.mkdtemp())
        with mock.patch.object(dispatch_mod.subprocess, "run") as run:
            for bad in ("$(id)", "a;rm -rf /", "../x", "a b", ""):
                with self.assertRaises(ValueError, msg=bad):
                    dispatch("tts_two_speaker", run_id=bad, work=work, settings={}, seed="tesla-fsd-eu")
            run.assert_not_called()

    def test_cleanup_settings_are_allow_listed_and_bounded(self):
        self.assertEqual(rc.highpass_hz({"highpass_hz": 120}), 120)
        self.assertEqual(rc.highpass_hz({}), 80)
        for bad in ("80,volume=10", "80; rm -rf /", -5, 5000, True, 1.5):
            with self.assertRaises(ValueError, msg=repr(bad)):
                rc.highpass_hz({"highpass_hz": bad})
        self.assertEqual(rc.vocal_separator({}), "htdemucs")
        self.assertEqual(rc.vocal_separator({"vocal_separator": "none"}), "none")
        with self.assertRaises(ValueError):
            rc.vocal_separator({"vocal_separator": "htdemucs --evil"})
        self.assertEqual(rc.denoise_steps({"denoise": ["deepfilternet"]}), ["deepfilternet"])
        with self.assertRaises(ValueError):
            rc.denoise_steps({"denoise": ["deepfilternet", "`id`"]})


class NoDynamicExecutables(unittest.TestCase):
    """Guard: every subprocess call in the worker uses an argv list whose executable is a string literal, never shell=True."""

    def test_subprocess_calls_use_literal_executables_and_no_shell(self):
        offenders = []
        for path in PKG.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"run", "Popen", "call", "check_call", "check_output"}):
                    continue
                if not (isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"):
                    continue
                if any(k.arg == "shell" for k in node.keywords) or any(k.arg == "args" for k in node.keywords):
                    offenders.append(f"{path.name}:{node.lineno} shell/args keyword")
                argv = node.args[0] if node.args else None
                if not (isinstance(argv, ast.List) and argv.elts and isinstance(argv.elts[0], ast.Constant) and isinstance(argv.elts[0].value, str)):
                    offenders.append(f"{path.name}:{node.lineno} non-literal executable")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
