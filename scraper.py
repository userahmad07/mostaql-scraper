"""
scraper.py — Fetches job listings and detail pages from mostaql.com

IMPORTANT — CSS SELECTORS:
    Mostaql's HTML structure can change at any time. If this scraper
    stops returning results, you need to update the selectors manually:

    1. Open https://mostaql.com/projects in Chrome (logged in)
    2. Right-click a job card → Inspect
    3. Find the repeating container element for each job
    4. Search for the constant CARD_SELECTORS below and update it

    The scraper tries multiple fallback strategies before giving up,
    so it is reasonably resilient — but a major site redesign will
    require a selector update.
"""

import re
import time
import random
import logging
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

import config
import database

logger = logging.getLogger(__name__)

# ─── Constants ────────────────────────────────────────────────────────────────

LISTINGS_URL = "https://mostaql.com/projects"
BASE_URL     = "https://mostaql.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ar,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://mostaql.com/projects",
}

# ─── Selector hints (update these if results come back empty) ─────────────────
#
# CARD_SELECTORS: CSS selectors tried in order to find job card containers.
#   Inspect mostaql.com/projects and find the element that wraps each job row.
CARD_SELECTORS = [
    "tr.project",
    "tr[class*='project']",
    "div[class*='project-item']",
    "div[class*='project_item']",
    "article[class*='project']",
    "li[class*='project']",
]

# ─── Helpers ──────────────────────────────────────────────────────────────────

def _arabic_to_latin(text: str) -> str:
    """Convert Arabic-Indic numerals (٠١٢..٩) to ASCII digits."""
    table = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    return text.translate(table)


def _first_int(text: str) -> int:
    """Return the first integer found in text, 0 if none."""
    text = _arabic_to_latin(text)
    m = re.search(r"\d+", text)
    return int(m.group()) if m else 0


def _parse_budget(text: str) -> tuple[float, float]:
    """
    Parse budget strings like '$25.00 - $50.00' or '25 - 50 ر.س'.
    Returns (min, max) as floats. Returns (0.0, 0.0) on failure.
    """
    text = _arabic_to_latin(text)
    text = re.sub(r"[$,ر\.س\s]", " ", text)
    nums = re.findall(r"\d+(?:\.\d+)?", text)
    if len(nums) >= 2:
        return float(nums[0]), float(nums[1])
    if len(nums) == 1:
        return float(nums[0]), float(nums[0])
    return 0.0, 0.0


def _extract_job_id(url: str) -> str | None:
    """Pull the numeric ID from a Mostaql project URL."""
    m = re.search(r"/project/(\d+)", url)
    return m.group(1) if m else None


def _full_url(href: str) -> str:
    return href if href.startswith("http") else urljoin(BASE_URL, href)


# ─── HTTP client ──────────────────────────────────────────────────────────────

def _make_client() -> httpx.Client:
    return httpx.Client(
        headers=HEADERS,
        cookies={
    "mostaqlweb":  config.SESSION_COOKIE,
    "XSRF-TOKEN":  config.XSRF_TOKEN,
},
        follow_redirects=True,
        timeout=30.0,
    )


# ─── Listings page ────────────────────────────────────────────────────────────

def fetch_job_listings() -> list[dict]:
    """
    Fetch https://mostaql.com/projects and parse visible job cards.

    Returns a list of dicts with keys:
        job_id, job_title, job_url, offer_count, time_posted, budget_display
    """
    jobs: list[dict] = []

    try:
        with _make_client() as client:
            resp = client.get(LISTINGS_URL)
    except httpx.RequestError as exc:
        logger.error(f"Network error fetching listings: {exc}")
        return jobs

    # Detect session expiry / redirect to login
    if resp.status_code in (302, 301) or "login" in str(resp.url).lower():
        logger.error(
            "Redirected to login page — your MOSTAQL_SESSION_COOKIE has expired.\n"
            "  → Go to mostaql.com, open DevTools → Application → Cookies,\n"
            "    copy the new 'laravel_session' value, and update your .env file."
        )
        return jobs

    if resp.status_code != 200:
        logger.error(f"Listings page returned HTTP {resp.status_code}")
        return jobs

    soup = BeautifulSoup(resp.text, "lxml")

    # ── Strategy 1: known CSS selectors ───────────────────────────────────────
    cards: list[Tag] = []
    for selector in CARD_SELECTORS:
        found = soup.select(selector)
        if found:
            logger.debug(f"Matched card selector: '{selector}' → {len(found)} cards")
            cards = found
            break

    # ── Strategy 2: any element wrapping a /project/ link ─────────────────────
    if not cards:
        logger.warning(
            "No cards matched the known selectors. Falling back to link-parent strategy.\n"
            "  → Inspect mostaql.com/projects and update CARD_SELECTORS in scraper.py."
        )
        seen_ids: set[int] = set()
        for link in soup.select("a[href*='/project/']"):
            parent = link.find_parent(["tr", "div", "li", "article"])
            if parent and id(parent) not in seen_ids:
                seen_ids.add(id(parent))
                cards.append(parent)

    logger.info(f"Parsing {len(cards)} job cards from listings page")

    for card in cards:
        try:
            job = _parse_card(card)
            if job:
                jobs.append(job)
        except Exception as exc:
            logger.warning(f"Skipped a card due to parse error: {exc}")

    return jobs


def _parse_card(card: Tag) -> dict | None:
    """Extract fields from a single job card element."""

    # Title + URL
    title_link = card.select_one("a[href*='/project/']")
    if not title_link:
        return None

    href     = _full_url(title_link.get("href", ""))
    job_id   = _extract_job_id(href)
    job_title = title_link.get_text(strip=True)

    if not job_id or not job_title:
        return None

    # Offer count — look for text containing offer/عرض near a number
    offer_count = 0
    for node in card.find_all(string=re.compile(r"offer|عرض|عروض", re.I)):
        offer_count = _first_int(str(node))
        if offer_count:
            break

    # Time posted
    time_posted = "unknown"
    time_el = card.select_one("time, [class*='time'], [class*='date'], [class*='ago']")
    if time_el:
        time_posted = (
            time_el.get("title")
            or time_el.get("datetime")
            or time_el.get_text(strip=True)
        )
    else:
        for node in card.find_all(string=re.compile(r"ago|منذ|دقيق|ساع|يوم|أمس", re.I)):
            time_posted = node.strip()
            break

    # Budget display
    budget_display = "unknown"
    budget_el = card.select_one("[class*='budget'], [class*='price'], [class*='salary']")
    if budget_el:
        budget_display = budget_el.get_text(strip=True)
    else:
        for node in card.find_all(string=re.compile(r"\$|ر\.س", re.I)):
            budget_display = node.strip()
            break

    return {
        "job_id":         job_id,
        "job_title":      job_title,
        "job_url":        href,
        "offer_count":    offer_count,
        "time_posted":    time_posted,
        "budget_display": budget_display,
    }


# ─── Individual job page ──────────────────────────────────────────────────────

def fetch_job_details(job_url: str) -> dict:
    """
    Fetch a single job page and extract rich details.

    Returns a dict with keys:
        description, skills, budget_min, budget_max,
        client_deadline, existing_offer_count,
        existing_price_range, client_employment_rate
    """
    result = {
        "description":           "Not available",
        "skills":                [],
        "budget_min":            0.0,
        "budget_max":            0.0,
        "client_deadline":       None,
        "existing_offer_count":  0,
        "existing_price_range":  "unknown",
        "client_employment_rate": "unknown",
    }

    try:
        with _make_client() as client:
            resp = client.get(job_url)
    except httpx.RequestError as exc:
        logger.error(f"Network error fetching {job_url}: {exc}")
        return result

    if resp.status_code != 200:
        logger.warning(f"Job page returned HTTP {resp.status_code}: {job_url}")
        return result

    soup = BeautifulSoup(resp.text, "lxml")

    # ── Description ───────────────────────────────────────────────────────────
    desc_el = (
        soup.select_one("[class*='description']")
        or soup.select_one("[class*='details']")
        or soup.select_one(".project-body")
        or soup.select_one("article .content")
    )
    if desc_el:
        result["description"] = desc_el.get_text(separator="\n", strip=True)[:4000]
    else:
        # Fallback: largest <p>-containing block
        candidates = sorted(
            soup.find_all("div"),
            key=lambda d: len(d.get_text()),
            reverse=True,
        )
        for c in candidates[:3]:
            text = c.get_text(separator="\n", strip=True)
            if len(text) > 100:
                result["description"] = text[:4000]
                break

    # ── Skills / Tags ─────────────────────────────────────────────────────────
    skill_els = (
        soup.select("[class*='skill']")
        or soup.select("[class*='tag']")
        or soup.select("[class*='badge']")
        or soup.select("[class*='label']")
    )
    result["skills"] = list({
        el.get_text(strip=True)
        for el in skill_els
        if 2 < len(el.get_text(strip=True)) < 40
    })

    # ── Budget ────────────────────────────────────────────────────────────────
    budget_el = soup.select_one("[class*='budget'], [class*='price'], [class*='salary']")
    if budget_el:
        bmin, bmax = _parse_budget(budget_el.get_text())
        result["budget_min"], result["budget_max"] = bmin, bmax

    if result["budget_min"] == 0:
        # Scan all text nodes for $ or ر.س pattern
        for node in soup.find_all(string=re.compile(r"\$|ر\.س")):
            bmin, bmax = _parse_budget(str(node))
            if bmin > 0:
                result["budget_min"], result["budget_max"] = bmin, bmax
                break

    # ── Client deadline (delivery days requested) ──────────────────────────────
    deadline_el = soup.select_one("[class*='deadline'], [class*='duration'], [class*='period']")
    if deadline_el:
        days = _first_int(deadline_el.get_text())
        if 0 < days <= 365:
            result["client_deadline"] = days
    if not result["client_deadline"]:
        # Scan text nodes mentioning days
        for node in soup.find_all(string=re.compile(r"\d+\s*(?:day|يوم|أيام)", re.I)):
            days = _first_int(str(node))
            if 0 < days <= 365:
                result["client_deadline"] = days
                break

    # ── Offer count on detail page ────────────────────────────────────────────
    for node in soup.find_all(string=re.compile(r"offer|عرض|عروض", re.I)):
        count = _first_int(str(node))
        if count > 0:
            result["existing_offer_count"] = count
            break

    # ── Employment rate ───────────────────────────────────────────────────────
    emp_el = soup.select_one("[class*='employ'], [class*='hire'], [class*='rate']")
    if emp_el:
        result["client_employment_rate"] = emp_el.get_text(strip=True)
    else:
        for node in soup.find_all(string=re.compile(r"\d+\.?\d*\s*%")):
            result["client_employment_rate"] = node.strip()
            break

    return result


# ─── Main entry point ─────────────────────────────────────────────────────────

def get_new_jobs() -> list[dict]:
    """
    Fetch listings, filter to unseen jobs, enrich each with detail page data.
    Returns a list of merged dicts ready for Gemini evaluation.
    """
    listings = fetch_job_listings()
    logger.info(f"Total jobs visible on listings page: {len(listings)}")

    new_jobs = [j for j in listings if not database.is_seen(j["job_id"])]
    logger.info(f"New jobs (not yet processed): {len(new_jobs)}")

    enriched: list[dict] = []
    for job in new_jobs:
        logger.info(f"  → Fetching details: {job['job_title'][:70]}")
        details = fetch_job_details(job["job_url"])
        enriched.append({**job, **details})
        # Polite delay between requests
        time.sleep(random.uniform(2.0, 4.5))

    return enriched
