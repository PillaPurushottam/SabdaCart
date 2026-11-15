import base64
import httpx
import hmac
import json
import logging
import os
import re
import sqlite3
import uuid
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from contextlib import contextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.business import MENU, calculate_order_total, get_promotions, validate_cart
from backend.llm import LLMConfig, LLMError, create_router, provider_availability
from backend.tools import ORDER_TOOLS, execute_tool_call_once
from backend.parser import parse_order

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DB_PATH = os.getenv("SQLITE_PATH", str(ROOT / "orders.db"))
app = FastAPI(title="SabdaCart Voice Ordering", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://sabdacart-frontend.onrender.com"
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
logger = logging.getLogger("sabdacart.api")
MONGO_CLIENT = None

def mongo_collection(name: str = "orders"):
    global MONGO_CLIENT
    uri = os.getenv("MONGODB_URI")
    if not uri:
        return None
    if MONGO_CLIENT is None:
        from pymongo import MongoClient
        MONGO_CLIENT = MongoClient(uri, serverSelectionTimeoutMS=5000)
    return MONGO_CLIENT[os.getenv("MONGODB_DATABASE", "sabda_cart")][name]


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    if os.getenv("MONGODB_URI"):
        return
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, customer_name TEXT, phone TEXT NOT NULL,
            items_json TEXT NOT NULL, subtotal INTEGER NOT NULL, discount INTEGER NOT NULL,
            total INTEGER NOT NULL, payment_method TEXT NOT NULL, payment_status TEXT NOT NULL,
            order_status TEXT NOT NULL, promotion_json TEXT, free_items_json TEXT, notes TEXT
        )""")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(orders)")}
        for column, declaration in {
            "payment_status": "TEXT NOT NULL DEFAULT 'demo_pending'",
            "order_status": "TEXT NOT NULL DEFAULT 'confirmed'",
            "promotion_json": "TEXT",
            "free_items_json": "TEXT",
        }.items():
            if column not in columns:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {column} {declaration}")
        conn.execute("""CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY, history_json TEXT NOT NULL, cart_json TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")


init_db()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1800)
    conversation_id: str = Field(min_length=1, max_length=100)
    language_mode: str = "tenglish"
    cart: list[dict[str, Any]] = Field(default_factory=list)


class QuoteRequest(BaseModel):
    items: list[dict[str, Any]] = Field(default_factory=list)


class OrderRequest(BaseModel):
    customer_name: str = Field(default="Guest", max_length=100)
    phone: str = Field(min_length=7, max_length=20)
    items: list[dict[str, Any]]
    payment_method: Literal["Demo UPI"] = "Demo UPI"


class LiveKitTokenRequest(BaseModel):
    name: str = "Guest"
    language_mode: str = "tenglish"
    conversation_id: str = Field(min_length=8, max_length=80)


def language_name(mode: str) -> str:
    return "Hinglish (Hindi-English code-switching)" if mode.lower() == "hinglish" else "Tenglish (Telugu-English code-switching)"


def language_code(mode: str) -> str:
    return "hi-IN" if mode.lower() == "hinglish" else "te-IN"


def conversation_collection():
    return mongo_collection("conversations")


def load_conversation(conversation_id: str):
    collection = conversation_collection()
    if collection is not None:
        doc = collection.find_one({"id": conversation_id}, {"_id": 0})
        return (doc or {}).get("history", []), (doc or {}).get("cart", [])
    with db() as conn:
        row = conn.execute("SELECT history_json, cart_json FROM conversations WHERE id=?", (conversation_id,)).fetchone()
    if not row:
        return [], []
    return json.loads(row["history_json"]), json.loads(row["cart_json"])


def save_conversation(conversation_id: str, history: list[dict], cart: list[dict]):
    record = {"id": conversation_id, "history": history[-32:], "cart": cart, "updated_at": datetime.now(timezone.utc).isoformat()}
    collection = conversation_collection()
    if collection is not None:
        collection.replace_one({"id": conversation_id}, record, upsert=True)
        return
    with db() as conn:
        conn.execute("INSERT INTO conversations VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET history_json=excluded.history_json, cart_json=excluded.cart_json, updated_at=excluded.updated_at", (conversation_id, json.dumps(record["history"], ensure_ascii=False), json.dumps(cart, ensure_ascii=False), record["updated_at"]))


def system_prompt(mode: str, cart: list[dict]) -> str:
    summary = calculate_order_total(cart)
    menu_data = [{k: item[k] for k in ("id", "name", "name_te", "name_hi", "description", "price", "category", "available", "vegetarian")} for item in MENU]
    next_promo = summary["next_promotion"]
    promo_hint = f"The next promotion is {next_promo['label']} at ₹{next_promo['threshold']}; the backend says ₹{summary['amount_to_next']} remaining." if next_promo else "All configured subtotal promotions are currently unlocked."
    return f"""You are SabdaCart's friendly restaurant concierge for Spice Republic in Visakhapatnam. Speak in {language_name(mode)} and naturally follow the customer's code-switching and dialect. Keep spoken answers concise, warm, and conversational. Menu data (the only source of dishes, availability and prices): {json.dumps(menu_data, ensure_ascii=False)}. Current validated basket and exact pricing from the backend: {json.dumps(summary, ensure_ascii=False)}. {promo_hint}

Use update_cart only when the customer's intent and quantities are clear. Call update_clarify with one concise question when an item, quantity, or customization is ambiguous; do not change the basket until clarified. Preserve item customizations and attach them to the correct item; use unit_notes when different units have different preparations. Do not invent menu items, prices, discounts, taxes, or availability. For prices, basket totals, eligibility and thresholds, call get_order_summary and use its returned values exactly. Offer relevant additions sparingly, at most once after the customer finishes choosing or asks about offers/totals; respect a decline. Read the complete basket and backend total back and ask whether to proceed. Call request_checkout only on an explicit customer confirmation or request to proceed. Never claim an order or payment is complete; payment is a demo interaction in the checkout. Do not ask again for details already present in this conversation."""


@app.get("/api/health")
def health():
    config = LLMConfig.from_env()
    return {"ok": True, "storage": "MongoDB Atlas" if os.getenv("MONGODB_URI") else "SQLite", "llm": {"provider": config.provider, "model": config.model, "configured": bool(config.api_key and config.base_url)}, "models": {"prisma": bool(os.getenv("GNANI_API_KEY")), "timbre": bool(os.getenv("GNANI_API_KEY")), "livekit": bool(os.getenv("LIVEKIT_URL") and os.getenv("LIVEKIT_API_KEY") and os.getenv("LIVEKIT_API_SECRET"))}}


@app.get("/api/internal/llm/providers")
def llm_provider_diagnostics(authorization: str | None = Header(default=None)):
    expected = os.getenv("LLM_DIAGNOSTICS_TOKEN", "")
    supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
    if not expected or not hmac.compare_digest(supplied, expected):
        raise HTTPException(404, "Not found.")
    return provider_availability()


@app.get("/api/menu")
def menu():
    return {"items": MENU, "promotions": get_promotions()}


@app.post("/api/quote")
def quote(req: QuoteRequest):
    return calculate_order_total(req.items)


@app.post("/api/transcribe")
async def transcribe(audio_file: UploadFile = File(...), language_mode: str = "tenglish"):
    key = os.getenv("GNANI_API_KEY")
    if not key:
        raise HTTPException(503, "Add GNANI_API_KEY on the server to enable Prisma speech recognition.")
    content = await audio_file.read()
    if len(content) > 12_000_000:
        raise HTTPException(413, "Audio clip is too large. Try a shorter order.")
    mode = "hinglish" if language_mode.lower() == "hinglish" else "tenglish"
    languages = "hi-IN,en-IN" if mode == "hinglish" else "te-IN,en-IN"
    async with httpx.AsyncClient(timeout=60) as client:
        res = await client.post("https://api.vachana.ai/stt/v3", headers={"X-API-Key-ID": key}, files={"audio_file": (audio_file.filename or "order.wav", content, audio_file.content_type or "audio/wav")}, data={"model": os.getenv("PRISMA_MODEL", "prisma-v3.0"), "language_code": languages, "format": "codemix", "topic": "Restaurant food order, menu items, customer customizations and delivery details"})
    if res.status_code >= 400:
        raise HTTPException(502, f"Prisma transcription failed ({res.status_code}).")
    data = res.json()
    return {"transcript": data.get("transcript", ""), "language": data.get("detected_language_code"), "model": data.get("model", os.getenv("PRISMA_MODEL", "prisma-v3.0"))}


@app.post("/api/tts")
async def tts(body: dict):
    key = os.getenv("GNANI_API_KEY")
    if not key:
        raise HTTPException(503, "Add GNANI_API_KEY on the server to enable Timbre voice replies.")
    lang = language_code(str(body.get("language_mode", "tenglish")))
    payload = {"text": str(body.get("text", ""))[:1200], "voice": os.getenv("TIMBRE_VOICE_TE", "Sravani") if lang == "te-IN" else os.getenv("TIMBRE_VOICE_HI", "Kaveri"), "model": os.getenv("TIMBRE_MODEL", "timbre-v2.5"), "language": lang, "audio_config": {"sample_rate": 24000, "num_channels": 1, "sample_width": 2, "encoding": "linear_pcm", "container": "wav"}}
    async with httpx.AsyncClient(timeout=60) as client:
        res = await client.post("https://api.vachana.ai/api/v1/tts/inference", headers={"X-API-Key-ID": key}, json=payload)
    if res.status_code >= 400:
        raise HTTPException(502, f"Timbre speech generation failed ({res.status_code}).")
    return {"audio": base64.b64encode(res.content).decode(), "content_type": res.headers.get("content-type", "audio/wav")}


@app.post("/api/chat")
async def chat(req: ChatRequest):
    mode = req.language_mode.lower()
    if mode not in {"tenglish", "hinglish"}:
        raise HTTPException(422, "language_mode must be 'tenglish' or 'hinglish'.")
    try:
        history, stored_cart = load_conversation(req.conversation_id)
        cart = validate_cart(req.cart) if req.cart else stored_cart
        parsed = parse_order(req.message, cart, history)
        if parsed is not None:
            cart, reply = parsed
            history = [*history, {"role": "user", "content": req.message}, {"role": "assistant", "content": reply}][-30:]
            save_conversation(req.conversation_id, history, cart)
            return {"reply": reply, "order": calculate_order_total(cart), "should_checkout": False,
                    "conversation_id": req.conversation_id, "provider": "deterministic-parser", "model": "menu-parser"}
        messages = [{"role": "system", "content": system_prompt(mode, cart)}, *history, {"role": "user", "content": req.message}]
        provider = create_router()
        checkout = False
        executed_calls: dict[str, dict[str, Any]] = {}
        selected_provider = ""
        selected_model = ""
        for _ in range(4):
            answer = await provider.complete(messages, ORDER_TOOLS)
            selected_provider = answer.get("provider", selected_provider)
            selected_model = answer.get("model", selected_model)
            calls = answer.get("tool_calls") or []
            if not calls:
                reply = str(answer.get("content", "")).strip()
                break
            unique_calls = []
            calls_by_id = {}
            for index, call in enumerate(calls):
                call_id = str(call.get("id") or f"tool_{uuid.uuid4().hex}_{index}")
                prior = calls_by_id.get(call_id)
                if prior is not None:
                    if prior.get("name") != call.get("name") or prior.get("arguments") != call.get("arguments"):
                        raise LLMError("The assistant returned conflicting tool calls with the same ID.", 502)
                    logger.warning("Duplicate tool-call ID collapsed tool=%s", str(call.get("name", ""))[:80])
                    continue
                calls_by_id[call_id] = call
                unique_calls.append((call_id, call))
            assistant_tool_calls = [{"id": call_id, "type": "function", "function": {"name": str(call.get("name", "")), "arguments": call.get("arguments", "{}")} } for call_id, call in unique_calls]
            messages.append({"role": "assistant", "content": answer.get("content") or None, "tool_calls": assistant_tool_calls})
            for call_id, call in unique_calls:
                tool_name = str(call.get("name", ""))
                result, cart, requested, dispatch_status = execute_tool_call_once(call_id, tool_name, call.get("arguments", "{}"), cart, executed_calls)
                checkout = checkout or requested
                if dispatch_status != "executed":
                    logger.warning("LLM tool call %s tool=%s provider=%s", dispatch_status, tool_name[:80], selected_provider)
                messages.append({"role": "tool", "tool_call_id": call_id, "name": tool_name, "content": json.dumps(result, ensure_ascii=False)})
            # Commit validated cart changes and tool context before requesting the
            # next model turn, so an outage cannot discard already accepted work.
            save_conversation(req.conversation_id, messages[1:], cart)
        else:
            raise LLMError("The assistant used too many tool steps. Please rephrase the order.")
        if not reply:
            raise LLMError("The assistant returned an empty response.")
        messages.append({"role": "assistant", "content": reply})
        history = messages[1:][-30:]
        save_conversation(req.conversation_id, history, cart)
        summary = calculate_order_total(cart)
        return {"reply": reply, "order": summary, "should_checkout": checkout, "conversation_id": req.conversation_id, "provider": selected_provider, "model": selected_model}
    except LLMError as exc:
        raise HTTPException(getattr(exc, "status_code", 502), str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"Conversation service failed: {type(exc).__name__}") from exc


@app.post("/api/orders")
def create_order(req: OrderRequest):
    if not re.fullmatch(r"\+?[0-9 ()-]{7,20}", req.phone.strip()):
        raise HTTPException(400, "Enter a valid phone number.")
    summary = calculate_order_total(req.items)
    if not summary["items"]:
        raise HTTPException(400, "Add at least one valid, available menu item before placing an order.")
    order_id = "SR-" + uuid.uuid4().hex[:16].upper()
    created = datetime.now(timezone.utc).isoformat()
    document = {"id": order_id, "restaurant": "Spice Republic", "created_at": created, "customer_name": req.customer_name or "Guest", "phone": req.phone.strip(), "items": summary["items"], "free_items": summary["free_items"], "subtotal": summary["subtotal"], "discount": summary["discount"], "promotion": summary["promotion"], "tax": summary["tax"], "total": summary["total"], "payment_method": req.payment_method, "payment_status": "demo_paid", "order_status": "confirmed", "notes": ""}
    try:
        collection = mongo_collection()
        if collection is not None:
            collection.insert_one({**document})
        else:
            with db() as conn:
                conn.execute("INSERT INTO orders (id,created_at,customer_name,phone,items_json,subtotal,discount,total,payment_method,payment_status,order_status,promotion_json,free_items_json,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (order_id, created, document["customer_name"], document["phone"], json.dumps(document["items"], ensure_ascii=False), document["subtotal"], document["discount"], document["total"], document["payment_method"], document["payment_status"], document["order_status"], json.dumps(document["promotion"]), json.dumps(document["free_items"], ensure_ascii=False), ""))
    except Exception as exc:
        raise HTTPException(503, "Order storage is unavailable. Check MONGODB_URI or SQLite storage settings.") from exc
    return {"order_id": order_id, **document}


@app.get("/api/orders/{order_id}")
def get_order(order_id: str):
    try:
        collection = mongo_collection()
        if collection is not None:
            row = collection.find_one({"id": order_id}, {"_id": 0})
        else:
            with db() as conn:
                row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            if row:
                row = dict(row)
                row["items"] = json.loads(row.pop("items_json"))
                row["promotion"] = json.loads(row.pop("promotion_json") or "null")
                row["free_items"] = json.loads(row.pop("free_items_json") or "[]")
                row["tax"] = 0
    except Exception as exc:
        raise HTTPException(503, "Order storage is unavailable.") from exc
    if not row:
        raise HTTPException(404, "Order not found.")
    if isinstance(row, dict):
        row.pop("phone", None)
    return row


@app.post("/api/livekit/token")
async def livekit_token(body: LiveKitTokenRequest):
    try:
        from livekit import api as livekit_api
    except ImportError as exc:
        raise HTTPException(503, "Install the livekit-api backend dependency.") from exc
    url = os.getenv("LIVEKIT_URL")
    key = os.getenv("LIVEKIT_API_KEY")
    secret = os.getenv("LIVEKIT_API_SECRET")
    if not (url and key and secret):
        raise HTTPException(503, "LiveKit is not configured. Set LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET.")
    # Use a server-shaped room name; the opaque conversation ID safely joins web chat and voice call context.
    mode = body.language_mode.lower()
    if mode not in {"tenglish", "hinglish"}:
        raise HTTPException(422, "language_mode must be 'tenglish' or 'hinglish'.")
    conversation_id = re.sub(r"[^a-zA-Z0-9_-]", "", body.conversation_id)[:60]
    room = f"sabda-{mode}-{conversation_id}"
    name = str(body.name or "Guest")[:60]
    token = livekit_api.AccessToken(key, secret).with_identity(name + "-" + uuid.uuid4().hex[:6]).with_name(name).with_ttl(timedelta(minutes=10)).with_grants(livekit_api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True, can_publish_data=True)).to_jwt()
    return {"url": url, "token": token, "room": room, "conversation_id": conversation_id, "language_mode": mode}


DIST = ROOT / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def frontend(path: str):
        target = DIST / path
        return FileResponse(target if target.is_file() else DIST / "index.html")
