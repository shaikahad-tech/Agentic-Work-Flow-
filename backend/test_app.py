import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import MAX_PUBLIC_REQUEST_BYTES, PublicRequestLimit, app


class PipelineApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_and_model_catalogue(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        models = self.client.get("/models").json()
        self.assertIn("gemini-3.5-flash-lite", models["providers"]["google"])

    def test_validation_does_not_echo_supplied_api_keys(self):
        response = self.client.post("/pipelines/run", json={"api_keys": {"google": "private"}})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("private", response.text)

    def test_analysis_rejects_invalid_edges(self):
        response = self.client.post("/pipelines/parse", json={
            "nodes": [{"id": "input"}],
            "edges": [{"source": "input", "target": "missing"}],
        })
        self.assertEqual(response.status_code, 422)

    def test_api_node_requires_an_allowed_https_origin(self):
        payload = {"nodes": [{"id": "api", "type": "api", "data": {
            "url": "https://weather.example.com/forecast",
        }}], "edges": [], "api_keys": {"google": "test-key"}}
        with patch.dict("os.environ", {"APP_API_ORIGINS": ""}):
            response = self.client.post("/pipelines/run", json=payload).json()
        self.assertEqual(response["status"], "error")
        self.assertIn("APP_API_ORIGINS", response["error"])

    def test_api_node_calls_an_allowed_https_origin(self):
        payload = {"nodes": [{"id": "api", "type": "api", "data": {
            "url": "https://weather.example.com/forecast",
        }}], "edges": [], "api_keys": {"google": "test-key"}}
        with (
            patch.dict("os.environ", {"APP_API_ORIGINS": "https://weather.example.com"}),
            patch("engine.httpx.Client") as http_client,
        ):
            outbound = http_client.return_value.__enter__.return_value.request
            outbound.return_value.json.return_value = {"temperature": 19}
            response = self.client.post("/pipelines/run", json=payload).json()
        self.assertEqual(response["status"], "success")
        self.assertIn('"temperature": 19', response["final_output"])
        self.assertEqual(str(outbound.call_args.args[1]), "https://weather.example.com/forecast")
        self.assertFalse(http_client.call_args.kwargs["follow_redirects"])


    def test_run_requires_a_configured_provider_key(self):
        with patch.dict("os.environ", clear=True), patch("main.execute_pipeline") as execute:
            response = self.client.post("/pipelines/run", json={
                "nodes": [{"id": "input"}], "edges": [], "api_keys": {"google": "   "},
            })
        self.assertEqual(response.status_code, 400)
        execute.assert_not_called()

    def test_public_run_ignores_server_keys_and_requires_connections(self):
        with (
            patch("main.PUBLIC_MODE", True),
            patch.dict("os.environ", {"GOOGLE_API_KEY": "server-key"}),
            patch("main.execute_pipeline") as execute,
        ):
            payload = {"nodes": [{"id": "input"}], "edges": []}
            self.assertEqual(self.client.post("/pipelines/run", json=payload).status_code, 400)
            self.assertFalse(self.client.get("/keys").json()["google"])
            payload["api_keys"] = {"google": "visitor-key"}
            self.assertEqual(self.client.post("/pipelines/run", json=payload).status_code, 422)
        execute.assert_not_called()

    def test_public_request_limit_rejects_large_pipeline_payloads(self):
        response = TestClient(PublicRequestLimit(app)).post(
            "/pipelines/run", content=b" " * (MAX_PUBLIC_REQUEST_BYTES + 1),
        )
        self.assertEqual(response.status_code, 413)
