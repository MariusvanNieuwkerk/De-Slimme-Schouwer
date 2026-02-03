## De Slimme Schouwer (MVP)

MVP agent voor een **snelle pre-scan (“schouw”)** van een warmtepomp-installatie, met focus op **meterkast analyse** via **Gemini Vision** en een **PDF opname/offerte**.

Deze folder bevat:
- **Streamlit UI** (`app.py`) – iPad/monteur-vibe: grote knoppen, duidelijke NL-tekst
- **Gemini Vision analyse** (`vision_analyst.py`)
- **Offerte/PDF engine** (`quote_engine.py`)
- **Taskyard API/Webhook mode** (`api_server.py`) – `POST /run` met signing + idempotency + upload_url PUT

### Env vars

Maak een `.env` (naast deze README) met:

```bash
GOOGLE_API_KEY=...           # verplicht voor Gemini Vision
TASKYARD_SECRET=...          # verplicht voor Taskyard /run (HMAC)
```

Optioneel (key rotation):

```bash
TASKYARD_SECRETS='{"kid1":"secret1","kid2":"secret2"}'
TASKYARD_SIGNING_KID=kid1
```

### Installeren

Vanuit deze folder:

```bash
pip install -r requirements.txt
```

### Streamlit (UI)

```bash
streamlit run app.py
```

### Taskyard API service (`POST /run`)

Run lokaal:

```bash
uvicorn api_server:app --reload --host 0.0.0.0 --port 8080
```

#### Request body (multipart/form-data)

- **Altijd**: `job_id`
- **Eén van**:
  - `input_file` (of `transcript_file`) → meterkast foto (jpg/png/webp)
  - `input_text` (of `transcript_text`) → bij voorkeur JSON met:

```json
{ "postcode": "1234 AB", "huisnummer": "10", "construction_year": 2008 }
```

- Optioneel:
  - `upload_url` (presigned PUT) → agent uploadt PDF (aanrader)
  - `return_pdf_base64=true` → PDF base64 in response (fallback)
  - `completion_mode=review|completed`

#### Signing (Taskyard Webhook Spec v1)

Compute:
- `payload_sha256`:
  - file: `sha256(raw_file_bytes)`
  - text: canonicalize (newline-normalize + strip) → `sha256(utf8(canonical_text))`
- `msg`:
  - `{ts}.POST./run.{job_id}.{payload_sha256}`
- `sig`:
  - `hex(hmac_sha256(TASKYARD_SECRET, msg))`

Header:
- `X-Taskyard-Signature: v1=<sig>`
- `X-Taskyard-Timestamp` moet binnen ±300s vallen.

### Docker

Build & run:

```bash
docker build -t slimme-schouwer .
docker run -p 8080:8080 --env-file .env slimme-schouwer
```
