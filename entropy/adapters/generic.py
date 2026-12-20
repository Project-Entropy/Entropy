"""Single adapter for every OpenAI-compatible provider.

Replaces the old per-provider SDK adaptors (google/meta/mistral/nvidia).
The caller supplies base_url + api_key (from entropy/providers.py + the
resolved user/server key); this module only knows the chat-completions shape and
the retry policy (3 attempts, transient errors only — logic inherited
from the old nvidia_adaptor).

Supports both modes:
- generic_ai(...)        -> (response_text, usage) in one call
- generic_ai_stream(...) -> yields text deltas; fills a usage dict
Pass `messages` (full conversation, incl. system prompts) instead of a
plain `query` string to use conversation history verbatim.
"""

from openai import APIConnectionError, APIStatusError, OpenAI

SYSTEM_PROMPT = (
    "In 'some cases', you'll be provided with context to help you answer "
    "the user's query. If context is provided, use it to answer the query. "
    "If no context is provided, answer the query based on your own "
    "knowledge. Also don't just output the context. It's only for your "
    "reference. You should answer the query in your own words."
)

_TRANSIENT = {408, 409, 429}


def _build_messages(query, messages):
    if messages:
        return list(messages)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": query},
    ]


def _normalize_usage(usage):
    prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
    completion_tokens = getattr(usage, "completion_tokens", 0) or 0
    total_tokens = getattr(usage, "total_tokens", 0) or (
        prompt_tokens + completion_tokens
    )
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    }


def _is_transient(error):
    return error.status_code in _TRANSIENT or error.status_code >= 500


def generic_ai(base_url, api_key, model, query=None, messages=None):
    """Call one OpenAI-compatible chat endpoint.

    Returns (response_text, usage) with normalized usage keys:
    prompt_tokens / completion_tokens / total_tokens.
    """
    client = OpenAI(base_url=base_url, api_key=api_key, max_retries=0)
    for attempt in range(3):
        try:
            completion = client.chat.completions.create(
                model=model,
                messages=_build_messages(query, messages),
                temperature=1,
                top_p=0.95,
                max_tokens=2048,
                stream=False,
            )
            return (
                completion.choices[0].message.content or "",
                _normalize_usage(completion.usage),
            )
        except APIConnectionError:
            if attempt == 2:
                raise
        except APIStatusError as error:
            if not _is_transient(error) or attempt == 2:
                raise


def generic_ai_stream(base_url, api_key, model, query=None, messages=None,
                      usage_out=None):
    """Yield text deltas from a streaming chat completion.

    usage_out (a dict, if given) is filled with normalized prompt_tokens /
    completion_tokens / total_tokens once the stream finishes. Retries
    follow the same transient-only policy, but only before the first
    delta has been yielded (a half-streamed answer can't be restarted).
    """
    client = OpenAI(base_url=base_url, api_key=api_key, max_retries=0)
    attempt = 0
    while True:
        yielded = False
        try:
            stream = client.chat.completions.create(
                model=model,
                messages=_build_messages(query, messages),
                temperature=1,
                top_p=0.95,
                max_tokens=2048,
                stream=True,
            )
            for event in stream:
                if getattr(event, "usage", None):
                    if usage_out is not None:
                        usage_out.update(_normalize_usage(event.usage))
                for choice in getattr(event, "choices", []) or []:
                    delta = getattr(choice, "delta", None)
                    content = getattr(delta, "content", None) if delta else None
                    if content:
                        yielded = True
                        yield content
            return
        except APIConnectionError:
            if yielded or attempt == 2:
                raise
            attempt += 1
        except APIStatusError as error:
            if yielded or not _is_transient(error) or attempt == 2:
                raise
            attempt += 1
