"""Run the same multilingual order-intent cases against selectable LLMs.

Example (PowerShell):
  $env:GROQ_API_KEY = '...'
  python -m backend.evaluate_models --models groq:qwen/qwen3.8-27b,gemini:gemini-3.8-flash,openrouter:qwen/qwen3.8-27b:free
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

from backend.business import MENU
from backend.llm import LLMConfig, create_provider
from backend.tools import ORDER_TOOLS

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "evaluation_cases.json").read_text(encoding="utf-8"))


def matches(expected, actual):
    by_id = {item.get("id"): item for item in actual if isinstance(item, dict)}
    for item in expected:
        found = by_id.get(item["id"])
        if not found or int(found.get("qty", -1)) != item["qty"]:
            return False, f"missing/wrong quantity for {item['id']}"
        if item["note_keywords"]:
            item_notes = " ".join(str(x) for x in (found.get("notes") or []))
            unit_notes = " ".join(str(x) for unit in (found.get("unit_notes") or []) for x in unit)
            notes = unit_notes if item.get("note_scope") == "unit" else f"{item_notes} {unit_notes}"
            if not any(keyword.casefold() in notes.casefold() for keyword in item["note_keywords"]):
                return False, f"customization not captured for {item['id']}"
    expected_ids = {item["id"] for item in expected}
    if set(by_id) != expected_ids:
        return False, "unexpected or missing basket items"
    return True, ""


async def evaluate_model(provider_name: str, model: str, base_url: str | None = None):
    defaults = {
        "groq": "https://api.groq.com/openai/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
        "google": "https://generativelanguage.googleapis.com/v1beta/openai",
        "openrouter": "https://openrouter.ai/api/v1",
        "xai": "https://api.x.ai/v1",
        "openai": "https://api.openai.com/v1",
        "openai-compatible": "",
        "anthropic": "https://api.anthropic.com/v1",
    }
    suffix = provider_name.upper().replace("-", "_")
    conventional_keys = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY", "google": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY", "xai": "XAI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
    api_key = os.getenv(f"LLM_API_KEY_{suffix}") or os.getenv(conventional_keys.get(provider_name, "")) or os.getenv("LLM_API_KEY", "")
    endpoint = base_url or os.getenv(f"LLM_BASE_URL_{suffix}") or defaults.get(provider_name) or os.getenv("LLM_BASE_URL", "")
    config = LLMConfig(provider_name, model, api_key, endpoint.rstrip("/"))
    provider = create_provider(config)
    menu = [{"id": x["id"], "name": x["name"], "price": x["price"], "available": x["available"]} for x in MENU]
    results = []
    for case in CASES:
        lang = "Hindi-English Hinglish" if case["language_mode"] == "hinglish" else "Telugu-English Tenglish"
        messages = [
            {"role": "system", "content": f"Understand {lang}, including Indian scripts, transliteration and code-switching. For this evaluation, use update_cart to represent only the customer's clear requested basket. Attach each requested customization to its item; use unit_notes if only one unit has a special preparation. Do not invent menu items. Available menu: {json.dumps(menu, ensure_ascii=False)}."},
            {"role": "user", "content": case["utterance"]},
        ]
        try:
            response = await provider.complete(messages, ORDER_TOOLS)
            call = next((tool for tool in response.get("tool_calls", []) if tool.get("name") == "update_cart"), None)
            args = json.loads(call["arguments"]) if call else {}
            ok, reason = matches(case["expected"], args.get("items", []))
            results.append({"case": case["id"], "language": case["language_mode"], "pass": ok, "reason": reason, "reply": response.get("content", "")[:160], "basket": args.get("items", [])})
        except Exception as exc:
            results.append({"case": case["id"], "language": case["language_mode"], "pass": False, "reason": f"{type(exc).__name__}: {exc}"})
    passed = sum(bool(row["pass"]) for row in results)
    return {"provider": provider_name, "model": model, "passed": passed, "total": len(results), "accuracy": round(passed / len(results), 3), "results": results}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", required=True, help="Comma-separated provider:model[@base-url] entries. Example: groq:qwen/qwen3.8-27b,gemini:gemini-3.8-flash,openrouter:qwen/qwen3.8-27b:free")
    parser.add_argument("--output", default="llm-evaluation-results.json")
    args = parser.parse_args()
    comparisons = []
    for entry in args.models.split(","):
        provider, separator, model_spec = entry.strip().partition(":")
        model, at, base_url = model_spec.partition("@")
        if not separator or not provider or not model:
            parser.error(f"Invalid model entry: {entry!r}; expected provider:model")
        comparisons.append(await evaluate_model(provider, model, base_url if at else None))
    print(json.dumps(comparisons, ensure_ascii=False, indent=2))
    Path(args.output).write_text(json.dumps(comparisons, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
