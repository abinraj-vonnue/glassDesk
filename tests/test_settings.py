import json
import os
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src import settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "settings.json"
        self.original_settings_path = settings.settings_path
        path_patch = patch.object(settings, "settings_path", return_value=self.path)
        path_patch.start()
        self.addCleanup(path_patch.stop)

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")


    def test_absolute_config_path(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/glasspanel-tests"}):
            self.assertEqual(self.original_settings_path(), Path("/tmp/glasspanel-tests/glasspanel/settings.json"))


    def test_missing_config_path(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, "home", return_value=Path("/home/test")):
            self.assertEqual(self.original_settings_path(), Path("/home/test/.config/glasspanel/settings.json"))


    def test_relative_config_path(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "relative"}), patch.object(Path, "home", return_value=Path("/home/test")):
            self.assertEqual(self.original_settings_path(), Path("/home/test/.config/glasspanel/settings.json"))


    def test_first_run_defaults(self):
        self.assertEqual(settings.load_settings(), settings.DEFAULTS)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), settings.DEFAULTS)


    def test_independent_settings_results(self):
        loaded = settings.load_settings()
        loaded["tiles"]["clock"] = False
        self.assertTrue(settings.load_settings()["tiles"]["clock"])
        self.assertTrue(settings.DEFAULTS["tiles"]["clock"])


    def test_settings_creation_failure(self):
        with patch.object(settings, "_write_defaults", side_effect=PermissionError), redirect_stderr(StringIO()) as errors:
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)
        self.assertIn("could not create settings file", errors.getvalue())


    def test_malformed_settings_(self):
        self.path.write_text("{", encoding="utf-8")
        with redirect_stderr(StringIO()) as errors:
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)
        self.assertIn("could not read settings file", errors.getvalue())
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{")


    def test_invalid_settings_encoding(self):
        self.path.write_bytes(bytes([255]))
        with redirect_stderr(StringIO()):
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)


    def test_settings_read_failure(self):
        self.write({"version": 1})
        with patch.object(Path, "read_text", side_effect=PermissionError), redirect_stderr(StringIO()):
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)


    def test_nonobject_settings(self):
        self.write(["clock"])
        with redirect_stderr(StringIO()) as errors:
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)
        self.assertIn("unsupported settings format", errors.getvalue())


    def test_missing_settings_version(self):
        self.write({"clock": {"format": "12h"}})
        with redirect_stderr(StringIO()):
            self.assertEqual(settings.load_settings()["clock"]["format"], "24h")


    def test_unsupported_settings_version(self):
        self.write({"version": 2, "clock": {"format": "12h"}})
        with redirect_stderr(StringIO()):
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)


    def test_boolean_settings_version(self):
        self.write({"version": True, "clock": {"format": "12h"}})
        with redirect_stderr(StringIO()):
            self.assertEqual(settings.load_settings(), settings.DEFAULTS)


    def test_12_hour_clock_preference(self):
        self.write({"version": 1, "clock": {"format": "12h"}})
        self.assertEqual(settings.load_settings()["clock"]["format"], "12h")


    def test_invalid_clock_preference(self):
        self.write({"version": 1, "clock": {"format": "24-hour"}})
        self.assertEqual(settings.load_settings()["clock"]["format"], "24h")


    def test_disabled_tile_preference(self):
        self.write({"version": 1, "tiles": {"network": False}})
        self.assertFalse(settings.load_settings()["tiles"]["network"])
        self.assertTrue(settings.load_settings()["tiles"]["clock"])


    def test_invalid_tile_preference_types(self):
        self.write({"version": 1, "tiles": {"network": 0, "clock": "false"}})
        self.assertTrue(settings.load_settings()["tiles"]["network"])
        self.assertTrue(settings.load_settings()["tiles"]["clock"])


    def test_unknown_tile_settings(self):
        self.write({"version": 1, "tiles": {"unknown": True}})
        self.assertNotIn("unknown", settings.load_settings()["tiles"])


    def test_malformed_preference_sections(self):
        self.write({"version": 1, "clock": "12h", "tiles": []})
        self.assertEqual(settings.load_settings(), settings.DEFAULTS)
