"""Canonical tool definitions and deterministic tool execution for chat, calls and evals."""
import json
from typing import Any

from backend.business import MENU, calculate_order_total, validate_cart


def validate_tool_arguments(name: str, arguments: Any) -> tuple[bool, str]:
    """Validate an LLM tool payload against the exact canonical schema before dispatch."""
    definitions = {tool["function"]["name"]: tool["function"]["parameters"] for tool in ORDER_TOOLS}
    schema = definitions.get(name)
    if schema is None:
        return False, "Tool is not registered."

    def check(value: Any, rule: dict[str, Any], path: str) -> str | None:
        kind = rule.get("type")
        if kind == "object":
            if not isinstance(value, dict):
                return f"{path} must be an object."
            for required in rule.get("required", []):
                if required not in value:
                    return f"{path}.{required} is required."
            properties = rule.get("properties", {})
            if rule.get("additionalProperties") is False:
                extra = set(value) - set(properties)
                if extra:
                    return f"{path} has unrecognized field(s): {', '.join(sorted(extra))}."
            for key, child in value.items():
                if key in properties:
                    error = check(child, properties[key], f"{path}.{key}")
                    if error:
                        return error
        elif kind == "array":
            if not isinstance(value, list):
                return f"{path} must be an array."
            if "items" in rule:
                for index, child in enumerate(value):
                    error = check(child, rule["items"], f"{path}[{index}]")
                    if error:
                        return error
        elif kind == "string":
            if not isinstance(value, str):
                return f"{path} must be a string."
            if len(value) < rule.get("minLength", 0) or len(value) > rule.get("maxLength", 10**9):
                return f"{path} has an invalid length."
            if "enum" in rule and value not in rule["enum"]:
                return f"{path} is not a valid menu item."
        elif kind == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                return f"{path} must be an integer."
            if value < rule.get("minimum", value) or value > rule.get("maximum", value):
                return f"{path} is outside the allowed range."
        return None

    if not isinstance(arguments, dict):
        return False, "Tool arguments must be a JSON object."
    error = check(arguments, schema, "arguments")
    return (error is None, error or "")


def execute_tool_call_once(call_id: str, name: str, raw_arguments: Any, cart: list[dict[str, Any]], executed: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]], bool, str]:
    """Validate and dispatch one registered tool at most once per chat request."""
    try:
        fingerprint = f"{name}:{raw_arguments if isinstance(raw_arguments, str) else json.dumps(raw_arguments, sort_keys=True, ensure_ascii=False)}"
    except (TypeError, ValueError):
        fingerprint = f"{name}:<invalid>"
    if call_id in executed:
        previous = executed[call_id]
        if previous["fingerprint"] != fingerprint:
            return {"ok": False, "message": "Conflicting tool calls reused the same call ID."}, cart, False, "invalid"
        return previous["result"], cart, False, "duplicate"
    registered = {tool["function"]["name"] for tool in ORDER_TOOLS}
    if name not in registered:
        result = {"ok": False, "message": f"Tool '{name or 'unknown'}' is not registered. Use only the tools provided."}
        executed[call_id] = {"fingerprint": fingerprint, "result": result}
        return result, cart, False, "unknown"
    try:
        arguments = json.loads(raw_arguments or "{}") if isinstance(raw_arguments, str) else raw_arguments
    except (json.JSONDecodeError, TypeError):
        arguments = None
    valid, reason = validate_tool_arguments(name, arguments)
    if not valid:
        result = {"ok": False, "message": f"Invalid arguments for {name}: {reason}"}
        executed[call_id] = {"fingerprint": fingerprint, "result": result}
        return result, cart, False, "invalid"
    result, cart, checkout = execute_order_tool(name, arguments, cart)
    executed[call_id] = {"fingerprint": fingerprint, "result": result}
    return result, cart, checkout, "executed"

ORDER_TOOLS = [
    {"type": "function", "function": {
        "name": "update_cart",
        "description": "Replace the basket with this complete, intended basket after a clear add/remove/change request. Do not guess ambiguous items. A unit_notes entry applies only to that unit; notes apply to all units.",
        "parameters": {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string", "enum": [item["id"] for item in MENU]}, "qty": {"type": "integer", "minimum": 0, "maximum": 20}, "notes": {"type": "array", "items": {"type": "string"}}, "unit_notes": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}}, "required": ["id", "qty"], "additionalProperties": False}}}, "required": ["items"], "additionalProperties": False}
    }},
    {"type": "function", "function": {
        "name": "get_order_summary", "description": "Get the exact server-calculated subtotal, promotion, discount, and payable total for the current basket.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False}
    }},
    {"type": "function", "function": {
        "name": "request_checkout", "description": "Open the checkout only after the customer explicitly confirms the read-back, or explicitly asks to proceed/place the order. Never call this to confirm for the customer.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False}
    }},
    {"type": "function", "function": {
        "name": "update_clarify", "description": "Ask the customer a concise clarification when an item, quantity, or customization is ambiguous. Do not change the basket.",
        "parameters": {"type": "object", "properties": {"question": {"type": "string", "minLength": 1, "maxLength": 500}}, "required": ["question"], "additionalProperties": False}
    }},
]


def execute_order_tool(name: str, arguments: dict[str, Any], cart: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    if name == "update_cart":
        new_cart = validate_cart(arguments.get("items", []))
        return {"ok": True, "summary": calculate_order_total(new_cart)}, new_cart, False
    if name == "get_order_summary":
        return {"ok": True, "summary": calculate_order_total(cart)}, cart, False
    if name == "request_checkout":
        if not cart:
            return {"ok": False, "message": "The basket is empty. Ask what they want to order."}, cart, False
        return {"ok": True, "message": "Checkout can open now. Read back the exact server summary first."}, cart, True
    if name == "update_clarify":
        question = str(arguments.get("question", "")).strip()[:500]
        if not question:
            return {"ok": False, "message": "A clarification question is required."}, cart, False
        return {"ok": True, "question": question}, cart, False
    return {"ok": False, "message": "Unknown tool."}, cart, False
