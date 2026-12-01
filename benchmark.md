# Benchmark: Clairic+Clef vs Gemini (agy) vs Claude

Perbandingan skor rekomendasi CV untuk role **Junior Machine Learning / Data Analyst**.

| Item | Detail |
|---|---|
| Dataset | 4 CV di `ai_forecasting/data` |
| Requirements | Python, Machine Learning, Deep Learning, SQL, Data Analysis, Tableau |
| Match threshold | skill ≥ **0.6** |
| Fit score | `overall_fit / 4` (0–1) |
| Decisions | `strongly_recommend` · `consider` · `not_recommended` |

---

## Run config (wajib dibaca)

Setiap provider dijalankan dengan **extract independen** (tidak saling meminjam teks OCR), lalu decide dengan rubrik skill yang sama.

### A. Clairic + Clef (Cloudflare)

| Parameter | Nilai |
|---|---|
| Extract model | **Clairic** (`clairic`) |
| Decide model | **Clef** (`clef`) |
| Effort / sampling | native calibrated probabilities (1 pass) |
| Tanggal run | 2026-11-30 |
| Output | `results/cv_clairic_clef_results.json` |

### B. Gemini via Antigravity (`agy`)

| Parameter | Nilai |
|---|---|
| CLI | Antigravity **`agy`** (OAuth Google, no API key) |
| Model ID | **`gemini-4-hydrogen-xhigh`** |
| Model label | Gemini 4 Hydrogen (**XHigh** effort) |
| Effort tier | **xhigh** (opsi CLI: `low` · `medium` · `high` · **`xhigh`**) |
| Self-consistency | **`GEMINI_SAMPLES=2`** (2 independent decide samples, lalu aggregate) |
| Extract path | **Re-OCR/extract lokal** `pymupdf` text-layer → Gemini structure JSON (**bukan** teks Clairic) |
| Timeout | `GEMINI_TIMEOUT=180`s (1× long-suggestion timeout di Ryan; decide tetap ada) |
| Tanggal run | 2026-12-01 |
| Output | `results/cv_gemini_results.json` |

> Run lama (`gemini-4-hydrogen-low`) **diganti** oleh run ini. Jangan bandingkan angka lama dengan tabel di bawah.

### C. Claude (judge)

| Parameter | Nilai |
|---|---|
| Judge model | **`claude-opus-5-5`** |
| Effort | single-pass judge (tidak multi-sample) |
| Extract path | **Re-OCR independen** `pymupdf` text-layer dari PDF asli → `results/cv_reocr_pymupdf.json` (**bukan** teks Clairic) |
| Tanggal run | 2026-12-01 |
| Output | `results/cv_claude_results.json` |

### OCR char coverage (extract independen)

| Candidate | Clairic chars | pymupdf re-OCR (Claude input) | Gemini structured chars (setelah pymupdf→agy) |
|---|---:|---:|---:|
| Anuva | 2500 | 2905 | 5363 |
| Evelynn | 635 | 1054 | 2149 |
| Ryan | 1352 | 737 | 1497 |
| Christian | 1316 | 904 | 2045 |

Catatan: Gemini “chars” = teks terstruktur hasil model (bisa lebih panjang dari raw PDF text). Claude & perbandingan skill memakai **teks re-OCR pymupdf yang sama sumber file**, terpisah dari Clairic.

---

## Cost & kuota (berapa sering bisa hit)

Ringkasan praktis untuk operasi harian / batch CV. Harga Cloudflare bisa berubah — sumber resmi: [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).

### Ringkas

| Provider | Biaya ke kita (setup ini) | Batas praktis | Perlu akun tambahan? |
|---|---|---|---|
| **Clairic + Clef** | **Gratis** di free allocation Workers AI | **~10.000 Neurons / hari** lalu 429 sampai reset | Tidak (pakai Cloudflare account yang sudah ada) |
| **Gemini (`agy`)** | **Praktis tanpa biaya ekstra API** | Mengikuti kuota / fair-use akun Google kantor yang login di Antigravity | Tidak — OAuth akun kantor (`@itgroupinc.asia`) sudah cukup |
| **Claude** | **Berbayar / berlangganan terpisah** | Sesuai plan Claude / Anthropic yang dibeli | **Ya — butuh akun Claude terpisah** (Claude Code / Claude.ai / API), tidak ikut Cloudflare maupun Google kantor |

### Clairic + Clef (free Neurons)

| Item | Nilai |
|---|---|
| Free allocation | **10.000 Neurons / hari** (Workers Free **dan** Paid sama-sama dapat ini dulu) |
| Reset | **00:00 UTC** ≈ **07:00 WIB** |
| Setelah habis (Free) | Request gagal (**429**) sampai reset — tidak auto-bill |
| Setelah habis (Paid) | Lanjut bayar **$0.011 / 1.000 Neurons** |
| Tarif `clairic` | **21.818 Neurons / 1M input** (promo 9.091 berakhir **1 Dec 2026**) |
| Tarif `clef` | **21.818 Neurons / 1M input** |
| Flash hemat | `clairic-flash` 9.091/M · `clef-flash` 3.455/M |

**Hitungan kasar dari ukur 4 CV 1 halaman di project ini** (schema CV penuh):

| Jenis request | ≈ Neurons / PDF | ≈ hit `/analyze` / hari (free 10k) |
|---|---:|---:|
| OCR saja (`/ocr`) | ~2.600 (promo) → ~6.300 (full) | **~3–4** → **~1–2** |
| HR analyze Clairic + Clef (+ explain pendek) | ~2.900–3.100 (promo) → lebih tinggi di full | **~3** → **~1** |
| Analyze + saran panjang | ~3.000–3.200 | **~3** → **~1** |
| `/general` lebih ringan + Clef + saran panjang | ~800–1.200 | **~8–12** |
| `/general/text` (tanpa Clairic) | ~150–400 | **puluhan–ratusan** |

**Intinya free Clairic+Clef:** untuk pipeline HR CV penuh, kira-kira **hanya ~1–3 analyze PDF / hari** setelah tarif full Clairic; bottleneck = extract Clairic (banyak pass), bukan Clef. Batch 4 CV di benchmark ini sudah mendekati / menghajar kuota harian free.

Tips hemat: `clairic-flash` + `clef-flash`, `explain=false`, atau extract sekali lalu decide dari teks.

### Gemini via `agy` (akun kantor)

| Item | Nilai |
|---|---|
| Auth | OAuth Antigravity — **tanpa API key**, tanpa charge Cloudflare |
| Akun | Google **kantor** yang sudah login di `agy` |
| Biaya tambahan project ini | **Tidak** (tidak pakai Gemini API key billing terpisah) |
| Limit | Mengikuti kebijakan / kuota produk Google pada akun tersebut (bukan Neurons CF). Untuk praktik internal: **boleh dipakai longgar** dibanding free Clairic |
| Cost per `/analyze` (benchmark) | 1× extract-structure + **`GEMINI_SAMPLES` decide** + 1× suggestion ≈ **1 + 2 + 1 = 4 `agy` calls / PDF** (samples=2); production default samples=5 → ≈ **7 calls / PDF** |
| Catatan | Effort **`xhigh`** lebih lambat / berat; timeout 180s bisa kena di saran panjang |

### Claude (akun terpisah)

| Item | Nilai |
|---|---|
| Dipakai di benchmark sebagai | Judge offline (`claude-opus-5-5`) atas teks re-OCR |
| **Akun** | **Harus ada Claude terpisah** — tidak termasuk Cloudflare free tier, tidak termasuk Google/agy kantor |
| Opsi akses | Claude.ai Pro/Team, Claude Code subscription, atau Anthropic API key (billing terpisah) |
| Biaya ke org | **Tambahan** (langganan atau pay-per-token API) — angka mengikuti plan yang dibeli, bukan dihitung dari Neurons |
| MCP di repo | `ocr-clef` MCP bisa dipanggil dari Claude Code **setelah** Claude Code terpasang + login |
| Tanpa akun Claude | Provider Claude **tidak bisa** dijalankan sebagai runtime; tetap bisa pakai Clairic+Clef dan/atau Gemini `agy` |

### Rekomendasi biaya untuk operasi

1. **Dev / volume harian kecil (≤~3 CV analyze/hari):** Clairic+Clef free masih cukup; pantau dashboard Neurons.
2. **Batch / demo sering / volume lebih besar:** utamakan **Gemini `agy` + akun kantor** (tanpa makan 10k Neurons).
3. **Gold judge / review kualitas:** Claude **opsional** — siapkan anggaran & akun Claude terpisah; jangan anggap “gratis ikut kantor Google”.
4. Campuran praktis: extract/decide rutin di **agy**, cadangan kalibrasi di **Clef**, audit sampel di **Claude**.

---

## 1. Decision & fit (side-by-side)

| Candidate | File | Clairic+Clef | fit | Gemini xhigh | fit | Claude (re-OCR) | fit |
|---|---|---|---:|---|---:|---|---:|
| ANUVA GOYAL | AnuvaGoyal_Latex.pdf | consider | 0.565 | consider | 0.625 | **strongly_recommend** | 0.875 |
| EVELYNN ADAMS | candidate_018.pdf | consider | 0.504 | consider | 0.500 | consider | 0.625 |
| Ryan Nelson | candidate_042.pdf | consider | 0.370 | consider | 0.375 | **not_recommended** | 0.375 |
| Christian Von Kelin | candidate_056.pdf | consider | 0.468 | consider | 0.500 | consider | 0.750 |

### Ranking by fit

| Rank | Clairic+Clef | Gemini `xhigh` (samples=2) | Claude re-OCR |
|---:|---|---|---|
| 1 | Anuva (0.57) | Anuva (0.625) | Anuva (0.875) |
| 2 | Evelynn (0.50) | Evelynn / Christian (0.50) | Christian (0.75) |
| 3 | Christian (0.47) | Ryan (0.375) | Evelynn (0.625) |
| 4 | Ryan (0.37) | — | Ryan (0.375) |

**Agreement:** Anuva teratas, Ryan terbawah di ketiga sistem.  
**Dengan xhigh:** Gemini lebih konservatif (semua `consider`) dibanding run `low` sebelumnya yang menaikkan Anuva ke `strongly_recommend`. Claude tetap paling tegas di Anuva (strong) dan Ryan (not recommended).

---

## 2. Decision probabilities

### Clairic + Clef (native)

| Candidate | strongly_recommend | consider | not_recommended |
|---|---:|---:|---:|
| Anuva | 0.413 | **0.545** | 0.043 |
| Evelynn | 0.309 | **0.622** | 0.070 |
| Ryan | 0.063 | **0.628** | 0.309 |
| Christian | 0.116 | **0.777** | 0.107 |

### Gemini `gemini-4-hydrogen-xhigh` (self-consistency, samples=2)

| Candidate | strongly_recommend | consider | not_recommended | sample agreement |
|---|---:|---:|---:|---:|
| Anuva | 0.00 | **1.00** | 0.00 | 0.879 |
| Evelynn | 0.00 | **1.00** | 0.00 | 0.901 |
| Ryan | 0.00 | **0.50** | 0.50 | 0.911 |
| Christian | 0.00 | **1.00** | 0.00 | 0.890 |

Claude: single-judge (tidak ada distribusi multi-sample).

---

## 3. Skill presence (noul / probability)

Skala 0–1. **Bold** = matched (≥ 0.6).

### Anuva Goyal

| Skill | Clairic+Clef | Gemini xhigh | Claude re-OCR |
|---|---:|---:|---:|
| Python | **0.959** | **0.975** | **0.90** |
| Machine Learning | **0.964** | **0.970** | **0.90** |
| Deep Learning | **0.940** | **0.945** | **0.85** |
| SQL | **0.941** | **0.700** | **0.60** |
| Data Analysis | 0.469 | **0.765** | **0.60** |
| Tableau | 0.018 | 0.020 | 0.00 |
| overall_fit (0–4) | 2.26 | 2.50 | 3.50 |

### Evelynn Adams

| Skill | Clairic+Clef | Gemini xhigh | Claude re-OCR |
|---|---:|---:|---:|
| Python | **0.940** | **0.970** | **0.80** |
| Machine Learning | **0.970** | **0.925** | **0.75** |
| Deep Learning | **0.949** | **0.925** | **0.75** |
| SQL | 0.016 | 0.025 | 0.00 |
| Data Analysis | 0.333 | 0.500 | 0.50 |
| Tableau | 0.013 | 0.020 | 0.00 |
| overall_fit (0–4) | 2.02 | 2.15 | 2.50 |

### Ryan Nelson

| Skill | Clairic+Clef | Gemini xhigh | Claude re-OCR |
|---|---:|---:|---:|
| Python | **0.944** | **0.815** | 0.50 |
| Machine Learning | **0.971** | **0.885** | **0.60** |
| Deep Learning | 0.015 | 0.135 | 0.10 |
| SQL | 0.012 | 0.040 | 0.00 |
| Data Analysis | 0.087 | 0.165 | 0.10 |
| Tableau | 0.010 | 0.020 | 0.00 |
| overall_fit (0–4) | 1.48 | 1.50 | 1.50 |

### Christian Von Kelin

| Skill | Clairic+Clef | Gemini xhigh | Claude re-OCR |
|---|---:|---:|---:|
| Python | **0.950** | **0.875** | **0.65** |
| Machine Learning | **0.961** | **0.835** | **0.60** |
| Deep Learning | 0.015 | 0.030 | 0.00 |
| SQL | 0.016 | 0.045 | 0.00 |
| Data Analysis | **0.977** | **0.955** | **0.85** |
| Tableau | **0.970** | **0.735** | **0.70** |
| overall_fit (0–4) | 1.87 | 1.98 | 3.00 |

### Matched skills (≥ 0.6)

| Candidate | Clairic+Clef | Gemini xhigh | Claude re-OCR |
|---|---|---|---|
| Anuva | Python, ML, DL, SQL | Python, ML, DL, SQL, Data Analysis | Python, ML, DL, SQL, Data Analysis |
| Evelynn | Python, ML, DL | Python, ML, DL | Python, ML, DL |
| Ryan | Python, ML | Python, ML | ML |
| Christian | Python, ML, Data Analysis, Tableau | Python, ML, Data Analysis, Tableau | Python, ML, Data Analysis, Tableau |

---

## 4. Takeaways

1. **Extract harus independen** — Claude sekarang pakai **re-OCR pymupdf** (`cv_reocr_pymupdf.json`), bukan teks Clairic. Gemini juga dari pymupdf → structure, bukan Clairic.
2. **Model Gemini harus eksplisit:** benchmark ini = **`gemini-4-hydrogen-xhigh`** + effort **`xhigh`** + **`GEMINI_SAMPLES=2`**.
3. **xhigh lebih hati-hati** dari run `low` sebelumnya: Anuva turun dari strongly_recommend → consider; fit cohort lebih dekat ke Clef.
4. **Clef** tetap semua `consider` dengan ranking mirip; probabilitas native berguna untuk kalibrasi.
5. **Claude** paling tinggi di Anuva (0.875) setelah melihat text-layer lengkap (project NLP/OCR/BERT dll. yang sempat terpotong di Clairic preview pendek).

---

## 5. Cara reproduce

```powershell
cd D:\portofolio\OCR-with-llm
.\.venv\Scripts\activate
$env:PYTHONPATH = "D:\portofolio\OCR-with-llm"

# A) Clairic + Clef
python scripts\batch_cv_test.py

# B) Gemini Hydrogen XHigh via agy
$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path
$env:DEFAULT_PROVIDER = "gemini"
$env:GEMINI_MODEL = "gemini-4-hydrogen-xhigh"   # effort = xhigh
$env:GEMINI_SAMPLES = "2"                       # self-consistency samples
$env:GEMINI_ALLOW_API_KEY = "false"
python scripts\batch_cv_gemini_test.py

# C) Independent re-OCR text for Claude judge
python -c "import json,pymupdf; from pathlib import Path; ..."  # atau pakai results/cv_reocr_pymupdf.json yang sudah ada
# lalu skor dengan claude-opus-5-5 → results/cv_claude_results.json
```

Cek model yang tersedia:

```powershell
agy models
# gemini-4-hydrogen-low | medium | high | xhigh
```
