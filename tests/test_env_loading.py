import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app


class EnvironmentLoadingTests(unittest.TestCase):
    def test_load_environment_file_sets_values_without_overwriting_existing(self):
        original_secret = os.environ.get("SECRET_KEY")
        original_app_base_url = os.environ.get("APP_BASE_URL")
        original_existing_flag = os.environ.get("EXISTING_FLAG")

        with tempfile.TemporaryDirectory() as tmp_dir:
            env_path = Path(tmp_dir) / ".env"
            env_path.write_text(
                "SECRET_KEY=test-secret\nAPP_BASE_URL=http://example.test\n",
                encoding="utf-8",
            )

            os.environ["SECRET_KEY"] = "existing-secret"
            os.environ.pop("APP_BASE_URL", None)
            os.environ["EXISTING_FLAG"] = "keep-me"

            try:
                result = app.load_environment_file(str(env_path))
                self.assertTrue(result)
                self.assertEqual(os.environ["SECRET_KEY"], "existing-secret")
                self.assertEqual(os.environ["APP_BASE_URL"], "http://example.test")
                self.assertEqual(os.environ["EXISTING_FLAG"], "keep-me")
            finally:
                if original_secret is None:
                    os.environ.pop("SECRET_KEY", None)
                else:
                    os.environ["SECRET_KEY"] = original_secret

                if original_app_base_url is None:
                    os.environ.pop("APP_BASE_URL", None)
                else:
                    os.environ["APP_BASE_URL"] = original_app_base_url

                if original_existing_flag is None:
                    os.environ.pop("EXISTING_FLAG", None)
                else:
                    os.environ["EXISTING_FLAG"] = original_existing_flag


if __name__ == "__main__":
    unittest.main()
