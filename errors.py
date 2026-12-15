"""Structured error catalog (see docs/ERROR_CATALOG.md).

Every Entropy failure maps to exactly one code, and each code maps to
exactly one router action:

    fail     -> stop, return the error to the caller
    retry    -> retry the same candidate (handled inside the adapter)
    fallback -> move to the next candidate model
    degrade  -> continue without the optional feature (e.g. grounding)

Response shape (also used by the FastAPI server):

    {
      "error_id": "08",
      "text": "Provider unreachable after retries",
      "operation_status": "Request Failed",
      "entropy": {
        "provider": "nvidia", "model": "…", "stage": "provider",
        "retryable": true, "candidates_tried": ["…"]
      }
    }
"""

# error_id -> (text, http_status, stage, retryable)
ERROR_CATALOG = {
    "01": ("Invalid or missing entropy_api_key", 401, "auth", False),
    "02": ("Invalid request: model, query/messages are required", 400, "validation", False),
    "03": ("Model is not available for this ent- key", 400, "resolution", False),
    "04": ("Default-model rate limit exceeded", 429, "rate_limit", True),
    "05": ("Daily quota exceeded for this ent- key", 429, "quota", False),
    "06": ("Grounding unavailable; answering without search", 200, "grounding", False),
    "07": ("Provider returned a transient error", 502, "provider", True),
    "08": ("Provider unreachable after retries", 502, "provider", True),
    "09": ("Server is missing its default-model provider key", 500, "config", False),
    "10": ("Unknown provider in model string", 400, "resolution", False),
}

# The single action each code maps to (used by tests/docs, informational here).
ERROR_ACTIONS = {
    "01": "fail",
    "02": "fail",
    "03": "fallback",
    "04": "fallback",
    "05": "fail",
    "06": "degrade",
    "07": "retry",
    "08": "fallback",
    "09": "fallback",
    "10": "fallback",
}


class EntropyError(Exception):
    """Base for all structured Entropy errors."""

    def __init__(self, error_id, message=None, provider=None, model=None,
                 candidates_tried=None):
        self.error_id = error_id
        text, self.status_code, self.stage, self.retryable = ERROR_CATALOG[error_id]
        self.text = text
        super().__init__(message or text)
        self.provider = provider
        self.model = model
        self.candidates_tried = candidates_tried or []

    def to_dict(self):
        return {
            "error_id": self.error_id,
            "text": self.text,
            "operation_status": "Request Failed",
            "entropy": {
                "provider": self.provider,
                "model": self.model,
                "stage": self.stage,
                "retryable": self.retryable,
                "candidates_tried": self.candidates_tried,
            },
        }


class InvalidKeyError(EntropyError, ValueError):
    def __init__(self, message=None):
        super().__init__("01", message)


class InvalidRequestError(EntropyError, ValueError):
    def __init__(self, message=None, provider=None, model=None):
        super().__init__("02", message, provider=provider, model=model)


class ModelNotAvailableError(EntropyError, ValueError):
    def __init__(self, message=None, provider=None, model=None):
        super().__init__("03", message, provider=provider, model=model)


class UnknownProviderError(EntropyError, ValueError):
    def __init__(self, message=None, provider=None, model=None):
        super().__init__("10", message, provider=provider, model=model)


class RateLimitError(EntropyError, RuntimeError):
    def __init__(self, message=None, model=None, quota=False):
        super().__init__("05" if quota else "04", message, model=model)


class ProviderError(EntropyError, RuntimeError):
    """All candidates failed at the provider stage (after adapter retries)."""

    def __init__(self, message=None, provider=None, model=None):
        super().__init__("08", message, provider=provider, model=model)
