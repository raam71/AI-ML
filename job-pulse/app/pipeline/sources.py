"""Connectors for public job-board APIs with normalization to the shared schema."""

import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.schemas import CleanJobSchema

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"


def _strip_html(raw: str | None) -> str | None:
    """Convert an HTML description to readable text without markup."""
    if not raw:
        return None
    soup = BeautifulSoup(html.unescape(raw), "html.parser")
    for element in soup(["script", "style"]):
        element.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    return text or None


def _parse_iso_datetime(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        value = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _stripped(value: Any, fallback: str = "") -> str:
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _as_dicts(payload: Any, key: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError("Job source returned an invalid JSON object")
    records = payload.get(key, [])
    if not isinstance(records, list):
        raise ValueError(f"Job source field {key!r} is not a list")
    return [record for record in records if isinstance(record, dict)]


def _within_cutoff(posted_at: datetime, cutoff: datetime) -> bool:
    return posted_at >= cutoff


async def fetch_remotive_jobs(keywords: str, days: int = 17) -> list[CleanJobSchema]:
    """Fetch and normalize recent Remotive API jobs matching the search phrase."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(REMOTIVE_URL, params={"search": keywords})
        response.raise_for_status()
        payload = response.json()

    jobs: list[CleanJobSchema] = []
    for item in _as_dicts(payload, "jobs"):
        posted_at = _parse_iso_datetime(item.get("publication_date"))
        if posted_at is None or not _within_cutoff(posted_at, cutoff):
            continue
        external_id = item.get("id")
        title = _stripped(item.get("title"))
        job_url = _stripped(item.get("url"))
        if external_id is None or not title or not job_url:
            continue

        jobs.append(
            CleanJobSchema(
                job_id=f"remotive:{external_id}",
                title=title[:255],
                company=_stripped(item.get("company_name"), "Unknown")[:255],
                location=_stripped(item.get("candidate_required_location"), "Remote")[:255],
                job_url=job_url,
                posted_date=posted_at,
                source="remotive",
                description=_strip_html(item.get("description")),
            )
        )
    return jobs


async def fetch_arbeitnow_jobs(keywords: str, days: int = 17) -> list[CleanJobSchema]:
    """Fetch and normalize recent Arbeitnow jobs matching title or description."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    needle = keywords.casefold().strip()
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(ARBEITNOW_URL)
        response.raise_for_status()
        payload = response.json()

    jobs: list[CleanJobSchema] = []
    for item in _as_dicts(payload, "data"):
        timestamp = item.get("created_at")
        if not isinstance(timestamp, (int, float)):
            continue
        try:
            posted_at = datetime.fromtimestamp(timestamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            continue
        if not _within_cutoff(posted_at, cutoff):
            continue

        title = _stripped(item.get("title"))
        description = _strip_html(item.get("description"))
        if not title or (needle and needle not in f"{title} {description or ''}".casefold()):
            continue
        slug = _stripped(item.get("slug"))
        job_url = _stripped(item.get("url"))
        if not slug or not job_url:
            continue

        jobs.append(
            CleanJobSchema(
                job_id=f"arbeitnow:{slug}",
                title=title[:255],
                company=_stripped(item.get("company_name"), "Unknown")[:255],
                location=_stripped(item.get("location"), "Unknown")[:255],
                job_url=job_url,
                posted_date=posted_at,
                source="arbeitnow",
                description=description,
            )
        )
    return jobs
