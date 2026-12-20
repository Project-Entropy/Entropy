"""Provider table: provider name -> OpenAI-compatible endpoint config.

Providers are data, not code. Every entry here is called through the single
generic adapter in adapters/generic.py, so adding a provider = adding a row.
"""

import os

# Entropy's built-in models, served via NVIDIA's endpoint with Entropy's own
# server-side NVIDIA_API_KEY (see .env), rate-limited per user.
DEFAULT_PROVIDER = "nvidia"
DEFAULT_MODELS = [
    "nvidia/moonshotai/kimi-k3.1-pro",
    "nvidia/mistralai/mistral-large-4-1t-a52b",
    "nvidia/thinkingmachines/inkling-2-small",
]
DEFAULT_RATE_LIMIT_RPM = 1
DEFAULT_RATE_LIMIT_RPD = 10

# Per-user daily quota across ALL models (BYOK + defaults).
# Override on the server with ENTROPY_USER_DAILY_QUOTA.
USER_DAILY_QUOTA = int(os.getenv("ENTROPY_USER_DAILY_QUOTA", "1000"))

# Substrings that mark a /models entry as non-chat; filtered out of the
# available_models stored for a user at registration.
NON_CHAT_KEYWORDS = (
    "embed",
    "safety",
    "guard",
    "clip",
    "translate",
    "detector",
    "retriever",
    "gliner",
    "rerank",
    "nemoguard",
    "moderation",
)

PROVIDERS = {
    "nvidia": {
        "base_url": "https://integrate.api.nvidia.com/v1",
        "key_prefixes": ("NVAPI-",),
    },
    "google": {
        # Gemini's OpenAI-compatible endpoint (no google-genai SDK needed).
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_prefixes": ("AIza",),
    },
    "mistral": {
        "base_url": "https://api.mistral.ai/v1",
        "key_prefixes": (),
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_prefixes": ("gsk_",),
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_prefixes": ("sk-or-",),
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "key_prefixes": (),
    },
}
