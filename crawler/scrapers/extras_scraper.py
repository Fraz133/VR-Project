"""
Extra Social Media & Portfolio Scraper
Discovers and collects metadata from non-LinkedIn, non-GitHub links found
in a person's LinkedIn contact info (Twitter/X, Instagram, portfolio sites, etc.).
"""

import re
import logging
import requests
from typing import Optional
from bs4 import BeautifulSoup

from models import SocialProfile

logger = logging.getLogger(__name__)

# Timeout for fetching external pages (keep it short — best effort)
_FETCH_TIMEOUT = 10

# ── Platform detection rules ─────────────────────────────────────────────
_PLATFORM_RULES = [
    (r"twitter\.com|x\.com",              "twitter"),
    (r"instagram\.com",                   "instagram"),
    (r"facebook\.com|fb\.com",            "facebook"),
    (r"medium\.com",                      "medium"),
    (r"dev\.to",                          "devto"),
    (r"stackoverflow\.com",              "stackoverflow"),
    (r"kaggle\.com",                      "kaggle"),
    (r"behance\.net",                     "behance"),
    (r"dribbble\.com",                    "dribbble"),
    (r"youtube\.com|youtu\.be",           "youtube"),
    (r"reddit\.com",                      "reddit"),
    (r"leetcode\.com",                    "leetcode"),
    (r"hackerrank\.com",                  "hackerrank"),
    (r"codeforces\.com",                  "codeforces"),
    (r"scholar\.google",                  "google_scholar"),
    (r"researchgate\.net",                "researchgate"),
    (r"orcid\.org",                       "orcid"),
]


def _detect_platform(url: str) -> str:
    """Classify a URL into a known platform or 'portfolio'/'other'."""
    url_lower = url.lower()
    for pattern, platform in _PLATFORM_RULES:
        if re.search(pattern, url_lower):
            return platform
    # If it looks like a personal site
    if re.search(r"\.(me|dev|io|tech|xyz|design|art|app|page|site|blog)(/|$)", url_lower):
        return "portfolio"
    return "other"


def _fetch_page_meta(url: str) -> tuple[Optional[str], Optional[str]]:
    """
    Fetch a URL and extract <title> and <meta description>.
    Best-effort: returns (None, None) on any error.
    """
    try:
        resp = requests.get(
            url,
            timeout=_FETCH_TIMEOUT,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/125.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html",
            },
            allow_redirects=True,
        )
        if resp.status_code != 200:
            return None, None
        
        # Only parse HTML responses
        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type.lower():
            return None, None
        
        soup = BeautifulSoup(resp.text[:50_000], "lxml")  # limit parsing
        
        title = None
        title_tag = soup.find("title")
        if title_tag and title_tag.string:
            title = title_tag.string.strip()[:200]
        
        description = None
        meta_desc = soup.find("meta", attrs={"name": re.compile(r"description", re.I)})
        if meta_desc and meta_desc.get("content"):
            description = meta_desc["content"].strip()[:500]
        
        # Also try og:description
        if not description:
            og_desc = soup.find("meta", attrs={"property": "og:description"})
            if og_desc and og_desc.get("content"):
                description = og_desc["content"].strip()[:500]
        
        return title, description
    
    except Exception as e:
        logger.debug(f"  Could not fetch meta for {url}: {e}")
        return None, None


def _scrape_twitter_bio(url: str) -> Optional[str]:
    """
    Attempt to get a Twitter/X bio. This is best-effort since 
    Twitter heavily restricts scraping. Returns None if it fails.
    """
    try:
        # Nitter instances sometimes work as a Twitter frontend
        # but they're unreliable. We'll just try the basic page.
        title, desc = _fetch_page_meta(url)
        return desc
    except Exception:
        return None


def _scrape_instagram_bio(url: str) -> Optional[str]:
    """
    Attempt to get an Instagram bio from meta tags.
    Best-effort — Instagram blocks most scraping.
    """
    try:
        title, desc = _fetch_page_meta(url)
        return desc
    except Exception:
        return None


def scrape_extra_links(
    urls: list[str],
    twitter_url: Optional[str] = None,
) -> list[SocialProfile]:
    """
    Process a list of discovered URLs: classify them, fetch metadata,
    and return enriched SocialProfile objects.
    
    Args:
        urls: List of URLs found in LinkedIn contact info
        twitter_url: Explicit Twitter URL if found separately
        
    Returns:
        List of SocialProfile objects with platform, title, description
    """
    profiles: list[SocialProfile] = []
    seen_urls: set[str] = set()
    
    # Combine all URLs
    all_urls = list(urls)
    if twitter_url and twitter_url not in all_urls:
        all_urls.insert(0, twitter_url)
    
    for url in all_urls:
        # Normalize & deduplicate
        url = url.strip()
        if not url or url in seen_urls:
            continue
        # Skip LinkedIn and GitHub (already handled separately)
        if "linkedin.com" in url.lower() or "github.com" in url.lower():
            continue
        
        seen_urls.add(url)
        platform = _detect_platform(url)
        
        logger.info(f"  [Extras] Processing {platform}: {url}")
        
        # Fetch page metadata
        title, description = _fetch_page_meta(url)
        
        # Platform-specific enrichment
        if platform == "twitter":
            bio = _scrape_twitter_bio(url)
            if bio and not description:
                description = bio
        elif platform == "instagram":
            bio = _scrape_instagram_bio(url)
            if bio and not description:
                description = bio
        
        profiles.append(SocialProfile(
            platform=platform,
            url=url,
            title=title,
            description=description,
        ))
    
    logger.info(f"  [Extras] Collected {len(profiles)} social profiles")
    return profiles
