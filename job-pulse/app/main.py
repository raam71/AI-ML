# app/main.py
from datetime import datetime, timedelta, timezone
import asyncio
import io
import json
import os
import re
from collections import Counter
from xml.sax.saxutils import escape

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.database import Base, SessionLocal, engine, get_db, migrate_sqlite_schema
from app.models import CleanJob, PipelineRun, TailoredResume, User
from app.pipeline.extract import fetch_linkedin_jobs
from app.pipeline.load import save_raw_pages, upsert_clean_jobs
from app.pipeline.transform import parse_and_clean_jobs
from app.pipeline.sources import fetch_arbeitnow_jobs, fetch_remotive_jobs
from app.schemas import (
    CleanJobListSchema,
    CleanJobSchema,
    EnrichmentRunResponse,
    PipelineRunResponse,
)

from app.pipeline.enrich import enrich_descriptions
from app.pipeline.load import get_unenriched_job_ids, update_job_descriptions
from app.config import LLM_MODEL, PROMPT_VERSION
from app.pipeline.ai_extract import (
    extract_metadata_with_ai,
    tailor_resume_locally,
    tailor_resume_with_ai,
)
from app.security import create_access_token, get_current_user, hash_password, require_admin, verify_password
from app.schemas import CredentialsSchema, ResumeTextSchema, TailoredResumeSchema, TokenSchema, UserSchema

Base.metadata.create_all(bind=engine)
migrate_sqlite_schema()


def seed_admin_account() -> None:
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not email or not password:
        return
    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == email).first()
        if user is None:
            db.add(User(email=email, password_hash=hash_password(password), role="admin"))
        else:
            user.role = "admin"
            if not verify_password(password, user.password_hash):
                user.password_hash = hash_password(password)
        db.commit()
    finally:
        db.close()


seed_admin_account()

app = FastAPI(title="Job Pulse Pipeline")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/auth/register", response_model=TokenSchema, status_code=201)
def register(payload: CredentialsSchema, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=422, detail="A valid email address is required")
    if len(payload.password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters")
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=email, password_hash=hash_password(payload.password), role="user")
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenSchema(access_token=create_access_token(user.id), user=UserSchema.model_validate(user))


@app.post("/auth/login", response_model=TokenSchema)
def login(payload: CredentialsSchema, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return TokenSchema(access_token=create_access_token(user.id), user=UserSchema.model_validate(user))


@app.get("/users/me", response_model=UserSchema)
def read_current_user(user: User = Depends(get_current_user)):
    return user


@app.put("/users/me/resume", response_model=UserSchema)
def update_base_resume(
    payload: ResumeTextSchema,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if len(payload.resume_text) > 50_000:
        raise HTTPException(status_code=422, detail="Resume text must be 50,000 characters or fewer")
    user.resume_text = payload.resume_text.strip()
    db.commit()
    db.refresh(user)
    return user

@app.post("/pipelines/run", response_model=PipelineRunResponse)
async def run_pipeline(
    keywords: str = "Data Engineer",
    location: str = "Bengaluru",
    days: int = Query(default=17, ge=1, le=30),
    max_pages: int = Query(default=3, ge=1, le=10),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    run = PipelineRun(source="linkedin", keywords=keywords[:255], status="running")
    db.add(run)
    db.commit()
    db.refresh(run)
    run_id = run.id
    try:
        raw_pages = await fetch_linkedin_jobs(
            keywords=keywords,
            location=location,
            days=days,
            max_pages=max_pages,
        )
        raw_count = save_raw_pages(db, raw_pages)
        run.raw_records = raw_count

        cleaned_by_id = {}
        for page in raw_pages:
            for job in parse_and_clean_jobs(page["raw_html"], max_age_days=days):
                job.job_id = f"linkedin:{job.job_id.removeprefix('linkedin:')}"
                cleaned_by_id[job.job_id] = job

        upserted_count = upsert_clean_jobs(db, list(cleaned_by_id.values()))
        run.jobs_upserted = upserted_count
        run.status = "partial" if raw_count < max_pages else "success"
        if run.status == "partial":
            run.error_message = "Fewer result pages returned than requested; source may have throttled the request."
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return PipelineRunResponse(raw_pages_saved=raw_count, jobs_upserted=upserted_count)
    except Exception as exc:
        db.rollback()
        run = db.get(PipelineRun, run_id)
        if run is not None:
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {exc}"[:500]
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(status_code=502, detail="LinkedIn ingestion run failed") from exc


@app.post("/pipelines/run-all")
async def run_all_sources(
    keywords: str = "Data Engineer",
    location: str = "Bengaluru",
    days: int = Query(default=17, ge=1, le=30),
    max_pages: int = Query(default=2, ge=1, le=5),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Ingest LinkedIn, Remotive, and Arbeitnow with one auditable run per source."""
    summary: list[dict[str, object]] = []

    for source_name in ("linkedin", "remotive", "arbeitnow"):
        run = PipelineRun(source=source_name, keywords=keywords[:255], status="running")
        db.add(run)
        db.commit()
        db.refresh(run)
        run_id = run.id

        try:
            if source_name == "linkedin":
                raw_pages = await fetch_linkedin_jobs(
                    keywords=keywords,
                    location=location,
                    days=days,
                    max_pages=max_pages,
                )
                raw_count = save_raw_pages(db, raw_pages)
                run.raw_records = raw_count
                by_id = {}
                for page in raw_pages:
                    for job in parse_and_clean_jobs(page["raw_html"], max_age_days=days):
                        job.job_id = f"linkedin:{job.job_id.removeprefix('linkedin:')}"
                        by_id[job.job_id] = job
                upserted = upsert_clean_jobs(db, list(by_id.values()))
                run.status = "partial" if raw_count < max_pages else "success"
                if run.status == "partial":
                    run.error_message = "Fewer result pages returned than requested; source may have throttled the request."
            else:
                fetcher = fetch_remotive_jobs if source_name == "remotive" else fetch_arbeitnow_jobs
                items = await fetcher(keywords, days)
                run.raw_records = len(items)
                upserted = upsert_clean_jobs(db, items)
                run.status = "success"

            run.jobs_upserted = upserted
        except Exception as exc:
            db.rollback()
            run = db.get(PipelineRun, run_id)
            if run is None:
                raise
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {exc}"[:500]
            run.jobs_upserted = 0

        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        summary.append(
            {
                "source": source_name,
                "status": run.status,
                "raw_records": run.raw_records,
                "jobs_upserted": run.jobs_upserted,
                "error_message": run.error_message,
            }
        )

    return {"runs": summary}

@app.get("/jobs", response_model=list[CleanJobListSchema])
def list_jobs(
    days: int = Query(default=17, ge=1, le=60),
    company: str | None = None,
    source: str | None = None,
    role: str | None = Query(default=None, max_length=100, description="Case-insensitive title/role substring"),
    location: str | None = Query(default=None, max_length=100),
    description_status: str | None = Query(default=None, pattern="^(ready|pending|dead_letter)$"),
    keywords: str | None = Query(default=None, max_length=200),
    experience: str | None = Query(default=None, max_length=128),
    work_mode: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    query = db.query(CleanJob).filter(CleanJob.posted_date >= cutoff)
    if company:
        query = query.filter(CleanJob.company.ilike(f"%{company}%"))
    if source:
        query = query.filter(CleanJob.source == source.strip().lower())
    if role and role.strip():
        query = query.filter(func.lower(CleanJob.title) == role.strip().lower())
    if location and location.strip():
        query = query.filter(CleanJob.location.ilike(f"%{location.strip()}%"))
    if keywords and keywords.strip():
        pattern = f"%{keywords.strip()}%"
        query = query.filter(
            or_(
                CleanJob.title.ilike(pattern),
                CleanJob.company.ilike(pattern),
                CleanJob.description.ilike(pattern),
                CleanJob.skills.ilike(pattern),
            )
        )
    if experience and experience.strip():
        if experience.strip().casefold() == "unknown":
            query = query.filter(
                or_(
                    CleanJob.experience_required.is_(None),
                    CleanJob.experience_required == "",
                    CleanJob.experience_required.ilike("%unknown%"),
                )
            )
        else:
            query = query.filter(CleanJob.experience_required.ilike(f"%{experience.strip()}%"))
    if work_mode and work_mode.strip():
        if work_mode.strip().casefold() == "unknown":
            query = query.filter(
                or_(CleanJob.work_mode.is_(None), CleanJob.work_mode == "", CleanJob.work_mode.ilike("unknown"))
            )
        else:
            query = query.filter(CleanJob.work_mode.ilike(work_mode.strip()))
    if description_status == "ready":
        query = query.filter(CleanJob.description.isnot(None), CleanJob.description != "")
    elif description_status == "pending":
        query = query.filter(
            CleanJob.description.is_(None),
            CleanJob.enrich_attempts < 3,
        )
    elif description_status == "dead_letter":
        query = query.filter(
            CleanJob.description.is_(None),
            CleanJob.enrich_attempts >= 3,
        )
    jobs = query.order_by(CleanJob.posted_date.desc()).limit(limit).all()
    return [
        CleanJobListSchema(
            job_id=job.job_id,
            title=job.title,
            company=job.company,
            location=job.location,
            job_url=job.job_url,
            posted_date=job.posted_date,
            source=job.source,
            description_available=bool(job.description),
            enrich_attempts=job.enrich_attempts,
            last_enrich_error=job.last_enrich_error,
            skills=job.skills,
            seniority=job.seniority,
            experience_required=job.experience_required,
            work_mode=job.work_mode,
            ai_model=job.ai_model,
            ai_prompt_version=job.ai_prompt_version,
            ai_enriched_at=job.ai_enriched_at,
        )
        for job in jobs
    ]


@app.get("/jobs/roles", response_model=list[str])
def list_job_roles(
    days: int = Query(default=17, ge=1, le=60),
    source: str | None = None,
    db: Session = Depends(get_db),
):
    """List distinct role titles available for the current jobs view."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    query = db.query(CleanJob.title).filter(CleanJob.posted_date >= cutoff)
    if source:
        query = query.filter(CleanJob.source == source.strip().lower())
    return [title for (title,) in query.distinct().order_by(CleanJob.title.asc()).all()]

@app.post("/pipelines/enrich", response_model=EnrichmentRunResponse)
async def run_enrichment(
    limit: int = Query(default=25, ge=1, le=100),
    max_concurrency: int = Query(default=2, ge=1, le=5),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    run = PipelineRun(source="linkedin_enrichment", keywords="", status="running")
    db.add(run)
    db.commit()
    db.refresh(run)
    run_id = run.id

    job_ids: list[str] = []
    try:
        job_ids = get_unenriched_job_ids(db, limit=limit)
        results = await enrich_descriptions(job_ids=job_ids, max_concurrency=max_concurrency)
        saved = update_job_descriptions(db, results)

        error_counts = Counter(
            item.get("error") or "empty_description"
            for item in results
            if item.get("error") or not item.get("description")
        )
        failed_or_empty = len(job_ids) - saved
        run.raw_records = len(job_ids)
        run.jobs_upserted = saved
        run.status = "partial" if failed_or_empty else "success"
        run.error_message = (
            "; ".join(f"{error}: {count}" for error, count in error_counts.items())[:500]
            if error_counts
            else None
        )
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return EnrichmentRunResponse(
            requested_jobs=len(job_ids),
            descriptions_saved=saved,
            skipped_or_failed=failed_or_empty,
            errors=dict(error_counts),
        )
    except Exception as exc:
        db.rollback()
        if job_ids:
            try:
                update_job_descriptions(
                    db,
                    [
                        {
                            "job_id": job_id,
                            "description": None,
                            "error": f"batch_error:{type(exc).__name__}",
                        }
                        for job_id in job_ids
                    ],
                )
            except Exception:
                db.rollback()
        run = db.get(PipelineRun, run_id)
        if run is not None:
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {exc}"[:500]
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(status_code=502, detail="LinkedIn enrichment run failed") from exc


@app.post("/pipelines/ai-enrich")
async def run_ai_enrichment(
    limit: int = Query(default=15, ge=1, le=50),
    max_concurrency: int = Query(default=3, ge=1, le=5),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Extract structured role metadata from stored descriptions using Groq."""
    run = PipelineRun(
        source="ai_enrichment",
        keywords="",
        status="running",
        ai_model=LLM_MODEL[:64],
        ai_prompt_version=PROMPT_VERSION[:16],
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    run_id = run.id

    try:
        jobs = (
            db.query(CleanJob)
            .filter(
                CleanJob.description.isnot(None),
                CleanJob.description != "",
                or_(
                    CleanJob.ai_enriched_at.is_(None),
                    CleanJob.ai_model.is_(None),
                    CleanJob.ai_model != LLM_MODEL,
                    CleanJob.ai_prompt_version.is_(None),
                    CleanJob.ai_prompt_version != PROMPT_VERSION,
                    CleanJob.experience_required.is_(None),
                    CleanJob.experience_required == "",
                ),
            )
            .order_by(CleanJob.posted_date.desc())
            .limit(limit)
            .all()
        )

        semaphore = asyncio.Semaphore(max_concurrency)

        async def process_job(job_id: str, description: str):
            async with semaphore:
                try:
                    metadata, tokens = await extract_metadata_with_ai(description)
                    return job_id, metadata, tokens, None
                except Exception as exc:
                    return job_id, None, 0, f"{job_id}: {type(exc).__name__}"

        results = await asyncio.gather(
            *(process_job(job.job_id, job.description or "") for job in jobs)
        )

        now = datetime.now(timezone.utc)
        processed = 0
        total_tokens = 0
        errors: list[str] = []
        jobs_by_id = {job.job_id: job for job in jobs}
        for job_id, metadata, tokens, error in results:
            if error or metadata is None:
                if error:
                    errors.append(error)
                continue
            job = jobs_by_id[job_id]
            job.skills = json.dumps(metadata.skills, ensure_ascii=False)
            job.seniority = metadata.seniority
            job.experience_required = metadata.experience_required or "Unknown"
            job.work_mode = metadata.work_mode
            job.ai_model = LLM_MODEL[:64]
            job.ai_prompt_version = PROMPT_VERSION[:16]
            job.ai_enriched_at = now
            total_tokens += tokens
            processed += 1

        run.raw_records = len(jobs)
        run.jobs_upserted = processed
        run.total_tokens = total_tokens
        run.status = "partial" if errors else "success"
        run.error_message = "; ".join(errors[:10])[:500] if errors else None
        run.finished_at = now
        db.commit()
        return {
            "requested": len(jobs),
            "processed": processed,
            "failed": len(errors),
            "total_tokens": total_tokens,
            "model": LLM_MODEL,
            "prompt_version": PROMPT_VERSION,
            "errors": errors[:10],
        }
    except Exception as exc:
        db.rollback()
        run = db.get(PipelineRun, run_id)
        if run is not None:
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {exc}"[:500]
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(status_code=502, detail="AI enrichment run failed") from exc


@app.get("/jobs/top-skills")
def get_top_skills(
    limit: int = Query(default=15, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Return the most frequently extracted skills across enriched job rows."""
    rows = db.query(CleanJob.skills).filter(CleanJob.skills.isnot(None)).all()
    counts: Counter[str] = Counter()
    display_names: dict[str, str] = {}
    for (raw_skills,) in rows:
        try:
            parsed = json.loads(raw_skills)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(parsed, list):
            continue
        for skill in parsed:
            if not isinstance(skill, str) or not skill.strip():
                continue
            normalized = skill.strip()
            key = normalized.casefold()
            display_names.setdefault(key, normalized)
            counts[key] += 1
    return [
        {"skill": display_names[key], "count": count}
        for key, count in counts.most_common(limit)
    ]

class JobStatsResponse(BaseModel):
    total_jobs: int
    enriched_jobs: int
    pending_enrichment: int
    top_companies: list[dict]

@app.get("/jobs/stats", response_model=JobStatsResponse)
def get_job_stats(db: Session = Depends(get_db)):
    total = db.query(func.count(CleanJob.job_id)).scalar() or 0
    enriched = (
        db.query(func.count(CleanJob.job_id))
        .filter(CleanJob.description.isnot(None), CleanJob.description != "")
        .scalar()
        or 0
    )
    top_rows = (
        db.query(CleanJob.company, func.count(CleanJob.job_id).label("count"))
        .group_by(CleanJob.company)
        .order_by(func.count(CleanJob.job_id).desc())
        .limit(5)
        .all()
    )
    return JobStatsResponse(
        total_jobs=total,
        enriched_jobs=enriched,
        pending_enrichment=max(total - enriched, 0),
        top_companies=[{"company": r.company, "count": r.count} for r in top_rows],
    )


@app.get("/pipelines/runs")
def list_pipeline_runs(
    limit: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List most recent source-ingestion and enrichment audit records."""
    return (
        db.query(PipelineRun)
        .order_by(PipelineRun.started_at.desc())
        .limit(limit)
        .all()
    )


@app.post("/resumes/tailor/{job_id}", response_model=TailoredResumeSchema)
async def tailor_resume(
    job_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not user.resume_text or not user.resume_text.strip():
        raise HTTPException(status_code=400, detail="Save your base resume before tailoring")
    cached = (
        db.query(TailoredResume)
        .filter(TailoredResume.user_id == user.id, TailoredResume.job_id == job_id)
        .first()
    )
    if cached:
        if cached.ai_model == "local-fallback-v1" or any(marker in (cached.resume_text or "") for marker in ("TAILORED APPLICATION SUMMARY", "JD-FOCUSED KEYWORDS", "BASE RESUME")):
            cached.resume_text = user.resume_text.strip()
            db.commit()
        return TailoredResumeSchema(
            id=cached.id,
            job_id=cached.job_id,
            match_score=cached.match_score,
            created_at=cached.created_at,
            cached=True,
        )
    job = db.query(CleanJob).filter(CleanJob.job_id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.description or not job.description.strip():
        raise HTTPException(status_code=409, detail="This job has no full description to tailor against")
    try:
        tailored_text, match_score, tokens = await tailor_resume_with_ai(user.resume_text, job.description)
        ai_model = LLM_MODEL[:64]
    except Exception:
        tailored_text, match_score, tokens = tailor_resume_locally(user.resume_text, job.description)
        ai_model = "local-fallback-v1"
    tailored = TailoredResume(
        user_id=user.id,
        job_id=job.job_id,
        resume_text=tailored_text,
        match_score=match_score,
        ai_model=ai_model,
        total_tokens=tokens,
    )
    db.add(tailored)
    try:
        db.commit()
    except Exception:
        db.rollback()
        # A concurrent request may have populated the unique cache key.
        cached = (
            db.query(TailoredResume)
            .filter(TailoredResume.user_id == user.id, TailoredResume.job_id == job_id)
            .first()
        )
        if cached is None:
            raise HTTPException(status_code=500, detail="Could not save tailored resume")
        tailored = cached
        return TailoredResumeSchema(
            id=tailored.id,
            job_id=tailored.job_id,
            match_score=tailored.match_score,
            created_at=tailored.created_at,
            cached=True,
        )
    db.refresh(tailored)
    return TailoredResumeSchema(
        id=tailored.id,
        job_id=tailored.job_id,
        match_score=tailored.match_score,
        created_at=tailored.created_at,
        cached=False,
    )


@app.get("/resumes/{resume_id}/download")
def download_tailored_resume(
    resume_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tailored = (
        db.query(TailoredResume)
        .filter(TailoredResume.id == resume_id, TailoredResume.user_id == user.id)
        .first()
    )
    if tailored is None:
        raise HTTPException(status_code=404, detail="Resume not found")
    job = db.query(CleanJob).filter(CleanJob.job_id == tailored.job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Associated job not found")
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=letter, title=f"{job.title} - {job.company}")
    styles = getSampleStyleSheet()
    story = []
    for block in tailored.resume_text.split("\n"):
        text = escape(block.strip()) or "&nbsp;"
        story.append(Paragraph(text, styles["BodyText"]))
        story.append(Spacer(1, 5))
    document.build(story)
    filename = "-".join(
        part for part in (
            re.sub(r"[^a-z0-9]+", "-", job.company.lower()).strip("-"),
            re.sub(r"[^a-z0-9]+", "-", job.title.lower()).strip("-"),
        ) if part
    ) or f"tailored-resume-{resume_id}"
    return Response(
        content=output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename[:120]}.pdf"'},
    )

@app.get("/jobs/{job_id}", response_model=CleanJobSchema)
def get_job_detail(job_id: str, db: Session = Depends(get_db)):
    job = db.query(CleanJob).filter(CleanJob.job_id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
