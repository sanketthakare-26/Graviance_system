"""Load the three organiser CSVs into the database, after validating them.

Run:  python -m app.db.seed            (insert / update, safe to re-run)
      python -m app.db.seed --reset    (drop every table first: wipes grievances and audit log)
"""
import argparse
import csv
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, Department, HistoryCase
from app.db.session import Base, SessionLocal, engine, init_db

FILES = {
    "departments": "department_directory.csv",
    "categories": "grievance_category_master.csv",
    "history": "mock_grievance_history.csv",
}

REQUIRED_COLUMNS = {
    "departments": {"department_id", "department_name", "service_scope", "jurisdiction_type",
                    "jurisdiction_mapping", "contact_email_demo", "contact_channel",
                    "mock_webhook_id", "is_real_contact", "notes"},
    "categories": {"category_id", "category", "subcategory", "responsible_department_id",
                   "responsible_department", "default_assignee", "sla_days", "sensitive",
                   "identity_hiding", "default_priority", "auto_resolution_allowed", "policy_note"},
    "history": {"grievance_id", "complaint_text", "category_id", "department_id",
                "broad_location_taluka", "broad_location_locality", "submission_date",
                "resolution_date", "status", "resolution_text", "citizen_feedback", "priority",
                "sla_days", "sensitive", "identity_hiding", "resolution_actor", "ai_auto_closed"},
}

PRIORITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}


class SeedError(ValueError):
    pass


def _bool(value: str, where: str) -> bool:
    v = value.strip().lower()
    if v == "true":
        return True
    if v == "false":
        return False
    # Fail closed: an unreadable policy flag must never silently become False.
    raise SeedError(f"{where}: expected True/False, got {value!r}")


def _date(value: str) -> date | None:
    return date.fromisoformat(value.strip()) if value and value.strip() else None


def _read(kind: str, data_dir: Path) -> list[dict]:
    path = data_dir / FILES[kind]
    if not path.exists():
        raise SeedError(f"Missing {path}. Copy the organiser CSVs into {data_dir}.")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS[kind] - set(reader.fieldnames or [])
        if missing:
            raise SeedError(f"{path.name} is missing columns: {sorted(missing)}")
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in reader]
    return rows


def _unique(rows: list[dict], key: str, name: str) -> None:
    seen = set()
    for r in rows:
        if r[key] in seen:
            raise SeedError(f"{name}: duplicate {key} {r[key]}")
        seen.add(r[key])


def _parse_talukas(mapping: str) -> list[str]:
    # "All 16 sample talukas: Nanded; Ardhapur; ..." -> ["Nanded", "Ardhapur", ...]
    tail = mapping.split(":", 1)[1] if ":" in mapping else mapping
    return [t.strip() for t in tail.split(";") if t.strip()]


def seed_all(db: Session, data_dir: Path | None = None, verbose: bool = False) -> dict:
    data_dir = Path(data_dir or settings.data_dir)
    deps = _read("departments", data_dir)
    cats = _read("categories", data_dir)
    hist = _read("history", data_dir)

    _unique(deps, "department_id", FILES["departments"])
    _unique(deps, "mock_webhook_id", FILES["departments"])
    _unique(cats, "category_id", FILES["categories"])
    _unique(hist, "grievance_id", FILES["history"])

    dep_ids = {d["department_id"] for d in deps}
    warnings: list[str] = []

    for d in deps:
        db.merge(Department(
            department_id=d["department_id"],
            department_name=d["department_name"],
            service_scope=d["service_scope"],
            jurisdiction_type=d["jurisdiction_type"],
            jurisdiction_talukas=_parse_talukas(d["jurisdiction_mapping"]),
            contact_email_demo=d["contact_email_demo"],
            contact_channel=d["contact_channel"],
            mock_webhook_id=d["mock_webhook_id"],
            is_real_contact=_bool(d["is_real_contact"], f"department {d['department_id']}.is_real_contact"),
            notes=d["notes"],
        ))
    db.flush()

    cat_ids = set()
    for c in cats:
        cid = c["category_id"]
        if c["responsible_department_id"] not in dep_ids:
            raise SeedError(f"category {cid}: unknown department {c['responsible_department_id']}")
        if c["default_priority"] not in PRIORITIES:
            raise SeedError(f"category {cid}: unknown priority {c['default_priority']!r}")
        sensitive = _bool(c["sensitive"], f"category {cid}.sensitive")
        identity_hiding = _bool(c["identity_hiding"], f"category {cid}.identity_hiding")
        auto_ok = _bool(c["auto_resolution_allowed"], f"category {cid}.auto_resolution_allowed")
        if sensitive and auto_ok:
            # The policy gate blocks this anyway; flag the inconsistent master data.
            warnings.append(f"{cid} is sensitive but auto_resolution_allowed=True (gate will still force human review)")
        db.merge(Category(
            category_id=cid,
            category=c["category"],
            subcategory=c["subcategory"],
            responsible_department_id=c["responsible_department_id"],
            responsible_department=c["responsible_department"],
            default_assignee=c["default_assignee"],
            sla_days=int(c["sla_days"]),
            sensitive=sensitive,
            identity_hiding=identity_hiding,
            default_priority=c["default_priority"],
            auto_resolution_allowed=auto_ok,
            policy_note=c["policy_note"],
        ))
        cat_ids.add(cid)
    db.flush()

    sensitive_auto_closed = 0
    for h in hist:
        gid = h["grievance_id"]
        if h["category_id"] not in cat_ids:
            raise SeedError(f"history {gid}: unknown category {h['category_id']}")
        if h["department_id"] not in dep_ids:
            raise SeedError(f"history {gid}: unknown department {h['department_id']}")
        sub, res = _date(h["submission_date"]), _date(h["resolution_date"])
        if sub is None:
            raise SeedError(f"history {gid}: missing submission_date")
        sla = int(h["sla_days"])
        days = (res - sub).days if res else None
        sensitive = _bool(h["sensitive"], f"history {gid}.sensitive")
        ai_closed = _bool(h["ai_auto_closed"], f"history {gid}.ai_auto_closed")
        sensitive_auto_closed += int(sensitive and ai_closed)
        db.merge(HistoryCase(
            grievance_id=gid,
            complaint_text=h["complaint_text"],
            category_id=h["category_id"],
            department_id=h["department_id"],
            taluka=h["broad_location_taluka"],
            locality=h["broad_location_locality"],
            submission_date=sub,
            resolution_date=res,
            status=h["status"],
            resolution_text=h["resolution_text"],
            citizen_feedback=h["citizen_feedback"],
            priority=h["priority"],
            sla_days=sla,
            sensitive=sensitive,
            identity_hiding=_bool(h["identity_hiding"], f"history {gid}.identity_hiding"),
            resolution_actor=h["resolution_actor"],
            ai_auto_closed=ai_closed,
            days_taken=days,
            breached_sla=(days > sla) if days is not None else None,
        ))
    if sensitive_auto_closed:
        warnings.append(f"{sensitive_auto_closed} sensitive history cases are marked ai_auto_closed=True")
    db.commit()

    report = {
        "departments": len(deps),
        "categories": len(cats),
        "history_cases": len(hist),
        "sensitive_categories": sorted(c["category_id"] for c in cats if c["sensitive"].lower() == "true"),
        "warnings": warnings,
    }
    if verbose:
        for k, v in report.items():
            print(f"{k}: {v}")
    return report


def is_seeded(db: Session) -> bool:
    return (db.scalar(select(func.count()).select_from(Category)) or 0) > 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed PRATISAAD from the organiser CSVs")
    parser.add_argument("--reset", action="store_true", help="drop all tables first (destroys grievances and audit log)")
    parser.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args()
    if args.reset:
        from app.db import models  # noqa: F401

        Base.metadata.drop_all(engine)
    init_db()
    with SessionLocal() as db:
        seed_all(db, args.data_dir, verbose=True)


if __name__ == "__main__":
    main()
