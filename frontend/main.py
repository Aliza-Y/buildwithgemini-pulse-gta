"""PulseGTA FastAPI Web Server & Proxy.

Operates in two modes:
1. Local Mode (default): Directly runs the ADK agent engine locally with
   persistent cross-session memory via Vertex AI Memory Bank.
2. Deployed A2A Proxy Mode: When AGENT_ENGINE_RESOURCE_NAME is set,
   proxies chat to the deployed Agent Runtime via the A2A protocol.
"""

from datetime import datetime, timezone
import os
import re
import sys
import time
import uuid
from pathlib import Path

# Ensure root project directory is on sys.path for local imports
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

import google.auth
import google.auth.transport.requests
from google.cloud import firestore
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="PulseGTA")

# Guardrails
MAX_MESSAGE_LENGTH = 1000
RATE_LIMIT_MESSAGES = 20
RATE_LIMIT_WINDOW_SECONDS = 3600  # 1 hour

_request_history: dict[str, list[float]] = {}


def check_rate_limit(key: str) -> bool:
    """Sliding-window in-memory rate limiter per key (client IP + user ID)."""
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    history = [t for t in _request_history.get(key, []) if t > cutoff]
    if len(history) >= RATE_LIMIT_MESSAGES:
        return False
    history.append(now)
    _request_history[key] = history
    return True

# Check if running in deployed A2A mode or local mode
RESOURCE = os.environ.get("AGENT_ENGINE_RESOURCE_NAME")
MEMORY_BANK_ID = os.environ.get("MEMORY_BANK_ID", "5243243573276573696")
GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "project-869223d4-d271-4096-be9")

if RESOURCE:
    # ═══════════════════════════════════════════════════════
    # DEPLOYED A2A PROXY MODE
    # ═══════════════════════════════════════════════════════
    from a2a.client import ClientConfig, ClientFactory
    from a2a.types import (
        AgentCard,
        FilePart,
        Message,
        Part,
        Role,
        TaskArtifactUpdateEvent,
        TextPart,
        TransportProtocol,
    )

    AGENT_DIRECTORY = os.environ.get("AGENT_DIRECTORY", "app")
    LOCATION = RESOURCE.split("/locations/")[1].split("/")[0]
    A2A_BASE = (
        f"https://{LOCATION}-aiplatform.googleapis.com/reasoningEngines/v1/"
        f"{RESOURCE}/api/a2a/{AGENT_DIRECTORY}"
    )
    A2A_CARD_URL = f"{A2A_BASE}/.well-known/agent-card.json"
    _A2UI_MIME = "application/json+a2ui"

    _creds, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )

    def _auth_headers() -> dict[str, str]:
        _creds.refresh(google.auth.transport.requests.Request())
        return {
            "Authorization": f"Bearer {_creds.token}",
            "Content-Type": "application/json",
        }

    _contexts: dict[str, str] = {}
    _card: AgentCard | None = None

    async def _get_card(client: httpx.AsyncClient) -> AgentCard:
        global _card
        if _card is None:
            resp = await client.get(A2A_CARD_URL)
            resp.raise_for_status()
            card = AgentCard(**resp.json())
            card.url = A2A_BASE
            _card = card
        return _card

    def _extract_parts(parts: list) -> list[dict]:
        out: list[dict] = []
        for p in parts:
            root = getattr(p, "root", p)
            if isinstance(root, TextPart) and getattr(root, "text", None):
                out.append({"kind": "text", "text": root.text})
            elif getattr(root, "data", None) is not None:
                meta = getattr(root, "metadata", None) or {}
                mime = meta.get("mimeType") if isinstance(meta, dict) else None
                if mime == _A2UI_MIME:
                    out.append({"kind": "a2ui", "data": root.data})
            elif isinstance(root, FilePart):
                uri = getattr(getattr(root, "file", None), "uri", None)
                if uri:
                    out.append({"kind": "text", "text": uri})
        return out

    @app.post("/chat")
    async def chat_deployed(req: Request):
        body = await req.json()
        message = body.get("message", "")
        user_id = body.get("user_id") or "web-user"

        if len(message) > MAX_MESSAGE_LENGTH:
            return JSONResponse(
                {"parts": [{"kind": "text", "text": f"Message exceeds the maximum allowed length of {MAX_MESSAGE_LENGTH} characters."}]},
                status_code=400,
            )

        client_ip = req.client.host if req.client else "unknown"
        rate_limit_key = f"{client_ip}_{user_id}"
        if not check_rate_limit(rate_limit_key):
            return JSONResponse(
                {"parts": [{"kind": "text", "text": f"Rate limit reached: PulseGTA is limited to {RATE_LIMIT_MESSAGES} messages per hour per visitor to conserve community resources. Please try again later."}]},
                status_code=429,
            )

        parts: list[dict] = []

        async with httpx.AsyncClient(headers=_auth_headers(), timeout=120) as client:
            card = await _get_card(client)
            factory = ClientFactory(
                ClientConfig(
                    supported_transports=[
                        TransportProtocol.jsonrpc,
                        TransportProtocol.http_json,
                    ],
                    httpx_client=client,
                )
            )
            a2a_client = factory.create(card)

            msg = Message(
                message_id=str(uuid.uuid4()),
                role=Role.user,
                parts=[Part(root=TextPart(text=message))],
                context_id=_contexts.get(user_id),
                metadata={"user_id": user_id},
            )

            last_task = None
            got_artifact_update = False
            async for event in a2a_client.send_message(msg):
                if not isinstance(event, tuple):
                    continue
                task, update = event
                if task is not None:
                    last_task = task
                    if getattr(task, "context_id", None):
                        _contexts[user_id] = task.context_id
                if isinstance(update, TaskArtifactUpdateEvent):
                    got_artifact_update = True
                    parts.extend(_extract_parts(update.artifact.parts))

            if not got_artifact_update and last_task is not None:
                for artifact in getattr(last_task, "artifacts", None) or []:
                    parts.extend(_extract_parts(artifact.parts))

        if not parts:
            parts = [{"kind": "text", "text": "(The agent didn't return a reply.)"}]
        return JSONResponse({"parts": parts})

else:
    # ═══════════════════════════════════════════════════════
    # LOCAL MODE (ADK Runner + Vertex AI Memory Bank)
    # ═══════════════════════════════════════════════════════
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.adk.memory import VertexAiMemoryBankService
    from google.genai import types
    from app.agent import root_agent

    print("[PulseGTA] Initializing in Local Engine mode...")
    _session_service = InMemorySessionService()
    try:
        _memory_service = VertexAiMemoryBankService(
            project=GCP_PROJECT,
            location="us-central1",
            agent_engine_id=MEMORY_BANK_ID,
        )
        print(f"[PulseGTA] Memory Bank connected (ID: {MEMORY_BANK_ID})")
    except Exception as e:
        print(f"[PulseGTA] Warning: Memory Bank init failed: {e}. Falling back to standard mode.")
        _memory_service = None

    _runner = Runner(
        agent=root_agent,
        session_service=_session_service,
        memory_service=_memory_service,
        app_name="pulse_gta",
    )
    _user_sessions: dict[str, str] = {}

    @app.post("/chat")
    async def chat_local(req: Request):
        body = await req.json()
        message = body.get("message", "")
        user_id = body.get("user_id") or "web-user"

        if len(message) > MAX_MESSAGE_LENGTH:
            return JSONResponse(
                {"parts": [{"kind": "text", "text": f"Message exceeds the maximum allowed length of {MAX_MESSAGE_LENGTH} characters."}]},
                status_code=400,
            )

        client_ip = req.client.host if req.client else "unknown"
        rate_limit_key = f"{client_ip}_{user_id}"
        if not check_rate_limit(rate_limit_key):
            return JSONResponse(
                {"parts": [{"kind": "text", "text": f"Rate limit reached: PulseGTA is limited to {RATE_LIMIT_MESSAGES} messages per hour per visitor to conserve community resources. Please try again later."}]},
                status_code=429,
            )

        if user_id not in _user_sessions:
            sess = await _session_service.create_session(
                app_name="pulse_gta",
                user_id=user_id,
            )
            _user_sessions[user_id] = sess.id

        session_id = _user_sessions[user_id]
        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=message)],
        )

        accumulated_text = ""
        try:
            async for event in _runner.run_async(
                session_id=session_id,
                user_id=user_id,
                new_message=content,
            ):
                if event.content and event.content.parts:
                    for p in event.content.parts:
                        if p.text:
                            accumulated_text += p.text
        except Exception as e:
            accumulated_text = f"Error during agent turn: {e}"

        if not accumulated_text:
            accumulated_text = "(The agent didn't return a reply.)"

        return JSONResponse({"parts": [{"kind": "text", "text": accumulated_text}]})


@app.exception_handler(Exception)
async def _json_errors(request: Request, exc: Exception):
    return JSONResponse(
        status_code=200,
        content={"parts": [{"kind": "text", "text": f"Error: {type(exc).__name__}: {exc}"}]},
    )


# ═══════════════════════════════════════════════════════
# DIRECT FIRESTORE SAVED EVENTS API
# ═══════════════════════════════════════════════════════
_firestore_client: firestore.Client | None = None

def get_firestore_client() -> firestore.Client:
    global _firestore_client
    if _firestore_client is None:
        creds, _ = google.auth.default(
            scopes=[
                "https://www.googleapis.com/auth/datastore",
                "https://www.googleapis.com/auth/cloud-platform",
            ]
        )
        _firestore_client = firestore.Client(project=GCP_PROJECT, credentials=creds)
    return _firestore_client


USER_ID_REGEX = re.compile(r"^[a-zA-Z0-9_\-]{3,64}$")


class SaveEventRequest(BaseModel):
    user_id: str = Field(..., max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    start: str = Field(..., min_length=1, max_length=50)
    url: str = Field(..., min_length=1, max_length=1000)
    source: str = Field(..., min_length=1, max_length=50)
    venue: str = Field("", max_length=200)
    address: str = Field("", max_length=200)
    price: str = Field("price not listed", max_length=100)
    notes: str = Field("", max_length=500)

    @field_validator("user_id")
    @classmethod
    def validate_user_id(cls, v: str) -> str:
        v_strip = v.strip()
        if not USER_ID_REGEX.match(v_strip):
            raise ValueError("Invalid user_id format. Must be 3-64 alphanumeric characters, underscores, or hyphens.")
        return v_strip

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        v_strip = v.strip()
        if not (v_strip.startswith("http://") or v_strip.startswith("https://")):
            raise ValueError("URL must start with http:// or https://")
        return v_strip

    @field_validator("title", "start", "source")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        v_strip = v.strip()
        if not v_strip:
            raise ValueError("Field cannot be empty or whitespace only.")
        return v_strip


@app.get("/api/saved")
async def list_saved_endpoint(req: Request, user_id: str = ""):
    resolved_user_id = user_id or req.headers.get("x-user-id", "").strip()
    if not resolved_user_id or not USER_ID_REGEX.match(resolved_user_id):
        return JSONResponse(
            status_code=400,
            content={"error": "Valid user_id query parameter or X-User-ID header required."},
        )

    client_ip = req.client.host if req.client else "unknown"
    rate_limit_key = f"{client_ip}_{resolved_user_id}"
    if not check_rate_limit(rate_limit_key):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Please try again later."},
        )

    try:
        db = get_firestore_client()
        docs = db.collection("saved_events").where("user_id", "==", resolved_user_id).stream()
        saved = []
        for d in docs:
            item = d.to_dict()
            item["id"] = d.id
            saved.append(item)
        saved.sort(key=lambda x: x.get("start", ""))
        return JSONResponse(status_code=200, content={"events": saved, "count": len(saved)})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Failed to retrieve saved events: {e}"})


@app.post("/api/saved")
async def save_event_endpoint(req: Request, payload: SaveEventRequest):
    client_ip = req.client.host if req.client else "unknown"
    rate_limit_key = f"{client_ip}_{payload.user_id}"
    if not check_rate_limit(rate_limit_key):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Please try again later."},
        )

    try:
        db = get_firestore_client()
        event_slug = "".join(c for c in payload.title.lower() if c.isalnum() or c == " ").replace(" ", "-")[:40]
        date_clean = payload.start[:10].replace("-", "") if len(payload.start) >= 10 else "date"
        doc_id = f"{payload.user_id}_{date_clean}_{event_slug}"

        now_iso = datetime.now(timezone.utc).isoformat()
        data = {
            "user_id": payload.user_id,
            "title": payload.title,
            "start": payload.start,
            "venue": payload.venue,
            "address": payload.address,
            "url": payload.url,
            "price": payload.price,
            "source": payload.source,
            "notes": payload.notes,
            "saved_at": now_iso,
        }
        db.collection("saved_events").document(doc_id).set(data)
        data["id"] = doc_id
        return JSONResponse(status_code=200, content={"status": "success", "event": data})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Failed to save event: {e}"})


@app.delete("/api/saved/{event_id}")
async def delete_saved_endpoint(req: Request, event_id: str, user_id: str = ""):
    resolved_user_id = user_id or req.headers.get("x-user-id", "").strip()
    if not resolved_user_id:
        try:
            body = await req.json()
            resolved_user_id = body.get("user_id", "").strip()
        except Exception:
            pass

    if not resolved_user_id or not USER_ID_REGEX.match(resolved_user_id):
        return JSONResponse(
            status_code=400,
            content={"error": "Valid user_id parameter, header, or body required."},
        )

    client_ip = req.client.host if req.client else "unknown"
    rate_limit_key = f"{client_ip}_{resolved_user_id}"
    if not check_rate_limit(rate_limit_key):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Please try again later."},
        )

    try:
        db = get_firestore_client()
        doc_ref = db.collection("saved_events").document(event_id)
        doc = doc_ref.get()
        if not doc.exists:
            return JSONResponse(status_code=404, content={"error": "Saved event not found."})

        data = doc.to_dict()
        if data.get("user_id") != resolved_user_id:
            return JSONResponse(status_code=403, content={"error": "Forbidden: You do not own this saved event."})

        doc_ref.delete()
        return JSONResponse(status_code=200, content={"status": "deleted", "id": event_id})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Failed to delete saved event: {e}"})


# Mount the futuristic dark-mode chat UI
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8080))
    print(f"🚀 PulseGTA running at http://localhost:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port)
