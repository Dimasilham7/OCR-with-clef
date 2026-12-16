# OCR + HR Recommendation API

FastAPI service with **two providers** (tanpa API key — pakai login CLI):

- **Gemini** via **Antigravity CLI** (`agy`, Login with Google). Decide pakai **self-consistency** (`GEMINI_SAMPLES=3`).
- **Claude** via **Claude Code CLI** (`claude -p`, login user OS yang menjalankan API). Model di-*route* per tahap (lihat di bawah).

Pilih per request dengan `"provider": "gemini" | "claude"` (default: `DEFAULT_PROVIDER`).

> Provider Cloudflare (Clairic/Clef) sudah dihapus. Nama "Clairic"/"Clef" di kode hanya sisa format jawaban; bagian kapasitas Cloudflare di bawah adalah arsip.

## Kuota CV harian (default 40 CV / hari)

`/api/v1/analyze`, `/api/v1/recommend` dan tool MCP `analyze_cv` memakai **satu kuota bersama** per hari:

| Setting | Default | Arti |
|---|---|---|
| `CV_DAILY_LIMIT` | `40` | maks CV per hari; `0` = tanpa batas |
| `CV_QUOTA_UTC_OFFSET_HOURS` | `7` | hari berganti jam 00:00 WIB |
| `CV_QUOTA_FILE` | `var/cv_quota.json` | file counter (dipakai bersama API + MCP, aman multi-worker) |

- CV ke-41 dapat **HTTP 429** `{"detail": {"code": "cv_daily_limit", "used": 40, "limit": 40, "resets_at": ...}}` + header `Retry-After`.
- Request yang **gagal** (error model, timeout) **tidak** memakan kuota — slot dikembalikan.
- Cek sisa: `GET /api/v1/quota` (juga ada di `/health` → `cv_quota`, dan tool MCP `cv_quota`).
- HCA bridge cek kuota sebelum claim job; kalau habis, job **tetap di `queue/`** (tidak ditandai gagal) dan diproses besok.
- `/api/v1/ocr` dan `/api/v1/general` tidak dihitung (bukan alur screening CV).
- Worker laptop lama (`hca_worker/worker.ps1`) memanggil `claude` langsung, **tidak** lewat API → tidak ikut kuota. Pakai bridge.

## Routing model & efisiensi token

| Tahap | Kerja | Claude (default) | Gemini |
|---|---|---|---|
| `extract` | baca / transkrip CV (scan) | `CLAUDE_MODEL_EXTRACT=haiku`, `CLAUDE_EFFORT_EXTRACT=low` | `GEMINI_MODEL_EXTRACT=gemini-4-hydrogen-low`, effort low |
| `decide` | skor pertanyaan + (1 sampel) penjelasan | `CLAUDE_MODEL_DECIDE` (kosong = `CLAUDE_MODEL`=sonnet), `CLAUDE_EFFORT_DECIDE=medium` | `GEMINI_MODEL_DECIDE=gemini-4-hydrogen-medium`, effort medium |
| `suggest` | penjelasan / saran panjang | `CLAUDE_MODEL_SUGGEST` (kosong = `CLAUDE_MODEL`), `CLAUDE_EFFORT_SUGGEST=medium` | `GEMINI_MODEL_SUGGEST=gemini-4-hydrogen-medium`, effort medium |

Default per tahap **menang atas** `CLAUDE_MODEL` / `GEMINI_MODEL` (keduanya hanya cadangan untuk tahap yang dikosongkan). Jadi `.env` lama dengan `GEMINI_MODEL=...-xhigh` atau `CLAUDE_MODEL=opus` tidak lagi membuat semua tahap XHigh/Opus.

**Setting pribadi Claude Code tidak berpengaruh.** API memanggil `claude` dengan `--setting-sources project` (dari folder temp kosong) dan membuang env `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_*_MODEL`, `CLAUDE_CODE_EFFORT_LEVEL`, dll. Jadi `model: opus` / effort *xhigh* di laptop siapa pun tidak ikut terpakai; hanya `.env` repo yang menentukan.

Cek di server: `GET /health` → `claude_routing`. Setiap respons analyze punya `recommendation.details.llm_calls` berisi model yang **benar-benar** menjawab (dari `modelUsage` CLI), effort, dan biaya; `model_mismatch: true` + warning di log kalau beda dengan yang diminta.

Yang membuat hemat token:

1. **`claude -p` tanpa tool bawaan**: sebelumnya tiap panggilan membawa ~34.500 token definisi tool Claude Code sebelum CV dibaca. Sekarang `--tools ""` (≈1k token overhead), `--tools Read` hanya untuk scan (≈2k), dan `--strict-mcp-config`.
2. **CV tidak diketik ulang oleh model**: teks PDF dibaca lokal (PyMuPDF). Model tidak lagi diminta mengeluarkan `body_text`/`header_text` (output token = paling mahal).
3. **`extract_fields: false`** → kalau PDF punya text layer, **tidak ada panggilan LLM** untuk membaca CV sama sekali (dipakai HCA bridge & MCP `analyze_cv`). Scan tetap dibaca Haiku.
4. **Konteks job dikirim sekali** di STATE, bukan diulang di tiap pertanyaan skill (dulu deskripsi job ±1.500 karakter terkirim ±14×). Field hasil ekstrak tidak dikirim lagi bila teks sudah ada.
5. **Skor + penjelasan dalam satu panggilan Sonnet** saat sampel = 1 (`CLAUDE_SAMPLES=1`) dan model decide = suggest → CV dikirim sekali, bukan dua kali. Penjelasan sekarang terisi `strengths/gaps/risks/evidence/next_steps`.
6. Pertanyaan evidence `ev_*` (3 per skill, tidak pernah dipakai) dimatikan; pertanyaan `document_type` dilewati bila tipe sudah diketahui.
7. Hasil tool MCP ringkas secara default (tanpa teks CV & raw answers) karena masuk ke konteks Claude pemanggil; `verbose=true` untuk lengkap.

Alur HCA bridge per CV PDF (Claude): **1 panggilan Sonnet** (sebelumnya 3 panggilan Sonnet, masing-masing +34k token overhead).

## Hasil tes (16 Des 2026)

Semua tes memakai CV **sintetis** (bukan data kandidat asli) dan `claude` CLI asli (Claude Code 2.1.332). Model yang dicatat diambil dari `modelUsage` laporan CLI, yaitu model yang **benar-benar** menjawab.

### 1. Biaya per CV, sebelum vs sesudah (1 CV PDF, 8 requirement, alur bridge)

| | Sebelum (`4143710`) | Sesudah |
|---|---|---|
| Panggilan model | 3 × Sonnet | 1 × Sonnet |
| Input token | ~118.000 | 2.902 |
| Biaya | $0,233 | $0,020 |
| Waktu | 51 dtk | 10 dtk |
| Penjelasan gaps/risks/evidence | selalu kosong | terisi |

CV hasil scan (PNG): Haiku/low membaca ($0,0009), lalu Sonnet/medium menilai. Total $0,021.

### 2. Setting pribadi Claude Code tidak bisa mengubah model/effort

Simulasi laptop rekan: folder config terpisah (`CLAUDE_CONFIG_DIR`) dengan `settings.json` berisi `model: opus`, `effortLevel: xhigh`, dan blok `env` `ANTHROPIC_DEFAULT_SONNET_MODEL=<opus>`.

| Pemanggilan | Model yang menjawab |
|---|---|
| `claude -p` tanpa flag | **Opus** (simulasi terbukti berlaku) |
| Flag lama: `--model sonnet` | **Opus** (alias `sonnet` diarahkan ke Opus oleh setting pribadi) |
| Flag sekarang: `--setting-sources project --model sonnet --effort medium` | **Sonnet** |
| Tool MCP `analyze_cv` tanpa `provider` (`DEFAULT_PROVIDER=claude`) | **Sonnet**, effort medium, $0,015 |

Debug log CLI: dengan flag lama, env dari `settings.json` pribadi (`CLAUDE_CODE_EFFORT_LEVEL`, `ANTHROPIC_DEFAULT_*_MODEL`) ikut dimuat. Dengan flag sekarang, setting pribadi tidak dimuat sama sekali, jadi effort hanya dari `--effort` yang dikirim aplikasi. CLI tidak mencetak nilai effort akhirnya, jadi ini bukti tidak langsung.

Env var di proses API (`ANTHROPIC_DEFAULT_SONNET_MODEL=<opus>`, `CLAUDE_CODE_EFFORT_LEVEL=xhigh`) juga diuji lewat uvicorn sungguhan: tetap Haiku/low (baca) dan Sonnet/medium (skor).

### 3. Gemini: penyebab "xhigh" setelah `git pull`

`.env` lama berisi `GEMINI_MODEL=gemini-4-hydrogen-xhigh`, `DEFAULT_PROVIDER=gemini`, dan tool MCP dulu default ke `provider="gemini"`. `.env` tidak ikut `git pull`, jadi semua tahap tetap XHigh. Sekarang default per tahap (low untuk baca, medium untuk skor/saran) **menang atas** `GEMINI_MODEL`, `--effort` selalu dikirim ke `agy`, dan tool MCP mengikuti `DEFAULT_PROVIDER`. Diuji dengan unit test (argumen `agy`) dan satu panggilan live: `agy --model gemini-4-hydrogen-low --effort low` → `status: SUCCESS` dalam 3 dtk. Output JSON `agy` tidak menyebut model yang menjawab, jadi model aktualnya tidak bisa dicek seperti di Claude. Catatan token: satu panggilan `agy` membawa ~9.700 input token overhead (prompt agent bawaan), walau promptnya hanya satu kalimat.

### 4. HCA bridge end-to-end

`bridge.py` dijalankan apa adanya pada salinan struktur volume Joget di folder temp, dengan API uvicorn sungguhan (Claude) dan `CV_DAILY_LIMIT=1`. Perintah shell aslinya (`find`, `mv`, `tee`, `cat`, `rm`) dipakai; hanya awalan `sudo -n` yang dibuang (Windows).

| Langkah | Hasil |
|---|---|
| Cron run 1 (2 job antre, sisa kuota 1) | hanya 1 job di-claim. `cand_a` selesai: skor 73, 4 kriteria, gaps/next_steps/evidence terisi, Sonnet/medium |
| Cron run 2 (kuota habis) | tidak ada claim, `cand_b` tetap di `queue/`, log "quota reached" sekali |
| Cek kuota gagal → bridge tetap claim → API 429 | job dikembalikan ke `queue/`, tidak masuk `failed/` |

**Belum diuji:** bridge di server Joget asli (mesin pengujian tidak punya akses SSH ke server itu). Jalankan di server setelah `git pull` + restart uvicorn:

```bash
curl -s http://127.0.0.1:8000/health   # cek claude_routing / gemini_routing / cv_quota
python3 hca_bridge/bridge.py --check   # baca-saja: isi folder queue + health API
```

### 5. Unit test

`pytest`: **64 lulus**.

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

### Gemini OAuth setup (Antigravity)

```powershell
# 1) Install (sekali)
irm https://antigravity.google/cli/install.ps1 | iex
# pastikan PATH punya: %LOCALAPPDATA%\agy\bin  lalu buka terminal baru

# 2) Login OAuth sekali (browser siap; kalau diminta kode, paste dalam 60 detik)
agy
# pilih Sign in with Google → akun @itgroupinc.asia

# 3) Smoke
agy -p "Reply with the single word OK"
```

```env
DEFAULT_PROVIDER=gemini
ANTIGRAVITY_CLI_PATH=agy
GEMINI_SAMPLES=3
GEMINI_ALLOW_API_KEY=false
```

Cek: `GET /health` → `gemini_cli_available: true` setelah login.

> Jangan pakai `gemini` CLI OAuth untuk akun personal / AI Pro — sudah mati.  
> API key **sengaja dimatikan** default (`GEMINI_ALLOW_API_KEY=false`) biar tidak bocor di `.env`/git.

Run:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Docs: http://127.0.0.1:8000/docs

### Claude Code MCP

Repo ini expose tools MCP (`ocr_document`, `analyze_cv`, `general_suggest`, `cv_quota`) di [`mcp_server/server.py`](mcp_server/server.py).

```bash
npm install -g @anthropic-ai/claude-code
# dari root repo:
claude mcp add ocr-clef -- python -m mcp_server.server
# atau copy .mcp.json ke config Claude Code
```

Pastikan `PYTHONPATH` mengarah ke root repo (sudah di [`.mcp.json`](.mcp.json)). Kalau Claude Code menjalankan `python` sistem yang tidak punya paket `mcp`, server otomatis menjalankan ulang dirinya dengan `.venv` repo. Paket `mcp` 1.x (`FastMCP`) dan 2.x (`MCPServer`) sama-sama didukung.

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
| GET | `/health` | Health + Gemini / Claude CLI flags + kuota CV |
| GET | `/api/v1/quota` | Kuota CV hari ini (used / limit / remaining / resets_at) |
| POST | `/api/v1/general` | **General-purpose**: any purpose + file/text → decision + **long-form suggestion** |
| POST | `/api/v1/general/text` | Same as `/general`, JSON body only (no file) |
| POST | `/api/v1/ocr` | Extract only (`provider` form: `gemini` \| `claude`) |
| POST | `/api/v1/recommend` | HR: decide from provided text (**kuota CV**) |
| POST | `/api/v1/analyze` | HR: extract + decide + explanation (**kuota CV**) |

Semua endpoint analisis menerima `"provider": "gemini"` di JSON request (atau form `provider` untuk `/ocr`).

Interactive docs: http://127.0.0.1:8000/docs

### 0) General API (any use case, long text)

Pakai ini kalau tujuannya bebas: draft SOP, saran arsitektur, ringkas kontrak, pilih opsi, rencana migrasi, dll.

**Request JSON (`purpose` wajib):**

```json
{
  "purpose": "Buatkan saran arsitektur OCR untuk invoice dan langkah implementasinya",
  "text": "opsional jika upload file",
  "instruction": "Fokus ke MVP 2 minggu, budget terbatas",
  "options": ["Cloudflare Workers AI", "Self hosted"],
  "checklist": ["Ada estimasi biaya", "Bisa skala"],
  "output_style": "suggestion",
  "lang": "id",
  "use_clef": true,
  "max_tokens": 2048,
  "temperature": 0.4
}
```

| Field | Keterangan |
|-------|------------|
| `purpose` | mau dibuat / disarankan apa (bebas) |
| `text` / `file` | sumber konten |
| `instruction` | guidance tambahan |
| `options` | opsi untuk dipilih/diranking (Clef) |
| `checklist` | item dicek ada/tidak (Clef noul) |
| `output_style` | `suggestion` \| `plan` \| `analysis` \| `free` |
| `max_tokens` | panjang output LLM (default 2048, max 8192) |

**curl file + purpose:**

```bash
curl -X POST http://127.0.0.1:8000/api/v1/general \
  -F "file=@./dokumen.pdf" \
  -F 'request={
    "purpose": "Buatkan draft SOP dari dokumen ini",
    "output_style": "plan",
    "lang": "id",
    "max_tokens": 3000
  }'
```

**curl teks pendek:**

```bash
curl -X POST http://127.0.0.1:8000/api/v1/general/text \
  -H "Content-Type: application/json" \
  -d "{
    \"purpose\": \"Sarankan arsitektur OCR invoice + langkah 2 minggu\",
    \"text\": \"Budget terbatas, volume 5k dokumen/bulan\",
    \"options\": [\"Cloudflare Workers AI\", \"Self hosted\"],
    \"output_style\": \"suggestion\",
    \"lang\": \"id\",
    \"max_tokens\": 2048
  }"
```

**curl untuk output panjang (rencana detail):** pakai `output_style=plan` / `analysis`, `instruction` yang minta panjang, dan `max_tokens` tinggi (sampai 8192).

```bash
curl -X POST http://127.0.0.1:8000/api/v1/general/text \
  -H "Content-Type: application/json" \
  -d "{
    \"purpose\": \"Buatkan rencana implementasi OCR invoice end-to-end untuk 2 minggu, lengkap dengan arsitektur, backlog harian, risiko, dan kriteria sukses\",
    \"text\": \"Perusahaan proses ~5.000 invoice/bulan (PDF scan + digital). Tim 2 engineer + 1 ops. Budget cloud terbatas. Butuh: upload, OCR field (vendor, nomor, tanggal, total, PPN), validasi, export CSV/JSON ke ERP. Prefer cepat ke production. Constraints: tidak boleh simpan file >30 hari, harus ada audit log, bahasa UI Indonesia.\",
    \"instruction\": \"Tulis panjang dan detail dalam markdown. Wajib ada: ringkasan eksekutif, arsitektur (komponen + alasan), data flow, breakdown hari 1-14, API contract singkat, checklist QA, risiko+mitigasi, estimasi biaya kasar, dan definisi done. Jangan ringkas berlebihan.\",
    \"options\": [\"Cloudflare Workers AI (Clairic+Clef)\", \"Self-hosted GPU + open-source OCR\", \"Hybrid (CF untuk extract, on-prem untuk archive)\"],
    \"checklist\": [\"Bisa MVP 2 minggu\", \"Biaya operasional rendah\", \"Mudah audit\", \"Skalakan ke 20k/bulan\"],
    \"output_style\": \"plan\",
    \"lang\": \"id\",
    \"use_clef\": true,
    \"extract_fields\": true,
    \"max_tokens\": 4096,
    \"temperature\": 0.4
  }"
```

Contoh response panjang (disanitasi): [`docs/general_long_response.example.json`](docs/general_long_response.example.json)

**Response shape:**

```json
{
  "purpose": "...",
  "ocr": { "full_text": "...", "fields": {} },
  "decision": {
    "best_option": "Cloudflare Workers AI (Clairic+Clef)",
    "option_probabilities": {},
    "checklist_scores": { "Bisa MVP 2 minggu": 0.88 }
  },
  "suggestion": {
    "title": "Rencana OCR Invoice 2 Minggu",
    "summary": "ringkas 1-3 kalimat",
    "long_text": "## Ringkasan\n...\n## Arsitektur\n...\n## Backlog hari 1-14\n...",
    "action_items": ["Setup endpoint", "Sample 50 invoice", "..."],
    "sections": [
      { "heading": "Risiko", "content": "..." },
      { "heading": "Definisi done", "content": "..." }
    ]
  },
  "raw_answers": {},
  "warnings": []
}
```

Field yang “panjang” ada di **`suggestion.long_text`** (markdown). Naikkan `max_tokens` kalau masih kepotong.

Pipeline: **Clairic extract** → **Clef decide** (opsional) → **text LLM long suggestion**.

### 1) Health check

```bash
curl http://127.0.0.1:8000/health
```

```json
{ "status": "ok", "version": "0.1.0", "cloudflare_configured": true }
```

### 2) Analyze (utama — upload CV/PDF/image)

`multipart/form-data` dengan 2 field:

| Field | Type | Isi |
|-------|------|-----|
| `file` | binary | PDF / PNG / JPG / … |
| `request` | string (JSON) | body `AnalyzeRequest` di bawah |

**Request JSON (`request`):**

```json
{
  "task": "skill_match",
  "context": "Junior Machine Learning / Data Analyst",
  "requirements": ["Python", "Machine Learning", "SQL", "Tableau"],
  "threshold": 0.6,
  "explain": true,
  "lang": "id",
  "extract_fields": true
}
```

| Field | Default | Keterangan |
|-------|---------|------------|
| `task` | `auto` | `auto` \| `skill_match` \| `memo_triage` \| `custom` |
| `context` | `""` | deskripsi posisi / job context untuk Clef |
| `requirements` | `[]` | daftar skill yang dicek (untuk `skill_match` / `auto`) |
| `threshold` | `0.6` | ambang matched vs missing skill |
| `explain` | `true` | generate penjelasan singkat |
| `lang` | `id` | bahasa explanation |
| `extract_fields` | `true` | Clairic structured fields |
| `custom_questions` | `{}` | hanya untuk `task=custom` |

**curl (Windows PowerShell-friendly):**

```bash
curl -X POST http://127.0.0.1:8000/api/v1/analyze ^
  -F "file=@D:\path\to\cv.pdf" ^
  -F "request={\"task\":\"skill_match\",\"context\":\"Junior ML / Data Analyst\",\"requirements\":[\"Python\",\"Machine Learning\",\"SQL\",\"Tableau\"],\"threshold\":0.6,\"explain\":true,\"lang\":\"id\"}"
```

**bash / macOS / Linux:**

```bash
curl -X POST http://127.0.0.1:8000/api/v1/analyze \
  -F "file=@./cv.pdf" \
  -F 'request={
    "task": "skill_match",
    "context": "Junior Machine Learning / Data Analyst",
    "requirements": ["Python", "Machine Learning", "SQL", "Tableau"],
    "threshold": 0.6,
    "explain": true,
    "lang": "id"
  }'
```

### 3) Response format (`AnalyzeResponse`)

Response selalu JSON dengan 4 blok utama:

```text
{
  ocr              → hasil Clairic (teks + fields)
  recommendation   → keputusan Clef (decision, fit, matched/missing)
  explanation      → ringkasan “kenapa” (opsional LLM)
  raw_answers      → jawaban mentah Clef per pertanyaan
}
```

Contoh lengkap (disanitasi): [`docs/analyze_response.example.json`](docs/analyze_response.example.json)

**Ringkas — field yang biasanya dipakai UI/HR:**

```json
{
  "ocr": {
    "method": "clairic",
    "full_text": "**Nama:** Jane Doe\n## Skills\n- Python\n...",
    "fields": {
      "name": "Jane Doe",
      "email": "jane@example.com",
      "skills": ["Python", "Machine Learning"],
      "education": ["..."],
      "experience": ["..."],
      "document_type": "cv"
    },
    "document_type": { "value": "cv" },
    "warnings": []
  },
  "recommendation": {
    "decision": "consider",
    "decision_probabilities": {
      "strongly_recommend": 0.41,
      "consider": 0.55,
      "not_recommended": 0.04
    },
    "fit_score": 0.56,
    "matched_skills": ["Python", "Machine Learning"],
    "missing_skills": ["Tableau"],
    "details": { }
  },
  "explanation": {
    "summary": "Rekomendasi: consider. ...",
    "strengths": ["Python kuat"],
    "gaps": ["Belum ada Tableau"],
    "risks": [],
    "evidence": [{ "quote": "Python, SQL", "page": null }]
  },
  "raw_answers": {
    "skill_python": { "type": "noul", "noul": 0.96 },
    "decision": {
      "type": "choice",
      "choice": "consider",
      "probabilities": {
        "strongly_recommend": 0.41,
        "consider": 0.55,
        "not_recommended": 0.04
      }
    }
  }
}
```

**Cara baca hasil:**

| Path | Artinya |
|------|---------|
| `ocr.full_text` | teks CV yang terbaca (untuk display) |
| `ocr.fields.*` | field terstruktur Clairic (`name`, `skills`, …) |
| `recommendation.decision` | `strongly_recommend` / `consider` / `not_recommended` |
| `recommendation.decision_probabilities` | probabilitas tiap pilihan |
| `recommendation.fit_score` | skor agregat 0–1 |
| `recommendation.matched_skills` / `missing_skills` | skill lolos / gagal threshold |
| `explanation.summary` | narasi singkat (tidak mengubah decision Clef) |
| `raw_answers.skill_*` | `noul` = P(skill hadir), 0–1 |
| `raw_answers.overall_fit` | score Clef 0–4 (Poor → Excellent) |

### 4) OCR only

```bash
curl -X POST http://127.0.0.1:8000/api/v1/ocr \
  -F "file=@./memo.pdf" \
  -F "document_type_hint=memo"
```

Response: `{ "ocr": { ... }, "recommendation": null, "explanation": null, "raw_answers": {} }`

### 5) Recommend from text (tanpa upload file)

```bash
curl -X POST http://127.0.0.1:8000/api/v1/recommend \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Jane Doe\nSkills: Python, SQL, Machine Learning\n...",
    "task": "skill_match",
    "context": "Junior Data Analyst",
    "requirements": ["Python", "SQL", "Tableau"],
    "threshold": 0.6,
    "explain": true,
    "lang": "id"
  }'
```

## Task templates (Clef)

- `auto` — classify document type, then skill-match if `requirements` given
- `skill_match` — per-skill presence + evidence + hiring decision
- `memo_triage` — urgent / action / department / priority
- `custom` — raw Clef `custom_questions`

## Batch test (local)

Setelah `.env` terisi, bisa jalankan batch ke folder CV dan dapat Excel:

```bash
python scripts/batch_cv_test.py
```

Output default: `results/cv_clairic_clef_results.xlsx`

## Gemini capacity (self-consistency)

Per `/analyze` dengan `provider=gemini` dan `GEMINI_SAMPLES=3` (default, sebelumnya 5):

- **3× decide** + 1× penjelasan = **4 `agy` calls / PDF** (+1× extract kalau `extract_fields=true` atau CV hasil scan). Dengan 5 sampel: 6–7 calls.
- Setiap panggilan `agy` membawa ~9.700 input token overhead, jadi 3 sampel menghemat ~19.000 token per CV dibanding 5.
- Kuota mengikuti akun Google yang login di Antigravity (lihat limit di dashboard akun)
- Auth: **OAuth `agy`** (bukan API key, bukan `gemini.google.com` scraping)

Probabilitas decide = frekuensi vote antar 3 sampel (kelipatan 1/3) (`raw_answers._calibration`).

## Daily capacity (Neurons) — berapa PDF/hari? (Cloudflare)

Cloudflare Workers AI free tier: **10.000 Neurons / hari** (reset **00:00 UTC** ≈ **07:00 WIB**).  
Di atas itu butuh **Workers Paid** ($0.011 / 1.000 Neurons).  
Sumber harga: [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).

### Tarif model (ringkas)

| Model | Neurons |
|-------|---------|
| `clairic` | **9.091 / 1M input** (promo); **21.818 / 1M** sejak **1 Dec 2026** |
| `clairic-flash` | **9.091 / 1M input tokens** (tetap) |
| `clef` | **21.818 / 1M input tokens** |
| `clef-flash` | **3.455 / 1M input tokens** |
| `@cf/zai-org/glm-4.7-flash` (saran panjang) | **5.500 / 1M input** + **36.400 / 1M output** |

Clairic **tidak** charge output tokens; yang mahal biasanya **banyak pass** (tiap field `text` bisa 1 pass, state/image dihitung ulang).

### Hasil ukur nyata (4 CV 1 halaman di project ini)

Rata-rata Clairic `input_tokens` ≈ **289.000 / PDF** (schema CV penuh, ~150–256 passes)  
→ ≈ **2.600 Neurons / PDF** (tarif promo 9.091/M) atau ≈ **6.300 Neurons / PDF** (tarif penuh 21.818/M).

| Pipeline (estimasi / PDF 1 halaman) | ≈ Neurons (promo Clairic) | ≈ PDF / hari free | ≈ PDF / hari (Clairic full price) |
|-------------------------------------|---------------------------|-------------------|----------------------------------|
| **OCR saja** (`/ocr`, schema CV) | ~2.600 | **~3–4** | **~1–2** |
| **HR analyze** Clairic + Clef + explain pendek | ~2.900–3.100 | **~3** | **~1** |
| **HR analyze + saran panjang** (GLM 2–4k tokens) | ~3.000–3.200 | **~3** | **~1** |
| **`/general`** extract lebih ringan + Clef + **saran panjang** | ~800–1.200 | **~8–12** | **~4–6** |
| Teks saja `/general/text` (tanpa file/Clairic) + Clef + saran panjang | ~150–400 | **puluhan–ratusan** | sama (tanpa Clairic) |

**Intinya:** bottleneck terbesar = **Clairic extract CV schema penuh**, bukan saran panjang.  
Long-form GLM (~100 Neurons untuk ~3k in + 2.5k out) relatif murah dibanding 1x OCR CV.

> Angka di atas **estimasi**. PDF multi-halaman, gambar besar, schema field lebih banyak, atau `max_tokens` sangat tinggi akan menaikkan konsumsi. Pantau di [Workers AI dashboard](https://dash.cloudflare.com/).

### Tips hemat kuota

1. Eksperimen pakai `CLAIRIC_MODEL=clairic-flash` dan `CLEF_MODEL=clef-flash` di `.env`.
2. Untuk saran panjang dari teks yang sudah ada → `/api/v1/general/text` (hindari re-OCR).
3. Set `explain=false` di HR analyze kalau tidak butuh narasi.
4. Kurangi field extract / pakai `document_type_hint` yang tepat agar pass Clairic tidak meledak.
5. Habis 10k Neurons → error **429** sampai reset harian, atau upgrade Paid.

## Notes

- Clairic returns **typed values**, not free-form LLM prose. The API builds a clear `full_text` view from extracted sections (`header_text`, `body_text`, skills, experience, …) plus `fields` with `_confidence`.
- Clef returns **probabilities only**; the optional text LLM writes a short explanation and cannot change Clef’s decision.
- Free Workers AI allocation: **10k Neurons/day** — lihat tabel kapasitas di atas. Prefer `clairic-flash` / `clef-flash` when experimenting.
- PDF: native Clairic `documents` when ≤4 pages and ≤4 MiB; otherwise first pages are rasterized to images.

## Tests

```bash
pytest -q
```
