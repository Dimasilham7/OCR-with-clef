# Benchmark: Clairic+Clef vs Antigravity (agy) vs Claude

Perbandingan skor rekomendasi CV untuk role **Junior Machine Learning / Data Analyst**.

| Item | Detail |
|---|---|
| Dataset | 4 CV di `ai_forecasting/data` |
| Requirements | Python, Machine Learning, Deep Learning, SQL, Data Analysis, Tableau |
| Match threshold | skill ≥ **0.6** |
| Fit score | `overall_fit / 4` (0–1) |
| Decisions | `strongly_recommend` · `consider` · `not_recommended` |

## Providers

| Label | Stack | Tanggal run | Catatan |
|---|---|---|---|
| **Clairic + Clef** | Cloudflare Workers AI — Clairic extract + Clef decide | 2026-11-30 | Probabilitas native Clef (calibrated) |
| **agy (Gemini)** | Antigravity CLI `agy` · model `gemini-4-hydrogen-low` · `GEMINI_SAMPLES=2` | 2026-12-01 | Self-consistency; PDF → text lokal (pymupdf) lalu agy |
| **Claude** | Claude Opus (`claude-opus-5-5`) judge on Clairic-extracted text | 2026-12-01 | Rubrik sama; bukan Claude Code CLI (belum terpasang) |

Sumber mentah:

- `results/cv_clairic_clef_results.json` (+ `.xlsx`)
- `results/cv_gemini_results.json` (+ `.xlsx`, `cv_gemini_vs_clef.xlsx`)
- `results/cv_claude_results.json`

---

## 1. Decision & fit (side-by-side)

| Candidate | File | Clairic+Clef | fit | agy (Gemini) | fit | Claude | fit |
|---|---|---|---:|---|---:|---|---:|
| ANUVA GOYAL | AnuvaGoyal_Latex.pdf | consider | 0.565 | **strongly_recommend** | 0.75 | **strongly_recommend** | 0.75 |
| EVELYNN ADAMS | candidate_018.pdf | consider | 0.504 | consider | 0.75 | consider | 0.50 |
| Ryan Nelson | candidate_042.pdf | consider | 0.370 | consider | 0.50 | **not_recommended** | 0.25 |
| Christian Von Kelin | candidate_056.pdf | consider | 0.468 | consider | 0.625 | **strongly_recommend** | 0.75 |

### Ranking by fit

| Rank | Clairic+Clef | agy (Gemini) | Claude |
|---:|---|---|---|
| 1 | Anuva (0.57) | Anuva (0.75) / Evelynn (0.75) | Anuva (0.75) / Christian (0.75) |
| 2 | Evelynn (0.50) | Christian (0.625) | Evelynn (0.50) |
| 3 | Christian (0.47) | Ryan (0.50) | Ryan (0.25) |
| 4 | Ryan (0.37) | — | — |

**Agreement:** ketiga setuju Anuva paling kuat di antara cohort, dan Ryan paling lemah.  
**Disagreement utama:** Clef tetap `consider` untuk semua (probabilitas tersebar); agy & Claude lebih berani naik/turun kelas keputusan. Claude menaikkan Christian (analis+Tableau) dan menurunkan Ryan lebih tegas dari agy.

---

## 2. Decision probabilities

### Clairic + Clef (native)

| Candidate | strongly_recommend | consider | not_recommended |
|---|---:|---:|---:|
| Anuva | 0.413 | **0.545** | 0.043 |
| Evelynn | 0.309 | **0.622** | 0.070 |
| Ryan | 0.063 | **0.628** | 0.309 |
| Christian | 0.116 | **0.777** | 0.107 |

### agy / Gemini (self-consistency, samples=2)

| Candidate | strongly_recommend | consider | not_recommended | agreement |
|---|---:|---:|---:|---:|
| Anuva | **1.00** | 0.00 | 0.00 | 0.894 |
| Evelynn | 0.00 | **1.00** | 0.00 | 0.915 |
| Ryan | 0.00 | **1.00** | 0.00 | 0.920 |
| Christian | 0.00 | **1.00** | 0.00 | 0.891 |

Claude: single-judge (tidak ada distribusi probabilitas multi-sample).

---

## 3. Skill presence (noul / probability)

Skala 0–1. **Bold** = matched (≥ 0.6).

### Anuva Goyal

| Skill | Clairic+Clef | agy | Claude |
|---|---:|---:|---:|
| Python | **0.959** | **0.980** | **0.95** |
| Machine Learning | **0.964** | **0.975** | **0.85** |
| Deep Learning | **0.940** | **0.950** | **0.80** |
| SQL | **0.941** | **0.725** | **0.80** |
| Data Analysis | 0.469 | **0.775** | 0.40 |
| Tableau | 0.018 | 0.015 | 0.00 |
| overall_fit (0–4) | 2.26 | 3.10 | 3.00 |

### Evelynn Adams

| Skill | Clairic+Clef | agy | Claude |
|---|---:|---:|---:|
| Python | **0.940** | **0.950** | **0.80** |
| Machine Learning | **0.970** | **0.900** | **0.80** |
| Deep Learning | **0.949** | **0.900** | **0.75** |
| SQL | 0.016 | 0.050 | 0.05 |
| Data Analysis | 0.333 | **0.675** | 0.35 |
| Tableau | 0.013 | 0.050 | 0.00 |
| overall_fit (0–4) | 2.02 | 2.60 | 2.00 |

### Ryan Nelson

| Skill | Clairic+Clef | agy | Claude |
|---|---:|---:|---:|
| Python | **0.944** | **0.850** | **0.80** |
| Machine Learning | **0.971** | **0.900** | **0.75** |
| Deep Learning | 0.015 | 0.200 | 0.30 |
| SQL | 0.012 | 0.035 | 0.05 |
| Data Analysis | 0.087 | 0.150 | 0.10 |
| Tableau | 0.010 | 0.035 | 0.00 |
| overall_fit (0–4) | 1.48 | 2.00 | 1.00 |

### Christian Von Kelin

| Skill | Clairic+Clef | agy | Claude |
|---|---:|---:|---:|
| Python | **0.950** | **0.900** | **0.85** |
| Machine Learning | **0.961** | **0.825** | **0.80** |
| Deep Learning | 0.015 | 0.050 | 0.10 |
| SQL | 0.016 | 0.050 | 0.10 |
| Data Analysis | **0.977** | **0.950** | **0.95** |
| Tableau | **0.970** | **0.850** | **0.90** |
| overall_fit (0–4) | 1.87 | 2.55 | 3.00 |

### Matched skills (≥ 0.6)

| Candidate | Clairic+Clef | agy | Claude |
|---|---|---|---|
| Anuva | Python, ML, DL, SQL | Python, ML, DL, SQL, Data Analysis | Python, ML, DL, SQL |
| Evelynn | Python, ML, DL | Python, ML, DL, Data Analysis | Python, ML, DL |
| Ryan | Python, ML | Python, ML | Python, ML |
| Christian | Python, ML, Data Analysis, Tableau | Python, ML, Data Analysis, Tableau | Python, ML, Data Analysis, Tableau |

---

## 4. OCR / extract coverage

| Candidate | Clairic chars | Clairic method | agy chars | agy method |
|---:|---:|---|---:|---|
| Anuva | 2500 | clairic | 4332 | local text → gemini_cli |
| Evelynn | 635 | clairic | 1790 | local text → gemini_cli |
| Ryan | 1352 | clairic | 1484 | local text → gemini_cli |
| Christian | 1316 | clairic | 1840 | local text → gemini_cli |

Claude memakai teks hasil Clairic (bukan re-OCR). agy melihat teks PDF lebih lengkap → cenderung lebih tinggi di skill “soft” seperti Data Analysis untuk Anuva/Evelynn.

---

## 5. Takeaways

1. **Clef** paling konservatif: semua `consider`, tapi ranking fit (Anuva > Evelynn > Christian > Ryan) selaras dengan yang lain.
2. **agy** lebih agresif di Anuva (`strongly_recommend`) dan memberi fit lebih tinggi secara keseluruhan; skill noul mirip Clef untuk sinyal kuat (Python/ML/DL/Tableau), beda di Data Analysis edge cases.
3. **Claude** paling diskriminatif antar kandidat: Anuva & Christian `strongly_recommend`, Ryan `not_recommended`. Berguna sebagai “human-like” referee untuk kalibrasi threshold.
4. **Skill agreement tinggi** pada sinyal jelas (Christian → Tableau/DA; Ryan → lemah DA/SQL/DL; Anuva → ML/DL kuat).
5. Untuk production: Clef bagus untuk probabilitas terkalibrasi; agy bagus untuk extract+narasi panjang tanpa API key; Claude bagus sebagai offline gold/judge — belum di-wire sebagai provider runtime.

---

## 6. Cara reproduce

```powershell
# Clairic + Clef (butuh CLOUDFLARE_* di .env)
python scripts/batch_cv_test.py

# agy / Gemini (PATH harus include %LOCALAPPDATA%\agy\bin)
$env:Path = "$env:LOCALAPPDATA\agy\bin;" + $env:Path
$env:DEFAULT_PROVIDER = "gemini"
$env:GEMINI_MODEL = "gemini-4-hydrogen-low"
$env:GEMINI_SAMPLES = "2"
$env:GEMINI_ALLOW_API_KEY = "false"
python scripts/batch_cv_gemini_test.py
```

Claude judge di run ini: skor dari model `claude-opus-5-5` atas teks Clairic → `results/cv_claude_results.json`.
