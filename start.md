# How to start

Panduan singkat dari nol sampai API hidup. Detail endpoint ada di [README.md](README.md); hasil banding provider di [benchmark.md](benchmark.md).

## Prasyarat

- Python **3.11+**
- Windows PowerShell (contoh di bawah); macOS/Linux mirip, beda aktivasi venv
- Pilih minimal **satu** provider:
  - **Cloudflare** → Account ID + API Token (Workers AI / System One)
  - **Gemini (agy)** → Antigravity CLI + login Google (tanpa API key)

---

## 1. Clone & install

```powershell
cd D:\portofolio\OCR-with-llm

python -m venv .venv
.\.venv\Scripts\activate

pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` sesuai provider yang dipakai (lihat langkah 2).

---

## 2a. Provider Cloudflare (Clairic + Clef)

Isi di `.env`:

```env
CLOUDFLARE_ACCOUNT_ID=...
CLOUDFLARE_API_TOKEN=...
CLAIRIC_MODEL=clairic
CLEF_MODEL=clef
DEFAULT_PROVIDER=cloudflare
```

Token butuh akses Workers AI. Kuota neurons harian terbatas (~10k/hari pada akun free/trial).

---

## 2b. Provider Gemini via Antigravity (`agy`)

```powershell
# Install sekali
irm https://antigravity.google/cli/install.ps1 | iex

# Pastikan PATH (buka terminal baru setelah install)
$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path

# Login OAuth sekali (browser)
agy
# → Sign in with Google (akun kantor jika dipakai)

# Smoke
agy -p "Reply with the single word OK"
```

Di `.env`:

```env
DEFAULT_PROVIDER=gemini
ANTIGRAVITY_CLI_PATH=agy
GEMINI_SAMPLES=5
GEMINI_ALLOW_API_KEY=false
# opsional, cek daftar: agy models
# GEMINI_MODEL=gemini-4-hydrogen-low
```

> Jangan andalkan Gemini CLI (`gemini`) OAuth personal — sudah deprecated (`UNSUPPORTED_CLIENT`). Pakai **`agy`**.  
> API key dimatikan default supaya tidak bocor di git.

---

## 3. Jalankan API

```powershell
cd D:\portofolio\OCR-with-llm
.\.venv\Scripts\activate
$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path   # jika pakai gemini
$env:PYTHONPATH = "D:\portofolio\OCR-with-llm"

uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger: http://127.0.0.1:8000/docs  
- Health: http://127.0.0.1:8000/health → cek `gemini_cli_available` / Cloudflare flags

---

## 4. Smoke test cepat

**Health**

```powershell
curl http://127.0.0.1:8000/health
```

**General (teks) — Cloudflare atau Gemini sesuai `DEFAULT_PROVIDER`**

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/general/text `
  -H "Content-Type: application/json" `
  -d '{
    "purpose": "Sarankan perbaikan CV untuk junior data analyst",
    "text": "Punya Python dan satu project ML course",
    "output_style": "suggestion",
    "lang": "id",
    "max_tokens": 512,
    "provider": "gemini"
  }'
```

Ganti `"provider": "cloudflare"` jika mau lewat Clairic/Clef.

**Analyze CV (multipart)**

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/analyze `
  -F "file=@.\path\to\cv.pdf" `
  -F 'request={"task":"skill_match","context":"Junior ML / Data Analyst","requirements":["Python","Machine Learning","SQL"],"threshold":0.6,"explain":true,"lang":"id","provider":"gemini"}'
```

---

## 5. Batch benchmark (opsional)

```powershell
# Clairic + Clef → results/cv_clairic_clef_results.xlsx
python scripts\batch_cv_test.py

# agy / Gemini → results/cv_gemini_results.xlsx (+ vs Clef)
$env:GEMINI_SAMPLES = "2"
$env:GEMINI_MODEL = "gemini-4-hydrogen-low"
python scripts\batch_cv_gemini_test.py
```

Ringkasan perbandingan: [benchmark.md](benchmark.md).

---

## 6. Claude Code MCP (opsional)

```powershell
npm install -g @anthropic-ai/claude-code
claude mcp add ocr-clef -- python -m mcp_server.server
```

Atau pakai [`.mcp.json`](.mcp.json) di root. Tools: `ocr_document`, `analyze_cv`, `general_suggest`.

---

## Troubleshooting

| Gejala | Perbaikan |
|---|---|
| `agy` / `gemini` not found | Tambah `%LOCALAPPDATA%\agy\bin` ke PATH, buka terminal baru |
| `gemini_cli_available: false` | Jalankan `agy` login, smoke `agy -p "OK"` |
| Cloudflare 429 / neurons | Tunggu reset harian atau kurangi batch; atau switch `provider=gemini` |
| PDF gagal di agy (Sysdig / file tool) | Pipeline sudah extract text lokal dulu — pastikan `pymupdf` terpasang |
| Import error saat script | Set `$env:PYTHONPATH` ke root repo |
| Mau ganti model Gemini | `agy models` lalu set `GEMINI_MODEL=...` di `.env` |

---

## Checklist “sudah siap”

- [ ] `.venv` aktif + `pip install -r requirements.txt`
- [ ] `.env` terisi (Cloudflare **atau** agy login)
- [ ] `uvicorn` jalan di `:8000`
- [ ] `/health` OK
- [ ] Satu request `/api/v1/general/text` atau `/api/v1/analyze` sukses
