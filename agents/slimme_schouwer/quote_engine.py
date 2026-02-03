from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from fpdf import FPDF


def _eur(amount: int) -> str:
    # Dutch style: 12.000 -> but keep it simple and readable
    return f"€ {amount:,.0f}".replace(",", ".")


@dataclass(frozen=True)
class QuoteLine:
    description: str
    price_eur: int


class HeatPumpCalculator:
    """
    MVP rule engine for a quick Heat Pump quote.
    Inputs:
      - construction_year: int
      - vision_json: dict (from vision_analyst)
    """

    def __init__(self, construction_year: int, vision_json: Optional[Dict[str, Any]] = None):
        self.construction_year = int(construction_year)
        self.vision_json: Dict[str, Any] = vision_json or {}

    def calculate(self) -> Dict[str, Any]:
        lines: List[QuoteLine] = []

        if self.construction_year < 2005:
            advice = "Hybride Warmtepomp (4kW)"
            base = 6000
        else:
            advice = "All-Electric Warmtepomp (8kW)"
            base = 12000

        lines.append(QuoteLine(description=advice, price_eur=base))

        connection_type = (self.vision_json.get("connection_type") or "").strip()
        needs_3_phase_upgrade = connection_type == "1-fase" and "All-Electric" in advice
        if needs_3_phase_upgrade:
            lines.append(QuoteLine(description="Meterkast Ombouw naar 3-Fase", price_eur=1200))

        total = sum(l.price_eur for l in lines)

        return {
            "advice": advice,
            "lines": [{"description": l.description, "price_eur": l.price_eur} for l in lines],
            "total_eur": total,
        }

    def generate_pdf_bytes(
        self,
        *,
        postcode: str = "",
        huisnummer: str = "",
        analysis_text_nl: str = "",
    ) -> bytes:
        """
        Generates a simple professional PDF offer/report.
        """
        result = self.calculate()

        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        # Palette
        blue = (24, 64, 100)
        grey = (240, 244, 248)
        dark = (25, 25, 25)

        # Header band
        pdf.set_fill_color(*blue)
        pdf.rect(0, 0, 210, 22, style="F")
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_xy(12, 7)
        pdf.cell(0, 8, "Opname Rapport - De Slimme Schouwer")

        pdf.ln(18)
        pdf.set_text_color(*dark)

        # Meta block
        pdf.set_font("Helvetica", "", 10)
        today = _dt.date.today().strftime("%d-%m-%Y")
        address = " ".join(x for x in [postcode.strip(), huisnummer.strip()] if x)
        if address:
            pdf.cell(0, 6, f"Adres: {address}", ln=1)
        pdf.cell(0, 6, f"Bouwjaar: {self.construction_year}", ln=1)
        pdf.cell(0, 6, f"Datum: {today}", ln=1)

        pdf.ln(3)

        # Analysis section
        pdf.set_fill_color(*grey)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, "Meterkast analyse", ln=1, fill=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, (analysis_text_nl or "").strip() or "—")

        pdf.ln(2)

        # Quote section
        pdf.set_fill_color(*grey)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, "Advies & raming", ln=1, fill=True)
        pdf.ln(1)

        # Table header
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_fill_color(230, 235, 240)
        pdf.cell(140, 8, "Omschrijving", border=0, fill=True)
        pdf.cell(50, 8, "Prijs (indicatie)", border=0, ln=1, align="R", fill=True)

        pdf.set_font("Helvetica", "", 10)
        for line in result["lines"]:
            pdf.cell(140, 7, str(line["description"]))
            pdf.cell(50, 7, _eur(int(line["price_eur"])), ln=1, align="R")

        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(*blue)
        pdf.cell(140, 10, "Totaal (indicatie)")
        pdf.cell(50, 10, _eur(int(result["total_eur"])), ln=1, align="R")
        pdf.set_text_color(*dark)

        pdf.ln(6)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(90, 90, 90)
        pdf.multi_cell(
            0,
            5,
            "Let op: dit is een MVP-indicatie op basis van bouwjaar en foto-inschatting. "
            "Definitieve offerte volgt na controle op locatie en netwerk-/elektra-eisen (o.a. NEN 1010).",
        )

        out = pdf.output(dest="S")
        if isinstance(out, (bytes, bytearray)):
            return bytes(out)
        return out.encode("latin-1")
