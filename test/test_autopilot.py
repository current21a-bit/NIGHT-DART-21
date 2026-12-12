import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import autopilot
import autopilot_media


class GeminiIntegrationTests(unittest.TestCase):
    def test_image_endpoint_is_a_valid_gemini_rest_url(self):
        self.assertEqual(
            autopilot._build_gemini_image_endpoint("gemini-2.5-flash-image"),
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent",
        )

    def test_image_endpoint_rejects_url_injection(self):
        with self.assertRaises(ValueError):
            autopilot._build_gemini_image_endpoint("https://example.com/model")

    def test_text_model_selection_is_restricted_to_free_tier_allowlist(self):
        self.assertEqual(
            autopilot._candidate_text_models("gemini-4-carbon"),
            ["gemini-3.5-flash-lite", "gemini-3.8-flash"],
        )
        self.assertEqual(
            autopilot._candidate_text_models("gemini-3.8-flash"),
            ["gemini-3.8-flash", "gemini-3.5-flash-lite"],
        )

    def test_gemini_image_api_is_off_by_default_and_does_not_call_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "image.png"
            with mock.patch.object(autopilot_media, "_try_gemini_image_single_key") as gemini_call, \
                 mock.patch.object(autopilot_media, "_download_binary") as external_download:
                with self.assertRaisesRegex(RuntimeError, "mencegah biaya"):
                    autopilot_media.generate_ai_image(
                        endpoint_url="https://generativelanguage.googleapis.com/v1beta/models/test:generateContent",
                        prompt="test image",
                        ratio="1:1",
                        api_key="test-key",
                        w=512,
                        h=512,
                        out_png=output,
                    )
                gemini_call.assert_not_called()
                external_download.assert_not_called()

    def test_no_key_does_not_trigger_external_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "image.png"
            with mock.patch.object(autopilot_media, "_download_binary") as external_download:
                with self.assertRaises(RuntimeError):
                    autopilot_media.generate_ai_image(
                        endpoint_url="https://generativelanguage.googleapis.com/v1beta/models/test:generateContent",
                        prompt="test image",
                        ratio="1:1",
                        api_key="",
                        w=512,
                        h=512,
                        out_png=output,
                        allow_gemini_api=True,
                    )
                external_download.assert_not_called()


if __name__ == "__main__":
    unittest.main()
