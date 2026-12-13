import unittest
from unittest.mock import Mock, patch

from engine import NODE_HANDLERS, execute_pipeline


class PipelineTests(unittest.TestCase):
    def test_public_llm_defaults_to_256_output_tokens(self):
        node = {"id": "model", "type": "llm", "data": {"prompt": "Hello"}}
        with patch("engine.chat_completion", return_value="Hi") as complete:
            result = execute_pipeline([node], [], {}, public=True)
        self.assertEqual(result["final_output"], "Hi")
        self.assertEqual(complete.call_args.args[-1], 256)

    def test_local_llm_accepts_legacy_token_field_within_limit(self):
        node = {"id": "model", "type": "llm", "data": {"maxTokens": 4096}}
        with patch("engine.chat_completion", return_value="Hi") as complete:
            result = execute_pipeline([node], [], {})
            complete.assert_called_once()
            self.assertEqual(complete.call_args.args[-1], 4096)
            self.assertEqual(result["status"], "success")
            complete.reset_mock()
            node["data"]["maxTokens"] = 4097
            result = execute_pipeline([node], [], {})
        self.assertIn("between 1 and 4096", result["error"])
        complete.assert_not_called()

    def test_public_limits_are_enforced_before_any_node_runs(self):
        model = {"id": "model", "type": "llm"}
        delays = [
            {"id": f"pause-{i}", "type": "delay", "data": {"seconds": 3}}
            for i in range(2)
        ]
        cases = [
            ([{"id": "request", "type": "api"}], [], "API Request nodes"),
            ([{"id": f"model-{i}", "type": "llm"} for i in range(3)], [], "3 LLM nodes"),
            ([{"id": "large", "type": "llm", "data": {"max_tokens": 1025}}], [], "1024"),
            (delays, [], "5 seconds of total delay"),
            ([{"id": f"note-{i}", "type": "note"} for i in range(30)], [], "30 nodes"),
            ([], [{"source": "model", "target": "model"}] * 61, "60 connections"),
        ]
        for nodes, edges, error in cases:
            with self.subTest(error=error):
                with patch("engine.chat_completion") as complete:
                    result = execute_pipeline([model, *nodes], edges, {}, public=True)
                self.assertEqual(result["status"], "error")
                self.assertIn(error, result["error"])
                self.assertEqual(result["execution_order"], [])
                complete.assert_not_called()

    def test_condition_runs_only_selected_branch_and_its_output(self):
        nodes = [
            {"id": "input", "type": "customInput"},
            {"id": "condition-1", "type": "condition", "data": {"expression": "value >= 10"}},
            {"id": "high", "type": "text", "data": {"text": "high: {{value}}"}},
            {"id": "low", "type": "text", "data": {"text": "low: {{value}}"}},
            {"id": "high-output", "type": "customOutput"},
            {"id": "low-output", "type": "customOutput"},
        ]
        edges = [
            {"source": "input", "target": "condition-1", "targetHandle": None},
            {"source": "condition-1", "sourceHandle": "condition-1-true", "target": "high"},
            {"source": "condition-1", "sourceHandle": "false", "target": "low"},
            {"source": "high", "target": "high-output"},
            {"source": "low", "target": "low-output"},
        ]

        for value, branch in [("12", "high"), ("3", "low")]:
            with self.subTest(value=value):
                nodes[0]["data"] = {"inputValue": value}
                result = execute_pipeline(nodes, edges, {})
                order = ["input", "condition-1", branch, f"{branch}-output"]
                self.assertEqual(result["status"], "success")
                self.assertEqual(result["execution_order"], order)
                self.assertEqual(list(result["outputs"]), order)
                self.assertEqual(result["final_output"], f"{branch}: {value}")

    def test_invalid_condition_does_not_run_downstream_handler(self):
        nodes = [
            {"id": "condition", "type": "condition", "data": {"expression": "invalid"}},
            {"id": "output", "type": "customOutput"},
        ]
        handler = Mock()
        with patch.dict(NODE_HANDLERS, customOutput=handler):
            result = execute_pipeline(nodes, [{"source": "condition", "target": "output"}], {})
        self.assertEqual(result["status"], "error")
        self.assertIn("Enter a comparison", result["error"])
        handler.assert_not_called()

    def test_invalid_graph_is_rejected_before_nodes_run(self):
        input_node = {"id": "input", "type": "customInput"}
        cases = [
            ([input_node, input_node], [], "duplicate node IDs"),
            ([{}], [], "non-empty string ID"),
            ([input_node], [{"source": "input", "target": "missing"}], "existing nodes"),
            ([input_node], [{"source": "input", "target": "input", "targetHandle": 1}], "handles"),
            ([input_node], [{"source": "input", "target": "input"}], "cycle"),
        ]
        for nodes, edges, error in cases:
            with self.subTest(error=error):
                result = execute_pipeline(nodes, edges, {})
                self.assertEqual(result["status"], "error")
                self.assertIn(error, result["error"])
                self.assertEqual(result["execution_order"], [])
