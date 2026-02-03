from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Dict, Optional, Union

from dotenv import load_dotenv
from PIL import Image

try:
    import google.generativeai as genai
except Exception:  # pragma: no cover
    genai = None  # type: ignore[assignment]


load_dotenv()


SYSTEM_PROMPT = """
Je bent 'De Slimme Schouwer', een expert werkvoorbereider in de Nederlandse installatietechniek (NEN 1010).
Bekijk deze foto van een meterkast grondig.
Geef antwoord in puur JSON formaat (zonder markdown):
{
  "connection_type": "1-fase" of "3-fase" (zoek naar hoofdschakelaar/3x25A),
  "is_modern": boolean (true bij automaten, false bij stoppen),
  "has_space": boolean (is er ruimte op de DIN-rail?),
  "analysis_text_nl": "Korte, technische samenvatting voor de monteur. Begin met: 'De Slimme Schouwer ziet...'"
}
""".strip()


@dataclass(frozen=True)
class VisionResult:
    connection_type: str
    is_modern: bool
    has_space: bool
    analysis_text_nl: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connection_type": self.connection_type,
            "is_modern": self.is_modern,
            "has_space": self.has_space,
            "analysis_text_nl": self.analysis_text_nl,
        }


def _fallback_result(reason: str) -> Dict[str, Any]:
    return VisionResult(
        connection_type="onbekend",
        is_modern=False,
        has_space=False,
        analysis_text_nl=(
            "De Slimme Schouwer ziet geen betrouwbare analyse op basis van de aangeleverde foto. "
            f"Reden: {reason}."
        ),
    ).to_dict()


def _read_image(image_file: Any) -> Image.Image:
    """
    Accepts Streamlit UploadedFile, file-like objects, bytes, or PIL.Image.
    """
    if isinstance(image_file, Image.Image):
        return image_file

    if isinstance(image_file, (bytes, bytearray)):
        return Image.open(BytesIO(image_file)).convert("RGB")

    # Streamlit UploadedFile is file-like; ensure we read from start if needed
    try:
        if hasattr(image_file, "seek"):
            image_file.seek(0)
    except Exception:
        pass

    return Image.open(image_file).convert("RGB")


def _extract_json_object(text: str) -> Optional[str]:
    # Remove common code fences if present
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    # Try direct parse first
    try:
        json.loads(cleaned)
        return cleaned
    except Exception:
        pass

    # Fallback: find the first {...} block
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if not match:
        return None
    return match.group(0)


def _coerce_result(obj: Dict[str, Any]) -> Dict[str, Any]:
    connection_type = obj.get("connection_type")
    if connection_type not in ("1-fase", "3-fase"):
        connection_type = "onbekend"

    is_modern = obj.get("is_modern")
    has_space = obj.get("has_space")
    analysis_text_nl = obj.get("analysis_text_nl")

    return VisionResult(
        connection_type=str(connection_type),
        is_modern=bool(is_modern) if isinstance(is_modern, (bool, int)) else False,
        has_space=bool(has_space) if isinstance(has_space, (bool, int)) else False,
        analysis_text_nl=str(analysis_text_nl)
        if isinstance(analysis_text_nl, str) and analysis_text_nl.strip()
        else "De Slimme Schouwer ziet onvoldoende informatie om de meterkast betrouwbaar te beoordelen.",
    ).to_dict()


def analyze_meter_cupboard(image_file: Any) -> Dict[str, Any]:
    """
    Analyze a Dutch meter cupboard (groepenkast) photo with Gemini Vision.

    Returns a dict in the required JSON schema:
      - connection_type: "1-fase" | "3-fase" | "onbekend"
      - is_modern: bool
      - has_space: bool
      - analysis_text_nl: str
    """
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return _fallback_result("GOOGLE_API_KEY ontbreekt (zet hem in je .env)")

    if genai is None:
        return _fallback_result("google-generativeai is niet geïnstalleerd")

    try:
        image = _read_image(image_file)
    except Exception as e:
        return _fallback_result(f"Kon afbeelding niet openen ({type(e).__name__})")

    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            system_instruction=SYSTEM_PROMPT,
        )

        # Keep the user prompt minimal; system_instruction defines schema strictly.
        resp = model.generate_content(
            [
                "Analyseer de meterkastfoto en geef uitsluitend JSON terug volgens het schema.",
                image,
            ],
            generation_config={"temperature": 0.2},
        )

        text = getattr(resp, "text", None) or ""
        json_str = _extract_json_object(text)
        if not json_str:
            return _fallback_result("Model antwoordde geen JSON")

        try:
            obj = json.loads(json_str)
        except Exception:
            return _fallback_result("JSON parsing faalde (model output is niet strikt JSON)")

        if not isinstance(obj, dict):
            return _fallback_result("JSON is geen object")

        return _coerce_result(obj)
    except Exception as e:
        return _fallback_result(f"Gemini call faalde ({type(e).__name__})")
