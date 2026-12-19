# app/schemas.py
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class CleanJobSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: str
    title: str
    company: str
    location: str
    job_url: str
    posted_date: datetime
    source: str = "linkedin"
    description: str | None = None
    skills: str | None = None
    seniority: str | None = None
    experience_required: str | None = None
    work_mode: str | None = None
    ai_model: str | None = None
    ai_prompt_version: str | None = None
    ai_enriched_at: datetime | None = None

class CleanJobListSchema(BaseModel):
    job_id: str
    title: str
    company: str
    location: str
    job_url: str
    posted_date: datetime
    source: str = "linkedin"
    description_available: bool
    enrich_attempts: int = 0
    last_enrich_error: str | None = None
    skills: str | None = None
    seniority: str | None = None
    experience_required: str | None = None
    work_mode: str | None = None
    ai_model: str | None = None
    ai_prompt_version: str | None = None
    ai_enriched_at: datetime | None = None

class PipelineRunResponse(BaseModel):
    raw_pages_saved: int
    jobs_upserted: int
# Add to app/schemas.py
class EnrichmentRunResponse(BaseModel):
    requested_jobs: int
    descriptions_saved: int
    skipped_or_failed: int
    errors: dict[str, int]


class CredentialsSchema(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=256)


class UserSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: Literal["admin", "user"]
    resume_text: str | None = None


class TokenSchema(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSchema


class ResumeTextSchema(BaseModel):
    resume_text: str


class TailoredResumeSchema(BaseModel):
    id: int
    job_id: str
    match_score: int
    created_at: datetime
    cached: bool
