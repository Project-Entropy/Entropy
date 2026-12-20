"""One-time registration: turn a user's provider key into an Entropy key.

Key_Manager(email, primary_api_key, provider=<hint>, tavily_api_key,
groq_api_key) -> {"entropy_unified_key": "ent-…", "available_models": [...]}

How the provider is figured out (the key alone often can't tell us):
1. A provider hint from the user is tried first, as are key-prefix
   heuristics (NVAPI-, AIza, gsk_, sk-or-).
2. Otherwise we probe each known OpenAI-compatible endpoint with
   GET /models; whichever accepts the key is the provider.
The same /models response becomes the user's stored byok_models.
With no primary_api_key the user gets only Entropy's default models.
"""

import json
import secrets

import requests

from . import store
from .providers import DEFAULT_MODELS, NON_CHAT_KEYWORDS, PROVIDERS


def _probe_models(provider, api_key):
    """GET /models against one provider. Returns chat model IDs or None."""
    base_url = PROVIDERS[provider]["base_url"].rstrip("/")
    try:
        response = requests.get(
            f"{base_url}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None
    try:
        entries = response.json().get("data", [])
    except ValueError:
        return None
    model_ids = []
    for entry in entries:
        model_id = entry.get("id", "")
        lowered = model_id.lower()
        if model_id and not any(word in lowered for word in NON_CHAT_KEYWORDS):
            model_ids.append(model_id)
    return model_ids


def _detect_provider(api_key, hint=None):
    """Return (provider, model_ids) for the first endpoint accepting the key."""
    order = list(PROVIDERS)
    # Hint first, then key-prefix matches, then the rest in table order.
    preferred = []
    if hint:
        hint = hint.strip().lower()
        if hint not in PROVIDERS:
            raise ValueError(
                f"Unknown provider {hint!r}. Known: {', '.join(PROVIDERS)}"
            )
        preferred.append(hint)
    for name, config in PROVIDERS.items():
        if config["key_prefixes"] and api_key.startswith(config["key_prefixes"]):
            if name not in preferred:
                preferred.append(name)
    order = preferred + [name for name in order if name not in preferred]

    for name in order:
        model_ids = _probe_models(name, api_key)
        if model_ids is not None:
            return name, model_ids
    raise ValueError(
        "Could not validate primary_api_key against any known provider. "
        "Check the key, or pass provider= to specify its provider."
    )


class Key_Manager:
    """Register a user and issue their entropy_unified_key."""

    def __init__(
        self,
        email=None,
        primary_api_key=None,
        provider=None,
        tavily_api_key=None,
        groq_api_key=None,
        db_path=None,
    ):
        self.db_path = db_path
        byok_models = []
        detected_provider = None

        if primary_api_key:
            detected_provider, model_ids = _detect_provider(
                primary_api_key, hint=provider
            )
            byok_models = [f"{detected_provider}/{m}" for m in model_ids]

        available_models = list(byok_models)
        for default in DEFAULT_MODELS:
            if default not in available_models:
                available_models.append(default)

        self.output = {
            "entropy_unified_key": "ent-" + secrets.token_hex(16),
            "available_models": available_models,
        }

        store.save_user(
            {
                "entropy_unified_key": self.output["entropy_unified_key"],
                "email": email,
                "provider": detected_provider,
                "provider_api_key": primary_api_key,
                "tavily_api_key": tavily_api_key,
                "groq_api_key": groq_api_key,
                "available_models": available_models,
                "byok_models": byok_models,
            },
            db_path=db_path,
        )
        self.entropy_unified_key = self.output["entropy_unified_key"]
        self.available_models = available_models

    def __str__(self):
        return json.dumps(self.output, indent=2)
