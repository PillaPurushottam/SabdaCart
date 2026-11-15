import asyncio
import importlib
import os
import tempfile
import unittest
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.llm.providers import LLMConfig, LLMError, ProviderRouter, _PROVIDER_STATE

_MAIN_DB_TEMP = None


class FakeProvider:
    def __init__(self, name, outcome, seen):
        self.name = name
        self.outcome = outcome
        self.seen = seen

    async def complete(self, messages, tools):
        self.seen.append((self.name, messages, tools))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return {"content": "ok", "tool_calls": [], **self.outcome}


class ProviderRoutingTests(unittest.TestCase):
    def setUp(self):
        _PROVIDER_STATE.clear()

    def _router_env(self, **extra):
        values = {
            "LLM_ROUTING_MODE": "automatic",
            "LLM_PROVIDER_ORDER": "gemini,groq,openrouter",
            "LLM_PROVIDER_RETRIES": "0",
            "LLM_PROVIDER_COOLDOWN_SECONDS": "60",
            "GEMINI_API_KEY": "gemini-test",
            "GROQ_API_KEY": "groq-test",
            "OPENROUTER_API_KEY": "router-test",
        }
        values.update(extra)
        return patch.dict(os.environ, values, clear=True)

    def _configs(self, name):
        return LLMConfig(name, f"{name}-model", f"{name}-key", f"https://{name}.example/v1")

    def test_priority_and_429_failover_preserve_same_context_and_tools(self):
        seen = []
        adapters = {
            "gemini": FakeProvider("gemini", LLMError("rate", 429, 429), seen),
            "groq": FakeProvider("groq", {}, seen),
        }
        with self._router_env(), patch.object(LLMConfig, "for_provider", side_effect=self._configs), patch("backend.llm.providers.create_provider", side_effect=lambda config: adapters[config.provider]):
            messages, tools = [{"role": "user", "content": "order"}], [{"name": "update_cart"}]
            result = asyncio.run(ProviderRouter().complete(messages, tools))
        self.assertEqual(result["provider"], "groq")
        self.assertEqual([entry[0] for entry in seen], ["gemini", "groq"])
        self.assertIs(seen[1][1], messages)
        self.assertIs(seen[1][2], tools)

    def test_groq_failure_falls_through_to_openrouter(self):
        seen = []
        adapters = {
            "gemini": FakeProvider("gemini", {}, seen),
            "groq": FakeProvider("groq", LLMError("unavailable", 503, 503), seen),
            "openrouter": FakeProvider("openrouter", {}, seen),
        }
        with self._router_env(LLM_PROVIDER_ORDER="groq,openrouter"), patch.object(LLMConfig, "for_provider", side_effect=self._configs), patch("backend.llm.providers.create_provider", side_effect=lambda config: adapters[config.provider]):
            result = asyncio.run(ProviderRouter().complete([], []))
        self.assertEqual(result["provider"], "openrouter")
        self.assertEqual([entry[0] for entry in seen], ["groq", "openrouter"])

    def test_400_is_not_blindly_retried(self):
        seen = []
        adapters = {
            "gemini": FakeProvider("gemini", LLMError("invalid schema", 502, 400), seen),
            "groq": FakeProvider("groq", {}, seen),
        }
        with self._router_env(LLM_PROVIDER_ORDER="gemini,groq"), patch.object(LLMConfig, "for_provider", side_effect=self._configs), patch("backend.llm.providers.create_provider", side_effect=lambda config: adapters[config.provider]):
            with self.assertRaisesRegex(LLMError, "invalid schema"):
                asyncio.run(ProviderRouter().complete([], []))
        self.assertEqual([entry[0] for entry in seen], ["gemini"])

    def test_auth_failure_cools_provider_and_uses_next_provider(self):
        seen = []
        adapters = {
            "gemini": FakeProvider("gemini", LLMError("auth", 502, 403), seen),
            "groq": FakeProvider("groq", {}, seen),
        }
        with self._router_env(LLM_PROVIDER_ORDER="gemini,groq"), patch.object(LLMConfig, "for_provider", side_effect=self._configs), patch("backend.llm.providers.create_provider", side_effect=lambda config: adapters[config.provider]):
            result = asyncio.run(ProviderRouter().complete([], []))
            status = ProviderRouter().availability()["providers"]["gemini"]
        self.assertEqual(result["provider"], "groq")
        self.assertGreater(status["cooldown_seconds"], 0)
        self.assertEqual(status["last_status"], 403)

    def test_timeout_falls_back_and_provider_cooldown_skips_until_recovery(self):
        seen = []
        adapters = {
            "gemini": FakeProvider("gemini", LLMError("timeout", 504), seen),
            "groq": FakeProvider("groq", {}, seen),
        }
        with self._router_env(LLM_PROVIDER_ORDER="gemini,groq"), patch.object(LLMConfig, "for_provider", side_effect=self._configs), patch("backend.llm.providers.create_provider", side_effect=lambda config: adapters[config.provider]):
            result = asyncio.run(ProviderRouter().complete([], []))
            self.assertEqual(result["provider"], "groq")
            _PROVIDER_STATE["gemini"]["cooldown_until"] = time.monotonic() + 30
            seen.clear()
            result = asyncio.run(ProviderRouter().complete([], []))
            self.assertEqual(result["provider"], "groq")
            self.assertEqual([entry[0] for entry in seen], ["groq"])
            _PROVIDER_STATE["gemini"]["cooldown_until"] = 0
            adapters["gemini"] = FakeProvider("gemini", {}, seen)
            seen.clear()
            result = asyncio.run(ProviderRouter().complete([], []))
        self.assertEqual(result["provider"], "gemini")
        self.assertEqual([entry[0] for entry in seen], ["gemini"])

    def test_all_providers_exhausted_returns_clear_503(self):
        seen = []
        adapters = {
            "gemini": FakeProvider("gemini", LLMError("down", 503, 503), seen),
            "groq": FakeProvider("groq", LLMError("down", 503, 503), seen),
        }
        with self._router_env(LLM_PROVIDER_ORDER="gemini,groq"), patch.object(LLMConfig, "for_provider", side_effect=self._configs), patch("backend.llm.providers.create_provider", side_effect=lambda config: adapters[config.provider]):
            with self.assertRaisesRegex(LLMError, "All configured language model providers are unavailable") as caught:
                asyncio.run(ProviderRouter().complete([], []))
        self.assertEqual(caught.exception.status_code, 503)

    def test_manual_mode_uses_only_legacy_provider(self):
        seen = []
        adapter = FakeProvider("groq", {}, seen)
        with patch.dict(os.environ, {"LLM_PROVIDER": "groq", "LLM_ROUTING_MODE": "manual"}, clear=True), patch.object(LLMConfig, "from_env", return_value=self._configs("groq")), patch("backend.llm.providers.create_provider", return_value=adapter):
            result = asyncio.run(ProviderRouter().complete([], []))
        self.assertEqual(result["provider"], "groq")
        self.assertEqual(len(seen), 1)

    def test_successful_tool_update_is_saved_if_followup_provider_call_fails(self):
        global _MAIN_DB_TEMP
        _MAIN_DB_TEMP = tempfile.TemporaryDirectory()
        db_path = str(Path(_MAIN_DB_TEMP.name) / "test-orders.db")
        with patch.dict(os.environ, {"SQLITE_PATH": db_path}):
            main = importlib.import_module("backend.main")

        class SequenceProvider:
            def __init__(self):
                self.responses = [
                    {"provider": "gemini", "model": "test-model", "tool_calls": [{"id": "call-cart", "name": "update_cart", "arguments": '{"items":[{"id":"mango-lassi","qty":2}]}'}]},
                    LLMError("providers unavailable", 503),
                ]

            async def complete(self, _messages, _tools):
                response = self.responses.pop(0)
                if isinstance(response, Exception):
                    raise response
                return response

        save = MagicMock()
        request = main.ChatRequest(message="Recommend something refreshing", conversation_id="test-conversation", language_mode="tenglish", cart=[])
        with patch.object(main, "load_conversation", return_value=([], [])), patch.object(main, "save_conversation", save), patch.object(main, "create_router", return_value=SequenceProvider()):
            with self.assertRaises(main.HTTPException) as caught:
                asyncio.run(main.chat(request))
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(save.call_count, 1)
        history, saved_cart = save.call_args.args[1], save.call_args.args[2]
        self.assertEqual((saved_cart[0]["id"], saved_cart[0]["qty"]), ("mango-lassi", 2))
        self.assertEqual([message["role"] for message in history[-2:]], ["assistant", "tool"])


if __name__ == "__main__":
    unittest.main()
