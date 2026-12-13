"""
Agentic Work Flow — backend API.

Provides:
  GET  /healthz                   — health check
  GET  /models                    — list available LLM models by provider
  GET  /keys                      — check which API keys are configured
  POST /pipelines/parse           — analyse a pipeline (node/edge count, DAG)
  POST /pipelines/run             — execute a pipeline with real LLM calls

API keys are supplied in the request body so the frontend can manage them
without the backend persisting secrets to disk.  Keys can also be loaded
from environment variables as a fallback.
"""

from __future__ import annotations

import os
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from engine import execute_pipeline, validate_graph
from llm import AVAILABLE_MODELS, ALL_MODELS

PUBLIC_MODE = os.environ.get("APP_PUBLIC_MODE") == "1"
MAX_PUBLIC_REQUEST_BYTES = 128 * 1024


class PublicRequestLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or not (
            scope["method"] == "POST" and scope["path"] in ("/pipelines/parse", "/pipelines/run")
        ):
            await self.app(scope, receive, send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_PUBLIC_REQUEST_BYTES:
                response = JSONResponse({"detail": "Pipeline request exceeds 128 KiB."}, status_code=413)
                await response(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        async def buffered_receive():
            nonlocal body
            if body is None:
                return await receive()
            content = bytes(body)
            body = None
            return {"type": "http.request", "body": content, "more_body": False}

        await self.app(scope, buffered_receive, send)


app = FastAPI(title="Agentic Work Flow API", version="1.0.0")
if PUBLIC_MODE:
    app.add_middleware(PublicRequestLimit)

allowed_hosts = os.environ.get("APP_ALLOWED_HOSTS")
if allowed_hosts:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[host.strip() for host in allowed_hosts.split(",") if host.strip()],
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    # Validation errors can include supplied API keys in the rejected input.
    detail = [
        {field: error[field] for field in ("loc", "msg", "type")}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


# Lambda Function URLs supply CORS through their own configuration.
if not os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class Node(BaseModel):
    id: str

    model_config = ConfigDict(extra="allow")


class Edge(BaseModel):
    source: str
    target: str

    model_config = ConfigDict(extra="allow")


class Pipeline(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


class RunRequest(Pipeline):
    """Request body for /pipelines/run.

    ``api_keys`` is optional — if omitted the backend falls back to
    environment variables (OPENAI_API_KEY, ANTHROPIC_API_KEY, GOOGLE_API_KEY).
    """
    api_keys: dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# DAG check (kept from the original code)
# ---------------------------------------------------------------------------

def is_dag(nodes: list[Node], edges: list[Edge]) -> bool:
    """Kahn's algorithm: the graph is a DAG iff a full topological order exists."""
    node_ids = {node.id for node in nodes}
    adjacency = defaultdict(list)
    in_degree = {node_id: 0 for node_id in node_ids}

    for edge in edges:
        if edge.source not in node_ids or edge.target not in node_ids:
            continue
        adjacency[edge.source].append(edge.target)
        in_degree[edge.target] += 1

    queue = deque(nid for nid, deg in in_degree.items() if deg == 0)
    visited = 0

    while queue:
        current = queue.popleft()
        visited += 1
        for neighbor in adjacency[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    return visited == len(node_ids)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_api_keys(request_keys: dict[str, str]) -> dict[str, str]:
    """Merge request-supplied keys with environment variables.

    Request keys take priority; env vars fill the gaps.
    """
    env_map = {
        "openai": os.environ.get("OPENAI_API_KEY", ""),
        "anthropic": os.environ.get("ANTHROPIC_API_KEY", ""),
        "google": os.environ.get("GOOGLE_API_KEY", ""),
    }
    merged: dict[str, str] = {}
    for provider in ("openai", "anthropic", "google"):
        val = (request_keys.get(provider) or "").strip()
        if val:
            merged[provider] = val
        elif not PUBLIC_MODE and env_map[provider]:
            merged[provider] = env_map[provider]
    return merged


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/healthz")
def read_root():
    return {"Ping": "Pong"}


@app.get("/models")
def get_models():
    """Return the catalogue of available models grouped by provider."""
    return {"providers": AVAILABLE_MODELS, "all_models": ALL_MODELS, "public_mode": PUBLIC_MODE}


@app.get("/keys")
def get_keys():
    """Check which providers have keys available via environment variables.

    Returns a dict like {"openai": true, "anthropic": false, "google": true}.
    Does NOT return the actual key values.
    """
    return {
        "openai": not PUBLIC_MODE and bool(os.environ.get("OPENAI_API_KEY")),
        "anthropic": not PUBLIC_MODE and bool(os.environ.get("ANTHROPIC_API_KEY")),
        "google": not PUBLIC_MODE and bool(os.environ.get("GOOGLE_API_KEY")),
    }


@app.post("/pipelines/parse")
def parse_pipeline(pipeline: Pipeline):
    """Analyse a pipeline — count nodes/edges and check if it's a DAG."""
    try:
        validate_graph(
            [node.id for node in pipeline.nodes],
            [edge.model_dump() for edge in pipeline.edges],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "num_nodes": len(pipeline.nodes),
        "num_edges": len(pipeline.edges),
        "is_dag": is_dag(pipeline.nodes, pipeline.edges),
    }


@app.post("/pipelines/run")
def run_pipeline(req: RunRequest):
    """Execute a pipeline end-to-end.

    The frontend sends the full {nodes, edges} graph plus optional API keys.
    The engine executes nodes in topological order, calling real LLMs where
    LLM nodes are present, and returns the output of every node.
    """
    api_keys = _resolve_api_keys(req.api_keys)
    if not api_keys:
        raise HTTPException(status_code=400, detail="Add an API key in Settings before running a workflow.")
    if PUBLIC_MODE and not req.edges:
        raise HTTPException(status_code=422, detail="Connect workflow nodes before running.")

    result = execute_pipeline(
        [node.model_dump() for node in req.nodes],
        [edge.model_dump() for edge in req.edges],
        api_keys,
        public=PUBLIC_MODE,
    )
    return result


# Match API routes first, then serve the optional production React build.
frontend_dist = Path(
    os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[1] / "frontend" / "build")
)
if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
else:
    app.add_api_route("/", read_root, include_in_schema=False)
