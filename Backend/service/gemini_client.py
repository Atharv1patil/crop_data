import os
import textwrap
from typing import Any, Dict, Optional, List, Tuple

import google.generativeai as genai

class GeminiClient:
    def __init__(self, api_key: str, model_name: str = "gemini-1.5-flash") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        genai.configure(api_key=api_key)
        self._model = genai.GenerativeModel(model_name)

    def _build_context_text(self, soil_payload: Optional[Dict[str, Any]]) -> str:
        if not soil_payload:
            return "No soil context available."
        # Summarize the provided soil+weather JSON into a compact context block
        soil = soil_payload.get("soil", {})
        weather = soil_payload.get("weather", {})
        sm = soil_payload.get("soil_moisture", {})

        parts = [
            f'Location: {soil_payload.get("district", "N/A")}, {soil_payload.get("state", "N/A")}',
            f'Coords: {soil_payload.get("latitude", "N/A")}, {soil_payload.get("longitude", "N/A")}',
            "Soil:",
            f'  depth: {soil.get("depth", "N/A")}',
            f'  SOC_g_per_kg: {soil.get("SOC_g_per_kg", "N/A")}',
            f'  Est_N_g_per_kg: {soil.get("Estimated_N_g_per_kg", "N/A")}',
            f'  clay/silt/sand (%): {soil.get("clay", "N/A")}/{soil.get("silt", "N/A")}/{soil.get("sand", "N/A")}',
            f'  cec: {soil.get("cec", "N/A")}, bdod: {soil.get("bdod", "N/A")}, cfvo: {soil.get("cfvo", "N/A")}, ocd: {soil.get("ocd", "N/A")}',
            "Weather:",
            f'  temp_c: {weather.get("temperature_c", "N/A")}, humidity_pct: {weather.get("humidity_pct", "N/A")}, wind_m_s: {weather.get("wind_m_s", "N/A")}',
            "Soil Moisture:",
            f'  surface: {sm.get("sm_surface", "N/A")}, rootzone: {sm.get("sm_rootzone", "N/A")}',
        ]
        return "\n".join(parts)

    def generate_reply(
        self,
        user_message: str,
        system_prefix: str,
        soil_payload: Optional[Dict[str, Any]] = None,
        max_input_chars: int = 4000,
    ) -> str:
        # Truncate overly long inputs for safety
        prompt = user_message.strip()
        if len(prompt) > max_input_chars:
            prompt = prompt[:max_input_chars] + "..."

        context_block = self._build_context_text(soil_payload)
        full_prompt = textwrap.dedent(
            f"""
            {system_prefix}

            Context:
            {context_block}

            User message:
            {prompt}

            Instructions:
            - Use the context when relevant (soil, weather, moisture).
            - If the question is about markets, pests, or general agronomy, answer based on best practices.
            - Be concise (4-8 sentences), actionable, and avoid fluff.
            """
        ).strip()

        response = self._model.generate_content(full_prompt)
        # Basic safety: handle nulls or empty candidates
        text = getattr(response, "text", None)
        if not text:
            # Attempt reading from candidates
            candidates = getattr(response, "candidates", [])
            for c in candidates or []:
                safe_text = getattr(getattr(c, "content", None), "parts", None)
                if safe_text:
                    # Join parts if present
                    try:
                        text = "".join(getattr(p, "text", "") for p in safe_text)
                        break
                    except Exception:
                        pass
        return text or "Sorry, I couldn't generate a response at this time."

    def generate_multimodal_reply(
        self,
        user_message: str,
        system_prefix: str,
        soil_payload: Optional[Dict[str, Any]] = None,
        files: Optional[List[Tuple[str, bytes, str]]] = None,  # (filename, data, mime)
        max_input_chars: int = 4000,
    ) -> str:
        prompt = (user_message or "").strip()
        if len(prompt) > max_input_chars:
            prompt = prompt[:max_input_chars] + "..."

        context_block = self._build_context_text(soil_payload)

        parts: List[Dict[str, Any]] = [
            {"text": f"{system_prefix}\n\nContext:\n{context_block}\n"},
            {"text": f"User message:\n{prompt}"},
        ]

        # Attach files as Gemini content parts
        for fname, data, mime in (files or []):
            # Accept common image/audio/PDF; skip unknowns gracefully
            if not data or not mime:
                continue
            parts.append({"mime_type": mime, "data": data})

        response = self._model.generate_content(parts)
        text = getattr(response, "text", None)
        if not text:
            candidates = getattr(response, "candidates", []) or []
            for c in candidates:
                safe_parts = getattr(getattr(c, "content", None), "parts", None)
                if safe_parts:
                    try:
                        text = "".join(getattr(p, "text", "") for p in safe_parts)
                        if text:
                            break
                    except Exception:
                        pass
        return text or "Sorry, I couldn't generate a response at this time."
