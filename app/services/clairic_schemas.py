from __future__ import annotations

from typing import Any

# Shared readable sections so the API can show clear "OCR-like" content
COMMON_READ_FIELDS: dict[str, Any] = {
    "document_kind": {
        "type": "text",
        "instructions": (
            "Document type label as written or clearly implied "
            "(e.g. Curriculum Vitae, Memo, Certificate, Contract, Payslip, Leave Request)"
        ),
    },
    "document_title": {
        "type": "text",
        "instructions": "Main title or subject heading of the document",
    },
    "header_text": {
        "type": "text",
        "instructions": "Header / top identity block of the document, verbatim",
    },
    "body_text": {
        "type": "text",
        "instructions": (
            "Main body content of the document, as much readable text as possible, "
            "preserving order. Prefer longer contiguous spans."
        ),
    },
    "key_points": {
        "type": "list",
        "items": "text",
        "instructions": "Important bullet points or key statements in reading order",
    },
}

CV_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "name": {"type": "text", "instructions": "Full name of the candidate"},
    "email": {"type": "text", "instructions": "Email address"},
    "phone": {"type": "text", "instructions": "Phone number"},
    "location": {"type": "text", "instructions": "City / location"},
    "skills": {
        "type": "list",
        "items": "text",
        "instructions": "Each skill or technology listed",
    },
    "education": {
        "type": "list",
        "items": "text",
        "instructions": "Each education entry (school, degree, year) as written",
    },
    "experience": {
        "type": "list",
        "items": "text",
        "instructions": "Each work experience entry (role, company, period) as written",
    },
    "certifications": {
        "type": "list",
        "items": "text",
        "instructions": "Each certification or training entry",
    },
    "languages": {
        "type": "list",
        "items": "text",
        "instructions": "Spoken/written languages listed",
    },
    "years_experience": {
        "type": "estimate",
        "min": 0,
        "max": 40,
        "step": 0.5,
        "instructions": "Estimated total years of professional work experience",
    },
}

MEMO_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "from": {"type": "text", "instructions": "Sender / From"},
    "to": {"type": "text", "instructions": "Recipient / To"},
    "cc": {"type": "text", "instructions": "CC recipients if any"},
    "date": {"type": "date", "instructions": "Memo date"},
    "subject": {"type": "text", "instructions": "Subject line"},
    "action_items": {
        "type": "list",
        "items": "text",
        "instructions": "Each requested action or to-do",
    },
    "deadline": {"type": "date", "instructions": "Deadline or due date if mentioned"},
}

CERTIFICATE_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "holder": {"type": "text", "instructions": "Certificate holder name"},
    "title": {"type": "text", "instructions": "Certificate / credential title"},
    "issuer": {"type": "text", "instructions": "Issuing organization"},
    "issue_date": {"type": "date", "instructions": "Issue date"},
    "expiry_date": {"type": "date", "instructions": "Expiry date if any"},
    "credential_id": {"type": "text", "instructions": "Certificate or credential ID"},
}

CONTRACT_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "title": {"type": "text", "instructions": "Contract title"},
    "date": {"type": "date", "instructions": "Contract date"},
    "parties": {
        "type": "list",
        "items": "text",
        "instructions": "Each contracting party",
    },
    "start_date": {"type": "date", "instructions": "Start / effective date"},
    "end_date": {"type": "date", "instructions": "End date if any"},
}

PAYSLIP_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "employee": {"type": "text", "instructions": "Employee name"},
    "employer": {"type": "text", "instructions": "Employer / company name"},
    "period": {"type": "text", "instructions": "Pay period"},
    "gross": {
        "type": "number",
        "decimals": 2,
        "instructions": "Gross pay amount",
    },
    "net": {
        "type": "number",
        "decimals": 2,
        "instructions": "Net pay amount",
    },
}

LEAVE_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "employee": {"type": "text", "instructions": "Employee requesting leave"},
    "leave_type": {"type": "text", "instructions": "Type of leave"},
    "start_date": {"type": "date", "instructions": "Leave start date"},
    "end_date": {"type": "date", "instructions": "Leave end date"},
    "reason": {"type": "text", "instructions": "Reason for leave"},
    "days": {
        "type": "number",
        "integer": True,
        "instructions": "Number of leave days",
    },
}

OTHER_FIELDS: dict[str, Any] = {
    **COMMON_READ_FIELDS,
    "date": {"type": "date", "instructions": "Primary date on the document"},
    "parties": {
        "type": "list",
        "items": "text",
        "instructions": "People or organizations mentioned as parties",
    },
}

DOC_TYPE_FIELDS: dict[str, dict[str, Any]] = {
    "cv": CV_FIELDS,
    "memo": MEMO_FIELDS,
    "certificate": CERTIFICATE_FIELDS,
    "contract": CONTRACT_FIELDS,
    "payslip": PAYSLIP_FIELDS,
    "leave_request": LEAVE_FIELDS,
    "other": OTHER_FIELDS,
    "auto": {
        **COMMON_READ_FIELDS,
        # Broad fields useful before we know the type
        "name": {"type": "text", "instructions": "Primary person name if present"},
        "date": {"type": "date", "instructions": "Primary date if present"},
        "skills": {
            "type": "list",
            "items": "text",
            "instructions": "Skills if this looks like a CV/resume",
        },
        "subject": {
            "type": "text",
            "instructions": "Subject if this looks like a memo",
        },
        "parties": {
            "type": "list",
            "items": "text",
            "instructions": "Organizations or people named as parties",
        },
    },
}


def fields_for_document_type(document_type: str | None) -> dict[str, Any]:
    key = (document_type or "auto").strip().lower()
    if key in {"resume", "curriculum_vitae", "riwayat_hidup"}:
        key = "cv"
    if key in {"nota_dinas", "memorandum"}:
        key = "memo"
    if key in {"sertifikat", "diploma", "ijazah"}:
        key = "certificate"
    return dict(DOC_TYPE_FIELDS.get(key, DOC_TYPE_FIELDS["auto"]))


def guess_document_type_from_hint_and_answers(
    hint: str | None,
    answers: dict[str, Any],
) -> str:
    if hint and hint.strip().lower() in DOC_TYPE_FIELDS and hint.strip().lower() != "auto":
        return hint.strip().lower()

    kind = _plain_value(answers.get("document_kind"))
    title = _plain_value(answers.get("document_title"))
    blob = f"{kind or ''} {title or ''}".lower()

    if any(k in blob for k in ("cv", "curriculum", "resume", "riwayat")):
        return "cv"
    if any(k in blob for k in ("memo", "memorandum", "nota dinas")):
        return "memo"
    if any(k in blob for k in ("certificate", "sertifikat", "ijazah", "diploma")):
        return "certificate"
    if any(k in blob for k in ("contract", "perjanjian", "agreement")):
        return "contract"
    if any(k in blob for k in ("payslip", "slip gaji", "salary")):
        return "payslip"
    if any(k in blob for k in ("leave", "cuti")):
        return "leave_request"

    # Soft signals from extracted values
    if _plain_list(answers.get("skills")) or _plain_list(answers.get("experience")):
        return "cv"
    if _plain_value(answers.get("subject")) and (
        _plain_value(answers.get("from")) or _plain_value(answers.get("to"))
    ):
        return "memo"
    return "other"


def normalize_clairic_answers(answers: dict[str, Any]) -> dict[str, Any]:
    """Flatten Clairic answers into values + confidence metadata."""
    values: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    for key, raw in (answers or {}).items():
        value, info = _normalize_one(raw)
        values[key] = value
        meta[key] = info
    return {"values": values, "meta": meta, "raw": answers}


def build_readable_text(values: dict[str, Any]) -> str:
    """Compose a clear human-readable OCR/extract view from Clairic values."""
    lines: list[str] = []

    def add(label: str, key: str) -> None:
        val = values.get(key)
        if val is None or val == "" or val == []:
            return
        if isinstance(val, list):
            lines.append(f"## {label}")
            for item in val:
                lines.append(f"- {item}")
            lines.append("")
        else:
            lines.append(f"**{label}:** {val}")

    add("Jenis dokumen", "document_kind")
    add("Judul", "document_title")
    add("Nama", "name")
    add("Pemegang", "holder")
    add("Karyawan", "employee")
    add("Email", "email")
    add("Telepon", "phone")
    add("Lokasi", "location")
    add("Dari", "from")
    add("Kepada", "to")
    add("CC", "cc")
    add("Subjek", "subject")
    add("Tanggal", "date")
    add("Issuer", "issuer")
    add("Title", "title")
    add("Periode", "period")

    header = values.get("header_text")
    body = values.get("body_text")
    if header:
        lines.extend(["", "## Header", str(header), ""])
    if body:
        lines.extend(["", "## Isi dokumen", str(body), ""])

    for label, key in (
        ("Skills", "skills"),
        ("Pengalaman", "experience"),
        ("Pendidikan", "education"),
        ("Sertifikasi", "certifications"),
        ("Bahasa", "languages"),
        ("Action items", "action_items"),
        ("Pihak terkait", "parties"),
        ("Poin penting", "key_points"),
    ):
        add(label, key)

    years = values.get("years_experience")
    if years is not None:
        lines.append(f"**Estimasi pengalaman (tahun):** {years}")

    text = "\n".join(lines).strip()
    if text:
        return text
    # Fallback: dump non-null scalars/lists
    bits: list[str] = []
    for key, val in values.items():
        if val is None or val == "" or val == []:
            continue
        if isinstance(val, list):
            bits.append(f"{key}: " + "; ".join(str(v) for v in val))
        else:
            bits.append(f"{key}: {val}")
    return "\n".join(bits)


def _normalize_one(raw: Any) -> tuple[Any, dict[str, Any]]:
    info: dict[str, Any] = {"raw_type": None, "confidence": None, "p_null": None}
    if raw is None:
        return None, info
    if not isinstance(raw, dict):
        return raw, info

    info["raw_type"] = raw.get("type")
    if "confidence" in raw:
        info["confidence"] = raw.get("confidence")
    if "p_null" in raw:
        info["p_null"] = raw.get("p_null")
    if "span" in raw:
        info["span"] = raw.get("span")
    if "spans" in raw:
        info["spans"] = raw.get("spans")

    # null with confidence
    if raw.get("value") is None and "value" in raw:
        # estimate may use median
        if raw.get("type") == "estimate":
            return raw.get("median", raw.get("mean")), {
                **info,
                "median": raw.get("median"),
                "p10": raw.get("p10"),
                "p90": raw.get("p90"),
            }
        return None, info

    if raw.get("type") == "estimate":
        return raw.get("value", raw.get("median")), {
            **info,
            "median": raw.get("median"),
            "p10": raw.get("p10"),
            "p90": raw.get("p90"),
        }

    if raw.get("type") == "list":
        items = raw.get("value") or []
        cleaned = []
        for item in items:
            if isinstance(item, dict) and "value" in item:
                cleaned.append(item.get("value"))
            else:
                cleaned.append(item)
        return cleaned, info

    return raw.get("value", raw.get("guess")), info


def _plain_value(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        val = raw.get("value")
        return str(val) if val is not None else None
    return str(raw)


def _plain_list(raw: Any) -> list[Any]:
    if raw is None:
        return []
    if isinstance(raw, dict):
        val = raw.get("value")
        return val if isinstance(val, list) else []
    return raw if isinstance(raw, list) else []
