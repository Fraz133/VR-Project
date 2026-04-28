"""
Strategy 2 — Playwright Browser Scraper (Primary)
Uses a real Chromium browser with injected LinkedIn session cookie (li_at).

KEY APPROACH: Instead of brittle CSS selectors (which break when LinkedIn
randomizes class names), this scraper uses:
  1. document.body.innerText → gets ALL visible text
  2. document.querySelectorAll('a[href]') → gets ALL links
  3. Simple string/regex parsing → extracts structured fields
  4. Contact info modal → discovers GitHub/Twitter/portfolio URLs
"""

import re
import time
import json
import random
import logging
import asyncio
from typing import Optional

from config.settings import (
    LINKEDIN_COOKIE_LI_AT,
    REQUEST_DELAY_MIN, REQUEST_DELAY_MAX,
    PAGE_LOAD_TIMEOUT, SKILLS_LIMIT, MAX_RETRIES,
)
from models import LinkedInData

logger = logging.getLogger(__name__)


def _human_delay(min_s: float = None, max_s: float = None):
    """Sleep for a random human-like duration."""
    lo = min_s or REQUEST_DELAY_MIN
    hi = max_s or REQUEST_DELAY_MAX
    time.sleep(random.uniform(lo, hi))


def _extract_public_id(linkedin_url: str) -> str:
    """Extract public ID from LinkedIn URL."""
    clean = linkedin_url.split("?")[0].rstrip("/")
    match = re.search(r"linkedin\.com/in/([^/]+)", clean)
    if match:
        return match.group(1)
    raise ValueError(f"Cannot extract public ID from URL: {linkedin_url}")


def _parse_name_from_title(title: str) -> Optional[str]:
    """Extract name from page title like 'Bill Gates | LinkedIn'."""
    if " | LinkedIn" in title:
        return title.split(" | LinkedIn")[0].strip()
    if " - LinkedIn" in title:
        return title.split(" - LinkedIn")[0].strip()
    return None


def _parse_profile_text(page_text: str, page_title: str) -> dict:
    """
    Parse visible page text into structured profile fields.
    This works regardless of CSS class randomization because it
    operates on the human-readable text output.
    """
    data = {
        "name": None, "headline": None, "education": None,
        "experience": None, "raw_about": None, "websites_from_text": [],
    }
    
    # ── Name from title ──
    data["name"] = _parse_name_from_title(page_title)
    
    # Split text into lines and clean up
    lines = [l.strip() for l in page_text.split("\n") if l.strip()]
    
    if not lines:
        return data
    
    # ── LinkedIn footer noise detection ──
    # These appear in the footer and should be excluded from content parsing
    footer_noise = {
        "accessibility", "talent solutions", "community guidelines", "careers",
        "marketing solutions", "privacy & terms", "ad choices", "advertising",
        "sales solutions", "mobile", "small business", "safety center",
        "linkedin corporation", "visit our help center", "manage your account",
        "go to your settings", "recommendation transparency", "select language",
        "learn more about recommended content",
    }
    
    # Navigation noise
    nav_noise = {
        "skip to main content", "home", "my network", "jobs", "messaging",
        "notifications", "me", "for business", "try premium", "notification",
        "0 notifications",
    }
    
    # ── Find the name in the text body ──
    name_idx = None
    if data["name"]:
        for i, line in enumerate(lines):
            if data["name"] == line.strip():
                name_idx = i
                break
    
    # ── Headline: line right after the name ──
    if name_idx is not None and name_idx + 1 < len(lines):
        candidate = lines[name_idx + 1]
        skip_words = ["follower", "connection", "contact info",
                       "view my", "newsletter", "premium", "notification"]
        if (len(candidate) > 5 and len(candidate) < 200
                and not any(w in candidate.lower() for w in skip_words)
                and candidate.lower() not in nav_noise
                and candidate.lower() not in footer_noise):
            data["headline"] = candidate
    
    # ── Parse the header card area (between name and "About") ──
    # This is where LinkedIn shows company, university, location, URL
    about_idx = None
    for i, line in enumerate(lines):
        if line.strip() == "About":
            about_idx = i
            break
    
    # The header card is the content between name and "About"
    card_end = about_idx if about_idx else min((name_idx or 0) + 25, len(lines))
    card_start = (name_idx or 0) + 2  # Skip name and headline
    
    card_lines = lines[card_start:card_end] if card_start < card_end else []
    
    # Extract education (look for university-like keywords)
    edu_keywords = ["university", "college", "institute", "school", "academy",
                    "polytechnic", "iit", "mit", "stanford", "harvard", "yale",
                    "oxford", "cambridge"]
    for line in card_lines:
        if any(k in line.lower() for k in edu_keywords):
            data["education"] = line.strip()
            break
    
    # Extract experience/company (look for organization-like lines near the top)
    # The company usually appears right after name+headline+location
    for line in card_lines:
        line_lower = line.lower()
        # Skip the headline itself, noise lines, education, URLs
        if (line == data.get("headline") or line == data.get("education")
                or line_lower in nav_noise or line_lower in footer_noise 
                or "follower" in line_lower or "contact" in line_lower
                or "view my" in line_lower or "premium" in line_lower
                or line_lower == "·" or "http" in line_lower):
            continue
        # Company lines are usually short identifiers
        if 3 < len(line) < 80 and not line.startswith("http"):
            # Check if it looks like a company/org
            if any(k in line_lower for k in ["foundation", "inc", "corp", "llc",
                                               "company", "group", "energy",
                                               "microsoft", "google", "meta"]):
                data["experience"] = line.strip()
                break
    
    # If no experience found from keywords, use the first non-noise card line  
    if not data["experience"]:
        for line in card_lines:
            line_lower = line.lower()
            if (line_lower not in nav_noise and line_lower not in footer_noise
                    and "follower" not in line_lower and "contact" not in line_lower
                    and "view my" not in line_lower and "premium" not in line_lower
                    and line_lower != "·" and not line.startswith("http")
                    and line != data.get("education") and line != data.get("headline")
                    and "seattle" not in line_lower and "washington" not in line_lower
                    and "united states" not in line_lower
                    and len(line) > 3 and len(line) < 80):
                data["experience"] = line.strip()
                break
    
    # Extract URLs from ALL text lines (not just card)
    for line in lines:
        line = line.strip()
        if line.startswith("http") and "linkedin.com" not in line.lower():
            data["websites_from_text"].append(line)
    
    # Also find URLs via regex in the full page text
    url_matches = re.findall(r'https?://[^\s<>"]+', page_text)
    for url in url_matches:
        url = url.rstrip(".,;:)")
        if "linkedin.com" not in url.lower() and url not in data["websites_from_text"]:
            data["websites_from_text"].append(url)
    
    # ── About section: text between "About" header and footer/sections ──
    section_headers = {"About", "Experience", "Education", "Skills",
                       "Licenses", "Certifications", "Recommendations",
                       "Activity", "Interests", "Publications"}
    
    if about_idx is not None:
        about_lines = []
        for line in lines[about_idx + 1:about_idx + 30]:
            line_lower = line.lower()
            # Stop at next section or footer
            if line in section_headers:
                break
            if line_lower in footer_noise:
                break
            if line.lower() in ["see more", "...see more", "show more"]:
                continue
            about_lines.append(line)
        
        # Only keep if we got real content (not just footer noise)
        if about_lines and len(" ".join(about_lines)) > 20:
            data["raw_about"] = " ".join(about_lines)
    
    # ── Experience section (if a dedicated section exists) ──
    exp_idx = None
    for i, line in enumerate(lines):
        if line.strip() == "Experience":
            exp_idx = i
            break
    
    if exp_idx is not None:
        exp_lines = []
        for line in lines[exp_idx + 1:exp_idx + 30]:
            if line in section_headers and line != "Experience":
                break
            if line.lower() in footer_noise:
                break
            if line.lower() in ["see more", "show all"]:
                continue
            if len(line) > 3:
                exp_lines.append(line)
        if exp_lines:
            data["experience"] = " | ".join(exp_lines[:10])
    
    # ── Education section (if a dedicated section exists) ──
    edu_idx = None
    for i, line in enumerate(lines):
        if line.strip() == "Education":
            edu_idx = i
            break
    
    if edu_idx is not None:
        edu_lines = []
        for line in lines[edu_idx + 1:edu_idx + 20]:
            if line in section_headers and line != "Education":
                break
            if line.lower() in footer_noise:
                break
            if line.lower() in ["see more", "show all"]:
                continue
            if len(line) > 3:
                edu_lines.append(line)
        if edu_lines:
            data["education"] = " | ".join(edu_lines[:8])
    
    return data


def _extract_links_from_list(all_links: list[dict]) -> dict:
    """
    Extract GitHub, Twitter, and other URLs from a list of 
    {href, text} link objects scraped from the page.
    """
    result = {"github_url": None, "twitter_url": None, "websites": []}
    seen = set()
    
    for link in all_links:
        href = link.get("href", "").strip()
        if not href or href in seen:
            continue
        seen.add(href)
        
        href_lower = href.lower()
        
        # Skip LinkedIn internal links
        if "linkedin.com" in href_lower:
            continue
        
        if "github.com" in href_lower and not result["github_url"]:
            # Clean up GitHub URL
            match = re.search(r"github\.com/([a-zA-Z0-9_-]+)", href)
            if match:
                username = match.group(1)
                if username.lower() not in {"features", "enterprise", "pricing",
                                             "explore", "about", "settings"}:
                    result["github_url"] = f"https://github.com/{username}"
        
        elif ("twitter.com" in href_lower or "x.com" in href_lower) and not result["twitter_url"]:
            result["twitter_url"] = href
        
        elif href.startswith("http") and "linkedin.com" not in href_lower:
            result["websites"].append(href)
    
    return result


async def _scrape_with_playwright(linkedin_url: str) -> LinkedInData:
    """Async Playwright scraping logic — JS text+link based extraction."""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise ImportError(
            "Playwright not installed. Run:\n"
            "  pip install playwright playwright-stealth\n"
            "  python -m playwright install chromium"
        )
    
    if not LINKEDIN_COOKIE_LI_AT:
        raise ValueError(
            "LINKEDIN_COOKIE_LI_AT must be set in .env. "
            "Get it from your browser's Developer Tools -> Application -> Cookies -> linkedin.com -> li_at"
        )
    
    data = {
        "name": None, "headline": None, "education": None,
        "experience": None, "skills": [], "raw_about": None,
        "github_url": None, "contact_emails": [], "contact_phones": [],
        "websites": [], "twitter_url": None,
    }
    
    async with async_playwright() as p:
        # Random viewport to avoid fingerprinting
        width = random.randint(1280, 1920)
        height = random.randint(800, 1080)
        
        # Use a persistent context to keep cache, cookies, and fingerprint consistent
        # This makes the bot look like a regular returning user
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./playwright_profile",
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
            viewport={"width": width, "height": height},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        
        # Inject li_at session cookie if not already there
        await context.add_cookies([{
            "name": "li_at",
            "value": LINKEDIN_COOKIE_LI_AT,
            "domain": ".linkedin.com",
            "path": "/",
            "httpOnly": True,
            "secure": True,
            "sameSite": "None",
        }])
        
        # Apply stealth patches if available
        try:
            from playwright_stealth import stealth_async
            page = await context.new_page()
            await stealth_async(page)
        except ImportError:
            logger.warning("  playwright-stealth not found, continuing without stealth patches")
            page = await context.new_page()
        
        try:
            # ══════════════════════════════════════════════════════════
            #  STEP 1: Navigate to the LinkedIn profile
            # ══════════════════════════════════════════════════════════
            logger.info(f"  Navigating to {linkedin_url}")
            await page.goto(linkedin_url, wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
            _human_delay(3, 5)
            
            # Check if LinkedIn kicked us to an auth wall or login page
            current_url = page.url
            if "login" in current_url or "authwall" in current_url or "checkpoint" in current_url or "signup" in current_url:
                logger.warning("  Auth wall or login page detected! Proceeding with automated login...")
                import os
                email = os.getenv("LINKEDIN_EMAIL")
                password = os.getenv("LINKEDIN_PASSWORD")
                
                if not email or not password or email == "your-burner@email.com":
                    raise Exception("Real credentials not set in .env")
                
                # Make sure we are on a page with a login form
                if "login" not in current_url:
                    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
                    _human_delay(2, 4)
                
                # Fill login form
                await page.fill("input#username", email)
                _human_delay(1, 2)
                await page.fill("input#password", password)
                _human_delay(1, 2)
                await page.click("button[type='submit']")
                
                # Wait for login to process
                await page.wait_for_load_state("domcontentloaded")
                _human_delay(4, 6)
                
                if "login" in page.url or "checkpoint" in page.url:
                    error = await page.query_selector("#error-for-password, #error-for-username")
                    if error:
                        err_text = await error.inner_text()
                        raise Exception(f"Login failed: {err_text}")
                    logger.warning("  Might be stuck on Auth Wall / Captcha. Continuing anyway...")
                else:
                    logger.info("  Login successful! Saved to persistent session.")
                
                # Navigate back to the profile now that we are logged in
                logger.info(f"  Navigating back to {linkedin_url}")
                await page.goto(linkedin_url, wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
                _human_delay(3, 5)
                
                if "login" in page.url or "authwall" in page.url:
                    raise Exception("LinkedIn auth wall detected even after login attempt.")
            
            # ══════════════════════════════════════════════════════════
            #  STEP 2: Scroll the entire page to load lazy content
            # ══════════════════════════════════════════════════════════
            logger.info("  Scrolling page to load all sections...")
            for i in range(10):
                if i % 3 == 0:
                    await page.mouse.wheel(0, random.randint(600, 1000))
                elif i % 3 == 1:
                    await page.keyboard.press("PageDown")
                else:
                    await page.keyboard.press("End")
                _human_delay(1.0, 2.5)
            
            # Click any "see more" / "show all" buttons we can find
            try:
                see_more_buttons = await page.query_selector_all(
                    "button:has-text('see more'), "
                    "button:has-text('Show all'), "
                    "button.inline-show-more-text__button"
                )
                for btn in see_more_buttons[:5]:
                    try:
                        await btn.click()
                        _human_delay(0.5, 1.0)
                    except Exception:
                        pass
            except Exception:
                pass
            
            # Scroll back to top
            await page.keyboard.press("Home")
            _human_delay(1, 2)
            
            # Save debug screenshot AFTER scrolling
            try:
                await page.screenshot(path="playwright_debug.png", full_page=True)
                html_content = await page.content()
                with open("playwright_debug.html", "w", encoding="utf-8") as f:
                    f.write(html_content)
                logger.info("  Saved debug artifacts")
            except Exception:
                pass
            
            # ══════════════════════════════════════════════════════════
            #  STEP 3: Extract ALL visible text via JavaScript
            # ══════════════════════════════════════════════════════════
            logger.info("  Extracting page text via JavaScript...")
            page_text = await page.evaluate("document.body.innerText")
            page_title = await page.title()
            
            # Save raw text for debugging
            try:
                with open("playwright_debug_text.txt", "w", encoding="utf-8") as f:
                    f.write(page_text)
                logger.info("  Saved raw text to playwright_debug_text.txt")
            except Exception:
                pass
            
            # Parse text into structured fields
            parsed = _parse_profile_text(page_text, page_title)
            data["name"] = parsed.get("name")
            data["headline"] = parsed.get("headline")
            data["education"] = parsed.get("education")
            data["experience"] = parsed.get("experience")
            data["raw_about"] = parsed.get("raw_about")
            
            # Add any URLs discovered in the page text (e.g. gatesnot.es/tgn)
            for url in parsed.get("websites_from_text", []):
                if url not in data["websites"]:
                    data["websites"].append(url)
            
            logger.info(f"  Extracted from text: name={data['name']}, headline={data['headline']}")
            
            # ══════════════════════════════════════════════════════════
            #  STEP 4: Extract ALL links from the page via JavaScript
            # ══════════════════════════════════════════════════════════
            logger.info("  Extracting all links from page...")
            all_links = await page.evaluate("""
                () => Array.from(document.querySelectorAll('a[href]'))
                    .map(a => ({href: a.href, text: a.innerText.trim()}))
                    .filter(a => a.href && !a.href.startsWith('javascript'))
            """)
            
            link_data = _extract_links_from_list(all_links)
            data["github_url"] = link_data["github_url"]
            data["twitter_url"] = link_data["twitter_url"]
            for w in link_data["websites"][:10]:
                if w not in data["websites"]:
                    data["websites"].append(w)
            
            logger.info(f"  Found {len(all_links)} links total. GitHub: {data['github_url']}, Twitter: {data['twitter_url']}")
            
            # Also search raw text for URLs not in <a> tags
            if not data["github_url"]:
                gh_match = re.findall(r"github\.com/([a-zA-Z0-9_-]+)", page_text)
                if gh_match:
                    data["github_url"] = f"https://github.com/{gh_match[0]}"
                    logger.info(f"  Found GitHub in text: {data['github_url']}")
            
            # ══════════════════════════════════════════════════════════
            #  STEP 5: Click "Contact info" to discover more URLs
            # ══════════════════════════════════════════════════════════
            logger.info("  Attempting to open Contact Info modal...")
            try:
                # Try clicking the "Contact info" link
                contact_link = await page.query_selector(
                    "a:has-text('Contact info'), "
                    "a[href*='overlay/contact-info'], "
                    "#top-card-text-details-contact-info"
                )
                if contact_link:
                    await contact_link.click()
                    _human_delay(2, 3)
                    
                    # Wait for modal content
                    try:
                        await page.wait_for_selector(
                            "div.artdeco-modal__content, "
                            "div.pv-profile-section__section-info",
                            timeout=5000
                        )
                    except Exception:
                        pass
                    
                    # Extract text from the modal
                    modal_text = await page.evaluate("document.body.innerText")
                    
                    # Extract ALL links from modal
                    modal_links = await page.evaluate("""
                        () => Array.from(document.querySelectorAll('a[href]'))
                            .map(a => ({href: a.href, text: a.innerText.trim()}))
                            .filter(a => a.href && !a.href.startsWith('javascript'))
                    """)
                    
                    modal_link_data = _extract_links_from_list(modal_links)
                    
                    # Merge modal links (prefer modal data for GitHub/Twitter)
                    if modal_link_data["github_url"]:
                        data["github_url"] = modal_link_data["github_url"]
                    if modal_link_data["twitter_url"]:
                        data["twitter_url"] = modal_link_data["twitter_url"]
                    for url in modal_link_data["websites"]:
                        if url not in data["websites"]:
                            data["websites"].append(url)
                    
                    logger.info(f"  Contact modal: GitHub={data['github_url']}, websites={len(data['websites'])}")
                    
                    # Close modal
                    try:
                        close_btn = await page.query_selector(
                            "button.artdeco-modal__dismiss, "
                            "button[aria-label='Dismiss']"
                        )
                        if close_btn:
                            await close_btn.click()
                            _human_delay(0.5, 1)
                    except Exception:
                        pass
                else:
                    logger.info("  No Contact Info link found on page")
            except Exception as e:
                logger.warning(f"  Contact info extraction failed: {e}")
            
            # ══════════════════════════════════════════════════════════
            #  STEP 6: Navigate to skills page to extract skills
            # ══════════════════════════════════════════════════════════
            logger.info("  Navigating to skills page...")
            try:
                skills_url = linkedin_url.rstrip("/") + "/details/skills/"
                await page.goto(skills_url, wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
                _human_delay(2, 4)
                
                # Scroll to load skills
                for _ in range(3):
                    await page.keyboard.press("PageDown")
                    _human_delay(1, 2)
                
                # Extract skills from page text
                skills_text = await page.evaluate("document.body.innerText")
                skills_lines = [l.strip() for l in skills_text.split("\n") if l.strip()]
                
                # Save for debugging
                try:
                    with open("playwright_debug_skills.txt", "w", encoding="utf-8") as f:
                        f.write(skills_text)
                except Exception:
                    pass
                
                # Filter skill-like lines (short, no noise)
                noise = {"skills", "show all", "see more", "endorsement", 
                         "linkedin", "home", "my network", "jobs", "messaging",
                         "notifications", "me", "for business", "try premium",
                         "add profile section", "more", "edit", "open to",
                         "skip to main content", "view my newsletter",
                         "more profiles for you", "profile enhanced with premium",
                         "0 notifications", "select language",
                         "accessibility", "talent solutions",
                         "community guidelines", "careers",
                         "marketing solutions", "privacy & terms",
                         "ad choices", "advertising", "sales solutions",
                         "small business", "safety center", "mobile",
                         "back", "search", "people also viewed",
                         "people you may know", "about", "questions?",
                         "visit our help center.", "manage your account and privacy",
                         "go to your settings.", "recommendation transparency",
                         "learn more about recommended content.",
                         "corporation \u00a9"
                         }
                
                # Also skip the user's own name
                if data["name"]:
                    noise.add(data["name"].lower())
                
                for line in skills_lines:
                    line_lower = line.lower()
                    
                    # Stop parsing completely if we hit the language selector at the bottom
                    if "select language" in line_lower:
                        break
                        
                    if (3 < len(line) < 50 
                            and line_lower not in noise
                            and not line.startswith("http")
                            # Skip lines with digits (endorsement counts, dates)
                            and not any(c.isdigit() for c in line if c != '.')
                            # Skip "Role at Company" patterns (profile suggestions)
                            and " at " not in line_lower
                            and " ceo" not in line_lower
                            and "chairman" not in line_lower
                            and "founder" not in line_lower
                            and "president" not in line_lower
                            and "director" not in line_lower
                            and "manager" not in line_lower
                            and "endorsement" not in line_lower
                            and "follower" not in line_lower
                            and "connection" not in line_lower
                            and "premium" not in line_lower
                            and "linkedin" not in line_lower
                            and "profile" not in line_lower
                            # Skip names (usually 2-3 words with capitals)
                            and not (line[0].isupper() and " " in line and all(w[0].isupper() for w in line.split() if w))
                            and line not in data["skills"]):
                        data["skills"].append(line)
                    if len(data["skills"]) >= SKILLS_LIMIT:
                        break
                
                logger.info(f"  Extracted {len(data['skills'])} skills")
            except Exception as e:
                logger.warning(f"  Skills extraction failed: {e}")
            
            # ══════════════════════════════════════════════════════════
            #  SUMMARY
            # ══════════════════════════════════════════════════════════
            logger.info("  --- Extraction Summary ---")
            logger.info(f"    Name:       {data['name']}")
            logger.info(f"    Headline:   {data['headline']}")
            logger.info(f"    Education:  {data['education'][:80] if data['education'] else None}")
            logger.info(f"    Experience: {data['experience'][:80] if data['experience'] else None}")
            logger.info(f"    Skills:     {len(data['skills'])}")
            logger.info(f"    About:      {'Yes' if data['raw_about'] else 'No'}")
            logger.info(f"    GitHub:     {data['github_url']}")
            logger.info(f"    Twitter:    {data['twitter_url']}")
            logger.info(f"    Websites:   {data['websites']}")
        
        finally:
            await context.close()
    
    return LinkedInData(**data)


def scrape_linkedin_playwright(linkedin_url: str) -> LinkedInData:
    """
    Synchronous wrapper for the Playwright scraper.
    
    Args:
        linkedin_url: Full LinkedIn profile URL
        
    Returns:
        LinkedInData with extracted fields
        
    Raises:
        Exception: If scraping completely fails after retries
    """
    logger.info(f"[Strategy 2] Playwright scraping: {linkedin_url}")
    
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"  Attempt {attempt}/{MAX_RETRIES}")
            result = asyncio.run(_scrape_with_playwright(linkedin_url))
            logger.info(f"  [Strategy 2] SUCCESS -- scraped {result.name}")
            return result
        except Exception as e:
            last_error = e
            logger.warning(f"  [Strategy 2] Attempt {attempt} failed: {e}")
            if attempt < MAX_RETRIES:
                backoff = random.uniform(5, 10) * attempt
                logger.info(f"  Retrying in {backoff:.1f}s...")
                time.sleep(backoff)
    
    raise Exception(
        f"[Strategy 2] All {MAX_RETRIES} attempts failed. "
        f"Last error: {last_error}"
    )
