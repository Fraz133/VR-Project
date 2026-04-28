"""
Strategy 3 — Proxycurl REST API (Reliable Paid Backup)
Simple REST API call. Free trial gives 100 credits (~100 profiles).
Zero ban risk. Best for demo day reliability.
"""

import logging
import requests
from typing import Optional

from config.settings import PROXYCURL_API_KEY, SKILLS_LIMIT
from models import LinkedInData

logger = logging.getLogger(__name__)


def scrape_linkedin_proxycurl(linkedin_url: str) -> LinkedInData:
    """
    Scrape a LinkedIn profile using the Proxycurl API.
    
    Args:
        linkedin_url: Full LinkedIn profile URL
        
    Returns:
        LinkedInData with extracted fields
        
    Raises:
        Exception: If the API call fails
    """
    if not PROXYCURL_API_KEY:
        raise ValueError(
            "PROXYCURL_API_KEY not set in .env. "
            "Get a free trial key at https://nubela.co/proxycurl"
        )
    
    logger.info(f"[Strategy 3] Proxycurl API call for: {linkedin_url}")
    
    try:
        response = requests.get(
            "https://nubela.co/proxycurl/api/v2/linkedin",
            params={
                "url": linkedin_url,
                "skills": "include",
                "use_cache": "if-present",
                "fallback_to_cache": "on-error",
                "personal_email": "include",
                "personal_contact_number": "include",
                "extra": "include",
            },
            headers={"Authorization": f"Bearer {PROXYCURL_API_KEY}"},
            timeout=30,
        )
        
        if response.status_code == 401:
            raise ValueError("Proxycurl API key is invalid or expired")
        if response.status_code == 404:
            logger.warning("  Profile not found via Proxycurl")
            return LinkedInData()
        if response.status_code == 429:
            raise Exception("Proxycurl rate limit exceeded — try again later")
        
        response.raise_for_status()
        profile = response.json()
        
    except requests.exceptions.RequestException as e:
        raise Exception(f"Proxycurl API request failed: {e}")
    
    # ── Parse response ───────────────────────────────────────────
    full_name = profile.get("full_name") or None
    if not full_name:
        first = profile.get("first_name", "")
        last = profile.get("last_name", "")
        full_name = f"{first} {last}".strip() or None
    
    headline = profile.get("headline") or profile.get("occupation") or None
    raw_about = profile.get("summary") or None
    
    # Education
    education_parts = []
    for edu in (profile.get("education") or [])[:3]:
        school = edu.get("school", {}).get("name", "") if isinstance(edu.get("school"), dict) else edu.get("school", "")
        degree = edu.get("degree_name", "")
        field = edu.get("field_of_study", "")
        end_year = ""
        if edu.get("ends_at"):
            end_year = str(edu["ends_at"].get("year", ""))
        
        entry = ""
        if degree and field:
            entry = f"{degree} in {field}"
        elif degree:
            entry = degree
        elif field:
            entry = field
        if school:
            entry = f"{entry} — {school}" if entry else school
        if end_year:
            entry = f"{entry} ({end_year})"
        if entry:
            education_parts.append(entry)
    education = "; ".join(education_parts) if education_parts else None
    
    # Experience
    experience_parts = []
    for exp in (profile.get("experiences") or [])[:3]:
        title = exp.get("title", "")
        company = exp.get("company", "")
        entry = ""
        if title and company:
            entry = f"{title} at {company}"
        elif title:
            entry = title
        elif company:
            entry = company
        if entry:
            experience_parts.append(entry)
    experience = "; ".join(experience_parts) if experience_parts else None
    
    # Skills
    skills = []
    for s in (profile.get("skills") or [])[:SKILLS_LIMIT]:
        if isinstance(s, str):
            skills.append(s)
        elif isinstance(s, dict):
            skills.append(s.get("name", str(s)))
    
    # Links
    github_url = None
    twitter_url = None
    websites = []
    
    # Check personal_emails for GitHub
    # Check extra data for social profiles
    extra = profile.get("extra", {}) or {}
    if extra.get("github_profile_id"):
        github_url = f"https://github.com/{extra['github_profile_id']}"
    if extra.get("twitter_profile_id"):
        twitter_url = f"https://twitter.com/{extra['twitter_profile_id']}"
    
    # Also check websites list
    for url in (profile.get("personal_urls") or []):
        link = url if isinstance(url, str) else url.get("url", "")
        if not link:
            continue
        if "github.com" in link.lower() and not github_url:
            github_url = link
        elif "twitter.com" in link.lower() or "x.com" in link.lower():
            if not twitter_url:
                twitter_url = link
        else:
            websites.append(link)
    
    # Emails
    emails = []
    if profile.get("personal_emails"):
        emails = profile["personal_emails"][:3]
    
    # Phones
    phones = []
    if profile.get("personal_numbers"):
        phones = [str(p) for p in profile["personal_numbers"][:3]]
    
    result = LinkedInData(
        name=full_name,
        headline=headline,
        education=education,
        experience=experience,
        skills=skills,
        raw_about=raw_about,
        github_url=github_url,
        contact_emails=emails,
        contact_phones=phones,
        websites=websites,
        twitter_url=twitter_url,
    )
    
    logger.info(f"  [Strategy 3] SUCCESS — scraped {full_name}")
    return result
