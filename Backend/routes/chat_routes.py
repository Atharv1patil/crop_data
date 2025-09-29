import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from werkzeug.datastructures import FileStorage
import traceback

from flask import Blueprint, current_app, jsonify, request

from service.gemini_client import GeminiClient

chat_bp = Blueprint("chat", __name__)

# Load soil data once at import time for efficiency
_SOIL_PATH = Path(__file__).resolve().parent.parent / "data" / "data.json"
_SOIL_DATA: Optional[Dict[str, Any]] = None
if _SOIL_PATH.exists():
    try:
        with _SOIL_PATH.open("r", encoding="utf-8") as f:
            _SOIL_DATA = json.load(f)
    except Exception as e:
        # If file is malformed, fall back to no context
        _SOIL_DATA = None

# Lazy-init Gemini client (so it respects runtime env changes)
_gemini_client: Optional[GeminiClient] = None

def _get_gemini() -> GeminiClient:
    global _gemini_client
    if _gemini_client is None:
        cfg = current_app.config
        _gemini_client = GeminiClient(
            api_key=cfg.get("GEMINI_API_KEY", ""),
            model_name=cfg.get("GEMINI_MODEL", "gemini-1.5-flash"),
        )
    return _gemini_client

@chat_bp.get("/health")
def api_health():
    return jsonify({"status": "ok"})

@chat_bp.get("/soil")
def get_soil():
    if _SOIL_DATA is None:
        return jsonify({"error": "soil context unavailable"}), 404
    return jsonify(_SOIL_DATA)

@chat_bp.post("/chat")
def chat():
    """
    POST /api/chat
    - JSON:   { "message": string }
    - Multipart: fields: message (optional), files (one or more) -> images/audio/PDF
    Returns: { "reply": string }
    """
    try:
        cfg = current_app.config

        # If files are present, treat as multimodal
        if request.files:
            message = (request.form.get("message") or "").strip()
            uploads = request.files.getlist("files") or []
            if not message and not uploads:
                return jsonify({"error": "Either message or files are required"}), 400

            prepared: List[tuple] = []
            for f in uploads:
                try:
                    data = f.read()
                    mime = f.mimetype or ""
                    # Basic size guard (optional): skip empty
                    if not data:
                        continue
                    prepared.append((f.filename or "upload", data, mime))
                except Exception:
                    # Skip unreadable file
                    continue

            reply = _get_gemini().generate_multimodal_reply(
                user_message=message,
                system_prefix=cfg.get("SYSTEM_PROMPT_PREFIX", ""),
                soil_payload=_SOIL_DATA,
                files=prepared,
                max_input_chars=cfg.get("MAX_INPUT_CHARS", 4000),
            )
            return jsonify({"reply": reply})

        # Fallback: JSON text-only
        payload = request.get_json(silent=True) or {}
        message = (payload.get("message") or "").strip()
        if not message:
            return jsonify({"error": "message is required"}), 400

        reply = _get_gemini().generate_reply(
            user_message=message,
            system_prefix=cfg.get("SYSTEM_PROMPT_PREFIX", ""),
            soil_payload=_SOIL_DATA,
            max_input_chars=cfg.get("MAX_INPUT_CHARS", 4000),
        )
        return jsonify({"reply": reply})

    except ValueError as ve:
        return jsonify({"error": str(ve)}), 500
    except Exception as e:
        # Print full traceback for debugging
        traceback.print_exc()
        # Return actual error message to client temporarily
        return jsonify({"error": str(e)}), 500
