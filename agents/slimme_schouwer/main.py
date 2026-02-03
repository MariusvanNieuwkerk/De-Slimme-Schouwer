from __future__ import annotations

import json
import re
from io import BytesIO
from typing import Any, Dict, Optional, Tuple

from quote_engine import HeatPumpCalculator
from vision_analyst import analyze_meter_cupboard


def _extract_year_from_text(text: str) -> Optional[int]:
    m = re.search(r"\b(19\d{2}|20\d{2})\b", text or "")
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def parse_job_input(input_text: Optional[str]) -> Dict[str, Any]:
    """
    Expected (recommended) JSON in input_text:
      {
        "postcode": "1234 AB",
        "huisnummer": "10",
        "construction_year": 2008
      }
    """
    if not input_text:
        return {}
    txt = input_text.strip()
    if not txt:
        return {}

    # If it's JSON, prefer that.
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    # Fallback: best-effort extraction
    year = _extract_year_from_text(txt)
    return {"construction_year": year} if year else {}


def run_slimme_schouwer_job(
    *,
    construction_year: int,
    image_bytes: Optional[bytes],
    postcode: str = "",
    huisnummer: str = "",
) -> Tuple[bytes, Dict[str, Any], Dict[str, Any]]:
    """
    Returns: (pdf_bytes, quote_dict, vision_json)
    """
    if image_bytes:
        vision_json = analyze_meter_cupboard(BytesIO(image_bytes))
    else:
        vision_json = {
            "connection_type": "onbekend",
            "is_modern": False,
            "has_space": False,
            "analysis_text_nl": "De Slimme Schouwer ziet geen meterkastfoto in de input; analyse is overgeslagen.",
        }

    calc = HeatPumpCalculator(construction_year=construction_year, vision_json=vision_json)
    quote = calc.calculate()
    pdf_bytes = calc.generate_pdf_bytes(
        postcode=postcode,
        huisnummer=huisnummer,
        analysis_text_nl=str(vision_json.get("analysis_text_nl") or ""),
    )
    return pdf_bytes, quote, vision_json
