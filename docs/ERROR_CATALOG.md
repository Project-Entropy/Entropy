# Entropy Error Catalog

Every failure in Entropy maps to exactly one code below, and each code
maps to exactly one router action:

| Action | Meaning |
|--------|---------|
| `fail` | Stop and return the error to the caller |
| `retry` | Retry the same candidate (handled inside the adapter) |
| `fallback` | Move to the next candidate model |
| `degrade` | Continue without the optional feature |

## Codes

| ID | Text | HTTP | Stage | Retryable | Action |
|----|------|------|-------|-----------|--------|
| 01 | Invalid or missing entropy_api_key | 401 | auth | no | fail |
| 02 | Invalid request: model, query/messages are required | 400 | validation | no | fail |
| 03 | Model is not available for this ent- key | 400 | resolution | no | fallback |
| 04 | Default-model rate limit exceeded | 429 | rate_limit | yes | fallback |
| 05 | Daily quota exceeded for this ent- key | 429 | quota | no | fail |
| 06 | Grounding unavailable; answering without search | 200 | grounding | no | degrade |
| 07 | Provider returned a transient error | 502 | provider | yes | retry |
| 08 | Provider unreachable after retries | 502 | provider | yes | fallback |
| 09 | Server is missing its default-model provider key | 500 | config | no | fallback |
| 10 | Unknown provider in model string | 400 | resolution | no | fallback |

Notes:

- **01** is raised before anything runs (missing/short `ent-` key).
- **03 / 10 / 04 / 09** fail one candidate only — the fallback loop
  moves on; they surface to the caller only if every candidate fails.
- **04** applies per user per default model (1 RPM / 10 RPD on Entropy's
  built-in models). **05** applies per user across all models
  (`ENTROPY_USER_DAILY_QUOTA`, default 1000/day).
- **06** never fails a request: grounding silently degrades to
  `searched: false` in the response's `entropy.grounding` block.
- **07** is handled inside the generic adapter (3 attempts on
  408/409/429/5xx and connection errors); **08** is what surfaces when
  all candidates are exhausted at the provider stage.

## Response shape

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
    "candidates_tried": ["nvidia/nemotron-3-ultra"]
  }
}
```

In Python these are raised as `EntropyError` subclasses from
`entropy/errors.py` (`InvalidKeyError`, `InvalidRequestError`,
`ModelNotAvailableError`, `UnknownProviderError`, `RateLimitError`,
`ProviderError`); each carries `.error_id`, `.status_code`, `.stage`,
`.retryable`, and `.to_dict()` for the shape above. The FastAPI server
returns the same body with the catalog's HTTP status (in streaming
mode it is emitted as an SSE `data:` event before `[DONE]`).
