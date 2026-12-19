# app/pipeline/enrich.py
import asyncio
import random
from bs4 import BeautifulSoup
import httpx

DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

def extract_description_text(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    container = (
        soup.find("div", class_="show-more-less-html__markup")
        or soup.find("section", class_="description")
    )
    if not container:
        return None

    for tag in container(["script", "style"]):
        tag.decompose()

    lines = [line.strip() for line in container.get_text("\n").splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned or None

async def fetch_job_description(client: httpx.AsyncClient, job_id: str) -> tuple[str, str | None, str | None]:
    provider_job_id = job_id.removeprefix("linkedin:")
    url = DETAIL_URL.format(job_id=provider_job_id)
    try:
        response = await client.get(url)
        if response.status_code == 429:
            return job_id, None, "rate_limited_429"
        if response.status_code == 404:
            return job_id, None, "not_found_404"
        response.raise_for_status()
        return job_id, extract_description_text(response.text), None
    except httpx.HTTPError as exc:
        return job_id, None, f"http_error:{type(exc).__name__}"

async def enrich_descriptions(job_ids: list[str], max_concurrency: int = 2) -> list[dict]:
    """
    Fetches descriptions for a batch of unenriched job_ids with polite pacing.
    """
    semaphore = asyncio.Semaphore(max_concurrency)
    results: list[dict] = []

    async with httpx.AsyncClient(headers=HEADERS, timeout=15.0, follow_redirects=True) as client:
        async def worker(job_id: str) -> dict:
            async with semaphore:
                await asyncio.sleep(random.uniform(1.5, 4.0))
                jid, desc, error = await fetch_job_description(client, job_id)
                return {"job_id": jid, "description": desc, "error": error}

        tasks = [worker(jid) for jid in job_ids]
        results = await asyncio.gather(*tasks)

    return results
