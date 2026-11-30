# OCR + HR Recommendation API

FastAPI service using Cloudflare **System One** models:

1. **Clairic** (`@cf/cloudflare/clairic`) — **READ / extract** typed values from HR documents (CV, memo, certificate, …) with confidence + spans
2. **Clef** (`@cf/cloudflare/clef`) — **DECIDE** skill-fit / triage with calibrated probabilities
3. Optional text LLM — short “why” narrative only (quotes verified against extracted text)

This matches Cloudflare’s System One split: *extract with Clairic, decide with Clef* ([blog](https://blog.cloudflare.com/clairic-extraction-model/#context)).

## Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Fill `.env`:

```env
CLOUDFLARE_ACCOUNT_ID=...
CLOUDFLARE_API_TOKEN=...
CLAIRIC_MODEL=clairic
CLEF_MODEL=clef
TEXT_LLM_MODEL=@cf/zai-org/glm-4.7-flash
MAX_PDF_PAGES=4
```

Run:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Docs: http://127.0.0.1:8000/docs

## Pipeline

```text
file/text
   │
   ├─ image/PDF ──► Clairic (images/documents + typed fields)
   ├─ docx/xlsx ──► toMarkdown (text state) ──► Clairic fields
   │
   ▼
readable extract + structured fields (+ confidence)
   │
   ▼
Clef questions (skill_match / memo_triage / auto / custom)
   │
   ▼
decision + probabilities + explanation
```

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health + Cloudflare credentials flag |
| POST | `/api/v1/ocr` | Clairic extract only |
| POST | `/api/v1/recommend` | Clairic (optional) + Clef from provided text |
| POST | `/api/v1/analyze` | Clairic extract + Clef decide + explanation |

### Analyze

```bash
curl -X POST http://127.0.0.1:8000/api/v1/analyze \
  -F "file=@./cv.png" \
  -F 'request={
    "task": "skill_match",
    "context": "Posisi Backend Engineer, min 3 tahun",
    "requirements": ["Python", "FastAPI", "PostgreSQL", "Docker"],
    "threshold": 0.6,
    "explain": true,
    "lang": "id"
  }'
```

### OCR / extract only

```bash
curl -X POST http://127.0.0.1:8000/api/v1/ocr \
  -F "file=@./memo.pdf" \
  -F "document_type_hint=memo"
```

## Task templates (Clef)

- `auto` — classify document type, then skill-match if `requirements` given
- `skill_match` — per-skill yes/no + evidence + hiring decision
- `memo_triage` — urgent / action / department / priority
- `custom` — raw Clef `custom_questions`

## Notes

- Clairic returns **typed values**, not free-form LLM prose. The API builds a clear `full_text` view from extracted sections (`header_text`, `body_text`, skills, experience, …) plus `fields` with `_confidence`.
- Clef returns **probabilities only**; the optional text LLM writes a short explanation and cannot change Clef’s decision.
- Free Workers AI allocation: 10k Neurons/day. Prefer `clairic-flash` / `clef-flash` when experimenting.
- PDF: native Clairic `documents` when ≤4 pages and ≤4 MiB; otherwise first pages are rasterized to images.

## Tests

```bash
pytest -q
```
