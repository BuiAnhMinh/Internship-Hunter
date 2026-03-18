import json
import os
import tempfile
import unittest
from pathlib import Path

from mass_apply_bot.config import load_profile


class ConfigTests(unittest.TestCase):
    def test_load_profile_expands_env_and_resolves_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            config_dir = root / "config"
            assets_dir = root / "assets"
            config_dir.mkdir()
            assets_dir.mkdir()
            profile_path = config_dir / "profile.json"
            (assets_dir / "resume.pdf").write_text("placeholder", encoding="utf-8")
            (root / ".env").write_text("TEST_APPLY_EMAIL=student@example.com\n", encoding="utf-8")
            profile_path.write_text(
                json.dumps(
                    {
                        "first_name": "Anh",
                        "last_name": "Bui",
                        "email": "${TEST_APPLY_EMAIL}",
                        "assets": {
                            "resume": "../assets/resume.pdf",
                        },
                        "links": {
                            "linkedin": "https://linkedin.com/in/example"
                        },
                    }
                ),
                encoding="utf-8",
            )

            os.environ.pop("TEST_APPLY_EMAIL", None)
            profile = load_profile(profile_path)

            self.assertEqual(profile.email, "student@example.com")
            self.assertTrue(profile.assets["resume"].endswith("/assets/resume.pdf"))
            self.assertEqual(profile.canonical_fields()["linkedin_url"], "https://linkedin.com/in/example")


if __name__ == "__main__":
    unittest.main()
