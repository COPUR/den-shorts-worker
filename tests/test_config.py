"""Unit: twelve-factor server config (host/port come from env; loopback is only the dev default)."""
import unittest
from unittest import mock

from media_pipeline import config


class ServerAddress(unittest.TestCase):
    def test_dev_default_is_loopback_8010_when_env_is_unset(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(config.server_address(), (config.DEV_DEFAULT_HOST, 8010))
            self.assertEqual(config.DEV_DEFAULT_HOST, "127.0.0.1")

    def test_env_overrides_host_and_port(self):
        with mock.patch.dict("os.environ", {"MEDIA_PIPELINE_HOST": "0.0.0.0", "MEDIA_PIPELINE_PORT": "9100"}, clear=True):
            self.assertEqual(config.server_address(), ("0.0.0.0", 9100))

    def test_blank_host_falls_back_to_dev_default(self):
        with mock.patch.dict("os.environ", {"MEDIA_PIPELINE_HOST": "  "}, clear=True):
            self.assertEqual(config.server_address()[0], config.DEV_DEFAULT_HOST)

    def test_invalid_port_is_rejected(self):
        for bad in ("abc", "0", "70000", "-1"):
            with mock.patch.dict("os.environ", {"MEDIA_PIPELINE_PORT": bad}, clear=True):
                with self.assertRaises(ValueError, msg=bad):
                    config.server_address()

    def test_work_root_comes_from_env(self):
        with mock.patch.dict("os.environ", {"MEDIA_PIPELINE_WORK": "/tmp/mp-root"}, clear=True):
            self.assertEqual(str(config.work_root()), "/tmp/mp-root")


class RunIdPolicy(unittest.TestCase):
    def test_accepts_safe_ids_and_rejects_traversal(self):
        self.assertEqual(config.safe_run_id("mpr_abc-123"), "mpr_abc-123")
        for bad in ("../etc", "a/b", "", "x" * 129, "a b", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                config.safe_run_id(bad)


if __name__ == "__main__":
    unittest.main()
