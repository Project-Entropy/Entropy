import os

from dotenv import load_dotenv
from tavily import TavilyClient

load_dotenv()


def tavily_search_with_sources(query, api_key=None):
    """Search via Tavily. Returns (context_text, sources).

    sources is a list of {"title": ..., "url": ...} dicts — returned to
    the caller so Entropy can surface them in its response.
    Uses the caller's key, else .env's.
    """
    api_key = api_key or os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY is not set (user key or .env).")
    tavily_client = TavilyClient(api_key=api_key)
    response = tavily_client.search(
        query,
        max_results=2
    )

    context = ""
    sources = []
    for i, r in enumerate(response["results"], start=1):
        context += f"[{i}] {r['title']} ({r['url']})\n{r['content'][:500]}\n\n"
        sources.append({"title": r["title"], "url": r["url"]})

    return context, sources


def tavily_search(query, api_key=None):
    """Backward-compatible wrapper returning only the context text."""
    context, _sources = tavily_search_with_sources(query, api_key=api_key)
    return context
