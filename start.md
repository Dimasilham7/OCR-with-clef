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

\*Claude **bukan** engine di dalam FastAPI untuk decide runtime. Claude **nyambung** lewat Claude Code + MCP, atau dipakai offline sebagai judge (lihat [benchmark.md](benchmark.md)). Detail endpoint: [README.md](README.md).

---

## ELI5 — tiga cara “nyambung”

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

**Ibarat:** Gemini = dapur Google kantor. Claude = chef lain yang harus kamu undang + bayar tiketnya sendiri. **Tidak ikut** Cloudflare free, **tidak ikut** login Google `agy`.

Dua pola:

| Pola | Buat apa | Syarat |
|---|---|---|
| **A. Claude Code + MCP** | Claude chat memanggil tool `analyze_cv` / `ocr_document` / `general_suggest` → tool itu memanggil pipeline kita | Install Claude Code + login akun Claude |
| **B. Judge offline** | Skor CV di benchmark (bukan runtime API) | Akses model Claude (Pro / API) |

**Pola A — sambungkan Claude Code ke repo ini:**

```powershell
npm install -g @anthropic-ai/claude-code
cd D:\portofolio\OCR-with-llm

# opsi 1: daftar MCP manual
claude mcp add ocr-clef -- python -m mcp_server.server

# opsi 2: pakai file .mcp.json di root repo (sudah ada)
```

Pastikan:
- Claude Code sudah **login** (akun Claude berbayar / plan yang mendukung),
- `PYTHONPATH` mengarah ke root repo (sudah di [`.mcp.json`](.mcp.json)),
- Provider di `.env` (`gemini` atau `cloudflare`) sudah siap — MCP memakai pipeline yang sama.

Di Claude Code bilang misalnya: *“Pakai tool analyze_cv untuk file ini…”*. Claude **tidak** ganti Gemini/Clef; dia **memanggil** API/pipeline kita.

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

### Contoh 6 — Claude Code “konsumsi” lewat MCP (bukan HTTP langsung)

Claude tidak wajib curl. Setelah MCP `ocr-clef` aktif, Claude memanggil tool → tool menjalankan pipeline Python yang sama dengan API. Hasilnya balik ke chat Claude.

Alur:

```text
Kamu di Claude Code
   → tool analyze_cv(path, …)
      → Gemini atau Cloudflare (sesuai .env / argumen)
         → jawaban ke Claude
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
| Claude MCP tidak muncul | Cek `claude mcp list`, `.mcp.json`, `PYTHONPATH`, Claude Code sudah login |
| App luar timeout | Naikkan timeout client; model `xhigh` + samples besar lambat |
| App luar tidak nyambung | API harus `0.0.0.0`, firewall port 8000, pakai IP benar (bukan hanya localhost di mesin lain) |
| Import error script | `$env:PYTHONPATH` = root repo |

---

## Checklist “sudah siap”

- [ ] `.venv` + `pip install -r requirements.txt`
- [ ] Gemini: `agy` login OK **atau** Cloudflare: token di `.env`
- [ ] (Opsional) Claude Code + MCP `ocr-clef` kalau mau chat-driven
- [ ] `uvicorn` di `:8000`, `/health` OK
- [ ] Satu hit dari curl / Swagger / app luar sukses
