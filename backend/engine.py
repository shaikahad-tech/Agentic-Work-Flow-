"""
Pipeline execution engine.

Takes a graph of nodes and edges (as sent from the React Flow frontend) and
executes them in topological order.  Each node type has a dedicated handler
that receives the resolved outputs of all upstream nodes and returns its own
output.  The engine supports:

  * Input nodes        — inject the user-supplied input data
  * Text nodes         — template-substitute variables from upstream nodes
  * LLM nodes          — call a real LLM (OpenAI / Anthropic / Google)
  * API Request nodes  — call external HTTP endpoints
  * Math nodes         — arithmetic on two numbers
  * Condition nodes     — branch on a simple expression
  * Delay nodes         — sleep for N seconds
  * Output nodes        — collect results
  * Note nodes         — no-op (annotations only)

The output of each node is cached so multiple downstream consumers don't
re-run the same work.
"""

from __future__ import annotations

import json
import math
import os
import operator
import re
import time
from collections import defaultdict, deque
from typing import Any

import httpx

try:
    from .llm import chat_completion
except ImportError:
    from llm import chat_completion


# ---------------------------------------------------------------------------
# Graph utilities
# ---------------------------------------------------------------------------

def validate_graph(node_ids: list[str], edges: list[dict]) -> None:
    if any(not isinstance(node_id, str) or not node_id.strip() for node_id in node_ids):
        raise ValueError("Every node must have a non-empty string ID.")
    ids = set(node_ids)
    if len(ids) != len(node_ids):
        raise ValueError("Pipeline contains duplicate node IDs.")
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if not all(isinstance(endpoint, str) and endpoint in ids for endpoint in (source, target)):
            raise ValueError("Every edge must connect two existing nodes.")
        if any(edge.get(handle) is not None and not isinstance(edge[handle], str)
               for handle in ("sourceHandle", "targetHandle")):
            raise ValueError("Edge handles must be strings or null.")


def _topological_order(
    node_ids: list[str],
    edges: list[dict],
) -> list[str]:
    """Kahn's algorithm.  Raises ValueError if the graph has a cycle."""
    adjacency: dict[str, list[str]] = defaultdict(list)
    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}

    for edge in edges:
        src, tgt = edge["source"], edge["target"]
        adjacency[src].append(tgt)
        in_degree[tgt] += 1

    queue = deque(nid for nid, deg in in_degree.items() if deg == 0)
    order: list[str] = []

    while queue:
        current = queue.popleft()
        order.append(current)
        for neighbor in adjacency[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if len(order) != len(node_ids):
        raise ValueError("Pipeline contains a cycle — cannot execute.")

    return order


def _handle_key(node_id: str, handle: str | None) -> str:
    return (handle or "").removeprefix(f"{node_id}-")


def _build_inputs(
    node_id: str,
    edges: list[dict],
    outputs: dict[str, Any],
    branches: dict[str, str | None],
) -> dict[str, Any]:
    """Resolve the inputs for a node by looking at incoming edges.

    Returns a dict mapping handle-id -> output value of the upstream node.
    The handle id is extracted from the *target* handle (e.g. "llm-1-prompt"
    -> "prompt"), which tells us which input slot of this node the edge fills.
    """
    resolved: dict[str, Any] = {}
    for edge in edges:
        src = edge["source"]
        if src not in outputs:
            continue
        if src in branches:
            source_handle = _handle_key(src, edge.get("sourceHandle"))
            if branches[src] is None or (source_handle and source_handle != branches[src]):
                continue

        upstream_val = outputs[src]
        handle_key = _handle_key(node_id, edge.get("targetHandle")) or "value"
        resolved[handle_key] = upstream_val
        # also provide a generic "value" key for convenience (first edge wins)
        resolved.setdefault("value", upstream_val)
    return resolved


# ---------------------------------------------------------------------------
# Text templating
# ---------------------------------------------------------------------------

_VARIABLE_RE = re.compile(r"\{\{\s*([A-Za-z_$][A-Za-z0-9_$]*)\s*\}\}")


def _render_text(text: str, inputs: dict[str, Any]) -> str:
    """Replace {{var}} placeholders with values from the inputs dict."""

    def replacer(match: re.Match) -> str:
        var = match.group(1)
        if var in inputs:
            val = inputs[var]
            return str(val) if val is not None else ""
        return match.group(0)  # leave unknown vars as-is

    return _VARIABLE_RE.sub(replacer, text)


# ---------------------------------------------------------------------------
# Node data extraction helper
# ---------------------------------------------------------------------------

def _data(node: dict) -> dict[str, Any]:
    """Return the node's data dict, or {} if missing."""
    return node.get("data") or {}


# ---------------------------------------------------------------------------
# Node handlers
#
# Each handler receives (node, inputs, api_keys) and returns its output.
# ``inputs`` is the dict produced by _build_inputs — a mapping from handle id
# to the upstream node's output value.
# ---------------------------------------------------------------------------

def _handle_input(node: dict, inputs: dict, api_keys: dict) -> str:
    data = _data(node)
    # The frontend Input node has an "inputName" field; the actual payload
    # arrives via an edge from another Input/Text node, or is typed directly.
    if "value" in inputs and inputs["value"] is not None:
        return str(inputs["value"])
    # Fall back to a field called "inputValue" or "inputName"
    return str(data.get("inputValue", data.get("inputName", "")))


def _handle_text(node: dict, inputs: dict, api_keys: dict) -> str:
    text = _data(node).get("text", "")
    return _render_text(text, inputs)


def _max_tokens(data: dict, upper_limit: int = 4096) -> int:
    requested = data.get("max_tokens", data.get("maxTokens", 256))
    try:
        tokens = int(str(requested))
    except ValueError:
        tokens = 0
    if not 1 <= tokens <= upper_limit:
        raise ValueError(f"Max Tokens must be a whole number between 1 and {upper_limit}.")
    return tokens


def _handle_llm(node: dict, inputs: dict, api_keys: dict) -> str:
    data = _data(node)
    model = data.get("model", "gemini-3.5-flash-lite")
    system = str(inputs.get("system", "")) or data.get("systemPrompt", "")
    prompt = str(inputs.get("prompt", "")) or data.get("prompt", "")
    if not prompt:
        # if only a generic "value" edge is connected, use it as the prompt
        prompt = str(inputs.get("value", ""))

    temperature = float(data.get("temperature", 0.7))
    max_tokens = _max_tokens(data)

    return chat_completion(api_keys, model, system, prompt, temperature, max_tokens)


def _handle_api(node: dict, inputs: dict, api_keys: dict) -> str:
    data = _data(node)
    method = data.get("method", "GET").upper()
    url = data.get("url", "")
    if not url:
        return ""

    url = httpx.URL(url)
    origin = (url.scheme, url.host, url.port)
    allowed_origins = {
        (allowed.scheme, allowed.host, allowed.port)
        for entry in os.environ.get("APP_API_ORIGINS", "").split(",")
        if entry.strip()
        for allowed in [httpx.URL(entry.strip())]
    }
    if url.scheme != "https" or url.userinfo or origin not in allowed_origins:
        raise ValueError("API Request nodes require an HTTPS origin configured in APP_API_ORIGINS.")

    body = inputs.get("body") or inputs.get("value")

    with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
        kwargs: dict[str, Any] = {"method": method}
        if body and method in ("POST", "PUT", "PATCH"):
            if isinstance(body, (dict, list)):
                kwargs["json"] = body
            else:
                kwargs["content"] = str(body)
        resp = client.request(method, url, **kwargs)
        resp.raise_for_status()
        # Try JSON first, fall back to raw text
        try:
            return json.dumps(resp.json(), indent=2)
        except Exception:
            return resp.text


def _handle_math(node: dict, inputs: dict, api_keys: dict) -> str:
    data = _data(node)
    op = data.get("operation", "add")
    a_raw = inputs.get("a", inputs.get("value"))
    b_raw = inputs.get("b")

    try:
        a = float(a_raw) if a_raw is not None else 0.0
        b = float(b_raw) if b_raw is not None else 0.0
    except (ValueError, TypeError):
        return "Error: non-numeric input to Math node"

    if op == "add":
        result = a + b
    elif op == "subtract":
        result = a - b
    elif op == "multiply":
        result = a * b
    elif op == "divide":
        if b == 0:
            return "Error: division by zero"
        result = a / b
    else:
        return f"Error: unknown operation '{op}'"

    # Return integer-looking floats as ints for cleaner output
    if result == int(result):
        return str(int(result))
    return str(result)


_COMPARISONS = {
    ">=": operator.ge, "<=": operator.le, "!=": operator.ne,
    "==": operator.eq, ">": operator.gt, "<": operator.lt,
}


def _handle_condition(node: dict, inputs: dict, api_keys: dict) -> tuple[str, str]:
    """Return the upstream value and the output handle selected by the comparison."""
    expression = _data(node).get("expression", "").strip()
    match = re.fullmatch(r"value\s*(>=|<=|!=|==|>|<)\s*(.+)", expression)
    if not match:
        raise ValueError("Enter a comparison such as 'value > 10'.")

    operation, operand = match.groups()
    value = str(inputs.get("value", ""))
    compare = _COMPARISONS[operation]
    try:
        passed = compare(float(value), float(operand))
    except ValueError:
        if operation not in ("==", "!="):
            raise ValueError("Ordered comparisons require numeric values.") from None
        if len(operand) >= 2 and operand[0] == operand[-1] and operand[0] in "\"'":
            operand = operand[1:-1]
        passed = compare(value, operand)
    return value, "true" if passed else "false"


def _delay_seconds(data: dict) -> float:
    seconds = float(data.get("seconds", 5))
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Delay must be a finite, non-negative number of seconds.")
    return seconds


def _handle_delay(node: dict, inputs: dict, api_keys: dict) -> str:
    time.sleep(min(_delay_seconds(_data(node)), 60))  # cap at 60s to avoid hanging
    return str(inputs.get("in", inputs.get("value", "")))


def _handle_output(node: dict, inputs: dict, api_keys: dict) -> str:
    """The output node simply passes through whatever it receives."""
    return str(inputs.get("value", ""))


def _handle_note(node: dict, inputs: dict, api_keys: dict) -> str:
    """Notes are annotations — they produce no output."""
    return _data(node).get("note", "")


# Map React Flow node type -> handler
NODE_HANDLERS: dict[str, Any] = {
    "customInput": _handle_input,
    "text": _handle_text,
    "llm": _handle_llm,
    "api": _handle_api,
    "math": _handle_math,
    "condition": _handle_condition,
    "delay": _handle_delay,
    "customOutput": _handle_output,
    "note": _handle_note,
}


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _validate_public_workload(nodes: list[dict], edges: list[dict]) -> None:
    if len(nodes) > 30 or len(edges) > 60:
        raise ValueError("Public workflows support up to 30 nodes and 60 connections.")

    llm_count = 0
    delay_seconds = 0.0
    for node in nodes:
        node_type = node.get("type")
        if node_type == "api":
            raise ValueError("API Request nodes are unavailable in public workflows.")
        if node_type == "llm":
            llm_count += 1
            _max_tokens(_data(node), upper_limit=1024)
        if node_type == "delay":
            delay_seconds += _delay_seconds(_data(node))

    if llm_count > 3:
        raise ValueError("Public workflows support up to 3 LLM nodes.")
    if delay_seconds > 5:
        raise ValueError("Public workflows support up to 5 seconds of total delay.")


def execute_pipeline(
    nodes: list[dict],
    edges: list[dict],
    api_keys: dict[str, str],
    *,
    public: bool = False,
) -> dict[str, Any]:
    """Execute the full pipeline and return results.

    Returns a dict with:
        - status: "success" | "error"
        - outputs: { node_id: value } for every executed node
        - final_output: the output of the first executed Output node (or last executed node)
        - execution_order: list of node ids in execution order
        - error: error message if status == "error"
    """
    result: dict[str, Any] = {
        "status": "success",
        "outputs": {},
        "final_output": None,
        "execution_order": [],
        "error": None,
    }

    try:
        if public:
            _validate_public_workload(nodes, edges)
        node_ids = [n.get("id") for n in nodes]
        validate_graph(node_ids, edges)
        node_map = {n["id"]: n for n in nodes}
        order = _topological_order(node_ids, edges)
        incoming_edges: dict[str, list[dict]] = defaultdict(list)
        for edge in edges:
            incoming_edges[edge["target"]].append(edge)

        outputs: dict[str, Any] = {}
        branches: dict[str, str | None] = {}

        for nid in order:
            node = node_map[nid]
            ntype = node.get("type", "")
            handler = NODE_HANDLERS.get(ntype)
            incoming = incoming_edges[nid]
            resolved_inputs = _build_inputs(nid, incoming, outputs, branches)
            if incoming and not resolved_inputs:
                continue
            result["execution_order"].append(nid)

            if handler is None:
                outputs[nid] = f"[unknown node type: {ntype}]"
                continue

            try:
                out = handler(node, resolved_inputs, api_keys)
                if ntype == "condition":
                    out, branches[nid] = out
                outputs[nid] = out
            except Exception as e:
                if ntype == "condition":
                    branches[nid] = None
                outputs[nid] = f"[error: {e}]"
                # Continue executing other nodes but note the error
                result["status"] = "error"
                result["error"] = f"Node '{nid}' ({ntype}) failed: {e}"

        result["outputs"] = outputs

        # Find the final output: prefer customOutput nodes, else last node
        output_nodes = [n for n in nodes if n.get("type") == "customOutput" and n["id"] in outputs]
        if output_nodes:
            result["final_output"] = outputs.get(output_nodes[0]["id"], "")
        elif outputs:
            result["final_output"] = outputs[next(reversed(outputs))]

    except ValueError as e:
        result["status"] = "error"
        result["error"] = str(e)
    except Exception as e:
        result["status"] = "error"
        result["error"] = f"Unexpected error: {e}"

    return result
