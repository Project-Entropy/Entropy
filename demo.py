"""Entropy demo: register once, then call with your ent- unified key.

Step 1 runs only the first time (registration). Step 2 is the everyday
call — the user only ever holds the ent- key; Entropy resolves it in the
background to the stored provider key / available models.
"""

import json

from entropy import Entropy
from key_manager import Key_Manager

# --- Step 1: Register (only required the first time) -------------------
# primary_api_key decides which models you get (discovered from your key).
# Leave it empty and you only get Entropy's default models.
# tavily_api_key: needed for grounding "on"/"auto".
# groq_api_key:   needed for grounding "auto" (with a Tavily key).
register = Key_Manager(
    email="",
    primary_api_key="",  # e.g. a Google AI Studio / NVIDIA / Groq key
    provider="",  # optional hint: "nvidia" | "google" | "mistral" | "groq" | ...
    tavily_api_key="",
    groq_api_key="",
)

print(register)  # mandatory first time: shows your entropy_unified_key + models

# --- Step 2: Make the call with the ent- key ---------------------------
ent_key = register.output["entropy_unified_key"]

client = Entropy(
    entropy_api_key=ent_key,
    model="nvidia/moonshotai/kimi-k3.1-pro",  # a default model (or your BYOK models)
    fallback="nvidia/mistralai/mistral-large-4-1t-a52b",
    query="What's the price of Bitcoin right now?",
    grounding="auto",  # "on" | "off" | "auto"
)

print(json.dumps(client.output, indent=2))
