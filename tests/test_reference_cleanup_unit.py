"""Unit: reference_cleanup tool orchestration with external audio tools stubbed at the subprocess boundary."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from media_pipeline.stages import reference_cleanup as rc


def _fake_run(calls):
    def run(cmd, check, capture_output):
        calls.append(cmd)
        if cmd[0] == "ffmpeg":
            Path(cmd[-1]).write_bytes(b"RIFF")
        elif cmd[0] == "demucs":
            out = Path(cmd[cmd.index("-o") + 1]) / "htdemucs" / "female_source"
            out.mkdir(parents=True, exist_ok=True)
            (out / "vocals.wav").write_bytes(b"RIFF")
        return mock.Mock(returncode=0)
    return run


class CleanReference(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "ref.mov"
        self.src.write_bytes(b"\x00")

    def test_ffmpeg_fallback_chain_without_demucs_or_asr(self):
        calls = []
        with mock.patch.object(rc.subprocess, "run", side_effect=_fake_run(calls)), mock.patch.object(rc.shutil, "which", return_value=None):
            cleaned, transcript, tools = rc.clean_reference(self.src, self.tmp / "out", {"transcribe": False, "highpass_hz": 100})
        self.assertEqual(tools, ["ffmpeg-extract", "ffmpeg-afftdn-gate-fallback", "ffmpeg-loudnorm"])
        self.assertTrue(cleaned.exists())
        self.assertEqual(transcript, "")
        self.assertTrue(any("highpass=f=100" in " ".join(c) for c in calls))
        report = json.loads((self.tmp / "out" / "cleanup_tools.json").read_text())
        self.assertEqual(report["tools"], tools)

    def test_demucs_path_and_missing_deepfilternet_and_asr_degrade_gracefully(self):
        wav = self.tmp / "ref.wav"
        wav.write_bytes(b"\x00")
        calls = []
        with mock.patch.object(rc.subprocess, "run", side_effect=_fake_run(calls)), mock.patch.object(rc.shutil, "which", return_value="/usr/bin/demucs"):
            cleaned, transcript, tools = rc.clean_reference(wav, self.tmp / "out2", {"denoise": ["deepfilternet"]})
        self.assertEqual(tools[:2], ["ffmpeg-resample", "demucs-htdemucs"])
        self.assertNotIn("deepfilternet", tools)
        self.assertEqual(tools[-1], "ffmpeg-loudnorm")
        self.assertTrue(cleaned.exists())
        self.assertIsInstance(transcript, str)

    def test_demucs_failure_falls_back_to_ffmpeg_isolation(self):
        calls = []
        base = _fake_run(calls)

        def run(cmd, check, capture_output):
            if cmd[0] == "demucs":
                raise rc.subprocess.CalledProcessError(1, cmd)
            return base(cmd, check, capture_output)

        with mock.patch.object(rc.subprocess, "run", side_effect=run), mock.patch.object(rc.shutil, "which", return_value="/usr/bin/demucs"):
            _, _, tools = rc.clean_reference(self.src, self.tmp / "out3", {"transcribe": False})
        self.assertIn("ffmpeg-afftdn-gate-fallback", tools)
        self.assertNotIn("demucs-htdemucs", tools)


if __name__ == "__main__":
    unittest.main()
