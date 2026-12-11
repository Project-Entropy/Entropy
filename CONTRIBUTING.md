# Contributing to Project Entropy

Thank you for your interest in contributing! This is a learning-in-public project, so beginner-friendly PRs (new adapters, tests, docs, bug fixes) are especially appreciated. 💙

---

## Quick Start

1. **Fork** the repo
2. **Clone** your fork: `git clone https://github.com/YOUR-USERNAME/project-entropy.git`
3. **Create a branch**: `git checkout -b feature/my-feature`
4. **Install deps**: `pip install -r requirements.txt` (or `pip install requests python-dotenv mistralai openai tavily-python google-genai`)
5. **Add your API keys** to a `.env` file (see [Getting Started](README.md#-getting-started))
6. **Make changes**, test with `python demo.py`
7. **Commit** and open a PR

---

## Project Structure Overview

```
router.py             # Core: grounding, fallback loop, JSON output
registory.py          # Provider -> adapter mapping
*_adaptor.py          # Provider-specific adapters (google, mistral, nvidia, meta)
caller.py             # Auto-grounding classifier (uses Mistral small model)
tavily_grounding.py   # Web search via Tavily
demo.py               # Example usage
```

---

## Code Style

- **Python 3.10+** (type hints encouraged but not required)
- **No linter/formatter enforced** — keep it readable
- **Docstrings** for public functions; comments for non-obvious logic
- **Error handling**: adapters retry 3× on transient errors; router handles fallbacks

---

## Types of Contributions

### 🔌 New Provider Adapter
1. Create `newprovider_adaptor.py` with:
   ```python
   def newprovider_ai(provider, model, query):
       # return (response_text, usage_dict)
   ```
2. Register in `registory.py`:
   ```python
   ADAPTORS = {
       ...,
       "newprovider": newprovider_ai,
   }
   ```
3. Update README provider table

### 🐛 Bug Fixes
- Add a failing test case if possible (manual demo.py run is fine)
- Fix the root cause, not the symptom

### 📝 Documentation
- README updates for new features
- Inline code comments
- Example usage snippets

### 🧪 Tests (Wanted!)
- Unit tests for router logic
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

### Router Flow
```
Router.__init__
  ├─ grounding="on"  → tavily_search → prepend context
  ├─ grounding="auto" → auto_caller (Mistral classifier) → maybe search
  └─ fallback loop:
       for each candidate:
         split provider/model
         lookup adapter in ADAPTORS
         call adapter (retries inside)
         on success: build output JSON, return
         on fail: try next candidate
  raise last error if all exhausted
```

### Adapter Contract
```python
def provider_ai(provider: str, model: str, query: str) -> tuple[str, dict]:
    # Returns (response_text, usage_dict)
    # usage_dict keys: prompt_tokens, completion_tokens, total_tokens
    # Raise on unrecoverable errors; transient errors should be retried inside
```

### Grounding Modes
| Mode   | Behavior |
|--------|----------|
| `off`  | Pass query directly |
| `on`   | Always search via Tavily, prepend results |
| `auto` | Call `caller.auto_caller(query)` → parse JSON → search if `search_grounding: true` |

---

## Error Handling (Roadmap)

We're moving toward a unified error catalog (see [Error Catalog Preview](README.md#-error-catalog-preview)). When adding error handling:
- Use the standard error shape: `{"error_id", "text", "operation_status", "entropy": {...}}`
- Map each failure to exactly one router action: `fail`, `retry`, `fallback`, `degrade`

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