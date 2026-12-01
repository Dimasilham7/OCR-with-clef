# How to start (ELI5)

Repo ini = **satu dapur API**. Aplikasi luar (HRIS, bot, script, Claude Code) **pesan makanan** lewat HTTP. Dapur bisa masak pakai **Cloudflare (Clairic+Clef)**, **Gemini (`agy`)**, atau (untuk chat agent) **Claude lewat MCP**.

```text
  [Aplikasi luar / curl / Swagger / Claude Code]
                    │
                    │  HTTP  http://host:8000/api/v1/...
                    ▼
            ┌──────────────────┐
            │  FastAPI (dapur) │
            └────────┬─────────┘
         provider=   │
    ┌────────────────┼────────────────┐
    ▼                ▼                ▼
 Cloudflare       Gemini agy      Claude*
 Clairic+Clef     (OAuth kantor)  (MCP / judge)
```

\*Claude **bukan** engine decide di dalam FastAPI. Claude **nyambung** lewat Claude Code + MCP (di mesin yang sama dengan repo), **atau** lewat HTTP ke API kita di VM. Detail endpoint: [README.md](README.md). Cost: [benchmark.md](benchmark.md).

---

## Pilih mode: cuma Gemini / cuma Clairic+Clef / Claude

Kamu **tidak wajib** pasang semuanya. Pilih satu baris:

| Mau pakai apa saja | Wajib di VM / mesin API | Boleh skip | Di request / `.env` |
|---|---|---|---|
| **Cuma Gemini** | Python + repo + **`agy` login Google kantor** | Cloudflare token, Claude Code | `DEFAULT_PROVIDER=gemini` atau `"provider":"gemini"` |
| **Cuma Clairic+Clef** | Python + repo + **Cloudflare Account ID + API token** | `agy`, Claude Code | `DEFAULT_PROVIDER=cloudflare` atau `"provider":"cloudflare"` |
| **Cuma Claude (chat + tool)** | Python + repo + **satu provider backend** (Gemini **atau** CF) + **Claude Code + akun Claude** | Provider yang tidak dipilih | MCP `ocr-clef`; tool memakai `provider` argumen / default `.env` |
| **App luar HTTP saja** | API `uvicorn` + minimal 1 provider | Claude Code | curl / fetch / Postman ke `:8000` |

**ELI5:**

- **Gemini saja** = dapur Google. Install `agy`, login, jalanin API. Selesai.
- **Clairic+Clef saja** = dapur Cloudflare gratis terbatas. Isi token, jalanin API. Selesai.
- **Claude saja sebagai “remote control”** = Claude **tidak memasak sendiri** OCR/decide; dia tekan tombol tool yang memanggil dapur Gemini **atau** Clairic+Clef. Jadi di VM tetap harus ada **salah satu** dapur itu + login Claude Code.
- Mau ganti dapur per request: kirim `"provider": "gemini"` atau `"cloudflare"` (MCP: argumen `provider=...`).

### Checklist singkat per mode

**A) Cuma Gemini**

```env
DEFAULT_PROVIDER=gemini
ANTIGRAVITY_CLI_PATH=agy
GEMINI_ALLOW_API_KEY=false
GEMINI_MODEL=gemini-4-hydrogen-xhigh
GEMINI_SAMPLES=5
# CLOUDFLARE_* boleh dikosongkan / diabaikan
```

```powershell
agy -p "OK"          # harus sukses
uvicorn app.main:app --host 0.0.0.0 --port 8000
# request: "provider": "gemini"
```

**B) Cuma Clairic + Clef**

```env
DEFAULT_PROVIDER=cloudflare
CLOUDFLARE_ACCOUNT_ID=...
CLOUDFLARE_API_TOKEN=...
CLAIRIC_MODEL=clairic
CLEF_MODEL=clef
# agy tidak perlu
```

```powershell
# tidak perlu agy
uvicorn app.main:app --host 0.0.0.0 --port 8000
# request: "provider": "cloudflare"
```

**C) Claude sebagai pengontrol (tetap butuh A atau B di belakang)**

1. Setup dulu **A atau B** di VM (API/pipeline hidup).
2. Install + login **Claude Code** (akun Claude terpisah / berbayar).
3. Daftarkan MCP `ocr-clef` (langkah VM di bawah).
4. Di chat Claude: minta pakai tool `analyze_cv` / `ocr_document` / `general_suggest`.

---

## ELI5 — tiga cara “nyambung” provider

### 1) Gemini (akun Google kantor) — paling gampang untuk volume

**Ibarat:** kamu kasih kunci rumah Google ke asisten `agy`. API kita bilang ke `agy`, `agy` yang ngomong ke Gemini. **Tidak perlu API key** di `.env`.

1. Install Antigravity CLI sekali:
   ```powershell
   irm https://antigravity.google/cli/install.ps1 | iex
   ```
2. Pastikan PATH punya `%LOCALAPPDATA%\agy\bin` (buka terminal baru).
3. Login sekali:
   ```powershell
   agy
   # Sign in with Google → akun @itgroupinc.asia
   agy -p "Reply with the single word OK"
   ```
4. Isi `.env`:
   ```env
   DEFAULT_PROVIDER=gemini
   ANTIGRAVITY_CLI_PATH=agy
   GEMINI_ALLOW_API_KEY=false
   GEMINI_MODEL=gemini-4-hydrogen-xhigh
   GEMINI_SAMPLES=5
   ```
5. Jalankan API (bagian [Install & jalankan](#install--jalankan-api) di bawah).
6. Di request, set `"provider": "gemini"` — atau biarkan default `gemini`.

> Jangan pakai `gemini` CLI OAuth personal (sudah mati). Pakai **`agy`**.

### 2) Cloudflare Clairic + Clef — gratis terbatas

**Ibarat:** kartu makan siang gratis 10.000 “Neurons” per hari. Habis → berhenti (429) sampai besok pagi (~07:00 WIB).

1. Ambil `CLOUDFLARE_ACCOUNT_ID` + API Token (Workers AI).
2. Isi `.env`:
   ```env
   DEFAULT_PROVIDER=cloudflare
   CLOUDFLARE_ACCOUNT_ID=...
   CLOUDFLARE_API_TOKEN=...
   CLAIRIC_MODEL=clairic
   CLEF_MODEL=clef
   ```
3. Di request: `"provider": "cloudflare"`.

Kuota kasar CV analyze penuh: hanya **~1–3 PDF/hari** di free tier full price. Detail: [benchmark.md](benchmark.md) → Cost & kuota.

### 3) Claude — butuh akun Claude **terpisah**

**Ibarat:** Gemini/Cloudflare = dapur. Claude = **pelayan pintar** yang punya remote control ke dapur. Tiket Claude **bayar sendiri** (akun Claude terpisah).

Dua pola nyambung:

| Pola | Kapan | Syarat |
|---|---|---|
| **MCP (satu mesin / VM)** | Claude Code jalan **di VM yang sama** dengan repo | Claude Code + MCP `ocr-clef` + backend Gemini **atau** CF |
| **HTTP ke API di VM** | Claude / app di laptop, API di VM | `uvicorn` listen `0.0.0.0:8000` + curl/fetch ke IP VM |

---

## Step-by-step: VM — sambungkan API kita dengan Claude

Asumsi: kamu punya **satu VM Linux/Windows**, di situ repo + (opsional) Claude Code.

### Opsi 1 — Claude Code + MCP di VM yang sama (paling “native”)

```text
[Kamu SSH / RDP ke VM]
        │
        ▼
 Claude Code (login akun Claude)
        │  MCP tool
        ▼
 mcp_server (ocr-clef)  →  pipeline Gemini atau Clairic+Clef
```

**Langkah:**

1. **SSH/RDP ke VM**, clone repo, buat venv, install deps:
   ```bash
   cd ~/OCR-with-llm   # atau path Windows kamu
   python -m venv .venv
   # Linux/mac:
   source .venv/bin/activate
   # Windows:
   # .\.venv\Scripts\activate
   pip install -r requirements.txt
   cp .env.example .env
   ```

2. **Pilih dapur backend (wajib salah satu):**
   - Gemini: install `agy`, login Google kantor, set `DEFAULT_PROVIDER=gemini` (lihat mode A di atas).
   - Atau Cloudflare: isi `CLOUDFLARE_*`, `DEFAULT_PROVIDER=cloudflare` (mode B).

3. **Smoke backend tanpa Claude dulu:**
   ```bash
   export PYTHONPATH=.
   # Windows: $env:PYTHONPATH = (Get-Location)
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   # di terminal lain:
   curl http://127.0.0.1:8000/health
   ```
   Pastikan health OK. Stop uvicorn kalau mau; MCP bisa panggil pipeline langsung tanpa uvicorn, tapi health check tetap berguna.

4. **Install Node + Claude Code di VM:**
   ```bash
   # butuh Node.js 18+
   npm install -g @anthropic-ai/claude-code
   claude   # pertama kali: login akun Claude (browser / device flow)
   ```

5. **Daftarkan MCP `ocr-clef` dari root repo:**
   ```bash
   cd ~/OCR-with-llm
   source .venv/bin/activate   # penting: python yang sama dengan deps
   export PYTHONPATH=.

   # Cara A — perintah CLI
   claude mcp add ocr-clef -- python -m mcp_server.server

   # Cara B — pakai file .mcp.json yang sudah ada di root
   # pastikan Claude Code dibuka / dijalankan dari folder repo ini
   ```

6. **Cek MCP hidup:**
   ```bash
   claude mcp list
   # harus ada ocr-clef
   ```

7. **Pakai di chat Claude Code (di VM):**
   - *“Pakai tool `analyze_cv` untuk file `/path/ke/cv.pdf`, provider gemini, requirements Python, SQL, Machine Learning.”*
   - *“Pakai `ocr_document` pada invoice.pdf dengan provider cloudflare.”*
   - *“Pakai `general_suggest` untuk buatkan SOP dari teks berikut…”*

8. **Ganti dapur dari Claude:** kirim argumen `provider="gemini"` atau `provider="cloudflare"` di tool. Default tool MCP sering `cloudflare` — kalau cuma Gemini, **wajib** sebut `provider=gemini` atau ubah default di `.env` + pastikan tool resolve ke situ.

**Windows VM** bedanya hanya aktivasi venv + PATH `agy`:

```powershell
cd D:\portofolio\OCR-with-llm
.\.venv\Scripts\activate
$env:PYTHONPATH = "D:\portofolio\OCR-with-llm"
$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path
claude mcp add ocr-clef -- python -m mcp_server.server
```

### Opsi 2 — API di VM, Claude / laptop di luar (HTTP)

```text
[Laptop: Claude chat / Postman / app]
        │  HTTP
        ▼
[VM: uvicorn :8000] → Gemini atau Clairic+Clef
```

Pakai ini kalau Claude Code **tidak** diinstal di VM.

1. Di VM: setup mode A atau B, lalu:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. Buka firewall VM untuk port **8000** (atau taruh nginx + HTTPS + auth).
3. Dari laptop uji:
   ```bash
   curl http://IP_VM:8000/health
   ```
4. Claude di laptop **tidak otomatis** punya MCP ke VM. Pilih salah satu:
   - **Pakai HTTP:** di Claude.ai / Claude Code laptop, minta Claude *compose curl* / script yang hit `http://IP_VM:8000/api/v1/...` (atau kamu yang jalankan curl).
   - **Atau** install Claude Code di laptop + MCP yang mengarah ke script proxy HTTP (lebih advanced); pola sederhana = **Opsi 1 di VM**.

5. Contoh konsumsi dari luar VM (sama seperti app luar):
   ```bash
   curl -X POST http://IP_VM:8000/api/v1/general/text \
     -H "Content-Type: application/json" \
     -d '{"purpose":"Ringkas CV","text":"...","provider":"gemini","lang":"id"}'
   ```

### Ringkas: mana yang kamu pilih?

| Situasi | Pakai |
|---|---|
| “Saya mau ngobrol dengan Claude dan dia yang analisis PDF di server” | **Opsi 1** (Claude Code + MCP di VM) |
| “Saya punya HRIS/app yang panggil API; Claude tidak perlu” | HTTP saja, skip Claude |
| “Claude di laptop, API di VM” | **Opsi 2** (HTTP ke `IP_VM:8000`) |
| “Cuma mau Gemini, tanpa Claude & tanpa CF” | Mode A + uvicorn / MCP opsional |
| “Cuma mau Clairic+Clef gratis” | Mode B + uvicorn; ingat kuota ~1–3 CV analyze/hari |

---

## Install & jalankan API

```powershell
cd D:\portofolio\OCR-with-llm

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# edit .env — pilih gemini dan/atau cloudflare

$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path   # jika gemini
$env:PYTHONPATH = "D:\portofolio\OCR-with-llm"

uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger (klik-coba): http://127.0.0.1:8000/docs  
- Health: http://127.0.0.1:8000/health  

Kalau API mau diakses PC / server lain di LAN, ganti `127.0.0.1` jadi IP mesin ini, dan pastikan firewall mengizinkan port **8000**.

---

## ELI5 — aplikasi luar konsumsi API ini

**Prinsip:** aplikasi luar **tidak perlu** tahu Clairic/Gemini. Cukup **HTTP POST** ke base URL API.

Base URL lokal:

```text
http://127.0.0.1:8000
```

### Endpoint yang biasa dipakai

| Mau apa | Method | Path | Body |
|---|---|---|---|
| Cek hidup | GET | `/health` | — |
| Saran / analisis teks bebas | POST | `/api/v1/general/text` | JSON |
| Saran + upload file | POST | `/api/v1/general` | `multipart`: `file` + `request` (JSON string) |
| OCR saja | POST | `/api/v1/ocr` | multipart + `provider` |
| HR: teks → keputusan | POST | `/api/v1/recommend` | JSON |
| HR: PDF CV → extract + keputusan | POST | `/api/v1/analyze` | multipart: `file` + `request` |

Pilih dapur per request dengan field **`provider`**: `"gemini"` atau `"cloudflare"`. Kalau dihilangkan, pakai `DEFAULT_PROVIDER` di `.env`.

### Contoh 1 — curl (teks)

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/general/text `
  -H "Content-Type: application/json" `
  -d '{
    "purpose": "Sarankan perbaikan CV junior data analyst",
    "text": "Punya Python dan satu project ML",
    "output_style": "suggestion",
    "lang": "id",
    "provider": "gemini"
  }'
```

### Contoh 2 — curl (upload CV)

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/analyze `
  -F "file=@C:\path\to\cv.pdf" `
  -F 'request={"task":"skill_match","context":"Junior ML / Data Analyst","requirements":["Python","Machine Learning","SQL"],"threshold":0.6,"explain":true,"lang":"id","provider":"gemini"}'
```

### Contoh 3 — JavaScript / Node (fetch)

```javascript
const res = await fetch("http://127.0.0.1:8000/api/v1/general/text", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    purpose: "Ringkas risiko kontrak ini",
    text: "...isi kontrak...",
    output_style: "analysis",
    lang: "id",
    provider: "gemini",
  }),
});
const data = await res.json();
console.log(data.suggestion ?? data);
```

### Contoh 4 — Python (requests) + file

```python
import json, requests

url = "http://127.0.0.1:8000/api/v1/analyze"
request = {
    "task": "skill_match",
    "context": "Junior ML / Data Analyst",
    "requirements": ["Python", "Machine Learning", "SQL"],
    "threshold": 0.6,
    "explain": True,
    "lang": "id",
    "provider": "gemini",  # atau "cloudflare"
}
with open("cv.pdf", "rb") as f:
    r = requests.post(
        url,
        files={"file": ("cv.pdf", f, "application/pdf")},
        data={"request": json.dumps(request)},
        timeout=300,
    )
r.raise_for_status()
print(r.json())
```

### Contoh 5 — aplikasi luar di server lain

1. Jalankan uvicorn dengan `--host 0.0.0.0`.
2. Di app (Laravel, Nest, mobile, n8n, dll.) set base URL:
   ```text
   http://IP_MESIN_API:8000
   ```
3. Panggil endpoint sama seperti di atas.
4. Timeout client disarankan **≥ 60–180 detik** (Gemini xhigh + samples bisa lama).
5. Belum ada auth bawaan di API ini — kalau expose ke internet, taruh di balik VPN / reverse proxy + auth sendiri.

### Contoh 6 — Claude Code lewat MCP

Lihat langkah lengkap: [Step-by-step: VM — sambungkan API kita dengan Claude](#step-by-step-vm--sambungkan-api-kita-dengan-claude).

```text
Claude Code → tool analyze_cv / ocr_document / general_suggest
           → pipeline Gemini atau Clairic+Clef
           → jawaban ke chat
```

---

## Smoke test cepat

```powershell
curl http://127.0.0.1:8000/health
```

Lalu coba satu `general/text` atau `analyze` (contoh di atas). Kalau `health` bilang `gemini_cli_available: false`, login `agy` dulu.

---

## Batch benchmark (opsional)

```powershell
python scripts\batch_cv_test.py

$env:GEMINI_SAMPLES = "2"
$env:GEMINI_MODEL = "gemini-4-hydrogen-xhigh"
python scripts\batch_cv_gemini_test.py
```

Hasil banding + cost: [benchmark.md](benchmark.md).

---

## Troubleshooting

| Gejala | Perbaikan |
|---|---|
| `agy` not found | Tambah `%LOCALAPPDATA%\agy\bin` ke PATH, terminal baru |
| `gemini_cli_available: false` | `agy` login + smoke `agy -p "OK"` |
| Cloudflare 429 | Habis Neurons — tunggu reset atau `provider=gemini` |
| Claude MCP tidak muncul | `claude mcp list`, buka Claude dari folder repo, `PYTHONPATH=.`, venv aktif, Claude sudah login |
| MCP jalan tapi OCR gagal | Backend belum siap: cek `agy` / Cloudflare; set `provider=gemini` kalau default cloudflare kosong |
| App luar timeout | Naikkan timeout client; model `xhigh` + samples besar lambat |
| App luar / laptop → VM gagal | uvicorn `--host 0.0.0.0`, firewall **8000**, pakai **IP VM** (bukan localhost laptop) |
| Import error script | `$env:PYTHONPATH` / `export PYTHONPATH=.` = root repo |

---

## Checklist “sudah siap”

- [ ] Pilih mode: **cuma Gemini** / **cuma Clairic+Clef** / **+ Claude**
- [ ] `.venv` + `pip install -r requirements.txt` + `.env`
- [ ] Backend: `agy` OK **atau** Cloudflare token OK
- [ ] Kalau Claude: Claude Code login + `claude mcp list` tampil `ocr-clef`
- [ ] `uvicorn` di `:8000` (untuk HTTP) + `/health` OK
- [ ] Satu hit sukses: curl / Swagger / app luar / tool Claude
