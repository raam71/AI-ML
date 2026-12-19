# app/pipeline/load.py
from datetime import datetime, timezone
from sqlalchemy import func, or_
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from app.models import CleanJob, RawPage
from app.schemas import CleanJobSchema

def save_raw_pages(db: Session, pages: list[dict]) -> int:
    records = [
        RawPage(
            source=page["source"],
            keywords=page["keywords"],
            location=page["location"],
            page=page["page"],
            raw_html=page["raw_html"],
        )
        for page in pages
    ]
    db.add_all(records)
    db.commit()
    return len(records)

def upsert_clean_jobs(db: Session, jobs: list[CleanJobSchema]) -> int:
    if not jobs:
        return 0

    now = datetime.now(timezone.utc)
    rows = [
        {
            "job_id": job.job_id,
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "job_url": job.job_url,
            "posted_date": job.posted_date,
            "source": job.source,
            "description": job.description,
            "updated_at": now,
        }
        for job in jobs
    ]

    stmt = insert(CleanJob).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["job_id"],
        set_={
            "title": stmt.excluded.title,
            "company": stmt.excluded.company,
            "location": stmt.excluded.location,
            "job_url": stmt.excluded.job_url,
            "posted_date": stmt.excluded.posted_date,
            "source": stmt.excluded.source,
            "description": func.coalesce(stmt.excluded.description, CleanJob.description),
            "updated_at": stmt.excluded.updated_at,
        },
    )
    db.execute(stmt)
    db.commit()
    return len(rows)

def get_unenriched_job_ids(db: Session, limit: int = 25) -> list[str]:
    rows = (
        db.query(CleanJob.job_id)
        .filter(or_(CleanJob.description.is_(None), CleanJob.description == ""))
        .filter(CleanJob.source == "linkedin", CleanJob.enrich_attempts < 3)
        .order_by(CleanJob.posted_date.desc())
        .limit(limit)
        .all()
    )
    return [row.job_id for row in rows]

def update_job_descriptions(db: Session, updates: list[dict]) -> int:
    now = datetime.now(timezone.utc)
    updated_count = 0

    for item in updates:
        desc = item.get("description")
        error = item.get("error") or (None if desc else "empty_description")
        values = {
            CleanJob.enrich_attempts: CleanJob.enrich_attempts + 1,
            CleanJob.last_enrich_error: str(error)[:128] if error else None,
            CleanJob.updated_at: now,
        }
        if desc:
            values[CleanJob.description] = desc
        rows_updated = db.query(CleanJob).filter(
            CleanJob.job_id == item["job_id"],
            CleanJob.source == "linkedin",
            CleanJob.enrich_attempts < 3,
            or_(CleanJob.description.is_(None), CleanJob.description == ""),
        ).update(values, synchronize_session=False)
        if desc:
            updated_count += rows_updated

    db.commit()
    return updated_count
