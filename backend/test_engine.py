import unittest
from unittest.mock import Mock, patch

from engine import NODE_HANDLERS, execute_pipeline


class PipelineTests(unittest.TestCase):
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
