"""LiveKit audio worker. Prisma/Timbre handle media; the shared FastAPI chat
service handles conversation context, configurable LLM calls and validated tools.

Run as a separate worker: python backend/agent.py start
"""
import os
import json
import logging
from dotenv import load_dotenv
import httpx
from livekit import agents
from livekit.agents import Agent, AgentServer, AgentSession, ModelSettings, llm
from livekit.agents.llm import ChatContext
from livekit.plugins import gnani, silero

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
API_INTERNAL_URL = os.getenv("API_INTERNAL_URL", "http://127.0.0.1:8000").rstrip("/")
server = AgentServer()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("sabdacart.livekit")


class CustomNodeSchedulerLLM(llm.LLM):
    """Satisfy LiveKit's turn-scheduling guard; inference stays in llm_node."""

    def chat(self, **kwargs):
        raise RuntimeError("LiveKit's default LLM path is disabled; use SabdaCartCallAgent.llm_node.")


class SabdaCartCallAgent(Agent):
    """Custom LLM node that delegates each turn to the same API as voice chat."""

    def __init__(self, conversation_id: str, language_mode: str, participant):
        self.conversation_id = conversation_id
        self.language_mode = language_mode
        self.participant = participant
        style = "Hindi-English Hinglish" if language_mode == "hinglish" else "Telugu-English Tenglish"
        super().__init__(instructions=f"You are a friendly restaurant concierge speaking natural {style}. The shared ordering service handles every customer turn and cart update.")

    async def on_user_turn_completed(self, turn_ctx: ChatContext, new_message):
        logger.info("User turn completed conversation_id=%s transcript=%r", self.conversation_id, new_message.text_content)

    async def llm_node(self, chat_ctx: ChatContext, tools, model_settings: ModelSettings):
        logger.info("llm_node entered conversation_id=%s context_items=%d", self.conversation_id, len(chat_ctx.items))
        latest_user = next((item for item in reversed(chat_ctx.items) if str(item.role) in {"user", "ChatRole.USER"}), None)
        utterance = latest_user.text_content if latest_user else ""
        logger.info("Selected utterance conversation_id=%s utterance=%r", self.conversation_id, utterance)
        if not utterance:
            logger.warning("No user utterance found in committed chat context conversation_id=%s", self.conversation_id)
            yield "Sorry, I didn't catch that. Could you say it once more?"
            return
        try:
            logger.info("POST /api/chat conversation_id=%s", self.conversation_id)
            async with httpx.AsyncClient(timeout=55) as client:
                response = await client.post(
                    f"{API_INTERNAL_URL}/api/chat",
                    json={"message": utterance, "conversation_id": self.conversation_id, "language_mode": self.language_mode, "cart": []},
                )
            logger.info("POST /api/chat response conversation_id=%s status=%d", self.conversation_id, response.status_code)
            response.raise_for_status()
            result = response.json()
            reply = str(result.get("reply", ""))
            await self.participant.publish_data(json.dumps({"type": "assistant_turn", "user_text": utterance, **result}, ensure_ascii=False).encode("utf-8"), reliable=True)
            yield reply or "Sorry, I didn't get a response. Could you say that again?"
        except Exception:
            logger.exception("Voice turn failed conversation_id=%s", self.conversation_id)
            yield "Sorry, the order assistant is temporarily unavailable. Please try again in a moment."


@server.rtc_session()
async def spice_concierge(ctx: agents.JobContext):
    await ctx.connect()
    room_parts = ctx.room.name.split("-", 2)
    if len(room_parts) != 3 or room_parts[0] != "sabda" or room_parts[1] not in {"tenglish", "hinglish"}:
        return
    language_mode, conversation_id = room_parts[1], room_parts[2]
    stt_language = "hi-IN" if language_mode == "hinglish" else "te-IN"
    tts_voice = os.getenv("TIMBRE_VOICE_HI", "Poorvi") if language_mode == "hinglish" else os.getenv("TIMBRE_VOICE_TE", "Suhana")
    tts_language = "hi-en" if language_mode == "hinglish" else "te-IN"
    session = AgentSession(
        # LiveKit 1.8.11 skips automatic replies after the turn hook when llm is None.
        # The custom llm_node below performs the real request through /api/chat.
        llm=CustomNodeSchedulerLLM(),
        stt=gnani.STT(language=stt_language, sample_rate=16000, use_streaming=True),
        tts=gnani.TTS(voice=tts_voice, model=os.getenv("TIMBRE_MODEL", "timbre-v2.5"), language=tts_language, sample_rate=22050, synthesize_method="websocket"),
        vad=silero.VAD.load(),
        allow_interruptions=True,
    )
    @session.on("user_input_transcribed")
    def on_user_input_transcribed(event):
        logger.info(
            "User transcript conversation_id=%s is_final=%s language=%s transcript=%r",
            conversation_id,
            event.is_final,
            event.language,
            event.transcript,
        )

    @session.on("error")
    def on_session_error(event):
        error = event.error
        cause = getattr(error, "error", error)
        cause_traceback = cause.__traceback__ if isinstance(cause, BaseException) else None
        logger.error(
            "LiveKit session pipeline error conversation_id=%s source=%s recoverable=%s error=%s",
            conversation_id,
            type(event.source).__name__,
            error.recoverable,
            cause,
            exc_info=(type(cause), cause, cause_traceback) if cause_traceback else None,
        )

    await session.start(room=ctx.room, agent=SabdaCartCallAgent(conversation_id, language_mode, ctx.room.local_participant))
    greeting = "Namaste! Spice Republic mein swagat hai. Aap kya order karna chahenge?" if language_mode == "hinglish" else "Namaskaram! Spice Republic ki welcome. What would you like to order?"
    logger.info("Sending greeting conversation_id=%s text=%r", conversation_id, greeting)
    try:
        await session.say(greeting, allow_interruptions=True)
    except Exception:
        logger.exception("Greeting generation failed conversation_id=%s", conversation_id)
        raise


if __name__ == "__main__":
    agents.cli.run_app(server)
