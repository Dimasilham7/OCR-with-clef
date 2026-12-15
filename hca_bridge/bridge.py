"""HCA bridge: Joget AI queue -> OCR app (/api/v1/analyze, provider claude) -> Joget results.

Runs on the same server as Joget and the OCR app (cron, every minute, as a sudo-capable user):
  1. Requeue jobs stuck in processing/ for more than STUCK_MIN minutes.
  2. Ask the OCR app how many CVs are left today (GET /api/v1/quota, default 40/day) and
     claim at most min(MAX_PER_RUN, remaining) jobs: hca_ai/queue/<cid>.json -> processing/.
     When the daily quota is used up, jobs simply wait in queue/ until the next day.
  3. Send the CV file (or the CV text Joget extracted) plus the Job Requirement to the OCR app.
  4. Map the OCR app answer to the assessment format the Candidate Pipeline shows,
     compute the AI score with the Job Requirement weights, write hca_ai/results/<cid>.json.
  Failures -> results/<cid>.json with status=failed, job moved to failed/.

The Joget volume is root-only, so file access goes through `sudo` (same as the old laptop worker).
Config by environment (or hca_bridge/bridge.env): see DEFAULTS below.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

try:
    import fcntl  # Unix single-instance lock
except ImportError:  # Windows / non-Unix
    fcntl = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parent
DEFAULTS = {
    "HCA_VOLUME": "/var/lib/docker/volumes/jogetdx8_joget-wflow/_data",
    "OCR_API": "http://127.0.0.1:8000",
    "OCR_PROVIDER": "claude",
    "MAX_PER_RUN": "3",
    "STUCK_MIN": "30",
    "HTTP_TIMEOUT": "900",
    "HCA_LANG": "id",
}
GROUPS = ("Must-have Skills", "Nice-to-have Skills", "Experience", "Education")
SAFE = re.compile(r"^[A-Za-z0-9._-]+$")
CV_EXT = (".pdf", ".png", ".jpg", ".jpeg")


def load_config() -> dict[str, str]:
    cfg = dict(DEFAULTS)
    env_file = ROOT / "bridge.env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    for k in DEFAULTS:
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


CFG = load_config()
Q = f"{CFG['HCA_VOLUME']}/hca_ai"
UPLOAD = f"{CFG['HCA_VOLUME']}/app_formuploads/candidate"
LOG_DIR = ROOT / "logs"


def log(msg: str) -> None:
    LOG_DIR.mkdir(exist_ok=True)
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    with open(LOG_DIR / "bridge.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


# ---------- sudo file helpers ----------
def sudo(args: list[str], *, data: bytes | None = None, check: bool = True) -> bytes:
    proc = subprocess.run(["sudo", "-n", *args], input=data, capture_output=True, timeout=120)
    if check and proc.returncode != 0:
        raise RuntimeError(f"sudo {args[0]} failed: {proc.stderr.decode(errors='replace').strip()[:300]}")
    return proc.stdout


def read_bytes(path: str) -> bytes:
    return sudo(["cat", path])


def write_json(path: str, obj: dict) -> None:
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    sudo(["tee", f"{path}.tmp"], data=data)
    sudo(["chown", "1000:1000", f"{path}.tmp"])
    sudo(["mv", f"{path}.tmp", path])


def list_queue(limit: int) -> list[str]:
    out = sudo(["find", f"{Q}/queue", "-maxdepth", "1", "-name", "*.json", "-printf", "%T@ %f\n"], check=False)
    rows = sorted(line.split(" ", 1) for line in out.decode().splitlines() if " " in line)
    return [name for _, name in rows][:limit]


def claim(name: str) -> bool:
    # plain mv fails when another run already took the file
    return subprocess.run(
        ["sudo", "-n", "mv", f"{Q}/queue/{name}", f"{Q}/processing/{name}"], capture_output=True
    ).returncode == 0


# ---------- OCR app call ----------
def split_list(value) -> list[str]:
    if isinstance(value, list):
        items = value
    else:
        items = re.split(r"[,;\n]+", str(value or ""))
    return [s.strip() for s in items if s and str(s).strip()]


def build_request(job: dict) -> tuple[dict, list[str], list[str]]:
    jr = job.get("job_requirement") or {}
    must = split_list(jr.get("must_skills"))
    nice = split_list(jr.get("nice_skills"))
    parts = [
        f"Position: {jr.get('position') or jr.get('label') or '-'} ({jr.get('division') or '-'})",
        f"Job description: {(jr.get('description') or '-')[:1500]}",
        f"Minimum experience: {jr.get('min_exp') or 0} years",
        f"Minimum education: {jr.get('min_edu') or '-'}; preferred majors: {jr.get('majors') or '-'}",
        f"Must-have skills: {', '.join(must) or '-'}",
        f"Nice-to-have skills: {', '.join(nice) or '-'}",
    ]
    req = {
        "task": "skill_match",
        "context": "Screen this CV for the job below. " + " | ".join(parts),
        "requirements": must + nice,
        "threshold": 0.6,
        "explain": True,
        # Screening needs the CV text, not a model rewrite of it: with a PDF text layer this
        # skips the LLM read call entirely (scans are still read by the cheap extract model).
        "extract_fields": False,
        "lang": CFG["HCA_LANG"],
        "provider": CFG["OCR_PROVIDER"],
    }
    return req, must, nice


def multipart(fields: dict[str, str], file: tuple[str, bytes, str]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n".encode()
        out += v.encode("utf-8") + b"\r\n"
    name, content, ctype = file
    out += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode()
    out += content + b"\r\n" + f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class OcrHttpError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(f"OCR app HTTP {status}: {detail}")

    @property
    def quota_exhausted(self) -> bool:
        return self.status == 429 and "cv_daily_limit" in self.detail


def http(path: str, body: bytes, ctype: str) -> dict:
    req = urllib.request.Request(CFG["OCR_API"].rstrip("/") + path, data=body, method="POST")
    req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=float(CFG["HTTP_TIMEOUT"])) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:600]
        raise OcrHttpError(exc.code, detail) from None


def quota_remaining() -> int | None:
    """CVs the OCR app still accepts today; None = unlimited or unknown (the app enforces it)."""
    try:
        with urllib.request.urlopen(CFG["OCR_API"].rstrip("/") + "/api/v1/quota", timeout=10) as r:
            rem = json.loads(r.read().decode("utf-8")).get("remaining")
    except Exception:  # noqa: BLE001
        return None
    return int(rem) if isinstance(rem, (int, float)) else None


def log_quota_full_once() -> None:
    marker = LOG_DIR / f"quota_full_{datetime.now():%Y%m%d}"
    if not marker.exists():
        marker.touch()
        log("daily CV quota reached; queued jobs wait for tomorrow")


def call_ocr_app(job: dict, cid: str, req: dict) -> dict:
    for fn in job.get("cv_files") or []:
        fn = str(fn)
        if not SAFE.match(fn) or not fn.lower().endswith(CV_EXT):
            continue
        content = read_bytes(f"{UPLOAD}/{cid}/{fn}")
        if not content or len(content) > 15 * 1024 * 1024:
            continue
        ctype = "application/pdf" if fn.lower().endswith(".pdf") else "image/jpeg" if fn.lower().endswith(("jpg", "jpeg")) else "image/png"
        body, mp = multipart({"request": json.dumps(req)}, (fn, content, ctype))
        return http("/api/v1/analyze", body, mp)
    text = (job.get("cv_text") or "").strip()
    if not text:
        raise RuntimeError("no readable CV file or CV text in the job")
    payload = dict(req, text=text[:30000], document_type_hint="cv")
    return http("/api/v1/recommend", json.dumps(payload).encode("utf-8"), "application/json")


# ---------- mapping ----------
def prob(ans) -> float | None:
    if isinstance(ans, (int, float)):
        return float(ans)
    if isinstance(ans, dict):
        for k in ("probability", "value", "raw"):
            v = ans.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
            if isinstance(v, dict):
                p = prob(v)
                if p is not None:
                    return p
    return None


def level_score(ans) -> float | None:
    """score question 0..4 -> 0..1"""
    v = None
    if isinstance(ans, dict):
        v = ans.get("score", ans.get("value"))
        if isinstance(v, dict):
            v = v.get("score")
    elif isinstance(ans, (int, float)):
        v = ans
    if isinstance(v, (int, float)):
        return max(0.0, min(1.0, float(v) / 4.0 if v > 1 else float(v)))
    return None


def pct(values: list[float]) -> int | None:
    values = [v for v in values if v is not None]
    return int(round(100 * sum(values) / len(values))) if values else None


def map_result(resp: dict, must: list[str], nice: list[str], job: dict) -> tuple[dict, int | None]:
    rec = resp.get("recommendation") or {}
    details = rec.get("details") or {}
    raw = resp.get("raw_answers") or {}
    by_skill = {d.get("skill"): d.get("probability") for d in details.values() if isinstance(d, dict) and "skill" in d}

    def skill_probs(names):
        return [by_skill.get(n) for n in names if by_skill.get(n) is not None]

    matched = list(rec.get("matched_skills") or [])
    missing = list(rec.get("missing_skills") or [])
    exp = [prob(details.get("meets_min_experience") or raw.get("meets_min_experience")),
           level_score(raw.get("experience_level"))]
    edu = prob(details.get("relevant_education") or raw.get("relevant_education"))

    scores = {
        "Must-have Skills": pct(skill_probs(must)),
        "Nice-to-have Skills": pct(skill_probs(nice)),
        "Experience": pct(exp),
        "Education": pct([edu]),
    }
    reasons = {
        "Must-have Skills": _skill_reason(must, matched),
        "Nice-to-have Skills": _skill_reason(nice, matched),
        "Experience": f"Minimum {job.get('job_requirement', {}).get('min_exp') or 0} years; "
        f"meets minimum p={_fmt(exp[0])}, experience level {_fmt(exp[1])}",
        "Education": f"Relevant education p={_fmt(edu)} (minimum {job.get('job_requirement', {}).get('min_edu') or '-'})",
    }
    criteria = [{"group": g, "score": scores[g], "reason": reasons[g]} for g in GROUPS if scores[g] is not None]
    expl = resp.get("explanation") or {}

    weights = {str(k).lower(): float(v) for k, v in ((job.get("standard") or {}).get("weights") or {}).items()}
    total = wsum = 0.0
    for c in criteria:
        w = weights.get(c["group"].lower())
        if w:
            total += w * c["score"]
            wsum += w
    ai_score = int(round(total / wsum)) if wsum else pct([c["score"] / 100 for c in criteria])

    summary = (expl.get("summary") or "").strip()
    calib = details.get("calibration") or {}
    agreement = calib.get("agreement")
    confidence = "medium" if (calib.get("samples") or 1) <= 1 else ("high" if (agreement or 0) >= 0.8 else "low")
    decision = rec.get("decision") or ("consider" if matched else "not_recommended")

    assessment = {
        "criteria": criteria,
        "recommendation": decision if decision in ("strongly_recommend", "consider", "not_recommended") else "consider",
        "matched_requirements": matched,
        "missing_requirements": missing,
        "strengths": list(expl.get("strengths") or [])[:8] or [f"Terbukti: {m}" for m in matched][:8],
        "next_steps": list(expl.get("next_steps") or [])[:6],
        "gaps": list(expl.get("gaps") or [])[:8] or [f"Tidak ada bukti: {m}" for m in missing][:8],
        "risks": list(expl.get("risks") or [])[:6],
        "summary": summary[:1500],
        "evidence": [{"quote": e.get("quote", ""), "criterion": e.get("criterion") or ""}
                     for e in (expl.get("evidence") or []) if isinstance(e, dict)][:6],
        "confidence": confidence,
        "source": "ocr_app",
        "ocr_method": (resp.get("ocr") or {}).get("method"),
        "ocr_warnings": (resp.get("ocr") or {}).get("warnings") or [],
    }
    return assessment, ai_score


def _skill_reason(names: list[str], matched: list[str]) -> str:
    if not names:
        return "Tidak ada requirement di grup ini"
    hit = [n for n in names if n in matched]
    return f"{len(hit)} dari {len(names)} terpenuhi" + (f": {', '.join(hit)}" if hit else "")


def _fmt(v) -> str:
    return "-" if v is None else f"{v:.2f}"


# ---------- main ----------
def process(name: str) -> bool:
    """Handle one claimed job. Returns False when the run should stop (daily quota used up)."""
    cid = name[:-5]
    started = time.time()
    try:
        job = json.loads(read_bytes(f"{Q}/processing/{name}").decode("utf-8"))
        cid = str(job.get("candidate_id") or cid)
        if not SAFE.match(cid):
            raise RuntimeError("unsafe candidate_id")
        log(f"job {cid} ({(job.get('candidate') or {}).get('full_name')}) start")
        req, must, nice = build_request(job)
        resp = call_ocr_app(job, cid, req)
        assessment, score = map_result(resp, must, nice, job)
        result = {
            "candidate_id": cid,
            "job_id": job.get("job_id"),
            "jr_id": (job.get("job_requirement") or {}).get("id"),
            "status": "done",
            "scored_at": f"{datetime.now():%Y-%m-%d %H:%M}",
            "model": f"OCR app / {CFG['OCR_PROVIDER']}",
            "ai_score": score,
            "threshold": (job.get("standard") or {}).get("threshold"),
            "assessment": assessment,
            "duration_s": int(time.time() - started),
        }
        write_json(f"{Q}/results/{cid}.json", result)
        sudo(["rm", "-f", f"{Q}/processing/{name}"])
        log(f"job {cid} done: score={score} rec={assessment['recommendation']} in {result['duration_s']}s")
    except OcrHttpError as exc:
        if exc.quota_exhausted:
            # Not a failure: put it back, it is scored once the quota resets.
            sudo(["mv", f"{Q}/processing/{name}", f"{Q}/queue/{name}"], check=False)
            log_quota_full_once()
            return False
        _fail(cid, name, exc)
    except Exception as exc:  # noqa: BLE001
        _fail(cid, name, exc)
    return True


def _fail(cid: str, name: str, exc: Exception) -> None:
    msg = str(exc)[:800]
    log(f"job {cid} FAILED: {msg}")
    try:
        write_json(f"{Q}/results/{cid}.json", {
            "candidate_id": cid, "status": "failed",
            "scored_at": f"{datetime.now():%Y-%m-%d %H:%M}", "error": msg,
        })
        sudo(["mv", f"{Q}/processing/{name}", f"{Q}/failed/{name}"], check=False)
    except Exception as exc2:  # noqa: BLE001
        log(f"  could not report failure: {exc2}")


def check() -> None:
    log(f"check: queue dir -> {sudo(['ls', Q]).decode().split()}")
    try:
        with urllib.request.urlopen(CFG["OCR_API"].rstrip("/") + "/health", timeout=10) as r:
            log(f"check: OCR app health -> {r.read().decode()}")
    except Exception as exc:  # noqa: BLE001
        log(f"check: OCR app unreachable -> {exc}")


def main() -> None:
    if "--check" in sys.argv:
        check()
        return
    LOG_DIR.mkdir(exist_ok=True)
    lock = open(LOG_DIR / "bridge.lock", "w")
    if fcntl is not None:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
    else:
        # Windows: exclusive create of a sentinel lock file (best-effort)
        win_lock = LOG_DIR / "bridge.lock.win"
        try:  # a crashed run leaves the sentinel behind: treat it as stale after STUCK_MIN
            if time.time() - win_lock.stat().st_mtime > 60 * float(CFG["STUCK_MIN"]):
                win_lock.unlink()
        except OSError:
            pass
        try:
            fd = os.open(str(win_lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
        except FileExistsError:
            return
    try:
        sudo(["find", f"{Q}/processing", "-name", "*.json", "-mmin", f"+{CFG['STUCK_MIN']}",
              "-exec", "mv", "-t", f"{Q}/queue", "{}", "+"], check=False)
        budget = int(CFG["MAX_PER_RUN"])
        remaining = quota_remaining()
        if remaining is not None:
            budget = min(budget, remaining)
        if budget <= 0:
            if list_queue(1):
                log_quota_full_once()
            return
        for name in list_queue(budget):
            if SAFE.match(name) and claim(name) and not process(name):
                break
    finally:
        if fcntl is None:
            try:
                (LOG_DIR / "bridge.lock.win").unlink(missing_ok=True)
            except OSError:
                pass
        lock.close()


if __name__ == "__main__":
    main()
