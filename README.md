# 🌌 Project Entropy: A Smart AI Gateway

> One interface, many AI providers, and a built-in brain that decides when your prompt needs live web search.

An open-source, OpenRouter-style gateway written in plain Python. You register once with your own provider key (BYOK) and get one unified `ent-…` key; after that you send requests with `provider/model` and Entropy routes them through a single generic OpenAI-compatible adapter. It retries on temporary failures, falls back to other models, and returns one standard JSON response no matter which provider answered. No key? Entropy's built-in default models (Kimi, Mistral Large 4, Inkling-2-small — served via NVIDIA on Entropy's own key, rate-limited) are available right away.

⚠️ **Status:** early stage and under active development. The routing, fallback, JSON output, and grounding features in the [Roadmap](#-roadmap) below are implemented. Planned next work — an automated test suite, tool-calling design, configurable generation params, and a `LICENSE` file — is tracked as specific, claimable tasks in [issue #1](https://github.com/Project-Entropy/Entropy/issues/1).

---

## ✨ The Idea

Most gateways only **route**. Project Entropy also **thinks before routing**:

> A lightweight AI layer analyses the user's prompt and automatically decides whether it needs **search grounding**, so developers don't have to flip that switch by hand for every request.

- "Who won yesterday's match?" → needs fresh data → search first 🔍
- "Explain recursion" → no search needed → answer directly ⚡

---

## 🧱 How It Works

```
Register once:  Key_Manager(primary_api_key) -> ent-… key + available_models (stored in SQLite, per user)
                            │
Client request  ->  Grounding  ->  Entropy resolves ent- key  ->  Generic adapter  ->  Provider API
 ent- key +       off / on /        (BYOK key+endpoint, or       (retry 3×)          Gemini / NVIDIA /
 provider/model   auto               default models on           Groq / … (any
                                      Entropy's NVIDIA key)       OpenAI-compatible)
```

1. 🔑 **Register once** with `Key_Manager`: Entropy detects your provider (hint first, then auto-probe), discovers the models your key can use, stores them against your email, and issues one `ent-…` unified key
2. 📨 You pass that key, a model string like `google/gemini-3.5-flash`, a prompt, a grounding mode, and optional fallbacks
3. 🔍 **Grounding** (if enabled) fetches fresh web results and adds them to the prompt
4. ✂️ **Entropy** splits the model string into `provider` and `model`, resolves your stored key/endpoint for it — or Entropy's server key for built-in default models
5. 🔌 The **generic adapter** calls the provider's OpenAI-compatible endpoint, retrying temporary errors up to 3 times
6. 🛟 If a model still fails, Entropy **falls back** to the next model in your list
7. 📦 You get one standard JSON response, whichever model answered

---

## 🕵️ Grounding Modes

Search grounding means giving a model fresh web results so its answer rests on facts instead of memory.

| Mode | What happens |
|------|--------------|
| `"off"` | No search. The prompt goes straight to the model |
| `"on"` | Always search, then add the results to the prompt |
| `"auto"` | A small classifier model (Groq gpt-oss-20b) decides whether this prompt needs search |

The response tells you **what you asked for** and **what actually happened**:

```json
"grounding": {"mode": "auto", "searched": true}
```

---

## 📦 Request and Response Format

**Request**

```json
{
  "model": "google/gemini-3.5-flash",
  "messages": [{"role": "user", "content": "What are the latest AI developments?"}],
  "fallbacks": ["nvidia/nemotron-3.5-lightning-30b-a3b"],
  "grounding": "auto"
}
```

**Response**

```json
{
  "id": "en-3f9a1c7b2d4e",
  "model": "google/gemini-3.5-flash",
  "used_model": "nvidia/nemotron-3.5-lightning-30b-a3b",
  "choices": [
    {
      "message": {"role": "assistant", "content": "..."},
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 12,
    "completion_tokens": 240,
    "total_tokens": 252
  },
  "entropy": {
    "fallback_used": true,
    "latency_ms": 1840,
    "grounding": {"mode": "auto", "searched": true,
                  "sources": [{"title": "…", "url": "https://…"}]}
  }
}
```

- 🔌 The top part follows the familiar OpenAI-style shape
- 🌌 The `entropy` block is Project Entropy's own: whether a fallback was used, how long the request took, and what grounding did (including the `sources` it used)
- 💬 Full `messages` history is supported — system prompts and conversation turns are passed through verbatim; grounding wraps only the last user message. Or use the shorthand `query="…"` in Python.

---

## 📁 Project Structure

```
Entropy/
├── entropy/              # The package (import: from entropy import Entropy, Key_Manager)
│   ├── client.py         # Entropy class: ent-key resolution, grounding, fallback loop, JSON output
│   ├── key_manager.py    # One-time registration: provider detection, model discovery, ent- key
│   ├── providers.py      # Provider table (prefix -> OpenAI-compatible base_url) + default models
│   ├── store.py          # SQLite storage: users (email, keys, available models), usage/rate limits
│   ├── errors.py         # Structured error catalog (codes -> actions) + typed exceptions
│   ├── adapters/
│   │   └── generic.py    # The single adapter for ALL providers (retry logic lives here)
│   └── grounding/
│       ├── classifier.py # Classifier call used by grounding "auto" (Groq)
│       └── tavily.py     # Web search via Tavily (+ returned sources)
├── server.py             # FastAPI server: /v1/chat/completions (SSE streaming), /v1/models, /v1/usage
├── bench.py              # Benchmark harness (grounding accuracy on eval_cases.json)
├── eval_cases.json       # 20 hand-labeled grounding evaluation cases
├── docs/ERROR_CATALOG.md # Full error code table
└── demo.py               # End-to-end demo: register, then call with the ent- key
```

---

## 🔌 Supported Providers

Providers are **data, not code** — one generic adapter calls every OpenAI-compatible endpoint; the table in `entropy/providers.py` supplies the `base_url`:

| Provider | Prefix | Endpoint |
|----------|--------|----------|
| 🟢 NVIDIA | `nvidia/` | `integrate.api.nvidia.com/v1` (also hosts default models) |
| 🔵 Google Gemini | `google/` | OpenAI-compatible endpoint (no Google SDK) |
| 🟠 Mistral | `mistral/` | `api.mistral.ai/v1` |
| ⚡ Groq | `groq/` | `api.groq.com/openai/v1` |
| 🌐 OpenRouter | `openrouter/` | `openrouter.ai/api/v1` |
| 🐋 DeepSeek | `deepseek/` | `api.deepseek.com/v1` |

Any other OpenAI-compatible provider works by adding one row to that table. Meta models need no adapter: bring an NVIDIA key and they appear in discovery as `nvidia/meta-…`.

---

## 🚀 Getting Started

### 1. Clone the repo

```bash
git clone https://github.com/Project-Entropy/Entropy.git
cd Entropy
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
# or: pip install requests python-dotenv openai tavily-python fastapi uvicorn
```

### 3. Server keys (`.env`)

Entropy's own keys live in `.env` in the project root — only needed to serve the built-in default models and as grounding fallbacks. *Users* bring their own keys at registration; they're stored per-user in SQLite.

```
NVIDIA_API_KEY=entropy-server-nvidia-key   # serves the default models
TAVILY_API_KEY=...                          # optional grounding fallback
GROQ_API_KEY=...                            # optional grounding "auto" fallback
```

🔐 Never commit `.env` or `entropy.db` — both are in `.gitignore`.

### 4. Register once, then call

```python
import json
from entropy import Entropy, Key_Manager

# First time only: your provider key decides which models you get.
# Leave primary_api_key empty to get only Entropy's default models.
register = Key_Manager(
    email="you@example.com",
    primary_api_key="",        # e.g. your Google / NVIDIA / Groq key
    provider="",               # optional hint; otherwise auto-probed
    tavily_api_key="",         # needed for grounding "on"/"auto"
    groq_api_key="",           # needed for grounding "auto"
)
print(register)  # -> {"entropy_unified_key": "ent-…", "available_models": [...]}

# Every call after that: just the ent- key.
client = Entropy(
    entropy_api_key=register.output["entropy_unified_key"],
    model="nvidia/moonshotai/kimi-k3.1-pro",
    fallback="nvidia/mistralai/mistral-large-4-1t-a52b",
    query="What are the latest AI developments?",
    grounding="auto",
)
print(json.dumps(client.output, indent=2))
```

🏷️ There is no global model list anymore: `available_models` is discovered from *your* key at registration and stored against your email in SQLite.

---

## 🛟 Retry and Fallback

- 🔁 **Retry:** each adapter tries a request up to 3 times, retrying only temporary problems such as timeouts, rate limits (`429`), and server errors (`5xx`)
- 🛟 **Fallback:** if a model still fails, Entropy moves to the next model in your `fallbacks` list
- 🏷️ The response shows which model answered (`used_model`) and whether a fallback was used (`fallback_used`)

Tip: put fallbacks on a **different provider**, since an overloaded provider is often overloaded for all of its models.

---

## 📊 Benchmarking & Evaluation

Run the 20-case benchmark to measure grounding accuracy, latency, and fallback rates:

```bash
python bench.py
```

Outputs:
- **Grounding decision accuracy** (TP/TN/FP/FN on 20 hand-labeled cases)
- **Answer rate** (primary model vs fallback)
- **Average latency** per model
- Results saved to `bench_results.json`

Grounding accuracy runs against the Groq classifier and needs `GROQ_API_KEY` set (in `.env` or on the registered user); without it the bench reports `SKIPPED` instead of invented numbers. Add `--live-models` to also answer every case end-to-end and record answer/fallback rates and latency.

---

## 🔍 Model Discovery

There is no static model list. At registration, `Key_Manager` probes your provider's `/models` endpoint with your key, filters out obvious non-chat models, and stores the result as *your* `available_models` in SQLite (`entropy.db`), attached to your email — plus Entropy's three default models. Re-register to refresh what your key can access.

---

## ➕ Adding a New Provider

No new adapter file — providers are data. If the provider is OpenAI-compatible, add one row to `PROVIDERS` in `entropy/providers.py`:

```python
"yourprovider": {
    "base_url": "https://api.yourprovider.com/v1",
    "key_prefixes": ("sk-your-",),   # optional, speeds up auto-detection
},
```

That's it: registration probing, model discovery, and calls work immediately via the generic adapter. Call it with `"yourprovider/model-name"`. Done! 🎉

---

## 🌐 HTTP API (FastAPI)

```bash
python server.py        # serves on http://127.0.0.1:8000
```

| Endpoint | Auth | What it does |
|----------|------|--------------|
| `GET /health` | — | `{"status": "ok"}` |
| `GET /v1/models` | `ent-` key | Your registered `available_models` in OpenAI format |
| `POST /v1/chat/completions` | `ent-` key | Blocking JSON, or SSE chunks with `"stream": true` (ends `data: [DONE]`) |
| `GET /v1/usage` | `ent-` key | Requests/tokens (total + per model) and today's quota usage |

Send your key as `Authorization: Bearer ent-…`. Extras beyond the OpenAI shape: `fallbacks`, `grounding` (alias `search_grounding`), full `messages`. Errors return the structured catalog body with its HTTP status (see [Error Catalog](docs/ERROR_CATALOG.md)). Every successful call is metered against your daily quota and logged (tokens per model) in SQLite.

Python streaming works too: `Entropy(..., stream=True)`, then iterate `client.stream()`.

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer ent-…" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "nvidia/moonshotai/kimi-k3.1-pro",
    "messages": [{"role": "user", "content": "What are the latest AI developments?"}],
    "grounding": "auto"
  }'
```

---

## 🗺️ Roadmap

- [x] `Entropy` client with ent-key resolution and `provider/model` parsing
- [x] Provider table (`entropy/providers.py`) + single generic OpenAI-compatible adapter
- [x] 🔑 BYOK registration (`Key_Manager`): provider auto-probe, per-user model discovery in SQLite, default models on Entropy's key with rate limits
- [x] 🔁 Retry on temporary errors and 🛟 fallback across models
- [x] 📦 Standard JSON request and response format
- [x] 🕵️ Auto-grounding: `grounding: "off" | "on" | "auto"`
- [x] 📊 Benchmark harness with grounding accuracy metrics (`bench.py`)
- [x] 🔍 Model discovery at registration (probe your key's `/models`, stored per user)
- [x] 🧪 Evaluation set (20 hand-labeled cases in `eval_cases.json`; live accuracy needs a Groq key — bench reports SKIPPED without one)
- [x] ⚡ Grounding runs once, before the fallback loop
- [x] 📎 Grounding sources returned in the response (`entropy.grounding.sources`)
- [x] 💬 Full `messages` support (conversation history and system prompts)
- [x] 🌐 FastAPI server exposing `/v1/chat/completions` (+ `/v1/models`, `/v1/usage`, `/health`)
- [x] 🌊 Streaming responses (SSE, `"stream": true`; Python: `Entropy(..., stream=True)`)
- [x] 🔑 API key authentication (`ent-` key), per-user daily quotas, and default-model rate limits
- [x] 📊 Usage logging (requests + tokens per model in SQLite, via `/v1/usage`; tokens are the cost basis)
- [x] 🛡️ Structured error codes (see [Error Catalog](docs/ERROR_CATALOG.md))
- [ ] Deployment, and overall Stability and consistency,still remains.

**Next up** (tracked as specific tasks in [issue #1](https://github.com/Project-Entropy/Entropy/issues/1) — claim one there before starting):

- [ ] 🧪 Automated test suite (none exists yet; several no-API-key tasks are ready to claim)
- [ ] 🛠️ Tool calling — design first; not implemented yet (no `tools` parameter anywhere)
- [ ] ⚙️ Configurable generation params (`temperature`/`max_tokens` are currently hardcoded in the adapter)
- [ ] 🔐 Encrypted provider keys at rest (currently plaintext in local SQLite, by design for demo stage)
- [ ] 📄 `LICENSE` file (MIT planned; see below)

---

## 🛡️ Error Catalog

Project Entropy uses a unified error format that extends the existing response shape so clients can handle failures uniformly:

```json
{
  "error_id": "08",
  "text": "Provider unreachable after retries",
  "operation_status": "Request Failed",
  "entropy": {
    "provider": "nvidia",
    "model": "nemotron-3-ultra",
    "stage": "provider",
    "retryable": true,
    "candidates_tried": [...]
  }
}
```

Each error code maps to exactly one Entropy action: `fail` (stop), `retry` (same model), `fallback` (next candidate), or `degrade` (continue without optional feature). See the full [Error Catalog](docs/ERROR_CATALOG.md) for all codes and actions.

---

## 🤝 Contributing

Contributions, ideas, and issues are welcome! This is a learning-in-public project, so beginner-friendly PRs are especially appreciated. 💙

Rather than picking a broad area, please claim **one specific task** (IDs like `G1`–`G10` / `H1`–`H5`) by commenting on [issue #1](https://github.com/Project-Entropy/Entropy/issues/1) — several good-first-issue tasks need no API key. One task = one PR.

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

---

## 📄 License

Not yet chosen. A permissive license such as MIT is planned.

---

Built with 🐍 Python and curiosity by [@T-Priyanshu](https://github.com/T-Priyanshu)
