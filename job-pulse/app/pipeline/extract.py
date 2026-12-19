import asyncio
import random
import httpx

BASE_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

async def fetch_linkedin_jobs(keywords: str, location: str = "Bengaluru", days: int = 17, max_pages: int = 3) -> list[dict]:
    """
    Fetches raw HTML pages from LinkedIn's public guest job search endpoint.
    Returns a list of raw payloads to be stored in the Bronze layer.
    """
    seconds_window = days * 86400  # 17 days = 1468800 seconds
    raw_pages = []

    async with httpx.AsyncClient(headers=HEADERS, timeout=15.0) as client:
        for page in range(max_pages):
            start = page * 25
            params = {
                "keywords": keywords,
                "location": location,
                "f_TPR": f"r{seconds_window}",
                "start": start,
            }

            response = await client.get(BASE_URL, params=params)

            if response.status_code == 429:
                print(f"Rate limited on page {page}. Stopping extraction early.")
                break
            response.raise_for_status()

            raw_pages.append({
                "source": "linkedin",
                "keywords": keywords,
                "location": location,
                "page": page,
                "raw_html": response.text,
            })

            # Polite random delay between 2 and 5 seconds
            await asyncio.sleep(random.uniform(2.0, 5.0))

    return raw_pages
