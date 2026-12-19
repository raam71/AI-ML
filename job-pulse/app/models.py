# app/models.py
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from app.database import Base

class RawPage(Base):
    __tablename__ = "raw_pages"

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(64), nullable=False)
    keywords = Column(String(255), nullable=False)
    location = Column(String(255), nullable=False)
    page = Column(Integer, nullable=False)
    raw_html = Column(Text, nullable=False)
    ingested_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

class CleanJob(Base):
    __tablename__ = "clean_jobs"

    job_id = Column(String(64), primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    company = Column(String(255), nullable=False)
    location = Column(String(255), nullable=False)
    job_url = Column(Text, nullable=False)
    posted_date = Column(DateTime, index=True, nullable=False)
    source = Column(String(64), default="linkedin", nullable=False)
    description = Column(Text, nullable=True)  # Populated in Stage 2 enrichment
    enrich_attempts = Column(Integer, default=0, nullable=False)
    last_enrich_error = Column(String(128), nullable=True)
    skills = Column(Text, nullable=True)
    seniority = Column(String(64), nullable=True)
    experience_required = Column(String(128), nullable=True)
    work_mode = Column(String(32), nullable=True)
    ai_model = Column(String(64), nullable=True)
    ai_prompt_version = Column(String(16), nullable=True)
    ai_enriched_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(64), index=True, nullable=False)
    keywords = Column(String(255), nullable=False)
    status = Column(String(32), nullable=False, default="running")
    raw_records = Column(Integer, default=0, nullable=False)
    jobs_upserted = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    ai_model = Column(String(64), nullable=True)
    ai_prompt_version = Column(String(16), nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    finished_at = Column(DateTime, nullable=True)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(320), unique=True, index=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(16), nullable=False, default="user")
    resume_text = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class TailoredResume(Base):
    __tablename__ = "tailored_resumes"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_tailored_resume_user_job"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id = Column(String(64), ForeignKey("clean_jobs.job_id", ondelete="CASCADE"), nullable=False, index=True)
    resume_text = Column(Text, nullable=False)
    match_score = Column(Integer, nullable=False)
    ai_model = Column(String(64), nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
