"""Benchmark harness: grounding-decision accuracy on the eval set.

    python bench.py                 # classifier decisions only (needs GROQ_API_KEY)
    python bench.py --live-models   # also answer every case end-to-end (slow)

Grounding cases live in eval_cases.json (hand-labeled `needs_search`).
With no Groq key available the grounding section reports SKIPPED (not
fabricated numbers) and writes bench_results.json with counts of what ran.
"""

import argparse
import json
import os
import time

from entropy import Entropy
from entropy.grounding.classifier import auto_caller


def compute_metrics(cases, decisions):
    """Pure confusion-matrix computation. decisions: bool|None per case."""
    tp = tn = fp = fn = skipped = 0
    for case, decision in zip(cases, decisions):
        if decision is None:
            skipped += 1
        elif decision and case["needs_search"]:
            tp += 1
        elif decision and not case["needs_search"]:
            fp += 1
        elif not decision and case["needs_search"]:
            fn += 1
        else:
            tn += 1
    judged = tp + tn + fp + fn
    return {
        "tp": tp, "tn": tn, "fp": fp, "fn": fn, "skipped": skipped,
        "judged": judged,
        "accuracy": ((tp + tn) / judged) if judged else None,
    }


def decide(query, groq_key):
    """One classifier decision (True/False), or None if unavailable/failed."""
    if not groq_key:
        return None
    try:
        raw = auto_caller(query, api_key=groq_key)
    except Exception:
        return None
    return Entropy._parse_auto_response(raw).get("search_grounding") is True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default="eval_cases.json")
    parser.add_argument("--out", default="bench_results.json")
    parser.add_argument("--live-models", action="store_true",
                        help="also run every case through Entropy end-to-end (slow)")
    args = parser.parse_args()

    with open(args.cases, encoding="utf-8") as fh:
        cases = json.load(fh)

    groq_key = os.getenv("GROQ_API_KEY")
    decisions, latencies = [], []
    for case in cases:
        start = time.perf_counter()
        decisions.append(decide(case["query"], groq_key))
        latencies.append((time.perf_counter() - start) * 1000)

    metrics = compute_metrics(cases, decisions)
    judge_latency = (
        round(sum(latencies) / len(latencies), 1) if latencies else None
    )

    results = {
        "cases": len(cases),
        "grounding": {**metrics, "avg_classifier_latency_ms": judge_latency},
        "groq_key_available": bool(groq_key),
    }
    if metrics["accuracy"] is None:
        results["grounding"]["note"] = (
            "SKIPPED: set GROQ_API_KEY (or a user's groq key) to run the "
            "classifier. No accuracy numbers were fabricated."
        )

    if args.live_models:
        from entropy import Key_Manager

        register = Key_Manager(email="bench@localhost", primary_api_key="")
        ent_key = register.output["entropy_unified_key"]
        runs = []
        for case in cases:
            try:
                client = Entropy(
                    entropy_api_key=ent_key,
                    model="nvidia/moonshotai/kimi-k3.1-pro",
                    fallbacks=["nvidia/mistralai/mistral-large-4-1t-a52b"],
                    query=case["query"],
                    grounding="auto" if groq_key else "off",
                )
                runs.append({
                    "query": case["query"],
                    "used_model": client.output["used_model"],
                    "fallback_used": client.output["entropy"]["fallback_used"],
                    "searched": client.output["entropy"]["grounding"]["searched"],
                    "latency_ms": client.output["entropy"]["latency_ms"],
                })
            except Exception as error:  # noqa: BLE001 - bench records failures
                runs.append({"query": case["query"], "error": str(error)})
        answered = [r for r in runs if "used_model" in r]
        results["live_models"] = {
            "answered": len(answered),
            "fallbacks": sum(1 for r in answered if r["fallback_used"]),
            "avg_latency_ms": (
                round(sum(r["latency_ms"] for r in answered) / len(answered), 1)
                if answered else None
            ),
            "runs": runs,
        }

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)

    grounding = results["grounding"]
    if grounding["accuracy"] is None:
        print(f"Grounding: SKIPPED ({grounding['skipped']}/{len(cases)} cases, "
              f"no GROQ_API_KEY). Wrote {args.out}.")
    else:
        print(f"Grounding accuracy: {grounding['accuracy']:.1%} "
              f"(TP={grounding['tp']} TN={grounding['tn']} "
              f"FP={grounding['fp']} FN={grounding['fn']}, "
              f"avg classifier latency {grounding['avg_classifier_latency_ms']} ms)")
    if args.live_models:
        live = results["live_models"]
        print(f"Live models: answered {live['answered']}/{len(cases)}, "
              f"fallbacks {live['fallbacks']}, "
              f"avg latency {live['avg_latency_ms']} ms")


if __name__ == "__main__":
    main()
