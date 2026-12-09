"""Unit: every worker setting is loaded and validated in media_pipeline/config.py (load_settings)."""
import unittest
from pathlib import Path
from unittest import mock

from media_pipeline import config


class LoadSettings(unittest.TestCase):
    def test_dev_defaults_are_applied_in_one_place(self):
        s = config.load_settings({})
        self.assertEqual(s.env, "dev")
        self.assertEqual((s.host, s.port), (config.DEV_DEFAULT_HOST, 8010))
        self.assertEqual(s.fixture, config.DEFAULT_FIXTURE)
        self.assertIsNone(s.tts_hook)
        self.assertIsNone(s.render_hook)
        self.assertIsNone(s.female_ref)
        self.assertIsNone(s.assets_manifest)

    def test_every_key_is_read_from_the_environment(self):
        s = config.load_settings({
            "MEDIA_PIPELINE_ENV": "prod",
            "MEDIA_PIPELINE_HOST": "0.0.0.0",
            "MEDIA_PIPELINE_PORT": "9100",
            "MEDIA_PIPELINE_WORK": "/srv/media",
            "MEDIA_PIPELINE_FIXTURE": "/srv/fixtures/story.json",
            "MEDIA_PIPELINE_TTS_HOOK": "/opt/hooks/tts",
            "MEDIA_PIPELINE_RENDER_HOOK": "/opt/hooks/render",
            "DEN_MEDIA_FEMALE_REF": "/srv/voice/ref.wav",
            "DEN_MEDIA_ASSETS_MANIFEST": "/srv/assets.jsonl",
        })
        self.assertEqual((s.env, s.host, s.port), ("prod", "0.0.0.0", 9100))
        self.assertEqual(s.work_root, Path("/srv/media"))
        self.assertEqual(s.fixture, Path("/srv/fixtures/story.json"))
        self.assertEqual((s.tts_hook, s.render_hook), ("/opt/hooks/tts", "/opt/hooks/render"))
        self.assertEqual(s.female_ref, Path("/srv/voice/ref.wav"))
        self.assertEqual(s.assets_manifest, Path("/srv/assets.jsonl"))

    def test_prod_fails_when_a_required_variable_is_missing(self):
        for missing in ("MEDIA_PIPELINE_HOST", "MEDIA_PIPELINE_WORK"):
            env = {"MEDIA_PIPELINE_ENV": "prod", "MEDIA_PIPELINE_HOST": "0.0.0.0", "MEDIA_PIPELINE_WORK": "/srv/media"}
            env.pop(missing)
            with self.assertRaisesRegex(config.ConfigError, f"{missing} is required"):
                config.load_settings(env)

    def test_invalid_values_are_rejected(self):
        with self.assertRaisesRegex(config.ConfigError, "MEDIA_PIPELINE_ENV"):
            config.load_settings({"MEDIA_PIPELINE_ENV": "staging-ish"})
        with self.assertRaisesRegex(config.ConfigError, "MEDIA_PIPELINE_PORT"):
            config.load_settings({"MEDIA_PIPELINE_PORT": "70000"})

    def test_no_machine_specific_paths_are_baked_in(self):
        s = config.load_settings({})
        for value in (s.female_ref, s.assets_manifest):
            self.assertIsNone(value)
        self.assertNotIn("grok-handover", Path(config.__file__).read_text())

    def test_defaults_to_process_environment(self):
        with mock.patch.dict("os.environ", {"MEDIA_PIPELINE_PORT": "9200"}, clear=True):
            self.assertEqual(config.load_settings().port, 9200)


if __name__ == "__main__":
    unittest.main()
