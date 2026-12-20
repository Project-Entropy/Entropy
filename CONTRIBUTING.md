# Contributing to Project Entropy

Thank you for your interest in contributing! This is a learning-in-public project, so beginner-friendly PRs (new adapters, tests, docs, bug fixes) are especially appreciated. 💙

---

## Quick Start

1. **Fork** the repo
2. **Clone** your fork: `git clone https://github.com/YOUR-USERNAME/project-entropy.git`
3. **Create a branch**: `git checkout -b feature/my-feature`
4. **Install deps**: `pip install -r requirements.txt` (or `pip install requests python-dotenv openai tavily-python`)
5. **Add your API keys** to a `.env` file (see [Getting Started](README.md#-getting-started))
6. **Make changes**, test with `python demo.py`
7. **Commit** and open a PR

---

## Project Structure Overview

```
entropy/                # The package (`from entropy import Entropy, Key_Manager`)
  client.py             # Core: ent-key resolution, grounding, fallback loop, JSON output
  key_manager.py        # Registration: provider auto-probe + model discovery -> ent- key
  providers.py          # Provider table (prefix -> base_url) + default models
  store.py              # SQLite: users (email, keys, available models), usage
  errors.py             # Structured error catalog + typed exceptions
  adapters/generic.py   # Single OpenAI-compatible adapter for ALL providers
  grounding/classifier.py # Auto-grounding classifier (Groq)
  grounding/tavily.py   # Web search via Tavily
server.py               # FastAPI entrypoint (stays at repo root)
bench.py                # Benchmark harness (stays at repo root)
demo.py                 # Example usage (stays at repo root)
```

---

## Code Style

- **Python 3.10+** (type hints encouraged but not required)
- **No linter/formatter enforced** — keep it readable
- **Docstrings** for public functions; comments for non-obvious logic
- **Error handling**: the generic adapter retries 3× on transient errors; Entropy handles fallbacks

---

## Types of Contributions

### 🔌 New Provider
Providers are data, not code — there is one generic OpenAI-compatible adapter for all of them. To add a provider:
1. Add a row to `PROVIDERS` in `entropy/providers.py` (`base_url`, optional `key_prefixes` for faster auto-detection).
2. Make sure non-chat models from its `/models` endpoint are covered by `NON_CHAT_KEYWORDS` (add a keyword if needed).
3. Update README provider table

### 🐛 Bug Fixes
- Add a failing test case if possible (manual demo.py run is fine)
- Fix the root cause, not the symptom

### 📝 Documentation
- README updates for new features
- Inline code comments
- Example usage snippets

### 🧪 Tests (Wanted!)
- Unit tests for Entropy routing/grounding logic
- Integration tests with mocked providers
- Grounding decision accuracy eval set

---

## Commit Messages

Keep them short and descriptive:
- `feat: add Groq adapter`
- `fix: handle empty response from Mistral`
- `docs: update grounding modes table`
- `refactor: simplify retry logic in NVIDIA adapter`

---

## PR Guidelines

- **One feature/fix per PR** — easier to review
- **Update README** if you add/change user-facing behavior
- **Run demo.py** before submitting — verify it works
- **No secrets** — never commit `.env` or API keys

---

## Architecture Notes (for deeper changes)

### Entropy Flow
```
Entropy.__init__(entropy_api_key, model, query, grounding, fallbacks)
  ├─ store.get_user(ent_key) → provider, BYOK key/models, grounding keys
  ├─ grounding="on"  → tavily_search → prepend context
  ├─ grounding="auto" → auto_caller (Groq classifier) → maybe search
  └─ fallback loop:
       for each candidate:
         split provider/model
         resolve: user's BYOK endpoint+key, or default model on server NVIDIA key (rate-limited)
         call generic_ai (retries inside)
         on success: build output JSON, return
         on fail: try next candidate
  raise last error if all exhausted
```

### Adapter Contract
```python
def generic_ai(base_url: str, api_key: str, model: str, query: str) -> tuple[str, dict]:
    # Returns (response_text, usage_dict) for any OpenAI-compatible endpoint
    # usage_dict keys: prompt_tokens, completion_tokens, total_tokens
    # Raise on unrecoverable errors; transient errors are retried inside
```

### Grounding Modes
| Mode   | Behavior |
|--------|----------|
| `off`  | Pass query directly |
| `on`   | Always search via Tavily, prepend results |
| `auto` | Call `entropy.grounding.classifier.auto_caller(query)` → parse JSON → search if `search_grounding: true` |

---

## Error Handling (Roadmap)

We're moving toward a unified error catalog (see [Error Catalog Preview](README.md#-error-catalog-preview)). When adding error handling:
- Use the standard error shape: `{"error_id", "text", "operation_status", "entropy": {...}}`
- Map each failure to exactly one Entropy action: `fail`, `retry`, `fallback`, `degrade`

---

## Getting Help

- Open an issue for bugs or feature requests
- Start a discussion for design questions
- Tag `@priyanshuxsci-sudo` for urgent review

---

## License

By contributing, you agree that your contributions will be licensed under the same license as the project (MIT planned).

---

Built with 🐍 Python and curiosity by [@priyanshuxsci-sudo](https://github.com/priyanshuxsci-sudo)