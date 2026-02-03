from __future__ import annotations

from typing import Any, Dict, Optional

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from main import parse_job_input, run_slimme_schouwer_job
from utils import (
    InMemoryIdempotencyStore,
    get_signing_secret,
    sha256_hex_bytes,
    sha256_hex_text,
    verify_taskyard_signature,
    verify_timestamp,
    b64encode,
)


app = FastAPI(title="De Slimme Schouwer (Taskyard Agent)")
_idem = InMemoryIdempotencyStore(ttl_seconds=3600)

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_TEXT_CHARS = 250_000


def _get_required_header(headers: Dict[str, str], key: str) -> str:
    v = headers.get(key)
    if not v:
        raise HTTPException(status_code=401, detail=f"Missing header: {key}")
    return v


@app.post("/run")
async def run(request: Request):
    """
    Taskyard Webhook Spec v1:
      - multipart/form-data
      - headers: X-Taskyard-Timestamp, X-Taskyard-Idempotency-Key, X-Taskyard-Signature
      - body: job_id + (transcript_file|input_file) OR (transcript_text|input_text)
    """
    headers = {k.lower(): v for k, v in request.headers.items()}
    ts_header = _get_required_header(headers, "x-taskyard-timestamp")
    idem_key = _get_required_header(headers, "x-taskyard-idempotency-key")
    sig_header = _get_required_header(headers, "x-taskyard-signature")

    form = await request.form()

    job_id = str(form.get("job_id") or "").strip()
    if not job_id:
        raise HTTPException(status_code=422, detail="job_id ontbreekt")

    cached = _idem.get(idem_key)
    if cached:
        return JSONResponse(cached, headers={"X-Taskyard-Idempotent-Replay": "true"})

    completion_mode = str(form.get("completion_mode") or "review").strip() or "review"
    upload_url = str(form.get("upload_url") or "").strip()
    return_pdf_base64 = str(form.get("return_pdf_base64") or "").strip().lower() in ("1", "true", "yes")

    input_text = (
        form.get("transcript_text")
        or form.get("input_text")
        or form.get("transcript")
        or ""
    )
    input_text = str(input_text or "")
    if len(input_text) > MAX_TEXT_CHARS:
        raise HTTPException(status_code=413, detail="input_text te lang (max 250k chars)")

    # File field names supported
    upload_file = form.get("transcript_file") or form.get("input_file")
    image_bytes: Optional[bytes] = None
    file_mime: Optional[str] = None
    if upload_file is not None:
        try:
            # Starlette UploadFile interface
            image_bytes = await upload_file.read()  # type: ignore[attr-defined]
            file_mime = getattr(upload_file, "content_type", None)  # type: ignore[attr-defined]
        except Exception:
            image_bytes = None
    if image_bytes is not None and len(image_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="input_file te groot (max 25MB)")
    if file_mime and file_mime not in ALLOWED_MIME_TYPES:
        raise HTTPException(status_code=415, detail=f"Onjuist bestandstype: {file_mime}")

    # Signing payload sha
    if image_bytes:
        payload_sha256 = sha256_hex_bytes(image_bytes)
    else:
        payload_sha256 = sha256_hex_text(input_text)

    # Verify timestamp + signature
    try:
        ts = verify_timestamp(ts_header)
        secret = get_signing_secret()
        verify_taskyard_signature(
            secret=secret,
            ts=ts,
            job_id=job_id,
            payload_sha256=payload_sha256,
            signature_header=sig_header,
        )
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))

    # Parse job input (construction_year, address)
    parsed = parse_job_input(input_text)
    construction_year = int(parsed.get("construction_year") or 2005)
    postcode = str(parsed.get("postcode") or "")
    huisnummer = str(parsed.get("huisnummer") or "")

    try:
        pdf_bytes, quote, vision_json = run_slimme_schouwer_job(
            construction_year=construction_year,
            image_bytes=image_bytes,
            postcode=postcode,
            huisnummer=huisnummer,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent logic faalde: {type(e).__name__}")

    pdf_sha = sha256_hex_bytes(pdf_bytes)
    size_bytes = len(pdf_bytes)

    storage: Dict[str, Any] = {"upload_used": False}
    if upload_url:
        try:
            r = requests.put(
                upload_url,
                data=pdf_bytes,
                headers={"Content-Type": "application/pdf"},
                timeout=30,
            )
            if 200 <= r.status_code < 300:
                storage["upload_used"] = True
                storage["upload_status"] = r.status_code
            else:
                storage["upload_used"] = False
                storage["upload_status"] = r.status_code
        except Exception as e:
            storage["upload_used"] = False
            storage["upload_error"] = type(e).__name__

    if not upload_url and not return_pdf_base64:
        raise HTTPException(
            status_code=422,
            detail="Geef upload_url mee of zet return_pdf_base64=true",
        )

    response_json: Dict[str, Any] = {
        "result_status": "completed" if completion_mode == "completed" else "review",
        "analysis": {
            "summary": str(vision_json.get("analysis_text_nl") or "—"),
            "action_items": [],
            "decisions": [],
        },
        "output": {
            "content_type": "application/pdf",
            "filename": "opname-rapport-de-slimme-schouwer.pdf",
            "sha256": pdf_sha,
            "size_bytes": size_bytes,
            "storage": storage,
        },
    }

    if return_pdf_base64:
        response_json["output"]["pdf_base64"] = b64encode(pdf_bytes)

    # Include quote + vision for downstream consumers (non-breaking extra keys)
    response_json["analysis"]["quote"] = quote
    response_json["analysis"]["vision_json"] = vision_json

    _idem.set(idem_key, response_json)
    return JSONResponse(response_json)
