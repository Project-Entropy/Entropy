import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

INSTRUCTIONS = """You'll be provided with a query. You have to analyse that wether the query need search grounding or not.
If yes then output the query in the following format:
{ "query": "<query>", "search_grounding": true }

Reply with ONLY the JSON object. Use lowercase JSON booleans: true / false.

EXAMPLE 1:
input: 'What is the capital of France?'
output: { "query": "What is the capital of France?", "search_grounding": false }

Because the answer to this question is well known and does not require any search grounding.

EXAMPLE 2:
input: 'What is the latest research on quantum computing?'
output: { "query": "What is the latest research on quantum computing?", "search_grounding": true }

Because the answer to this question may require up-to-date information and search grounding to provide an accurate response.

EXAMPLE 3:
input: 'Who won the 2023 FIFA World Cup?'
output: { "query": "Who won the 2023 FIFA World Cup?", "search_grounding": false }

Because the answer to this question is well known and does not require any search grounding. Like the user is asking question of Previous Years. Not Latest. (Current Year is 2026)
"""


def auto_caller(query, api_key=None):
    """Ask the small Groq classifier whether `query` needs search grounding.

    Uses the caller's own Groq key when given, else GROQ_API_KEY from .env.
    Returns the classifier's raw text (expected JSON).
    """
    api_key = api_key or os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set (user key or .env).")
    client = OpenAI(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1",
    )

    response = client.responses.create(
        input=f"{INSTRUCTIONS}\n\nQuery: {query}",
        model="openai/gpt-oss-20b",
    )

    return response.output_text
