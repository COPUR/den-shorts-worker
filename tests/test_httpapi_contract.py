"""Integration: the HTTP contract DEN's Node HttpMediaStageWorker calls (POST /stages/{stage})."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

TONE = {"domains": {"editorial": {"screens": {"config": {"features": {"tone": {"emotions_selected": ["müjde"], "facts_override_tone": True}}}}}}}


class StageContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.mkdtemp()
        cls.env = mock.patch.dict("os.environ", {"MEDIA_PIPELINE_WORK": cls.work, "MEDIA_PIPELINE_HOST": "127.0.0.1", "MEDIA_PIPELINE_PORT": "8010"})
        cls.env.start()
        from media_pipeline import httpapi
        cls.httpapi = httpapi
        cls.server = httpapi.make_server(("127.0.0.1", 0))
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.env.stop()

    def _call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def test_healthz(self):
        self.assertEqual(self._call("GET", "/healthz"), (200, {"status": "ok"}))

    def test_stage_list_keeps_publish_disabled(self):
        code, body = self._call("GET", "/media-pipeline/stages")
        self.assertEqual(code, 200)
        self.assertEqual(body["publishDefault"], "disabled")
        self.assertEqual(body["stages"][0], "news")

    def test_runs_stages_in_sequence_for_one_run(self):
        code, news = self._call("POST", "/stages/news", {"runId": "it-1", "settings": TONE, "seed": "tesla-fsd-eu"})
        self.assertEqual(code, 200, news)
        self.assertEqual(news["output"]["source_count"], 2)
        code, script = self._call("POST", "/stages/script_dialogue", {"runId": "it-1", "settings": TONE, "seed": "tesla-fsd-eu"})
        self.assertEqual(code, 200, script)
        self.assertEqual(script["output"]["turns"], 10)
        self.assertEqual(script["output"]["emotions"], ["müjde"])
        self.assertTrue(script["output"]["path"].startswith(self.work))

    def test_publish_stage_is_refused(self):
        code, body = self._call("POST", "/stages/publish", {"runId": "it-2", "settings": {}})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], "publish_disabled")

    def test_unknown_stage_and_unsafe_run_id_are_rejected(self):
        self.assertEqual(self._call("POST", "/stages/nope", {"runId": "it-3"})[0], 404)
        code, body = self._call("POST", "/stages/news", {"runId": "../escape", "settings": {}})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "invalid_run_id")

    def test_stage_failure_is_reported_as_502_with_message(self):
        code, body = self._call("POST", "/stages/script_dialogue", {"runId": "it-4-no-story", "settings": {}})
        self.assertEqual(code, 502)
        self.assertEqual(body["error"], "stage_failed")
        self.assertEqual(body["stage"], "script_dialogue")

    def test_legacy_run_api_still_accepts_a_run(self):
        code, body = self._call("POST", "/media-pipeline/runs", {"seed": "tesla-fsd-eu"})
        self.assertEqual(code, 202)
        rid = body["data"]["id"]
        for _ in range(50):
            code, got = self._call("GET", f"/media-pipeline/runs/{rid}")
            if got["data"]["status"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual(code, 200)
        self.assertEqual(self._call("GET", "/media-pipeline/runs/does-not-exist")[0], 404)
        self.assertEqual(self._call("GET", "/media-pipeline/runs")[0], 200)
        self.assertEqual(self._call("GET", "/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()
