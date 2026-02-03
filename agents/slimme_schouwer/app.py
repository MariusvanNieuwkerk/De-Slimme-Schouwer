from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from quote_engine import HeatPumpCalculator
from vision_analyst import analyze_meter_cupboard


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return default


st.set_page_config(page_title="De Slimme Schouwer", layout="centered")

st.markdown(
    """
    <style>
      .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 860px; }
      .big-title { font-size: 2.2rem; font-weight: 800; margin-bottom: 0.2rem; }
      .sub-title { font-size: 1.05rem; color: #4a5568; margin-bottom: 1.2rem; }
      .result-card {
        border: 1px solid #e2e8f0; border-radius: 14px; padding: 14px 16px;
        background: #f8fafc; margin-top: 0.6rem;
      }
      .price { font-size: 2.0rem; font-weight: 800; color: #184064; }
      .advice { font-size: 1.15rem; font-weight: 700; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown('<div class="big-title">De Slimme Schouwer 👷‍♂️</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-title">Digitale opname &amp; calculatie in 10 seconden</div>',
    unsafe_allow_html=True,
)

with st.container(border=True):
    st.subheader("Projectgegevens")
    c1, c2 = st.columns(2)
    postcode = c1.text_input("Postcode", placeholder="1234 AB")
    huisnummer = c2.text_input("Huisnummer", placeholder="10")
    bouwjaar = st.number_input("Bouwjaar", min_value=1900, max_value=2100, value=2005, step=1)

st.subheader("Foto")
uploaded = st.file_uploader(
    "Maak een foto van de meterkast",
    type=["jpg", "jpeg", "png", "webp"],
    accept_multiple_files=False,
)

run_btn = st.button("Analyseer & maak offerte", type="primary", use_container_width=True)

if run_btn:
    if not uploaded:
        st.error("Upload eerst een foto van de meterkast.")
    else:
        with st.spinner("De Slimme Schouwer analyseert de groepenkast..."):
            vision_json: Dict[str, Any] = analyze_meter_cupboard(uploaded)

            calc = HeatPumpCalculator(construction_year=_as_int(bouwjaar, 2005), vision_json=vision_json)
            quote = calc.calculate()
            pdf_bytes = calc.generate_pdf_bytes(
                postcode=postcode,
                huisnummer=huisnummer,
                analysis_text_nl=str(vision_json.get("analysis_text_nl") or ""),
            )

            st.session_state["vision_json"] = vision_json
            st.session_state["quote"] = quote
            st.session_state["pdf_bytes"] = pdf_bytes

vision_json = st.session_state.get("vision_json")
quote = st.session_state.get("quote")
pdf_bytes = st.session_state.get("pdf_bytes")

if vision_json and quote and pdf_bytes:
    st.subheader("Resultaat")
    st.info(str(vision_json.get("analysis_text_nl") or "—"))

    advice = str(quote.get("advice", ""))
    price = f"€ {int(quote.get('total_eur', 0)):,}".replace(",", ".")
    st.markdown(
        f"""
        <div class="result-card">
          <div class="advice">{advice}</div>
          <div class="price">{price}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.download_button(
        "Download Offerte (PDF)",
        data=pdf_bytes,
        file_name="opname-rapport-de-slimme-schouwer.pdf",
        mime="application/pdf",
        use_container_width=True,
    )

    with st.expander("Details (JSON)"):
        st.json(vision_json)
