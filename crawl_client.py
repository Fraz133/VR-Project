"""
crawl_client.py — Interface to Fraz's LinkedIn crawler module.

HOW IT WORKS:
  Fraz's module (orchestrator.py / scrape_and_summarize) is now integrated
  directly. Two modes controlled by CRAWL_DUMMY_MODE in .env:

  DUMMY MODE (True)  — Fraz's folder not present / not set up yet.
    Returns a realistic simulated response so the pipeline works standalone.

  REAL MODE (False)  — Fraz's folder IS in place and credentials are set.
    Imports scrape_and_summarize() directly from Fraz's orchestrator.py
    and calls it. No HTTP server needed between you and Fraz.

FOLDER STRUCTURE (when Fraz is connected):
  mohsin_server/
  ├── server.py
  ├── crawl_client.py        ← this file
  ├── crawler/               ← Fraz's entire repo pasted here
  │   ├── orchestrator.py
  │   ├── models.py
  │   ├── ai/
  │   ├── config/
  │   ├── scrapers/
  │   └── .env               ← Fraz's credentials go here
  └── ...

FIELD MAPPING (Fraz's ProfileData → your Contract B):
  Fraz produces:   summary, skills, github_url, github_repos,
                   extra_links (list of SocialProfile objects), education, name
  Your server uses: raw_summary, skills, github_url, github_repos,
                    extra_links (list of URL strings), education, name
  This file handles the translation.
"""

import asyncio
import logging
import sys
from pathlib import Path

from server_config import settings

log = logging.getLogger("crawl_client")


async def enrich(
    linkedin_url: str,
    request_id: str,
    name: str,
    education: str = "",
    skills: list[str] = None,
    github_url: str | None = None,
) -> dict:
    if settings.CRAWL_DUMMY_MODE:
        log.info(f"[{request_id[:8]}] Crawl mode: DUMMY")
        return await _dummy_enrich(linkedin_url, request_id, name, education, skills, github_url)
    else:
        log.info(f"[{request_id[:8]}] Crawl mode: REAL -> calling Fraz's orchestrator")
        return await _real_enrich(linkedin_url, request_id, name, education, skills, github_url)


async def _real_enrich(
    linkedin_url: str,
    request_id: str,
    name: str,
    education: str,
    skills: list[str],
    github_url: str | None,
) -> dict:
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _call_fraz_orchestrator(linkedin_url)
        )
        log.info(f"[{request_id[:8]}] Fraz crawl complete: name={result.get('name')!r}")
        return result
    except Exception as e:
        log.warning(f"[{request_id[:8]}] Fraz orchestrator error: {e}. Falling back to dummy.")
        return await _dummy_enrich(linkedin_url, request_id, name, education, skills, github_url)


def _call_fraz_orchestrator(linkedin_url: str) -> dict:
    crawler_dir = Path(__file__).parent / "crawler"
    if not crawler_dir.exists():
        raise FileNotFoundError(
            f"crawler/ folder not found at {crawler_dir}. "
            "Paste Fraz's repo contents there. See FOLDER STRUCTURE in this file."
        )

    crawler_str = str(crawler_dir)
    if crawler_str not in sys.path:
        sys.path.insert(0, crawler_str)

    try:
        from orchestrator import scrape_and_summarize
        profile = scrape_and_summarize(linkedin_url)
        return _map_profile_to_contract(profile)
    finally:
        if crawler_str in sys.path:
            sys.path.remove(crawler_str)


def _map_profile_to_contract(profile) -> dict:
    # extra_links: SocialProfile objects -> plain URL strings
    extra_links = []
    for link in (profile.extra_links or []):
        if hasattr(link, "url") and link.url:
            extra_links.append(link.url)
        elif isinstance(link, dict) and link.get("url"):
            extra_links.append(link["url"])

    # github_repos: GitHubRepo objects -> plain dicts
    github_repos = []
    for repo in (profile.github_repos or []):
        if hasattr(repo, "model_dump"):
            github_repos.append(repo.model_dump())
        elif isinstance(repo, dict):
            github_repos.append(repo)

    return {
        "name":         profile.name or "",
        "education":    profile.education or "",
        "skills":       (profile.skills or [])[:5],
        "github_url":   profile.github_url,
        "github_repos": github_repos,
        "extra_links":  extra_links,
        "raw_about":    profile.raw_about or "",
        "raw_summary":  profile.summary or "",   # Fraz uses 'summary', server reads 'raw_summary'
    }


async def _dummy_enrich(
    linkedin_url: str,
    request_id: str,
    name: str,
    education: str,
    skills: list[str],
    github_url: str | None,
) -> dict:
    await asyncio.sleep(0.2)
    first_name = name.split()[0] if name else "This person"
    summary = (
        f"{first_name} is a computer science student at ITU with a background in "
        f"software development and AI. "
        f"They have hands-on experience with Python, machine learning, and web technologies. "
        f"[SIMULATED — set CRAWL_DUMMY_MODE=False to use Fraz's real module]"
    )
    return {
        "name":         name,
        "education":    education or "BS CS, ITU Lahore",
        "skills":       (skills or [])[:5] or ["Python", "Machine Learning", "FastAPI", "C++", "Git"],
        "github_url":   github_url,
        "github_repos": [
            {"name": "sample-project",
             "description": "Simulated repo — Fraz module not connected",
             "language": "Python"}
        ] if github_url else [],
        "extra_links":  [],
        "raw_about":    f"[SIMULATED] About section for {name}.",
        "raw_summary":  summary,
    }
