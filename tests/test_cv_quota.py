from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.api import deps
from app.services.cv_quota import CvQuota, CvQuotaExceeded


def test_reserve_until_limit_then_refuse(tmp_path):
    q = CvQuota(tmp_path / "q.json", limit=2)
    q.reserve()
    q.reserve()
    with pytest.raises(CvQuotaExceeded) as exc:
        q.reserve()
    assert exc.value.detail()["code"] == "cv_daily_limit"
    assert q.status()["remaining"] == 0


def test_failed_request_gives_slot_back(tmp_path):
    q = CvQuota(tmp_path / "q.json", limit=1)
    with pytest.raises(RuntimeError):
        with q.slot():
            raise RuntimeError("model down")
    assert q.status()["used"] == 0
    with q.slot():
        pass
    assert q.status()["used"] == 1


def test_counter_resets_next_day(tmp_path, monkeypatch):
    q = CvQuota(tmp_path / "q.json", limit=1, utc_offset_hours=7)
    day1 = datetime(2026, 12, 15, 23, 59, tzinfo=timezone(timedelta(hours=7)))
    monkeypatch.setattr(q, "_now", lambda: day1)
    q.reserve()
    with pytest.raises(CvQuotaExceeded):
        q.reserve()
    monkeypatch.setattr(q, "_now", lambda: day1 + timedelta(minutes=2))
    q.reserve()  # new WIB day
    assert q.status()["day"] == "2026-12-16"


def test_zero_limit_is_unlimited(tmp_path):
    q = CvQuota(tmp_path / "q.json", limit=0)
    for _ in range(50):
        q.reserve()
    assert q.status()["remaining"] is None


def test_api_enforces_daily_limit(client, fake_gemini, monkeypatch):
    monkeypatch.setenv("CV_DAILY_LIMIT", "2")
    deps.get_cv_quota.cache_clear()
    deps.get_settings.cache_clear()
    body = {"text": "Python dev", "requirements": ["Python"], "explain": False}
    assert client.post("/api/v1/recommend", json=body).status_code == 200
    assert client.post("/api/v1/recommend", json=body).status_code == 200
    resp = client.post("/api/v1/recommend", json=body)
    assert resp.status_code == 429
    assert resp.json()["detail"]["code"] == "cv_daily_limit"
    assert int(resp.headers["Retry-After"]) > 0
    quota = client.get("/api/v1/quota").json()
    assert quota["used"] == 2 and quota["remaining"] == 0
    assert client.get("/health").json()["cv_quota"]["limit"] == 2


def test_api_failure_does_not_consume_quota(client, fake_gemini, monkeypatch):
    async def broken(cmd, cwd, env, timeout):
        return 1, "", "quota exceeded"

    monkeypatch.setattr(fake_gemini, "_runner", broken)
    resp = client.post("/api/v1/recommend", json={"text": "x", "requirements": ["Python"]})
    assert resp.status_code == 429  # provider rate limit, not ours
    assert "cv_daily_limit" not in json.dumps(resp.json())
    assert client.get("/api/v1/quota").json()["used"] == 0
