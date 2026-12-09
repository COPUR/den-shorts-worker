"""Unit: each stage's local behaviour (hooks, fallbacks, failures) without external tools."""
import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from media_pipeline import cli
from media_pipeline.stages.dispatch import dispatch


def _hook(tmp: Path, body: str) -> str:
    p = tmp / "hook.sh"
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


class Stages(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.tmp = Path(tempfile.mkdtemp())
        self.home = mock.patch.dict(os.environ, {"HOME": str(self.tmp)})
        self.home.start()
        self.addCleanup(self.home.stop)

    def run_stage(self, name, **env):
        with mock.patch.dict(os.environ, env):
            return dispatch(name, run_id="u1", work=self.work, settings={}, seed="tesla-fsd-eu")

    def test_unknown_stage(self):
        with self.assertRaises(ValueError):
            self.run_stage("nope")

    def test_news_with_unknown_seed_and_missing_fixture_fails(self):
        with mock.patch.dict(os.environ, {"MEDIA_PIPELINE_FIXTURE": str(self.tmp / "missing.json")}):
            with self.assertRaises(FileNotFoundError):
                dispatch("news", run_id="u1", work=self.work, settings={}, seed="other-seed")

    def test_reference_cleanup_without_reference_fails_clearly(self):
        with self.assertRaises(FileNotFoundError):
            self.run_stage("reference_cleanup", DEN_MEDIA_FEMALE_REF=str(self.tmp / "none.wav"))

    def test_tts_defers_without_hook_and_uses_hook_when_set(self):
        os.environ.pop("MEDIA_PIPELINE_TTS_HOOK", None)
        self.assertEqual(self.run_stage("tts_two_speaker")["mode"], "deferred_or_hook")
        hook = _hook(self.tmp, 'echo noise; echo \'{"ok": true, "speakers": 2}\'')
        self.assertEqual(self.run_stage("tts_two_speaker", MEDIA_PIPELINE_TTS_HOOK=hook), {"ok": True, "speakers": 2})

    def test_tts_hook_failure_raises(self):
        hook = _hook(self.tmp, "echo boom >&2; exit 3")
        with self.assertRaisesRegex(RuntimeError, "boom"):
            self.run_stage("tts_two_speaker", MEDIA_PIPELINE_TTS_HOOK=hook)

    def test_audio_qa_writes_then_returns_existing_report(self):
        first = self.run_stage("audio_qa")
        self.assertTrue(first["ok"])
        self.assertEqual(self.run_stage("audio_qa"), {"ok": True, "clip_check": "pending_tts"})

    def test_assets_copy_licensed_manifest_or_report_none(self):
        manifest = self.tmp / "m.jsonl"
        manifest.write_text('{"a":1}\n\n{"b":2}\n')
        self.assertEqual(self.run_stage("asset_fetch", DEN_MEDIA_ASSETS_MANIFEST=str(manifest))["count"], 2)
        none = self.run_stage("asset_fetch", DEN_MEDIA_ASSETS_MANIFEST=str(self.tmp / "absent.jsonl"))
        self.assertEqual((none["count"], none["source"]), (0, "none"))

    def test_render_hook_existing_output_and_missing_output(self):
        os.environ.pop("MEDIA_PIPELINE_RENDER_HOOK", None)
        with self.assertRaises(FileNotFoundError):
            self.run_stage("render_9x16")
        (self.work / "den_tesla_fsd_eu_shorts_v2.mp4").write_bytes(b"\x00")
        self.assertTrue(self.run_stage("render_9x16")["output_path"].endswith(".mp4"))
        hook = _hook(self.tmp, 'echo \'{"ok": true, "output_path": "/x.mp4"}\'')
        self.assertEqual(self.run_stage("render_9x16", MEDIA_PIPELINE_RENDER_HOOK=hook)["output_path"], "/x.mp4")
        bad = _hook(self.tmp, "exit 1")
        with self.assertRaises(RuntimeError):
            self.run_stage("render_9x16", MEDIA_PIPELINE_RENDER_HOOK=bad)

    def test_human_approval_blocks_and_keeps_publish_disabled(self):
        out = self.run_stage("human_approval")
        self.assertEqual((out["status"], out["publish"]), ("blocked", "disabled"))
        self.assertTrue((self.work / "AWAITING_APPROVAL").exists())


class CliInProcess(unittest.TestCase):
    def test_main_success_and_failure(self):
        work = tempfile.mkdtemp()
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli.main(["--stage", "news", "--run-id", "c1", "--work-dir", work]), 0)
        self.assertTrue(json.loads(buf.getvalue())["ok"])
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main(["--stage", "nope", "--run-id", "c1", "--work-dir", work]), 1)
        self.assertIn("unknown stage", err.getvalue())


if __name__ == "__main__":
    unittest.main()
