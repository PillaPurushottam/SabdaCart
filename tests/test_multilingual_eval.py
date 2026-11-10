import unittest
import asyncio
from copy import deepcopy
import httpx
from unittest.mock import AsyncMock, patch

from backend.business import MENU, calculate_order_total, validate_cart
from backend.evaluate_models import CASES, matches
from backend.llm import LLMConfig, create_provider
from backend.llm.providers import GeminiAdapter, GroqAdapter, OpenRouterAdapter
from backend.tools import ORDER_TOOLS, execute_order_tool, execute_tool_call_once, validate_tool_arguments


class MultilingualEvaluationContractTests(unittest.TestCase):
    def test_eval_suite_covers_tenglish_and_hinglish(self):
        modes = {case["language_mode"] for case in CASES}
        self.assertEqual(modes, {"tenglish", "hinglish"})
        self.assertGreaterEqual(len(CASES), 8)

    def test_eval_cases_have_valid_menu_ids(self):
        menu_ids = {item["id"] for item in MENU}
        for case in CASES:
            self.assertTrue(case["utterance"])
            self.assertTrue(all(item["id"] in menu_ids for item in case["expected"]))

    def test_unit_customizations_stay_attached_to_units(self):
        cart = validate_cart([{"id": "dum-biryani", "qty": 2, "unit_notes": [[], ["extra spicy"]]}])
        self.assertEqual(cart[0]["unit_notes"], [[], ["extra spicy"]])
        self.assertEqual(cart[0]["qty"], 2)

    def test_backend_recomputes_price_and_discount(self):
        quote = calculate_order_total([{"id": "dum-biryani", "qty": 2, "price": 1, "notes": []}, {"id": "butter-naan", "qty": 3, "price": 999999}])
        self.assertEqual(quote["subtotal"], 2 * 289 + 3 * 59)
        self.assertEqual(quote["discount"], 75)
        self.assertEqual(quote["total"], quote["subtotal"] - 75)

    def test_discount_thresholds_are_server_calculated(self):
        before = calculate_order_total([{"id": "dum-biryani", "qty": 2}])
        unlocked = calculate_order_total([{"id": "dum-biryani", "qty": 1}, {"id": "paneer-tikka", "qty": 1}, {"id": "butter-naan", "qty": 3}])
        self.assertEqual(before["amount_to_next"], 121)
        self.assertEqual(unlocked["subtotal"], 715)
        self.assertEqual(unlocked["discount"], 75)
        self.assertEqual(unlocked["total"], 640)

    def test_order_tools_are_provider_neutral_and_validated(self):
        names = {tool["function"]["name"] for tool in ORDER_TOOLS}
        self.assertEqual(names, {"update_cart", "get_order_summary", "request_checkout", "update_clarify"})
        result, cart, should_checkout = execute_order_tool("update_cart", {"items": [{"id": "no-such-item", "qty": 1}, {"id": "mango-lassi", "qty": 1, "price": 0}]}, [])
        self.assertEqual([item["id"] for item in cart], ["mango-lassi"])
        self.assertEqual(result["summary"]["total"], 119)
        self.assertFalse(should_checkout)

    def test_tool_argument_validation_rejects_unknown_tools_and_malformed_payloads(self):
        valid, _ = validate_tool_arguments("update_cart", {"items": [{"id": "mango-lassi", "qty": 2, "unit_notes": [[], ["less ice"]]}]})
        self.assertTrue(valid)
        self.assertFalse(validate_tool_arguments("update_cart", {"items": [{"id": "not-on-menu", "qty": 1}]})[0])
        self.assertFalse(validate_tool_arguments("update_cart", {"items": [{"id": "mango-lassi", "qty": "two"}]})[0])
        self.assertFalse(validate_tool_arguments("update_clarify", {})[0])
        self.assertFalse(validate_tool_arguments("not_registered", {})[0])

    def test_clarification_tool_does_not_change_cart(self):
        original = [{"id": "mango-lassi", "qty": 1}]
        result, cart, should_checkout = execute_order_tool("update_clarify", {"question": "Which biryani would you like?"}, original)
        self.assertEqual(result["question"], "Which biryani would you like?")
        self.assertEqual(cart, original)
        self.assertFalse(should_checkout)

    def test_duplicate_tool_call_id_does_not_repeat_cart_update(self):
        executed = {}
        call_args = '{"items": [{"id": "mango-lassi", "qty": 1}]}'
        with patch("backend.tools.execute_order_tool", wraps=execute_order_tool) as execute:
            first = execute_tool_call_once("call-1", "update_cart", call_args, [], executed)
            second = execute_tool_call_once("call-1", "update_cart", call_args, first[1], executed)
        self.assertEqual(execute.call_count, 1)
        self.assertEqual(first[1], second[1])
        self.assertEqual(second[3], "duplicate")

    def test_lang_scenarios_have_verifiable_expected_result(self):
        for case in CASES:
            actual = []
            for item in case["expected"]:
                note = item["note_keywords"][0] if item["note_keywords"] else None
                sample = {"id": item["id"], "qty": item["qty"], "notes": [], "unit_notes": []}
                if note and item.get("note_scope") == "unit":
                    sample["unit_notes"] = [[] for _ in range(item["qty"])]
                    sample["unit_notes"][-1] = [note]
                elif note:
                    sample["notes"] = [note]
                actual.append(sample)
            valid, reason = matches(case["expected"], actual)
            self.assertTrue(valid, f"{case['id']}: {reason}")

    def test_provider_factory_selects_xai_default_adapter(self):
        config = LLMConfig("xai", "grok-4.7", "test-key", "https://api.x.ai/v1")
        provider = create_provider(config)
        self.assertEqual(provider.config.provider, "xai")

    def test_groq_is_default_with_requested_model_and_endpoint(self):
        with patch.dict("os.environ", {"LLM_MODEL": "grok-4.7", "LLM_BASE_URL": "https://api.x.ai/v1"}, clear=True):
            config = LLMConfig.from_env()
        self.assertEqual(config.provider, "groq")
        # Old generic xAI settings cannot override the selected provider's defaults.
        self.assertEqual(config.model, "qwen/qwen3.8-27b")
        self.assertEqual(config.base_url, "https://api.groq.com/openai/v1")

    def test_free_provider_defaults_are_configurable_and_provider_specific(self):
        with patch.dict("os.environ", {
            "LLM_PROVIDER": "gemini",
            "LLM_MODEL_GEMINI": "gemini-custom",
            "LLM_BASE_URL_GEMINI": "https://gemini.example/v1",
            "GEMINI_API_KEY": "gemini-key",
        }, clear=True):
            config = LLMConfig.from_env()
        self.assertEqual((config.model, config.base_url, config.api_key), ("gemini-custom", "https://gemini.example/v1", "gemini-key"))
        with patch.dict("os.environ", {
            "LLM_PROVIDER": "openrouter",
            "LLM_MODEL_OPENROUTER": "qwen/qwen3.8-27b:free",
            "OPENROUTER_API_KEY": "router-key",
        }, clear=True):
            config = LLMConfig.from_env()
        self.assertEqual(config.model, "qwen/qwen3.8-27b:free")
        self.assertEqual(config.base_url, "https://openrouter.ai/api/v1")
        self.assertEqual(config.api_key, "router-key")

    def test_provider_factory_selects_free_provider_adapters(self):
        self.assertIsInstance(create_provider(LLMConfig("groq", "qwen", "k", "https://api.groq.com/openai/v1")), GroqAdapter)
        self.assertIsInstance(create_provider(LLMConfig("gemini", "gemini", "k", "https://generativelanguage.googleapis.com/v1beta/openai")), GeminiAdapter)
        self.assertIsInstance(create_provider(LLMConfig("openrouter", "qwen:free", "k", "https://openrouter.ai/api/v1")), OpenRouterAdapter)

    def test_openrouter_disables_provider_failover_and_blocks_auto_model_router(self):
        adapter = create_provider(LLMConfig("openrouter", "qwen/qwen3.8-27b:free", "key", "https://openrouter.ai/api/v1"))
        with patch.object(adapter, "_request", new_callable=AsyncMock, return_value={"choices": [{"message": {"content": "hello", "tool_calls": []}}]}) as request:
            result = asyncio.run(adapter.complete([{"role": "user", "content": "hello"}], ORDER_TOOLS))
        self.assertEqual(result["content"], "hello")
        self.assertEqual(request.call_args.args[1]["provider"], {"allow_fallbacks": False, "require_parameters": True})
        auto_router = create_provider(LLMConfig("openrouter", "openrouter/free", "key", "https://openrouter.ai/api/v1"))
        with self.assertRaisesRegex(Exception, "chooses a model automatically"):
            asyncio.run(auto_router.complete([], ORDER_TOOLS))

    def test_free_provider_adapters_preserve_history_tools_and_tool_call_shape(self):
        messages = [{"role": "system", "content": "Order assistant"}, {"role": "user", "content": "Two biryanis"}]
        response = {"choices": [{"message": {"content": None, "tool_calls": [{"id": "call_1", "function": {"name": "update_cart", "arguments": "{\"items\": []}"}}]}}]}
        for name, adapter_type, endpoint in [
            ("groq", GroqAdapter, "https://api.groq.com/openai/v1"),
            ("gemini", GeminiAdapter, "https://generativelanguage.googleapis.com/v1beta/openai"),
            ("openrouter", OpenRouterAdapter, "https://openrouter.ai/api/v1"),
        ]:
            adapter = adapter_type(LLMConfig(name, "test-model", "key", endpoint))
            with self.subTest(provider=name), patch.object(adapter, "_request", new_callable=AsyncMock, return_value=response) as request:
                result = asyncio.run(adapter.complete(messages, ORDER_TOOLS))
                request.assert_awaited_once()
                path, payload = request.await_args.args
                self.assertEqual(path, "chat/completions")
                self.assertEqual(payload["messages"], messages)
                expected_tools = deepcopy(ORDER_TOOLS)
                if name == "gemini":
                    def strip_additional_properties(value):
                        if isinstance(value, dict):
                            value.pop("additionalProperties", None)
                            for child in value.values():
                                strip_additional_properties(child)
                        elif isinstance(value, list):
                            for child in value:
                                strip_additional_properties(child)
                    for tool in expected_tools:
                        strip_additional_properties(tool["function"]["parameters"])
                    self.assertNotIn("temperature", payload)
                else:
                    self.assertIn("temperature", payload)
                self.assertEqual(payload["tools"], expected_tools)
                self.assertIn("additionalProperties", ORDER_TOOLS[0]["function"]["parameters"])
                self.assertEqual(result["tool_calls"][0]["name"], "update_cart")
                self.assertEqual(result["tool_calls"][0]["arguments"], "{\"items\": []}")

    def test_provider_request_timeout_is_reported_with_retryable_status(self):
        adapter = create_provider(LLMConfig("groq", "qwen", "key", "https://api.groq.com/openai/v1"))

        class TimeoutClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

            async def post(self, *_args, **_kwargs):
                raise httpx.TimeoutException("simulated timeout")

        with patch("backend.llm.providers.httpx.AsyncClient", return_value=TimeoutClient()):
            with self.assertRaises(Exception) as caught:
                asyncio.run(adapter._request("chat/completions", {}))
        self.assertEqual(caught.exception.status_code, 504)

    def test_provider_errors_surface_rate_limit_outage_and_unsupported_tools(self):
        adapter = create_provider(LLMConfig("groq", "qwen", "key", "https://api.groq.com/openai/v1"))
        for status, message, expected_status in [
            (429, "rate limit", 429),
            (503, "temporarily unavailable", 503),
            (400, "does not support function calling tools", 422),
        ]:
            response = httpx.Response(status, request=httpx.Request("POST", "https://provider.test"), json={"error": {"message": message}})
            with self.subTest(status=status), self.assertRaises(Exception) as caught:
                adapter._raise_response(response)
            self.assertEqual(caught.exception.status_code, expected_status)

    def test_provider_factory_has_separate_anthropic_adapter(self):
        config = LLMConfig("anthropic", "claude-test", "test-key", "https://api.anthropic.com/v1")
        provider = create_provider(config)
        self.assertEqual(provider.__class__.__name__, "AnthropicAdapter")

    def test_provider_config_uses_specific_values_and_falls_back_from_blank(self):
        with patch.dict("os.environ", {"LLM_PROVIDER": "openai-compatible", "LLM_API_KEY": "generic", "LLM_API_KEY_OPENAI_COMPATIBLE": "", "LLM_MODEL": "generic-model", "LLM_BASE_URL": "https://custom.example/v1", "LLM_BASE_URL_OPENAI_COMPATIBLE": ""}, clear=True):
            config = LLMConfig.from_env()
        self.assertEqual(config.api_key, "generic")
        self.assertEqual(config.base_url, "https://custom.example/v1")
        self.assertEqual(config.model, "generic-model")
        with patch.dict("os.environ", {"LLM_PROVIDER": "openai-compatible", "LLM_API_KEY": "generic", "LLM_API_KEY_OPENAI_COMPATIBLE": "custom-key", "LLM_MODEL": "generic-model", "LLM_BASE_URL": "https://custom.example/v1", "LLM_BASE_URL_OPENAI_COMPATIBLE": "https://compatible.example/v1"}, clear=True):
            config = LLMConfig.from_env()
        self.assertEqual(config.api_key, "custom-key")
        self.assertEqual(config.base_url, "https://compatible.example/v1")


if __name__ == "__main__":
    unittest.main()
