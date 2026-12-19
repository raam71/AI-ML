from datetime import datetime, timedelta, timezone
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

class CleanJob(BaseModel):
    job_id: str
    title: str
    company: str
    location: str
    job_url: str
    posted_date: datetime
    source: str = "linkedin"

def parse_and_clean_jobs(raw_html: str, max_age_days: int = 17) -> list[CleanJob]:
    soup = BeautifulSoup(raw_html, "html.parser")
    cards = soup.find_all("li")
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    cleaned_jobs = []

    for card in cards:
        base_card = card.find("div", class_="base-card")
        if not base_card or not base_card.get("data-entity-urn"):
            continue

        # Extract unique ID from urn:li:jobPosting:123456789
        job_id = base_card["data-entity-urn"].split(":")[-1]

        title_tag = card.find("h3", class_="base-search-card__title")
        company_tag = card.find("h4", class_="base-search-card__subtitle")
        location_tag = card.find("span", class_="job-search-card__location")
        link_tag = card.find("a", class_="base-card__full-link")
        time_tag = card.find("time")

        if not (title_tag and company_tag and link_tag and time_tag):
            continue

        # Parse YYYY-MM-DD and enforce 17-day window
        raw_date = time_tag.get("datetime")
        posted_dt = datetime.strptime(raw_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if posted_dt < cutoff_date:
            continue

        cleaned_jobs.append(
            CleanJob(
                job_id=job_id,
                title=title_tag.get_text(strip=True),
                company=company_tag.get_text(strip=True),
                location=location_tag.get_text(strip=True) if location_tag else "Unknown",
                job_url=link_tag["href"].split("?")[0],
                posted_date=posted_dt,
            )
        )

    return cleaned_jobs
