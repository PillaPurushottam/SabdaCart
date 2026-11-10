"""Small provider-neutral chat completion layer.

The application supplies one canonical tool schema and message history. Adapters
translate that request/response shape at provider boundaries; order validation
and tool execution stay in the business layer.
"""
from dataclasses import dataclass
from copy import deepcopy
import asyncio
import json
import logging
import os
import re
import time
import uuid
from typing import Any

import httpx

logger = logging.getLogger("sabdacart.llm")
_PROVIDER_STATE: dict[str, dict[str, Any]] = {}


class LLMError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502, provider_status: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.provider_status = provider_status


def _safe_provider_detail(value: Any) -> str:
    detail = str(value or "")
    detail = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [redacted]", detail)
    detail = re.sub(r"(?i)(api[_ -]?key|token|authorization)(\s*[:=]\s*)[^,;\s}]+", r"\1\2[redacted]", detail)
    return re.sub(r"\s+", " ", detail).strip()[:320]


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    api_key: str
    base_url: str
    timeout: float = 45

    @classmethod
    def from_env(cls) -> "LLMConfig":
        provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
        env_suffix = provider.upper().replace("-", "_")
        base_urls = {
            "groq": "https://api.groq.com/openai/v1",
            "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
            "google": "https://generativelanguage.googleapis.com/v1beta/openai",
            "openrouter": "https://openrouter.ai/api/v1",
            "xai": "https://api.x.ai/v1",
            "openai": "https://api.openai.com/v1",
            "openai-compatible": "",
            "anthropic": "https://api.anthropic.com/v1",
        }
        default_models = {
            "groq": "qwen/qwen3.8-27b",
            "gemini": "gemini-3.8-flash",
            "google": "gemini-3.8-flash",
            "openrouter": "qwen/qwen3.8-27b:free",
            "xai": "grok-4.7",
            "openai": "",
            "openai-compatible": "",
            "anthropic": "",
        }
        conventional_keys = {
            "groq": "GROQ_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "google": "GEMINI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "xai": "XAI_API_KEY",
            "openai": "OPENAI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
        }
        provider_key = os.getenv(f"LLM_API_KEY_{env_suffix}") or os.getenv(conventional_keys.get(provider, ""))
        model = os.getenv(f"LLM_MODEL_{env_suffix}") or default_models.get(provider) or os.getenv("LLM_MODEL", "")
        endpoint = os.getenv(f"LLM_BASE_URL_{env_suffix}") or base_urls.get(provider) or os.getenv("LLM_BASE_URL", "")
        return cls(
            provider=provider,
            model=model.strip(),
            api_key=(provider_key or os.getenv("LLM_API_KEY", "")).strip(),
            base_url=endpoint.rstrip("/"),
            timeout=float(os.getenv("LLM_TIMEOUT_SECONDS", "45")),
        )

    @classmethod
    def for_provider(cls, provider: str) -> "LLMConfig":
        """Resolve one configured provider using the existing per-provider precedence."""
        name = provider.strip().lower()
        suffix = name.upper().replace("-", "_")
        aliases = {"google": "gemini"}
        key_name = aliases.get(name, name)
        conventional = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY", "xai": "XAI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
        defaults = {"groq": "https://api.groq.com/openai/v1", "gemini": "https://generativelanguage.googleapis.com/v1beta/openai", "openrouter": "https://openrouter.ai/api/v1", "xai": "https://api.x.ai/v1", "openai": "https://api.openai.com/v1", "anthropic": "https://api.anthropic.com/v1", "openai-compatible": ""}
        models = {"groq": "qwen/qwen3.8-27b", "gemini": "gemini-3.8-flash", "openrouter": "qwen/qwen3.8-27b:free", "xai": "grok-4.7", "openai": "", "anthropic": "", "openai-compatible": ""}
        key = os.getenv(f"LLM_API_KEY_{suffix}") or os.getenv(conventional.get(key_name, "")) or os.getenv("LLM_API_KEY", "")
        model = os.getenv(f"LLM_MODEL_{suffix}") or models.get(key_name) or os.getenv("LLM_MODEL", "")
        base_url = os.getenv(f"LLM_BASE_URL_{suffix}") or defaults.get(key_name) or os.getenv("LLM_BASE_URL", "")
        return cls(name, model.strip(), key.strip(), base_url.rstrip("/"), float(os.getenv("LLM_TIMEOUT_SECONDS", "45")))


class ProviderAdapter:
    def __init__(self, config: LLMConfig):
        self.config = config

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        raise NotImplementedError

    def _check_config(self):
        if not self.config.api_key:
            raise LLMError(f"The {self.config.provider} API key is not configured. Add its provider-specific key to the backend environment.", 503)
        if not self.config.base_url:
            raise LLMError(f"No base URL is configured for LLM provider '{self.config.provider}'.", 503)
        if not self.config.model:
            raise LLMError(f"No model is configured for LLM provider '{self.config.provider}'. Set LLM_MODEL_{self.config.provider.upper().replace('-', '_')}.", 503)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.config.api_key}"}

    def _raise_response(self, response: httpx.Response):
        if not response.is_error:
            return
        status = response.status_code
        provider_detail = ""
        provider_code = ""
        try:
            error = response.json().get("error", {})
            provider_detail = error.get("message", "") if isinstance(error, dict) else str(error)
            provider_code = error.get("code", "") if isinstance(error, dict) else ""
        except (ValueError, AttributeError):
            pass
        detail = _safe_provider_detail(provider_detail)
        logger.warning("LLM provider error provider=%s model=%s status=%d code=%s request_id=%s detail=%s",
                       self.config.provider, self.config.model, status, str(provider_code)[:80],
                       response.headers.get("x-request-id") or response.headers.get("request-id", ""), detail)
        lowered = detail.lower()
        if status == 429:
            raise LLMError(f"{self.config.provider} rate limit reached (HTTP 429)." + (f" {detail}" if detail else ""), 429, status)
        if status in {408, 504}:
            raise LLMError(f"{self.config.provider} request timed out. Retry after checking the provider status.", 504, status)
        if status >= 500:
            raise LLMError(f"{self.config.provider} is temporarily unavailable (HTTP {status})." + (f" {detail}" if detail else ""), 503, status)
        if status in {401, 403}:
            raise LLMError(f"{self.config.provider} rejected the API key or model access (HTTP {status})." + (f" {detail}" if detail else ""), 502, status)
        if any(term in lowered for term in ("tool", "function calling", "function_call")) and any(term in lowered for term in ("support", "unsupported", "not available", "not allowed", "invalid")):
            raise LLMError(f"The selected {self.config.provider} model or endpoint rejected function tools (HTTP {status})." + (f" {detail}" if detail else ""), 422, status)
        raise LLMError(f"{self.config.provider} returned HTTP {status}" + (f": {detail}" if detail else ""), 502, status)

    async def _request(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.config.timeout) as client:
                response = await client.post(f"{self.config.base_url}/{path.lstrip('/')}", headers=self._headers(), json=payload)
            self._raise_response(response)
            data = response.json()
            logger.info("LLM request complete provider=%s model=%s latency_ms=%d usage=%s",
                        self.config.provider, self.config.model, int((time.monotonic() - started) * 1000),
                        data.get("usage") if isinstance(data, dict) else None)
            return data
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            logger.warning("LLM provider timeout provider=%s model=%s", self.config.provider, self.config.model)
            raise LLMError(f"{self.config.provider} request timed out.", 504) from exc
        except httpx.HTTPError as exc:
            logger.warning("LLM provider network error provider=%s model=%s error_type=%s", self.config.provider, self.config.model, type(exc).__name__)
            raise LLMError(f"Could not reach {self.config.provider} (network error: {type(exc).__name__}).", 503) from exc
        except ValueError as exc:
            raise LLMError(f"{self.config.provider} returned an invalid JSON response.", 502) from exc


class OpenAICompatibleAdapter(ProviderAdapter):
    """OpenAI chat-completions wire format used by xAI and compatible APIs."""

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self._check_config()
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = await self._request("chat/completions", payload)
        return self._parse_chat_response(data)

    def _parse_chat_response(self, data: dict[str, Any]) -> dict[str, Any]:
        try:
            choice = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.config.provider} returned a response in an unsupported format.") from exc
        calls = []
        for index, call in enumerate(choice.get("tool_calls") or []):
            fn = call.get("function") or {}
            arguments = fn.get("arguments", "{}")
            if isinstance(arguments, (dict, list)):
                arguments = json.dumps(arguments, ensure_ascii=False)
            elif not isinstance(arguments, str):
                arguments = "{}"
            calls.append({"id": call.get("id") or f"{self.config.provider}_{uuid.uuid4().hex}_{index}", "name": fn.get("name", ""), "arguments": arguments})
        return {"content": choice.get("content") or "", "tool_calls": calls, "usage": data.get("usage")}


class GroqAdapter(OpenAICompatibleAdapter):
    """Groq chat-completions endpoint; models must support function calling."""

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self._check_config()
        payload: dict[str, Any] = {"model": self.config.model, "messages": messages, "temperature": 0.2, "parallel_tool_calls": False}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = await self._request("chat/completions", payload)
        return self._parse_chat_response(data)


class GeminiAdapter(OpenAICompatibleAdapter):
    """Google AI Studio's OpenAI-compatible Gemini endpoint."""

    def _headers(self) -> dict[str, str]:
        return {**super()._headers(), "x-goog-api-client": "sabdacart/1.0"}

    @staticmethod
    def _strip_additional_properties(value: Any) -> None:
        if isinstance(value, dict):
            value.pop("additionalProperties", None)
            for child in value.values():
                GeminiAdapter._strip_additional_properties(child)
        elif isinstance(value, list):
            for child in value:
                GeminiAdapter._strip_additional_properties(child)

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self._check_config()
        gemini_tools = deepcopy(tools)
        for tool in gemini_tools:
            schema = (tool.get("function") or {}).get("parameters")
            if schema is not None:
                self._strip_additional_properties(schema)

        payload: dict[str, Any] = {"model": self.config.model, "messages": messages}
        if gemini_tools:
            payload["tools"] = gemini_tools
            payload["tool_choice"] = "auto"
        data = await self._request("chat/completions", payload)
        return self._parse_chat_response(data)


class OpenRouterAdapter(OpenAICompatibleAdapter):
    """OpenRouter chat-completions endpoint for an explicitly selected model."""

    def _headers(self) -> dict[str, str]:
        headers = super()._headers()
        if os.getenv("OPENROUTER_HTTP_REFERER"):
            headers["HTTP-Referer"] = os.environ["OPENROUTER_HTTP_REFERER"]
        if os.getenv("OPENROUTER_APP_TITLE"):
            headers["X-Title"] = os.environ["OPENROUTER_APP_TITLE"]
        return headers

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        if self.config.model.strip().lower() == "openrouter/free":
            raise LLMError("Use an explicit OpenRouter model ID instead of openrouter/free; the free router chooses a model automatically.", 422)
        self._check_config()
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": 0.2,
            # Keep the selected model fixed; surface provider errors to the caller.
            "provider": {"allow_fallbacks": False, "require_parameters": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = await self._request("chat/completions", payload)
        return self._parse_chat_response(data)


class XAIAdapter(ProviderAdapter):
    """xAI-native Responses API adapter with the canonical application tool format."""

    def _responses_input(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        converted = []
        for message in messages:
            role = message.get("role")
            if role == "tool":
                converted.append({"type": "function_call_output", "call_id": message.get("tool_call_id", ""), "output": message.get("content", "")})
            elif role == "assistant" and message.get("tool_calls"):
                for call in message["tool_calls"]:
                    fn = call.get("function", {})
                    converted.append({"type": "function_call", "call_id": call.get("id", ""), "name": fn.get("name", ""), "arguments": fn.get("arguments", "{}")})
                if message.get("content"):
                    converted.append({"role": "assistant", "content": message["content"]})
            else:
                converted.append({"role": role, "content": message.get("content", "")})
        return converted

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self._check_config()
        native_tools = []
        for tool in tools:
            fn = tool.get("function", {})
            native_tools.append({"type": "function", "name": fn.get("name", ""), "description": fn.get("description", ""), "parameters": fn.get("parameters", {"type": "object", "properties": {}})})
        payload: dict[str, Any] = {"model": self.config.model, "input": self._responses_input(messages), "temperature": 0.2, "store": False, "parallel_tool_calls": False}
        if native_tools:
            payload["tools"] = native_tools
            payload["tool_choice"] = "auto"
        data = await self._request("responses", payload)
        output = data.get("output", [])
        calls = [{"id": item.get("call_id") or f"xai_{uuid.uuid4().hex}", "name": item.get("name", ""), "arguments": item.get("arguments", "{}")} for item in output if item.get("type") == "function_call"]
        content = "\n".join(part.get("text", "") for item in output if item.get("type") == "message" for part in item.get("content", []) if part.get("type") == "output_text")
        return {"content": content, "tool_calls": calls}


class AnthropicAdapter(ProviderAdapter):
    """Translate the canonical chat/tool format to Anthropic Messages API."""

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self._check_config()
        system = "\n\n".join(m["content"] for m in messages if m.get("role") == "system")
        converted = []
        for message in messages:
            role = message.get("role")
            if role == "system":
                continue
            if role == "tool":
                converted.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": message.get("tool_call_id", ""), "content": message.get("content", "")}]})
                continue
            if role == "assistant" and message.get("tool_calls"):
                content = []
                if message.get("content"):
                    content.append({"type": "text", "text": message["content"]})
                for call in message["tool_calls"]:
                    fn = call.get("function", {})
                    content.append({"type": "tool_use", "id": call.get("id", ""), "name": fn.get("name", ""), "input": __import__("json").loads(fn.get("arguments") or "{}")})
                converted.append({"role": "assistant", "content": content})
                continue
            converted.append({"role": "assistant" if role == "assistant" else "user", "content": message.get("content", "")})

        native_tools = []
        for tool in tools:
            fn = tool.get("function", {})
            native_tools.append({"name": fn.get("name", ""), "description": fn.get("description", ""), "input_schema": fn.get("parameters", {"type": "object", "properties": {}})})
        payload: dict[str, Any] = {"model": self.config.model, "max_tokens": 700, "messages": converted}
        if system:
            payload["system"] = system
        if native_tools:
            payload["tools"] = native_tools
        data = await self._request("messages", payload)
        blocks = data.get("content", [])
        import json
        calls = [{"id": b.get("id", ""), "name": b.get("name", ""), "arguments": json.dumps(b.get("input", {}))} for b in blocks if b.get("type") == "tool_use"]
        text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return {"content": text, "tool_calls": calls}


def create_provider(config: LLMConfig | None = None) -> ProviderAdapter:
    config = config or LLMConfig.from_env()
    providers = {
        "groq": GroqAdapter,
        "gemini": GeminiAdapter,
        "google": GeminiAdapter,
        "openrouter": OpenRouterAdapter,
        "xai": XAIAdapter,
        "openai": OpenAICompatibleAdapter,
        "openai-compatible": OpenAICompatibleAdapter,
        "anthropic": AnthropicAdapter,
    }
    adapter = providers.get(config.provider)
    if not adapter:
        raise LLMError(f"Unsupported LLM_PROVIDER '{config.provider}'. Supported providers: {', '.join(providers)}")
    return adapter(config)


class ProviderRouter:
    """Runtime provider selection with bounded retries and in-process cooldowns."""

    def __init__(self):
        self.automatic = os.getenv("LLM_ROUTING_MODE", "manual").strip().lower() == "automatic"
        if self.automatic:
            configured_order = os.getenv("LLM_PROVIDER_ORDER", "gemini,groq,openrouter")
            self.order = list(dict.fromkeys(name.strip().lower() for name in configured_order.split(",") if name.strip()))
        else:
            self.order = [LLMConfig.from_env().provider]
        self.max_retries = max(0, min(2, int(os.getenv("LLM_PROVIDER_RETRIES", "1"))))
        self.cooldown_seconds = max(5, min(900, int(os.getenv("LLM_PROVIDER_COOLDOWN_SECONDS", "60"))))

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        failures: list[str] = []
        now = time.monotonic()
        for name in self.order:
            config = LLMConfig.for_provider(name) if self.automatic else LLMConfig.from_env()
            state = _PROVIDER_STATE.setdefault(name, {"cooldown_until": 0.0, "reason": "", "last_status": None})
            if state["cooldown_until"] > now:
                failures.append(f"{name}: cooling down")
                logger.info("LLM provider skipped provider=%s reason=cooldown", name)
                continue
            if not config.api_key or not config.base_url or not config.model:
                failures.append(f"{name}: incomplete configuration")
                state.update({"reason": "incomplete configuration", "last_status": None})
                continue
            adapter = create_provider(config)
            for attempt in range(self.max_retries + 1):
                started = time.monotonic()
                try:
                    result = await adapter.complete(messages, tools)
                    state.update({"cooldown_until": 0.0, "reason": "", "last_status": 200})
                    logger.info("LLM provider selected provider=%s model=%s attempt=%d latency_ms=%d",
                                name, config.model, attempt + 1, int((time.monotonic() - started) * 1000))
                    return {**result, "provider": name, "model": config.model}
                except LLMError as exc:
                    upstream = exc.provider_status
                    retryable = upstream == 429 or (upstream is not None and upstream >= 500) or exc.status_code in {503, 504}
                    authentication_failure = upstream in {401, 403}
                    unsupported_tools = exc.status_code == 422 and exc.provider_status is not None
                    malformed_request = upstream is not None and 400 <= upstream < 500 and upstream not in {401, 403, 408, 429} and not unsupported_tools
                    state["last_status"] = upstream or exc.status_code
                    state["reason"] = f"HTTP {upstream}" if upstream else type(exc).__name__
                    if retryable and attempt < self.max_retries:
                        delay = min(1.0, 0.2 * (2 ** attempt))
                        logger.warning("LLM retry provider=%s model=%s attempt=%d delay_ms=%d reason=%s",
                                       name, config.model, attempt + 1, int(delay * 1000), state["reason"])
                        await asyncio.sleep(delay)
                        continue
                    if malformed_request:
                        # A 400 usually reflects this request/schema and must stay visible for diagnosis.
                        raise
                    if retryable or authentication_failure or unsupported_tools:
                        cooldown = 300 if authentication_failure else self.cooldown_seconds
                        if unsupported_tools:
                            state["reason"] = "model rejected function tools"
                        state["cooldown_until"] = time.monotonic() + cooldown
                        failures.append(f"{name}: {state['reason']}")
                        logger.warning("LLM failover provider=%s model=%s status=%s cooldown_seconds=%d",
                                       name, config.model, state["last_status"], cooldown)
                        break
                    raise
        message = "All configured language model providers are unavailable."
        if failures:
            message += " " + "; ".join(failures)
        raise LLMError(message, 503)

    def availability(self) -> dict[str, Any]:
        now = time.monotonic()
        providers = {}
        for name in self.order:
            config = LLMConfig.for_provider(name) if self.automatic else LLMConfig.from_env()
            state = _PROVIDER_STATE.get(name, {})
            remaining = max(0, int(state.get("cooldown_until", 0) - now))
            configured = bool(config.api_key and config.base_url and config.model)
            providers[name] = {"configured": configured, "available": configured and remaining == 0,
                               "cooldown_seconds": remaining, "last_status": state.get("last_status"),
                               "reason": state.get("reason", "")}
        return {"mode": "automatic" if self.automatic else "manual", "priority": self.order, "providers": providers}


def create_router() -> ProviderRouter:
    return ProviderRouter()


def provider_availability() -> dict[str, Any]:
    return ProviderRouter().availability()
