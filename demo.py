from entropy import Entropy


payload = {
  "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
  "messages": [{"role": "user", "content": "What's the price of Bitcoin Right now?"}],
  "fallbacks": ["google/gemini-3.8-flash"],
  "grounding": "auto"
}

output = Entropy(payload["model"], payload["messages"][0]["content"], payload["grounding"], payload["fallbacks"])
print(output.output)