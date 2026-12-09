"""Functional: the CLI runs one stage end to end and prints one JSON object (the pre-existing worker entry point)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Cli(unittest.TestCase):
    def _run(self, *args):
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, "-m", "media_pipeline.cli", *args], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=60)

    def test_news_then_script_stage(self):
        work = tempfile.mkdtemp()
        news = self._run("--stage", "news", "--run-id", "f1", "--work-dir", work, "--seed", "tesla-fsd-eu")
        self.assertEqual(news.returncode, 0, news.stderr)
        self.assertTrue(json.loads(news.stdout.strip().splitlines()[-1])["ok"])
        script = self._run("--stage", "script_dialogue", "--run-id", "f1", "--work-dir", work,
                           "--settings-json", json.dumps({"domains": {"editorial": {"screens": {"config": {"features": {"tone": {"emotions_selected": ["merak"]}}}}}}}))
        self.assertEqual(script.returncode, 0, script.stderr)
        out = json.loads(script.stdout.strip().splitlines()[-1])
        self.assertEqual(out["turns"], 10)
        self.assertEqual(out["emotions"], ["merak"])

    def test_unknown_stage_exits_non_zero_with_json_error(self):
        res = self._run("--stage", "nope", "--run-id", "f2", "--work-dir", tempfile.mkdtemp())
        self.assertEqual(res.returncode, 1)
        self.assertIn("unknown stage", json.loads(res.stderr.strip().splitlines()[-1])["error"])


if __name__ == "__main__":
    unittest.main()
