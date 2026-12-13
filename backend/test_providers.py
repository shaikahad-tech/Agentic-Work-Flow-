import json
import unittest
from unittest.mock import patch

import httpx

from llm import chat_completion


class GeminiTests(unittest.TestCase):
    def complete(self, transport, model="gemini-3.5-flash-lite", **options):
        client = httpx.Client(transport=httpx.MockTransport(transport))
        with patch("llm.providers.httpx.Client", return_value=client):
            return chat_completion({"google": "test-key"}, model, "Be concise", "Say hello", **options)

    def test_authentication_header_and_visible_answer(self):
        def generate(request):
            self.assertEqual(
                str(request.url),
                "https://generativelanguage.googleapis.com/v1beta/models/"
                "gemini-3.5-flash-lite:generateContent",
            )
            self.assertEqual(request.headers["x-goog-api-key"], "test-key")
            payload = json.loads(request.content)
            self.assertEqual(payload["systemInstruction"]["parts"], [{"text": "Be concise"}])
            self.assertEqual(payload["contents"][0]["parts"], [{"text": "Say hello"}])
            self.assertEqual(payload["generationConfig"]["maxOutputTokens"], 256)
            self.assertEqual(payload["generationConfig"]["thinkingConfig"], {"thinkingLevel": "MINIMAL"})
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [
                {"text": "Internal reasoning", "thought": True},
                {"text": "Hello!"},
            ]}}]})

        self.assertEqual(self.complete(generate), "Hello!")

    def test_thinking_level_matches_model_and_explicit_token_limit_is_preserved(self):
        for model, expected in (
            ("gemini-3.8-flash", {"thinkingLevel": "LOW"}),
            ("gemini-2.5-flash-lite", None),
        ):
            with self.subTest(model=model):
                def generate(request):
                    config = json.loads(request.content)["generationConfig"]
                    self.assertEqual(config.get("thinkingConfig"), expected)
                    self.assertEqual(config["maxOutputTokens"], 512)
                    return httpx.Response(200, json={"candidates": [
                        {"content": {"parts": [{"text": "Hello!"}]}},
                    ]})

                self.assertEqual(self.complete(generate, model, max_tokens=512), "Hello!")

    def test_rejection_does_not_return_provider_body(self):
        def reject(request):
            return httpx.Response(403, json={"error": "The key test-key was rejected."})

        with self.assertRaisesRegex(ValueError, r"^google rejected the request \(HTTP 403\)\.$"):
            self.complete(reject)

    def test_invalid_model_is_rejected_before_sending(self):
        def unexpected_request(request):
            self.fail("The provider should not receive a malformed model ID.")

        with self.assertRaisesRegex(ValueError, "Invalid Gemini model ID"):
            self.complete(unexpected_request, model="gemini-invalid model")

    def test_no_text_is_reported_as_an_error(self):
        def blocked(request):
            return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})

        with self.assertRaisesRegex(ValueError, "google returned no text"):
            self.complete(blocked)


class AntiFakeGuardTests(unittest.TestCase):
    """The pipeline must never run against a placeholder / sentinel key."""

    def _no_request_allowed(self, request):
        self.fail("A placeholder key must be rejected before any provider call.")

    def _call(self, key):
        def transport(request):
            return self._no_request_allowed(request)

        client = httpx.Client(transport=httpx.MockTransport(transport))
        with patch("llm.providers.httpx.Client", return_value=client):
            return chat_completion({"google": key}, "gemini-3.5-flash-lite", "", "Say hello")

    def test_placeholder_keys_are_rejected_before_calling_the_provider(self):
        for key in ("sk-...", "sk-ant-...", "AIza...", "changeme", "YOUR-API-KEY", "none", "  "):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "placeholder|No API key configured"):
                    self._call(key)

    def test_real_looking_key_still_reaches_the_provider(self):
        def generate(request):
            self.assertEqual(request.headers["x-goog-api-key"], "AIzaSyReal_Looking_Key_01234567890")
            return httpx.Response(200, json={"candidates": [
                {"content": {"parts": [{"text": "Hello!"}]}},
            ]})

        client = httpx.Client(transport=httpx.MockTransport(generate))
        with patch("llm.providers.httpx.Client", return_value=client):
            result = chat_completion(
                {"google": "AIzaSyReal_Looking_Key_01234567890"},
                "gemini-3.5-flash-lite", "", "Say hello",
            )
        self.assertEqual(result, "Hello!")
