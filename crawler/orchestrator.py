"""
Orchestrator — Main Pipeline
Uses Apify as the primary scraper for LinkedIn,
plus GitHub scraping, extra links collection, and AI summarization.

This is the single entry point that the server calls.
"""

import logging
import sys

from models import ProfileData, LinkedInData, GitHubData, SocialProfile
from scrapers.github_scraper import scrape_github
from scrapers.extras_scraper import scrape_extra_links
from ai.summarizer import summarize_profile

# ── Configure logging ────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
#  LINKEDIN SCRAPING — Apify Strategy
# ═══════════════════════════════════════════════════════════════════════════

def _try_strategy_1(linkedin_url: str) -> LinkedInData:
    """Strategy 1: linkedin-api library (internal API)."""
    from scrapers.linkedin_api_scraper import scrape_linkedin_api
    return scrape_linkedin_api(linkedin_url)


def _try_strategy_2(linkedin_url: str) -> LinkedInData:
    """Strategy 2: Playwright headless browser with cookie injection."""
    from scrapers.linkedin_playwright import scrape_linkedin_playwright
    return scrape_linkedin_playwright(linkedin_url)


def _try_strategy_3(linkedin_url: str) -> LinkedInData:
    """Strategy 3: Apify managed scraper (free tier available)."""
    from scrapers.linkedin_apify import scrape_linkedin_apify
    return scrape_linkedin_apify(linkedin_url)


def _try_strategy_4(linkedin_url: str) -> LinkedInData:
    """Strategy 4: Proxycurl REST API (paid, reliable backup)."""
    from scrapers.linkedin_proxycurl import scrape_linkedin_proxycurl
    return scrape_linkedin_proxycurl(linkedin_url)


def scrape_linkedin_with_fallback(linkedin_url: str) -> tuple[LinkedInData, str, list[str]]:
    """
    Try the Apify LinkedIn scraping strategy.
    Returns: (data, strategy_name, errors_list)
    
    NEVER fully crashes — always returns whatever data was collected.
    """
    strategies = [
        ("apify (Strategy 3)", _try_strategy_3),
    ]
    
    errors = []
    
    for name, strategy_fn in strategies:
        try:
            logger.info(f"{'='*60}")
            logger.info(f"  Trying: {name}")
            logger.info(f"{'='*60}")
            data = strategy_fn(linkedin_url)
            
            # Validate we got at least a name
            if data.name:
                logger.info(f"  ✅ {name} succeeded — got: {data.name}")
                return data, name, errors
            else:
                msg = f"{name} returned empty data (no name found)"
                logger.warning(f"  ⚠️ {msg}")
                errors.append(msg)
                # Still use this data if it's the last strategy
                if name == strategies[-1][0]:
                    return data, name, errors
        
        except Exception as e:
            msg = f"{name} failed: {type(e).__name__}: {str(e)[:200]}"
            logger.error(f"  ❌ {msg}")
            errors.append(msg)
    
    # All strategies failed — return empty data
    logger.error("  ❌ ALL LinkedIn strategies failed!")
    return LinkedInData(), "none (all failed)", errors


# ═══════════════════════════════════════════════════════════════════════════
#  MAIN PIPELINE
# ═══════════════════════════════════════════════════════════════════════════

def scrape_and_summarize(linkedin_url: str) -> ProfileData:
    """
    Complete scraping + AI summarization pipeline.
    
    Args:
        linkedin_url: Full LinkedIn profile URL
        
    Returns:
        ProfileData with all fields populated (or None where unavailable)
    """
    logger.info(f"{'═'*60}")
    logger.info(f"  PIPELINE START: {linkedin_url}")
    logger.info(f"{'═'*60}")
    
    all_errors: list[str] = []
    
    # ── Step 1: Scrape LinkedIn ──────────────────────────────────
    logger.info("\n📋 STEP 1/4: Scraping LinkedIn...")
    linkedin_data, strategy_used, linkedin_errors = scrape_linkedin_with_fallback(linkedin_url)
    all_errors.extend(linkedin_errors)
    
    # ── Step 1.5: Extract URLs from raw_about if missing ─────────
    if linkedin_data.raw_about:
        import re
        urls_in_about = re.findall(r'https?://[^\s,\)]+', linkedin_data.raw_about)
        for url in urls_in_about:
            url = url.rstrip('.')  # strip trailing periods
            if 'github.com' in url.lower() and not linkedin_data.github_url:
                linkedin_data.github_url = url
                logger.info(f"  🔍 Found GitHub URL in about: {url}")
            elif ('twitter.com' in url.lower() or 'x.com' in url.lower()) and not linkedin_data.twitter_url:
                linkedin_data.twitter_url = url
                logger.info(f"  🔍 Found Twitter URL in about: {url}")
            elif url not in linkedin_data.websites:
                linkedin_data.websites.append(url)
                logger.info(f"  🔍 Found website in about: {url}")
    
    # ── Step 2: Scrape GitHub (if found) ─────────────────────────
    github_data = GitHubData()
    if linkedin_data.github_url:
        logger.info(f"\n🐙 STEP 2/4: Scraping GitHub: {linkedin_data.github_url}")
        try:
            github_data = scrape_github(linkedin_data.github_url)
        except Exception as e:
            msg = f"GitHub scraping failed: {e}"
            logger.error(f"  ❌ {msg}")
            all_errors.append(msg)
    else:
        logger.info("\n🐙 STEP 2/4: No GitHub URL found — skipping")
    
    # ── Step 3: Scrape extra links ───────────────────────────────
    logger.info("\n🔗 STEP 3/4: Collecting extra social profiles...")
    extra_profiles: list[SocialProfile] = []
    try:
        extra_profiles = scrape_extra_links(
            urls=linkedin_data.websites,
            twitter_url=linkedin_data.twitter_url,
        )
    except Exception as e:
        msg = f"Extra links scraping failed: {e}"
        logger.error(f"  ❌ {msg}")
        all_errors.append(msg)

    
    # ── Build merged profile ─────────────────────────────────────
    profile = ProfileData(
        name=linkedin_data.name,
        headline=linkedin_data.headline,
        education=linkedin_data.education,
        experience=linkedin_data.experience,
        skills=linkedin_data.skills[:5],  # top 5 for output
        github_url=linkedin_data.github_url,
        github_repos=github_data.repos[:6],
        github_bio=github_data.bio,
        github_languages=github_data.primary_languages,
        github_readme=github_data.readme_content,
        extra_links=extra_profiles,
        raw_about=linkedin_data.raw_about,
        resume_url=linkedin_data.resume_url,
        linkedin_url=linkedin_url,
        scrape_strategy_used=strategy_used,
        errors=all_errors,
    )
    
    # ── Step 4: AI Summarization ─────────────────────────────────
    logger.info("\n🤖 STEP 4/4: Generating AI summary with Gemini...")
    try:
        profile_dict = profile.model_dump()
        # Inject extra context for the AI (not in ProfileData but useful for summary)
        if github_data.readme_content:
            profile_dict["github_readme"] = github_data.readme_content[:2000]  # cap at 2000 chars
        if linkedin_data.resume_url:
            profile_dict["resume_url"] = linkedin_data.resume_url
        summary = summarize_profile(profile_dict)
        profile.summary = summary
        logger.info(f"  ✅ Summary: {summary[:100]}...")
    except Exception as e:
        msg = f"AI summarization failed: {e}"
        logger.error(f"  ❌ {msg}")
        profile.summary = f"Summary unavailable — {str(e)[:100]}"
        all_errors.append(msg)
    
    # ── Done ─────────────────────────────────────────────────────
    logger.info(f"\n{'═'*60}")
    logger.info(f"  PIPELINE COMPLETE")
    logger.info(f"  Name:     {profile.name}")
    logger.info(f"  Strategy: {strategy_used}")
    logger.info(f"  Skills:   {len(profile.skills)}")
    logger.info(f"  GitHub:   {'✅' if profile.github_url else '❌'}")
    logger.info(f"  README:   {'✅' if github_data.readme_content else '❌'}")
    logger.info(f"  Resume:   {'✅ ' + linkedin_data.resume_url if linkedin_data.resume_url else '❌'}")
    logger.info(f"  Extras:   {len(profile.extra_links)} links")
    logger.info(f"  Errors:   {len(all_errors)}")
    logger.info(f"{'═'*60}")
    
    return profile
