# Agentic Work Flow

A visual pipeline builder for chaining LLM calls, API requests, text
templating, math operations, and more — using a drag-and-drop React Flow
canvas with a FastAPI execution engine backend.

## What's new

The original project was a VectorShift-style frontend assessment: a React
Flow canvas that POSTs `{nodes, edges}` to a backend which only checks if
the graph is a DAG. **This fork adds full pipeline execution with real LLM
integration.**

- **Backend execution engine** — nodes execute in topological order; each
  node type has a handler that receives upstream outputs and produces its
  own output.
- **Real LLM calls** — OpenAI, Anthropic Claude, and Google Gemini.
  New LLM nodes select a lightweight model for a configured provider
  and cap responses at 256 output tokens by default.
  No provider SDK required — all calls go through `httpx`.
- **API key management** — a settings panel (⚙ icon) lets you enter keys
  in the browser. Keys are stored in `localStorage` and sent with each run
  request. The backend never persists them. Keys can also be loaded from
  environment variables as a fallback.
- **Run pipeline** — the "▶ Run pipeline" button executes the full graph
  and shows the output of every node in a results modal.

## Architecture

```
frontend/                    React + React Flow
  src/
    App.js                   Header + canvas + settings
    store.js                 Zustand store (nodes, edges, fields)
    ui.js                    React Flow canvas, drag-and-drop
    toolbar.js               Node palette
    submit.js                Analyze + Run buttons, result modals
    settings.js              API key settings panel (localStorage)
    nodes/
      BaseNode.js            Config-driven node renderer
      inputNode.js           Input node (with value field)
      llmNode.js             LLM node (model, temperature, max_tokens)
      outputNode.js          Output node
      textNode.js            Text node ({{variable}} templating)
      nodeConfigs.js         API, Condition, Math, Delay, Note nodes

backend/                     FastAPI
  main.py                    API endpoints
  engine.py                  Pipeline execution engine
  llm/
    __init__.py
    providers.py             OpenAI / Anthropic / Google providers
  requirements.txt
  .env.example
```

## Setup

### Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

The backend runs on http://localhost:8000.

To configure backend keys for local development, copy `.env.example` to
`.env`, edit the file, and start Uvicorn with `--env-file`. Keys supplied
through the settings panel take priority.

```bash
cp .env.example .env
# Edit .env with your keys
uvicorn main:app --reload --env-file .env
```

### Frontend

```bash
cd frontend
npm ci
npm start
```

The frontend runs on http://localhost:3000.

### Production build on one server

From the repository root, use Python 3.12 and Node.js 22 or later.

```bash
npm --prefix frontend ci
npm --prefix frontend run build
python3.12 -m venv backend/venv
backend/venv/bin/python -m pip install -r backend/requirements.txt
APP_ALLOWED_HOSTS=127.0.0.1,localhost backend/venv/bin/python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8080
```

Open http://127.0.0.1:8080. FastAPI serves the React build and API from
the same origin. For remote access, put the server behind an authenticated
HTTPS reverse proxy and set `APP_ALLOWED_HOSTS` to the hostname it forwards.

Set `APP_API_ORIGINS` on the backend to a comma-separated list of trusted
HTTPS origins to enable API Request nodes. For example, set it to
`https://api.example.com,https://weather.example.com`. An empty list
blocks outbound requests from these nodes. Redirects are disabled.

### Public hosting

AWS Amplify Basic hosts the browser app. The Python API runs on AWS Lambda
with a Function URL.

1. Verify the AWS account is on an active Free account plan and Amplify
   is on its Basic plan. The AWS account Free plan ends when credits run
   out or after six months.
2. Deploy the serverless backend with AWS SAM. Set the `AmplifyOrigin`
   parameter to the HTTPS URL of the Amplify production environment.
3. Set the Amplify build variable `REACT_APP_API_BASE` to the Lambda
   Function URL returned by the stack, then deploy the frontend.

`APP_PUBLIC_MODE=1` requires visitor-supplied API keys for runs and blocks
API Request nodes. Each run allows up to 30 nodes, 60 connections, three
LLM calls, 1,024 output tokens per LLM call, and five seconds of total delay.
Keys are used for the request and are never saved on the server.

### Tests

```bash
backend/venv/bin/python -m unittest discover -s backend -v
CI=true npm --prefix frontend test -- --watchAll=false --runInBand
```

## Adding API keys

1. Open the app and click **Add API key**.
2. Enter an API key for Google Gemini, OpenAI, or Anthropic.
3. Click **Save keys** to open the builder.
4. Connect at least two nodes and click **Run pipeline** when ready.

You only need a key for the provider whose model you're using. For
example, if your LLM node uses `gpt-4o`, you only need an OpenAI key.

Get API keys from:
- OpenAI: https://platform.openai.com/api-keys
- Anthropic: https://console.anthropic.com/settings/keys
- Google: https://aistudio.google.com/app/apikey

## Using the pipeline builder

1. **Drag nodes** from the palette onto the canvas
2. **Connect nodes** by dragging from a right-side handle (output) to a
   left-side handle (input)
3. **Configure nodes** by editing their fields (click a node to see its
   fields)
4. **Run the pipeline** by clicking "▶ Run pipeline"

### Node types

| Node | What it does |
|------|-------------|
| **Input** | Injects data. Type the value in the "Value" field, or connect an upstream node. |
| **Text** | Templates text with `{{variable}}` placeholders. Each unique variable creates an input handle. |
| **LLM** | Calls a real LLM. Connect a system prompt and/or prompt via the input handles, or use the generic "value" input as the prompt. |
| **API Request** | Calls an approved HTTPS endpoint (GET/POST/PUT/DELETE). |
| **Math** | Arithmetic on two numbers (add/subtract/multiply/divide). |
| **Condition** | Pass the input to the selected branch using a numeric comparison such as `value > 10`. |
| **Delay** | Pauses execution for N seconds. |
| **Output** | Collects the final result. |
| **Note** | Annotation — produces no output. |

### Example: LLM summarization pipeline

1. Add an **Input** node, type your text in the "Value" field
2. Add a **Text** node, write `Summarize the following text: {{value}}`
3. Connect Input → Text (value handle)
4. Add an **LLM** node, select `gemini-3.5-flash-lite`
5. Connect Text → LLM (prompt handle)
6. Add an **Output** node
7. Connect LLM → Output
8. Click **▶ Run pipeline**

### Example: Multi-model comparison

1. Add an **Input** node with your prompt
2. Add two **LLM** nodes — one with `gpt-4o`, one with `claude-sonnet-4-6`
3. Connect Input → both LLM nodes (prompt handles)
4. Add two **Output** nodes, connect each LLM to its own output
5. Click **▶ Run pipeline** — you'll see both responses in the results modal

## API reference

| Method | Path | Description |
|--------|------|-------------|
| GET | `/healthz` | Health check |
| GET | `/models` | List available LLM models by provider |
| GET | `/keys` | Check which providers have env-var keys configured |
| POST | `/pipelines/parse` | Analyse a pipeline (node/edge count, DAG check) |
| POST | `/pipelines/run` | Execute a pipeline with real LLM calls |

### POST /pipelines/run

```json
{
  "nodes": [
    {"id": "input-1", "type": "customInput", "data": {"inputValue": "Hello"}},
    {"id": "llm-1", "type": "llm", "data": {"model": "gpt-4o", "temperature": "0.7", "max_tokens": "1000"}},
    {"id": "output-1", "type": "customOutput", "data": {}}
  ],
  "edges": [
    {"source": "input-1", "sourceHandle": "input-1-value", "target": "llm-1", "targetHandle": "llm-1-prompt"},
    {"source": "llm-1", "sourceHandle": "llm-1-response", "target": "output-1", "targetHandle": "output-1-value"}
  ],
  "api_keys": {
    "openai": "sk-..."
  }
}
```

Response:

```json
{
  "status": "success",
  "outputs": {
    "input-1": "Hello",
    "llm-1": "Hi there! How can I help you today?",
    "output-1": "Hi there! How can I help you today?"
  },
  "final_output": "Hi there! How can I help you today?",
  "execution_order": ["input-1", "llm-1", "output-1"],
  "error": null
}
```

## Supported models

The model picker and `GET /models` use the catalogue in `backend/llm/providers.py`.
