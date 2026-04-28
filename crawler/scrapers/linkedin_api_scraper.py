"""
Strategy 1 — linkedin-api library (Primary)
Uses LinkedIn's internal mobile API via the unofficial linkedin-api package.
Fastest and most complete method. Requires burner account credentials.
"""

import re
import time
import random
import logging
from typing import Optional

from config.settings import (
    LINKEDIN_EMAIL, LINKEDIN_PASSWORD, LINKEDIN_COOKIE_LI_AT,
    REQUEST_DELAY_MIN, REQUEST_DELAY_MAX,
    SKILLS_LIMIT, MAX_RETRIES,
)
from models import LinkedInData

logger = logging.getLogger(__name__)


def _extract_public_id(linkedin_url: str) -> str:
    """
    Extract the public profile ID from a LinkedIn URL.
    e.g. 'https://www.linkedin.com/in/john-doe/' -> 'john-doe'
         'https://linkedin.com/in/john-doe?param=1' -> 'john-doe'
    """
    # Remove query params and trailing slashes
    clean = linkedin_url.split("?")[0].rstrip("/")
    # Match /in/<public_id>
    match = re.search(r"linkedin\.com/in/([^/]+)", clean)
    if match:
        return match.group(1)
    raise ValueError(f"Cannot extract public ID from URL: {linkedin_url}")


def _format_education(education_list: list) -> Optional[str]:
    """Format education entries into a readable string."""
    if not education_list:
        return None
    parts = []
    for edu in education_list[:3]:  # top 3
        school = edu.get("schoolName", "")
        degree = edu.get("degreeName", "")
        field = edu.get("fieldOfStudy", "")
        period = edu.get("timePeriod", {})
        end_year = ""
        if period and period.get("endDate"):
            end_year = str(period["endDate"].get("year", ""))
        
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
            parts.append(entry)
    
    return "; ".join(parts) if parts else None


def _format_experience(experience_list: list) -> Optional[str]:
    """Format experience entries into a readable string."""
    if not experience_list:
        return None
    parts = []
    for exp in experience_list[:3]:  # top 3
        title = exp.get("title", "")
        company = exp.get("companyName", "")
        
        entry = ""
        if title and company:
            entry = f"{title} at {company}"
        elif title:
            entry = title
        elif company:
            entry = company
        
        if entry:
            parts.append(entry)
    
    return "; ".join(parts) if parts else None


def _extract_github_url(contact_info: dict, websites: list) -> Optional[str]:
    """Find GitHub URL from contact info or websites."""
    # Check websites from contact info
    all_urls = []
    if contact_info:
        for site in contact_info.get("websites", []):
            url = site.get("url", "") if isinstance(site, dict) else str(site)
            all_urls.append(url)
    all_urls.extend(websites)
    
    for url in all_urls:
        if "github.com" in url.lower() or "github.io" in url.lower():
            return url
    return None


def _extract_twitter_url(contact_info: dict) -> Optional[str]:
    """Find Twitter/X URL from contact info."""
    if not contact_info:
        return None
    twitter = contact_info.get("twitter", [])
    if twitter:
        handle = twitter[0] if isinstance(twitter, list) else twitter
        if isinstance(handle, dict):
            handle = handle.get("name", handle.get("handle", ""))
        if handle:
            if handle.startswith("http"):
                return handle
            return f"https://twitter.com/{handle}"
    return None


def _collect_websites(contact_info: dict) -> list[str]:
    """Collect all website URLs from contact info."""
    urls = []
    if not contact_info:
        return urls
    for site in contact_info.get("websites", []):
        url = site.get("url", "") if isinstance(site, dict) else str(site)
        if url:
            urls.append(url)
    return urls


def _human_delay():
    """Sleep for a random human-like duration."""
    time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))


def scrape_linkedin_api(linkedin_url: str) -> LinkedInData:
    """
    Scrape a LinkedIn profile using the linkedin-api library.
    
    Args:
        linkedin_url: Full LinkedIn profile URL
        
    Returns:
        LinkedInData with extracted fields
        
    Raises:
        Exception: If scraping completely fails after retries
    """
    try:
        from linkedin_api import Linkedin
    except ImportError:
        raise ImportError(
            "linkedin-api not installed. Run: pip install linkedin-api"
        )
    
    if not LINKEDIN_EMAIL or not LINKEDIN_PASSWORD:
        raise ValueError(
            "LINKEDIN_EMAIL and LINKEDIN_PASSWORD must be set in .env"
        )
    
    public_id = _extract_public_id(linkedin_url)
    logger.info(f"[Strategy 1] Scraping profile: {public_id}")
    
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"  Attempt {attempt}/{MAX_RETRIES} — authenticating...")
            
            cookies_jar = None
            if LINKEDIN_COOKIE_LI_AT:
                import requests
                cookies_jar = requests.cookies.cookiejar_from_dict({
                    "li_at": LINKEDIN_COOKIE_LI_AT,
                    "JSESSIONID": '"ajax:123456789"'
                })
                
            api = Linkedin(LINKEDIN_EMAIL, LINKEDIN_PASSWORD, cookies=cookies_jar)
            _human_delay()
            
            # ── Fetch profile ────────────────────────────────────────
            logger.info(f"  Fetching profile data...")
            profile = api.get_profile(public_id)
            _human_delay()
            
            # ── Fetch contact info ───────────────────────────────────
            logger.info(f"  Fetching contact info...")
            contact_info = {}
            try:
                contact_info = api.get_profile_contact_info(public_id)
            except Exception as e:
                logger.warning(f"  Could not fetch contact info: {e}")
            _human_delay()
            
            # ── Parse profile data ───────────────────────────────────
            first_name = profile.get("firstName", "")
            last_name = profile.get("lastName", "")
            full_name = f"{first_name} {last_name}".strip() or None
            
            headline = profile.get("headline") or None
            raw_about = profile.get("summary") or None
            
            # Education
            education_list = profile.get("education", [])
            education = _format_education(education_list)
            
            # Experience
            experience_list = profile.get("experience", [])
            experience = _format_experience(experience_list)
            
            # Skills — the library may return skills differently
            skills_raw = profile.get("skills", [])
            skills = []
            for s in skills_raw[:SKILLS_LIMIT]:
                if isinstance(s, dict):
                    skills.append(s.get("name", str(s)))
                else:
                    skills.append(str(s))
            
            # If skills are empty, try fetching them separately
            if not skills:
                try:
                    skills_data = api.get_profile_skills(public_id)
                    for s in skills_data[:SKILLS_LIMIT]:
                        if isinstance(s, dict):
                            skills.append(s.get("name", str(s)))
                        else:
                            skills.append(str(s))
                except Exception as e:
                    logger.warning(f"  Could not fetch skills: {e}")
            
            # Websites & links
            websites = _collect_websites(contact_info)
            github_url = _extract_github_url(contact_info, websites)
            twitter_url = _extract_twitter_url(contact_info)
            
            # Emails & phones
            emails = []
            if contact_info.get("email_address"):
                emails.append(contact_info["email_address"])
            phones = []
            if contact_info.get("phone_numbers"):
                for p in contact_info["phone_numbers"]:
                    num = p.get("number", str(p)) if isinstance(p, dict) else str(p)
                    phones.append(num)
            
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
            
            logger.info(f"  [Strategy 1] SUCCESS — scraped {full_name}")
            return result
        
        except Exception as e:
            last_error = e
            error_name = type(e).__name__
            logger.warning(
                f"  [Strategy 1] Attempt {attempt} failed: "
                f"{error_name}: {e}"
            )
            if attempt < MAX_RETRIES:
                backoff = random.uniform(3, 8) * attempt
                logger.info(f"  Retrying in {backoff:.1f}s...")
                time.sleep(backoff)
    
    raise Exception(
        f"[Strategy 1] All {MAX_RETRIES} attempts failed. "
        f"Last error: {last_error}"
    )
