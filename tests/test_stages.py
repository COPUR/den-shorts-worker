import json, tempfile, unittest
from pathlib import Path
from media_pipeline.stages.dispatch import dispatch

class Stages(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.settings = {
            "domains": {"editorial": {"screens": {"config": {"features": {"tone": {
                "emotions_selected": ["müjde"], "facts_override_tone": True
            }}}}}}
        }

    def test_news_and_script(self):
        news = dispatch("news", run_id="t", work=self.work, settings=self.settings, seed="tesla-fsd-eu")
        self.assertTrue(news["ok"])
        self.assertEqual(news["source_count"], 2)
        script = dispatch("script_dialogue", run_id="t", work=self.work, settings=self.settings, seed="tesla-fsd-eu")
        self.assertEqual(script["turns"], 10)
        self.assertEqual(script["emotions"], ["müjde"])
        approval = dispatch("human_approval", run_id="t", work=self.work, settings=self.settings, seed="tesla-fsd-eu")
        self.assertEqual(approval["publish"], "disabled")

if __name__ == "__main__":
    unittest.main()
