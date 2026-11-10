# SabdaCart — voice-first ordering for Spice Republic

SabdaCart is a bilingual restaurant concierge demo for Spice Republic in Visakhapatnam. Customers can browse a Telugu/English menu, order by text or voice, ask menu and offer questions, add item-specific preparation notes, review a server-calculated quote, simulate payment, and print, download, or share a ticket-style receipt.

## Architecture

- **React + Vite**: menu, conversation, synchronized basket, checkout, and receipt.
- **FastAPI**: canonical menu, conversation history, tool execution, cart validation, promotions, pricing, payment simulation, and order persistence.
- **Prisma v3.0**: short voice-chat clips through Gnani Vachana REST; the LiveKit worker uses streaming STT.
- **Timbre v2.5**: speech replies in the selected language mode.
- **LLM provider layer**: Groq is the initial default. The UI and order tools are independent of the model provider.
- **LiveKit Agents**: transports live browser audio; the worker delegates every recognized turn to the same `/api/chat` endpoint as voice chat. Conversation ID and basket state are shared.
- **SQLite by default**, or MongoDB Atlas if `MONGODB_URI` is configured.

### LLM providers

The default is Groq with `qwen/qwen3.8-27b`. Gemini uses Google AI Studio's OpenAI-compatible endpoint, while Groq and OpenRouter use their OpenAI-compatible chat-completions APIs. xAI/Grok uses its own Responses adapter; Anthropic has its Messages adapter. Every provider receives the same persisted conversation history and canonical ordering tools, and all tool execution and cart validation remain in this backend.

Use provider-specific variables on the server. Copy the desired values from [.env.example](.env.example) into your deployment settings; do not put keys in the frontend. Set `LLM_ROUTING_MODE=automatic` and `LLM_PROVIDER_ORDER=gemini,groq,openrouter` to route at runtime. The router uses only this configured list, so paid providers are never selected unless explicitly added.

```env
LLM_PROVIDER=groq
LLM_ROUTING_MODE=automatic
LLM_PROVIDER_ORDER=gemini,groq,openrouter
LLM_PROVIDER_RETRIES=1
LLM_PROVIDER_COOLDOWN_SECONDS=60
GROQ_API_KEY=your-server-side-key
LLM_MODEL_GROQ=qwen/qwen3.8-27b
LLM_BASE_URL_GROQ=https://api.groq.com/openai/v1
LLM_TIMEOUT_SECONDS=45
```

Automatic mode checks configured providers in priority order, retries transient 429/5xx/network failures once with a short bounded backoff, and skips providers during cooldown after availability or authentication failures. A 400 is returned with sanitized upstream detail and is not blindly retried, since it generally indicates an invalid request or tool schema. If all candidates are unavailable, `/api/chat` returns a clear 503. Omitting `LLM_ROUTING_MODE` preserves the legacy single-provider behavior controlled by `LLM_PROVIDER`; set it to `manual` to force that mode explicitly.

| Provider | API key | Model variable | Default model | API endpoint |
|---|---|---|---|---|
| Groq (default) | `GROQ_API_KEY` | `LLM_MODEL_GROQ` | `qwen/qwen3.8-27b` | `https://api.groq.com/openai/v1` |
| Gemini / AI Studio | `GEMINI_API_KEY` | `LLM_MODEL_GEMINI` | `gemini-3.8-flash` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| OpenRouter | `OPENROUTER_API_KEY` | `LLM_MODEL_OPENROUTER` | `qwen/qwen3.8-27b:free` | `https://openrouter.ai/api/v1` |

Provider-specific `LLM_API_KEY_<PROVIDER>`, `LLM_MODEL_<PROVIDER>`, and `LLM_BASE_URL_<PROVIDER>` variables take priority. Conventional keys above also work. Generic `LLM_API_KEY` is a fallback; generic `LLM_MODEL` and `LLM_BASE_URL` are used only when the selected provider has no built-in default. OpenRouter requests set `provider.allow_fallbacks=false` and require tool-capable endpoints. The app rejects OpenRouter's `openrouter/free` auto-router; keep an explicit model suffix such as `:free` for a free model. Free tiers are rate-limited.

Google AI Studio's free tier is available for supported Gemini models, but Google says free-tier content may be used to improve its products. Avoid sending sensitive personal information in conversations when using that tier. Review the current [Gemini pricing and data-use terms](https://ai.google.dev/gemini-api/docs/pricing) before deployment.

Optional paid providers remain available, but are excluded from the default automatic priority. In manual mode set `LLM_PROVIDER=xai`, `openai`, or `anthropic`, or explicitly add a paid provider to `LLM_PROVIDER_ORDER` to authorize its use. Configure its provider-specific key, model, and endpoint. xAI uses its Responses API; OpenAI and Anthropic have their own adapters. See [xAI Responses](https://docs.x.ai/developers/rest-api-reference/inference/responses), [Gemini OpenAI compatibility and function calling](https://ai.google.dev/gemini-api/docs/openai), [Groq tool use](https://console.groq.com/docs/tool-use/overview), and [OpenRouter API](https://openrouter.ai/docs/quickstart).

Provider errors and failover decisions are logged with provider/model, status, request ID when available, latency and usage; API keys and conversation text are not logged. Tool calls are restricted to canonical registered names, validated against the matching schema, and deduplicated by call ID during each chat request. Gemini schema adjustments operate on a deep copy. Groq requests disable parallel tool calls to reduce name/registration validation failures. Do not put any provider API key in frontend code.

The same canonical ordering tools are passed through the provider adapters:

- `update_cart`: validate item IDs, availability, quantities, and unit-specific notes.
- `get_order_summary`: calculate exact subtotal, promotions, discounts, and total on the server.
- `request_checkout`: open checkout only after the customer explicitly confirms.
- `update_clarify`: return one short clarification prompt without changing the basket.

## Language modes

Choose **Tenglish** (Telugu + English) or **Hinglish** (Hindi + English). The selected mode controls Prisma language hints, the assistant's response style, and Timbre language. The same conversation ID is used by text, voice chat, and LiveKit calls.

## Ordering and billing behavior

- The server's menu and pricing are canonical. Browser and model-supplied prices are ignored when quoting and placing an order.
- Orders store individual preparation notes and unit-specific notes, so “two biryanis, one regular and one extra spicy” can remain distinct.
- Default promotions are ₹75 off at ₹699 and ₹150 off at ₹999. `PROMOTIONS_JSON` can configure fixed, percent, and free-item offers. Promotions do not stack; the best eligible bracket is selected.
- The payment screen is simulated. The backend records `payment_status=demo_paid` only when the customer presses the demo payment button.
- The ticket is generated from the saved order response. Download receipt creates a standalone HTML receipt; Print / Save PDF opens the browser print dialog, where the customer can choose Save as PDF.
- WhatsApp uses the official `https://wa.me/` click-to-chat link. The bill is prefilled and the customer presses Send; the app does not claim to send it automatically.

## Run locally on Windows

Requirements: Node.js 20+ and Python 3.11+.

1. Keep your `.env` private. Set Gnani, the selected LLM provider, and LiveKit variables in the backend environment. Do not paste credentials into chat or commit `.env`.
2. In the project folder, install frontend dependencies and start Vite:

   ```powershell
   npm install
   npm run dev
   ```

3. In another terminal, install and start FastAPI:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r backend/requirements.txt
   uvicorn backend.main:app --reload --port 8000
   ```

4. To enable the LiveKit conversational call, install its worker dependencies and run another terminal:

   ```powershell
   pip install -r backend/agent-requirements.txt
   python backend/agent.py dev
   ```

Vite proxies `/api` to FastAPI on port 8000. The worker uses `API_INTERNAL_URL` to reach FastAPI; locally it defaults to `http://127.0.0.1:8000`.

## Environment variables

See [.env.example](.env.example). Main settings:

- `GNANI_API_KEY`, `PRISMA_MODEL`, `TIMBRE_MODEL`, `TIMBRE_VOICE_TE`, `TIMBRE_VOICE_HI`
- `LLM_PROVIDER`, `LLM_ROUTING_MODE`, `LLM_PROVIDER_ORDER`, provider-specific `LLM_MODEL_*`, `LLM_BASE_URL_*`, and provider keys, `LLM_TIMEOUT_SECONDS`, `LLM_PROVIDER_RETRIES`, `LLM_PROVIDER_COOLDOWN_SECONDS`
- Optional `LLM_DIAGNOSTICS_TOKEN` protects `GET /api/internal/llm/providers`; send it as a Bearer token. This endpoint reports configuration and cooldown state only.
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `API_INTERNAL_URL` when the LiveKit worker runs in a separate host/container
- Optional `PROMOTIONS_JSON`, `MONGODB_URI`, and `MONGODB_DATABASE`

This project no longer reads model-provider credentials from Hugging Face. Any old unused variables left in a local `.env` are ignored by the code; the existing `.env` file is intentionally left untouched.

## Deployment

The Dockerfile builds the React app and API together. Set the private environment variables on the hosting platform. For LiveKit, run two services from the image:

- API service: default Docker command, `uvicorn backend.main:app --host 0.0.0.0 --port 8000`.
- Agent service: command `python backend/agent.py start` and `API_INTERNAL_URL` pointed at the API service's private URL.

Use MongoDB Atlas or a persistent volume for durable order storage if the app host has an ephemeral filesystem. A free container host may sleep or have limited usage, so check its current limits before a public demo. Browser microphone and LiveKit require HTTPS when deployed.

LiveKit's included telephony number, where offered, is US-only. Judges in India should use the web app's browser voice call; no SIM or telephone number is involved.

## Multilingual model evaluation

`backend/evaluation_cases.json` contains Tenglish and Hinglish examples, including Telugu/Hindi scripts, transliteration, item notes, and unit-specific customization. The offline contract tests run without API keys:

```powershell
python -m unittest discover -s tests -v
```

To compare actual models, configure the matching provider keys and run the same cases through each provider. Provider/model pairs can include an endpoint override:

```powershell
python -m backend.evaluate_models --models "groq:qwen/qwen3.8-27b,gemini:gemini-3.8-flash,openrouter:qwen/qwen3.8-27b:free"
```

The command writes a per-case JSON report. Its checks cover expected item IDs, quantities, and customization terms; review the transcripts and adjust the cases as menu phrasing evolves. The evaluation endpoint uses the same canonical tool schema as the live ordering flow.

## API routes

- `GET /api/menu` — canonical menu and promotions
- `POST /api/quote` — validated cart and exact pricing
- `POST /api/transcribe` — Prisma audio upload with selected language mode
- `POST /api/tts` — Timbre speech response
- `POST /api/chat` — persistent conversation and provider-neutral order tools
- `POST /api/livekit/token` — short-lived, room-scoped browser token
- `POST /api/orders` — validated demo settlement and saved order
- `GET /api/orders/{order_id}` — saved receipt data
- `GET /api/health` — integration configuration status, without secrets

Use synthetic names and phone numbers in public screenshots and demos. Do not record real customer calls or personal data.
