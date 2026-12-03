# How to start (ELI5)

Repo ini = **satu dapur API** di mesin kamu. Praktik yang disarankan: **semuanya di 1 VM** (sebut saja **VM A**).

Detail endpoint: [README.md](README.md). Cost / kuota: [benchmark.md](benchmark.md).

---

## Praktik: semua di 1 VM (VM A) — ini yang dipakai sehari-hari

**Jangan pecah-pecah** ke banyak mesin dulu. Di **VM A** yang sama:

| Yang ada di VM A | Peran |
|---|---|
| **Kode repo** (`OCR-with-llm`) | Dapur FastAPI + pipeline |
| **Python venv** | Menjalankan API / MCP |
| **Gemini (`agy`)** *dan/atau* **Clairic+Clef** | Engine OCR / decide (pilih salah satu atau keduanya) |
| **Claude Code** (opsional) | Chat + tekan tool MCP ke dapur di VM yang sama |
| **curl / Swagger / app test** | Konsumen HTTP ke `localhost:8000` |

```text
┌──────────────────────────── VM A (satu mesin) ────────────────────────────┐
│                                                                           │
│   Kode repo + .venv + .env                                                │
│        │                                                                  │
│        ├─ uvicorn :8000  ←── curl / Swagger / app di VM A (localhost)     │
│        │                                                                  │
│        └─ MCP ocr-clef ←── Claude Code (juga di VM A)                     │
│                │                                                          │
│                ▼                                                          │
│        provider=gemini  →  agy (login Google di VM A)                     │
│        provider=cloudflare → Clairic+Clef (token di .env VM A)            │
│                                                                           │
└───────────────────────────────────────────────────────────────────────────┘
```

**ELI5:** VM A = rumah. Di rumah itu ada dapur (kode API), kompor Gemini dan/atau Clairic+Clef, dan kalau mau ada pelayan Claude. Semua pintu dalam rumah = `localhost`. Tidak perlu IP publik dulu.

### Urutan setup di VM A (copy-paste mental model)

1. Clone kode di VM A → venv → `pip install` → `.env`
2. Pilih dapur: **cuma Gemini** / **cuma Clairic+Clef** / **dua-duanya** (lihat tabel mode di bawah)
3. Login yang dibutuhkan **di VM A**:
   - Gemini → `agy` login di VM A
   - Clairic+Clef → isi token Cloudflare di `.env` VM A
   - Claude → install Claude Code + login akun Claude **di VM A**
4. Cek: `curl http://127.0.0.1:8000/health` dari VM A
5. Pakai:
   - HTTP: `"provider":"gemini"` atau `"cloudflare"`
   - Claude chat: tool MCP `analyze_cv` / `ocr_document` / `general_suggest` (jalan di VM A, memanggil dapur VM A)

### Yang *tidak* perlu di skenario 1 VM

- Tidak perlu API di VM lain
- Tidak perlu Claude di laptop mengarah ke IP VM (itu opsi lanjutan)
- Tidak perlu Gemini API key kalau sudah `agy` OAuth di VM A

> Claude **bukan** pengganti Gemini/Clef. Di VM A, Claude hanya **memanggil** pipeline lewat MCP; yang OCR/decide tetap Gemini atau Clairic+Clef yang juga ada di VM A.

---

## Pilih mode di VM A: cuma Gemini / cuma Clairic+Clef / + Claude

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

### 3) Claude di VM A yang sama — butuh akun Claude **terpisah**

**Ibarat:** di rumah VM A, Gemini/Cloudflare = kompor; Claude = pelayan yang tekan tombol dapur. Tiket Claude **bayar sendiri**.

**Praktik default = Claude Code juga di VM A** (bukan di laptop). Satu SSH/RDP ke VM A, semua beres.

---

## Step-by-step di VM A: kode + Gemini/Clef + Claude (satu mesin)

Ini alur **all-in-one**. Semua perintah di bawah dijalankan **di VM A**.

```text
VM A
├── OCR-with-llm/          ← kode
├── .venv + .env           ← runtime
├── agy  (opsional)        ← Gemini
├── CLOUDFLARE_* (opsional)← Clairic+Clef
├── uvicorn :8000          ← HTTP lokal
└── Claude Code + MCP      ← chat memanggil dapur lokal
```

### A. Pasang kode + backend di VM A

1. **SSH/RDP ke VM A**, clone repo, buat venv, install deps:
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

2. **Di VM A, pilih dapur backend (wajib minimal satu):**
   - Gemini: install `agy` **di VM A**, login Google kantor, `DEFAULT_PROVIDER=gemini`.
   - Atau Cloudflare: isi `CLOUDFLARE_*` di `.env` **VM A**, `DEFAULT_PROVIDER=cloudflare`.
   - Boleh keduanya; ganti per request dengan `"provider"`.

3. **Smoke dari VM A (tanpa Claude dulu):**
   ```bash
   export PYTHONPATH=.
   # Windows: $env:PYTHONPATH = (pwd)
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   # terminal lain di VM A:
   curl http://127.0.0.1:8000/health
   ```
   Kalau health OK, dapur lokal hidup. MCP nanti bisa panggil pipeline tanpa wajib biarkan uvicorn nyala, tapi health check tetap penting.

### B. Pasang Claude Code di VM A yang sama

4. **Install Node + Claude Code di VM A:**
   ```bash
   # butuh Node.js 18+
   npm install -g @anthropic-ai/claude-code
   claude   # login akun Claude (browser / device flow) — di VM A
   ```

5. **Daftarkan MCP dari folder repo di VM A:**
   ```bash
   cd ~/OCR-with-llm
   source .venv/bin/activate
   export PYTHONPATH=.

   claude mcp add ocr-clef -- python -m mcp_server.server
   # atau buka Claude Code dari folder repo agar .mcp.json terbaca
   ```

6. **Cek di VM A:**
   ```bash
   claude mcp list
   # harus ada ocr-clef
   ```

7. **Pakai Claude Code di VM A** (file PDF juga di VM A):
   - *“Pakai tool `analyze_cv` untuk `/home/.../cv.pdf`, provider gemini …”*
   - *“Pakai `ocr_document` … provider cloudflare.”*
   - *“Pakai `general_suggest` …”*

8. **Ganti dapur dari chat:** argumen `provider="gemini"` atau `provider="cloudflare"`. Kalau cuma Gemini di VM A, selalu sebut `provider=gemini` (default tool MCP sering `cloudflare`).

**Windows VM A** — PATH + venv:

```powershell
cd D:\portofolio\OCR-with-llm
.\.venv\Scripts\activate
$env:PYTHONPATH = "D:\portofolio\OCR-with-llm"
$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path
claude mcp add ocr-clef -- python -m mcp_server.server
```

### C. Cara pakai sehari-hari di VM A saja

| Kebutuhan | Di VM A lakukan |
|---|---|
| App / script hit API | `uvicorn` + `curl http://127.0.0.1:8000/...` + `"provider":"gemini"` atau `"cloudflare"` |
| Chat Claude analisis PDF | Claude Code + MCP; PDF path lokal VM A |
| Cuma Gemini | Mode A; skip Cloudflare & boleh skip Claude |
| Cuma Clairic+Clef | Mode B; skip `agy` & boleh skip Claude |
| Gemini + Clairic + Claude | Pasang A+B+Claude Code di VM A; pilih provider per request/tool |

### Lanjutan (bukan praktik default): laptop di luar VM A

Hanya jika terpaksa memisahkan mesin. API di VM A (`--host 0.0.0.0`), konsumen di laptop hit `http://IP_VM_A:8000`. Claude di laptop **tidak** otomatis dapat MCP ke VM A — lebih ribet. **Untuk practice / demo, tetap satukan di VM A.**

---

## Install & jalankan API (di VM A)

```powershell
cd D:\portofolio\OCR-with-llm

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# edit .env — pilih gemini dan/atau cloudflare

$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path   # jika gemini
$env:PYTHONPATH = "D:\portofolio\OCR-with-llm"
```

Lanjut ke bagian **expose** di bawah (pilih `127.0.0.1` atau `0.0.0.0`).

---

## 1) Cara expose API

**ELI5:** “expose” = membuka pintu dapur supaya ada yang bisa ketuk. Tanpa expose yang benar, app luar dapat *connection refused*.

### Level A — hanya di dalam VM A (paling aman, practice default)

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

| Item | Nilai |
|---|---|
| Base URL dari **dalam VM A** | `http://127.0.0.1:8000` |
| Swagger | http://127.0.0.1:8000/docs |
| Health | http://127.0.0.1:8000/health |
| Bisa diakses laptop/mesin lain? | **Tidak** (pintu terkunci ke dalam rumah) |

Cukup untuk: curl di VM A, Swagger di browser VM A, Claude MCP di VM A.

### Level B — expose ke LAN / mesin lain (HRIS, laptop, VM B)

Butuh tiga hal: **listen semua interface**, **tahu IP VM A**, **buka firewall**.

**1. Jalankan API mendengar semua IP:**

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
# jangan pakai 127.0.0.1 kalau mau diakses dari luar VM
```

**2. Cari IP VM A:**

```powershell
# Windows
ipconfig
# lihat IPv4, contoh 10.10.1.25

# Linux
hostname -I
# atau: ip -4 addr
```

**3. Buka port 8000 di firewall VM A:**

```powershell
# Windows (Admin PowerShell) — izinkan inbound TCP 8000
New-NetFirewallRule -DisplayName "OCR API 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
```

```bash
# Linux (ufw contoh)
sudo ufw allow 8000/tcp
sudo ufw reload
```

**4. Dari mesin lain uji:**

```text
http://IP_VM_A:8000/health
http://IP_VM_A:8000/docs
```

Contoh: `http://10.10.1.25:8000/health`

```text
┌──────── VM A ────────┐         ┌── Laptop / App / VM B ──┐
│ uvicorn 0.0.0.0:8000 │ ◄─LAN─ │ GET/POST http://IP:8000 │
│ Gemini / Clairic     │         │ (bukan localhost!)      │
└──────────────────────┘         └─────────────────────────┘
```

### Level C — expose ke internet (hati-hati)

API ini **belum punya API key / login bawaan**. Jangan buka port 8000 mentah ke publik.

Praktik aman:

1. Tetap `uvicorn` di `127.0.0.1:8000` di VM A  
2. Depan-i dengan **nginx / Caddy** + HTTPS  
3. Tambah auth (Basic Auth, VPN, Cloudflare Tunnel, reverse proxy + token)  
4. Atau akses hanya lewat **VPN kantor** (Level B di jaringan internal)

---

## 2) Cara consume API (aplikasi luar)

**ELI5:** “consume” = aplikasi ketuk pintu dengan **HTTP request**, terima **JSON**. App **tidak perlu** tahu Clairic/Gemini — cukup base URL + path + body.

### Kontrak singkat

| Langkah | Yang dilakukan app |
|---|---|
| 1 | Simpan `BASE_URL` = `http://127.0.0.1:8000` (sama VM) **atau** `http://IP_VM_A:8000` (beda mesin) |
| 2 | `GET {BASE_URL}/health` — harus 200 |
| 3 | `POST` ke endpoint yang sesuai (tabel di bawah) |
| 4 | Set `"provider": "gemini"` atau `"cloudflare"` di JSON / form |
| 5 | Timeout client **60–180 detik** (xhigh + samples lambat) |
| 6 | Baca JSON response (`suggestion`, `recommendation`, `ocr`, dll.) |

### Endpoint

| Mau apa | Method | Path | Body |
|---|---|---|---|
| Cek hidup | GET | `/health` | — |
| Saran / analisis teks | POST | `/api/v1/general/text` | JSON |
| Saran + upload file | POST | `/api/v1/general` | multipart: `file` + `request` (string JSON) |
| OCR saja | POST | `/api/v1/ocr` | multipart + `provider` |
| HR: teks → keputusan | POST | `/api/v1/recommend` | JSON |
| HR: PDF → extract + keputusan | POST | `/api/v1/analyze` | multipart: `file` + `request` |

Kalau `provider` dihilangkan → pakai `DEFAULT_PROVIDER` di `.env` VM A.

### Alur consume (gambaran)

```text
App HRIS / script / n8n / Postman
   │
   │  1) GET  /health
   │  2) POST /api/v1/analyze   (atau /general/text)
   │        header/body + optional file
   │        provider=gemini|cloudflare
   ▼
VM A  uvicorn :8000
   │
   ▼
Gemini agy  atau  Clairic+Clef
   │
   ▼
JSON balik ke app  →  app simpan / tampilkan hasil
```

### Contoh 1 — curl teks (dari VM A pakai 127.0.0.1; dari laptop ganti IP)

```powershell
$BASE = "http://127.0.0.1:8000"   # atau http://10.10.1.25:8000
curl "$BASE/health"
curl -X POST "$BASE/api/v1/general/text" `
  -H "Content-Type: application/json" `
  -d '{
    "purpose": "Sarankan perbaikan CV junior data analyst",
    "text": "Punya Python dan satu project ML",
    "output_style": "suggestion",
    "lang": "id",
    "provider": "gemini"
  }'
```

### Contoh 2 — curl upload CV

```powershell
$BASE = "http://127.0.0.1:8000"
curl -X POST "$BASE/api/v1/analyze" `
  -F "file=@C:\path\to\cv.pdf" `
  -F 'request={"task":"skill_match","context":"Backend Engineer","requirements":["Python","SQL","Docker"],"threshold":0.6,"explain":true,"lang":"id","provider":"gemini"}'

# Multi-posisi (bukan ML-only)
curl -X POST "$BASE/api/v1/analyze" `
  -F "file=@C:\path\to\cv.pdf" `
  -F 'request={"task":"position_recommend","target_roles":["Backend Engineer","UI/UX Designer","Product Manager","Finance / Accounting"],"provider":"claude","explain":true,"lang":"id"}'
```

### Contoh 3 — JavaScript / Node (fetch)

```javascript
const BASE = process.env.OCR_API_BASE || "http://127.0.0.1:8000";

const health = await fetch(`${BASE}/health`);
console.log(await health.json());

const res = await fetch(`${BASE}/api/v1/general/text`, {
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
import json, os, requests

BASE = os.environ.get("OCR_API_BASE", "http://127.0.0.1:8000")
print(requests.get(f"{BASE}/health", timeout=30).json())

request = {
    "task": "position_recommend",
    "target_roles": ["Backend Engineer", "UI/UX Designer", "Product Manager", "Finance / Accounting"],
    "threshold": 0.6,
    "explain": True,
    "lang": "id",
    "provider": "claude",  # atau "gemini"
}
with open("cv.pdf", "rb") as f:
    r = requests.post(
        f"{BASE}/api/v1/analyze",
        files={"file": ("cv.pdf", f, "application/pdf")},
        data={"request": json.dumps(request)},
        timeout=300,
    )
r.raise_for_status()
print(r.json())
```

### Contoh 5 — set di aplikasi luar (Laravel / Nest / n8n / dll.)

Di config app konsumen:

```env
OCR_API_BASE=http://10.10.1.25:8000
```

Lalu setiap call:

1. `GET {OCR_API_BASE}/health`
2. `POST {OCR_API_BASE}/api/v1/...` seperti contoh di atas  
3. Timeout panjang; handle HTTP 429 (Cloudflare neurons) / 502 (agy timeout)

### Contoh 6 — Claude di VM A (bukan HTTP, tapi “consume” lewat MCP)

Claude Code di VM A memanggil tool → pipeline lokal (sama dapur dengan API).  
Langkah: [Step-by-step di VM A](#step-by-step-di-vm-a-kode--geminiclef--claude-satu-mesin).

```text
Claude Code (VM A) → MCP tool → Gemini / Clairic+Clef (VM A) → jawaban chat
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

## Checklist “sudah siap” (semua di VM A)

- [ ] Kode + `.venv` + `.env` ada di **VM A**
- [ ] Mode dipilih: **cuma Gemini** / **cuma Clairic+Clef** / **+ Claude** (semua komponen di VM A)
- [ ] Backend di VM A: `agy` OK **dan/atau** Cloudflare token OK
- [ ] Kalau Claude: Claude Code **di VM A** + `claude mcp list` → `ocr-clef`
- [ ] API di-expose: Level A (`127.0.0.1`) atau Level B (`0.0.0.0` + firewall + IP)
- [ ] Dari VM A: `curl http://127.0.0.1:8000/health` OK
- [ ] Satu consume sukses: curl / app luar / tool Claude (pakai `BASE_URL` yang benar)
