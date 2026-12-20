"""Entropy: the user-facing client (formerly router.py / Router).

    client = Entropy(
        entropy_api_key="ent-…",          # issued by Key_Manager at registration
        model="google/gemini-3.5-flash",  # provider/model from BYOK discovery
        query="What's the price of Bitcoin right now?",
        grounding="auto",                 # "off" | "on" | "auto"
        fallbacks=["nvidia/moonshotai/kimi-k3.1-pro"],
    )
    print(client.output)  # standard JSON + "entropy" block (incl. grounding sources)

Full `messages` history and streaming are supported too:

    client = Entropy(..., messages=[{"role": "system", "content": "…"},
                                    {"role": "user", "content": "…"}])
    gen = Entropy(..., stream=True)       # defers the provider call
    for delta in gen.stream():            # yields text chunks, sets .output at the end
        ...

Behind the scenes: the ent- key resolves to the stored user (provider,
keys, available models in SQLite). Grounding runs ONCE, before the
fallback loop. Each candidate model is routed either to the user's own
provider endpoint/key (BYOK) or — for Entropy's default models — to
NVIDIA's endpoint with Entropy's server key, rate-limited. Every
successful call is metered against the user's daily quota and logged
(tokens per model) in SQLite. Grounding uses the user's Tavily/Groq
keys, falling back to .env keys, and degrades to no-search instead of
failing the request. Failures raise structured EntropyError subclasses
(see entropy/errors.py / docs/ERROR_CATALOG.md).
"""

import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

from . import store
from .adapters.generic import SYSTEM_PROMPT, generic_ai, generic_ai_stream
from .errors import (
    EntropyError,
    InvalidKeyError,
    InvalidRequestError,
    ModelNotAvailableError,
    ProviderError,
    RateLimitError,
    UnknownProviderError,
)
from .grounding.classifier import auto_caller
from .grounding.tavily import tavily_search_with_sources
from .providers import (
    DEFAULT_MODELS,
    DEFAULT_PROVIDER,
    DEFAULT_RATE_LIMIT_RPD,
    DEFAULT_RATE_LIMIT_RPM,
    PROVIDERS,
    USER_DAILY_QUOTA,
)


def _utc_db_string(moment):
    """Format matching SQLite datetime('now') so string compares work."""
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _day_start(moment):
    return _utc_db_string(
        moment.replace(hour=0, minute=0, second=0, microsecond=0)
    )


class Entropy:
    def __init__(
        self,
        entropy_api_key=None,
        model=None,
        query=None,
        messages=None,
        grounding="off",
        fallbacks=None,
        fallback=None,
        stream=False,
        db_path=None,
    ):
        if not entropy_api_key:
            raise InvalidKeyError(
                "entropy_api_key is required. Register first with "
                "Key_Manager to get an ent- key."
            )
        if grounding not in ("off", "on", "auto"):
            raise InvalidRequestError(
                f'grounding must be "off", "on" or "auto", got {grounding!r}.'
            )
        if not model:
            raise InvalidRequestError("model is required.")
        if not query and not messages:
            raise InvalidRequestError(
                "query or messages is required."
            )

        self.user = store.get_user(entropy_api_key, db_path=db_path)
        if self.user is None:
            raise InvalidKeyError(
                "Invalid entropy_api_key. Register first with Key_Manager."
            )
        self.db_path = db_path
        self.entropy_api_key = entropy_api_key
        self.messages = self._normalize_messages(messages, query)

        fallback_list = []
        for item in (fallbacks, fallback):
            if item:
                fallback_list += [item] if isinstance(item, str) else list(item)
        self.candidates = [model] + fallback_list
        self.candidates_tried = []

        self.model_name = model
        self.grounding = grounding
        self.searched = False
        self.sources = []
        self.output = None
        self._start_time = time.perf_counter()
        self._deferred = bool(stream)

        self._check_daily_quota()
        # Grounding runs ONCE, before the fallback loop (roadmap).
        self._apply_grounding()

        if not self._deferred:
            self._run_blocking()

    # -- setup helpers ----------------------------------------------------

    @staticmethod
    def _normalize_messages(messages, query):
        """Build the conversation to send. `messages` wins over `query`."""
        if messages:
            normalized = []
            for entry in messages:
                if (
                    not isinstance(entry, dict)
                    or "role" not in entry
                    or "content" not in entry
                ):
                    raise InvalidRequestError(
                        "Each message must be a dict with 'role' and 'content'."
                    )
                normalized.append(
                    {"role": entry["role"], "content": entry["content"]}
                )
            return normalized
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ]

    def _last_user_index(self):
        for i in range(len(self.messages) - 1, -1, -1):
            if self.messages[i]["role"] == "user":
                return i
        return len(self.messages) - 1

    # -- execution ---------------------------------------------------------

    def _run_blocking(self):
        last_error = None
        for name in self.candidates:
            self.candidates_tried.append(name)
            try:
                base_url, api_key, bare_model, is_default = self._resolve(name)
                text, usage = generic_ai(
                    base_url, api_key, bare_model, messages=self._messages()
                )
            except Exception as error:  # resolution or provider failure
                last_error = error
                continue
            self._finalize(text, usage, name, is_default)
            return
        raise self._final_error(last_error) from last_error

    def stream(self):
        """Yield response text deltas. Requires Entropy(..., stream=True).

        Falls back to the next candidate only if a provider fails before
        its first delta; a mid-stream failure raises instead of mixing
        two models' text. On success, self.output is populated exactly
        as in the blocking path.
        """
        if not self._deferred:
            raise RuntimeError(
                "stream() requires Entropy(..., stream=True) so the call "
                "is deferred until iteration."
            )
        last_error = None
        for name in self.candidates:
            self.candidates_tried.append(name)
            try:
                base_url, api_key, bare_model, is_default = self._resolve(name)
            except Exception as error:
                last_error = error
                continue

            usage_out = {}
            pieces = []
            try:
                for delta in generic_ai_stream(
                    base_url, api_key, bare_model,
                    messages=self._messages(), usage_out=usage_out,
                ):
                    pieces.append(delta)
                    yield delta
            except Exception as error:
                last_error = error
                if pieces:  # mid-stream: cannot silently switch models
                    raise self._final_error(last_error) from last_error
                continue

            usage = {
                "prompt_tokens": usage_out.get("prompt_tokens", 0),
                "completion_tokens": usage_out.get("completion_tokens", 0),
                "total_tokens": usage_out.get("total_tokens", 0),
            }
            self._finalize("".join(pieces), usage, name, is_default)
            return
        raise self._final_error(last_error) from last_error

    def _messages(self):
        return [dict(m) for m in self.messages]

    def _finalize(self, text, usage, used_model, is_default):
        self.a_response = text
        self.usage = usage
        self.used_model = used_model
        store.record_usage(
            self.entropy_api_key,
            used_model,
            db_path=self.db_path,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            kind="default" if is_default else "byok",
            provider=used_model.split("/", 1)[0],
        )
        self.output = {
            "id": f"en-{uuid.uuid4().hex[:12]}",
            "model": self.model_name,
            "used_model": self.used_model,
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": self.a_response,
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": self.usage,
            "entropy": {
                "fallback_used": self.used_model != self.model_name,
                "latency_ms": round(
                    (time.perf_counter() - self._start_time) * 1000
                ),
                "grounding": {
                    "mode": self.grounding,
                    "searched": self.searched,
                    "sources": self.sources,
                },
            },
        }

    def _final_error(self, last_error):
        """Normalize the all-candidates-failed error (structured)."""
        if isinstance(last_error, EntropyError):
            last_error.candidates_tried = list(self.candidates_tried)
            return last_error
        last = self.candidates_tried[-1] if self.candidates_tried else None
        provider, _, bare = (last or "").partition("/")
        error = ProviderError(
            str(last_error) if last_error else "No model candidates.",
            provider=provider or None,
            model=bare or None,
        )
        error.candidates_tried = list(self.candidates_tried)
        return error

    # -- grounding ---------------------------------------------------------

    def _apply_grounding(self):
        """Search (once) if needed and wrap the last user message w/ context."""
        user = self.user
        tavily_key = user.get("tavily_api_key") or os.getenv("TAVILY_API_KEY")
        groq_key = user.get("groq_api_key") or os.getenv("GROQ_API_KEY")
        idx = self._last_user_index()
        original = self.messages[idx]["content"]
        search_query = original

        try:
            if self.grounding == "on":
                if not tavily_key:
                    return
                context, sources = tavily_search_with_sources(
                    search_query, api_key=tavily_key
                )
            elif self.grounding == "auto":
                if not groq_key or not tavily_key:
                    return
                decision = self._parse_auto_response(
                    auto_caller(search_query, api_key=groq_key)
                )
                if decision.get("search_grounding") is not True:
                    return
                context, sources = tavily_search_with_sources(
                    decision.get("query", search_query), api_key=tavily_key
                )
            else:
                return
        except Exception:
            # Grounding is optional: degrade to answering without search.
            self.searched = False
            self.sources = []
            return

        self.searched = True
        self.sources = sources
        self.messages[idx]["content"] = (
            f"Here's the context :\n{context or ''}\n\nUser Query:\n{original}"
        )

    @staticmethod
    def _parse_auto_response(raw):
        """Extract the classifier's JSON decision, code fences or not."""
        text = (raw or "").strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].strip().lower() in ("```json", "```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines)
        try:
            start = text.index("{")
            end = text.rindex("}") + 1
            return json.loads(text[start:end])
        except (ValueError, TypeError):
            return {}

    # -- candidate resolution ----------------------------------------------

    def _resolve(self, name):
        """Map `provider/bare-model` -> (base_url, api_key, bare_model, is_default).

        BYOK first: the user's own provider + key, if this model was
        discovered for them at registration. Otherwise Entropy's default
        models go to NVIDIA on the server key, rate-limited.
        Raises (candidate failure) if neither applies.
        """
        if "/" not in name:
            raise InvalidRequestError(
                f"Model {name!r} must be 'provider/model' "
                f"(see your available_models from registration).",
                model=name,
            )
        provider, bare_model = name.split("/", 1)
        user = self.user

        if provider in PROVIDERS and (
            user.get("provider") == provider
            and name in user.get("byok_models", [])
            and user.get("provider_api_key")
        ):
            return (
                PROVIDERS[provider]["base_url"],
                user["provider_api_key"],
                bare_model,
                False,
            )

        if name in DEFAULT_MODELS:
            self._check_default_rate_limit(name)
            server_key = os.getenv("NVIDIA_API_KEY")
            if not server_key:
                raise EntropyError(
                    "09",
                    "NVIDIA_API_KEY is not set on the server; "
                    "default models are unavailable.",
                    provider=provider,
                    model=bare_model,
                )
            return (
                PROVIDERS[DEFAULT_PROVIDER]["base_url"],
                server_key,
                bare_model,
                True,
            )

        if provider not in PROVIDERS:
            raise UnknownProviderError(
                f"Unknown provider {provider!r} in model {name!r}. "
                f"Known: {', '.join(PROVIDERS)}",
                provider=provider,
                model=bare_model,
            )
        raise ModelNotAvailableError(
            f"Model {name!r} is not available for this ent- key. "
            f"Available: {user.get('available_models', [])}",
            provider=provider,
            model=bare_model,
        )

    # -- limits --------------------------------------------------------------

    def _check_daily_quota(self):
        now = datetime.now(timezone.utc)
        used = store.count_usage(
            self.entropy_api_key, None, _day_start(now), db_path=self.db_path
        )
        if used >= USER_DAILY_QUOTA:
            raise RateLimitError(
                f"Daily quota exceeded: {USER_DAILY_QUOTA} requests/day "
                f"for this ent- key.",
                quota=True,
            )

    def _check_default_rate_limit(self, model_name):
        now = datetime.now(timezone.utc)
        minute_ago = _utc_db_string(now - timedelta(minutes=1))
        if store.count_usage(
            self.entropy_api_key, model_name, minute_ago,
            db_path=self.db_path, kind="default",
        ) >= DEFAULT_RATE_LIMIT_RPM:
            raise RateLimitError(
                f"Default model rate limit: {DEFAULT_RATE_LIMIT_RPM} RPM "
                f"for {model_name}.",
                model=model_name,
            )
        if store.count_usage(
            self.entropy_api_key, model_name, _day_start(now),
            db_path=self.db_path, kind="default",
        ) >= DEFAULT_RATE_LIMIT_RPD:
            raise RateLimitError(
                f"Default model rate limit: {DEFAULT_RATE_LIMIT_RPD} RPD "
                f"for {model_name}.",
                model=model_name,
            )
