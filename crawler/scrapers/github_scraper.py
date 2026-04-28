"""
GitHub REST API Scraper
Fetches public profile data, repos, and languages using the free GitHub API.
No authentication needed for public profiles (60 req/hr unauthenticated,
5000 req/hr with a token).
"""

import re
import logging
import requests
from typing import Optional

from config.settings import GITHUB_TOKEN, GITHUB_REPOS_LIMIT
from models import GitHubData, GitHubRepo

logger = logging.getLogger(__name__)

BASE_URL = "https://api.github.com"


def _get_headers() -> dict:
    """Build request headers, with optional auth token."""
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "VR-Profile-Scraper/1.0",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


def _extract_username(github_url: str) -> str:
    """
    Extract the GitHub username from a URL.
    e.g. 'https://github.com/torvalds' -> 'torvalds'
         'https://github.com/torvalds/linux' -> 'torvalds'
    """
    clean = github_url.split("?")[0].rstrip("/")
    match = re.search(r"github\.com/([^/]+)", clean)
    if match:
        username = match.group(1)
        # Filter out github pages/special paths
        if username.lower() in {"features", "enterprise", "pricing", "explore",
                                  "topics", "collections", "sponsors", "settings",
                                  "marketplace", "orgs", "about"}:
            raise ValueError(f"'{username}' is not a valid GitHub username")
        return username
    raise ValueError(f"Cannot extract GitHub username from: {github_url}")


def _safe_get(url: str, headers: dict, timeout: int = 15) -> Optional[dict | list]:
    """Make a GET request with error handling."""
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        if resp.status_code == 404:
            logger.warning(f"  GitHub 404: {url}")
            return None
        if resp.status_code == 403:
            remaining = resp.headers.get("X-RateLimit-Remaining", "?")
            logger.warning(f"  GitHub rate limited (remaining: {remaining})")
            return None
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.RequestException as e:
        logger.warning(f"  GitHub request failed: {e}")
        return None


def scrape_github(github_url: str) -> GitHubData:
    """
    Scrape a GitHub user's public profile data.
    
    Args:
        github_url: Full GitHub profile URL (e.g. https://github.com/torvalds)
        
    Returns:
        GitHubData with user info, repos, and languages
    """
    username = _extract_username(github_url)
    headers = _get_headers()
    logger.info(f"[GitHub] Scraping profile: {username}")
    
    # ── Fetch user profile ───────────────────────────────────────
    user_data = _safe_get(f"{BASE_URL}/users/{username}", headers)
    if not user_data:
        logger.warning(f"  GitHub user '{username}' not found")
        return GitHubData(username=username)
    
    display_name = user_data.get("name") or username
    bio = user_data.get("bio") or None
    avatar_url = user_data.get("avatar_url") or None
    
    # ── Fetch repos (sorted by stars) ────────────────────────────
    repos_data = _safe_get(
        f"{BASE_URL}/users/{username}/repos"
        f"?sort=stars&direction=desc&per_page={GITHUB_REPOS_LIMIT}&type=owner",
        headers
    )
    
    repos: list[GitHubRepo] = []
    language_counts: dict[str, int] = {}
    
    if repos_data and isinstance(repos_data, list):
        for repo in repos_data:
            if repo.get("fork"):
                continue  # skip forks
            
            name = repo.get("name", "")
            description = repo.get("description") or None
            language = repo.get("language") or None
            
            repos.append(GitHubRepo(
                name=name,
                description=description,
                language=language,
            ))
            
            # Count languages
            if language:
                language_counts[language] = language_counts.get(language, 0) + (repo.get("stargazers_count", 0) + 1)
        
        # For top 6 repos, also fetch detailed language breakdown + README
        for repo_obj in repos[:6]:
            lang_data = _safe_get(
                f"{BASE_URL}/repos/{username}/{repo_obj.name}/languages",
                headers
            )
            if lang_data and isinstance(lang_data, dict):
                for lang, bytes_count in lang_data.items():
                    language_counts[lang] = language_counts.get(lang, 0) + bytes_count
            
            # Fetch README for this repo
            repo_readme = _fetch_repo_readme(username, repo_obj.name, headers)
            if repo_readme:
                repo_obj.readme = repo_readme[:1500]  # cap per-repo README
                logger.info(f"  [GitHub] Fetched README for {repo_obj.name} ({len(repo_readme)} chars)")
    
    # ── Sort languages by usage ──────────────────────────────────
    primary_languages = sorted(
        language_counts.keys(),
        key=lambda l: language_counts[l],
        reverse=True
    )[:8]  # top 8 languages
    
    # ── Fetch profile README ──────────────────────────────────────
    readme_content = _fetch_readme(username, headers)
    
    result = GitHubData(
        username=username,
        display_name=display_name,
        bio=bio,
        avatar_url=avatar_url,
        repos=repos[:6],  # top 6 repos max
        primary_languages=primary_languages,
        readme_content=readme_content,
    )
    
    logger.info(
        f"  [GitHub] SUCCESS — {display_name}: "
        f"{len(repos)} repos, {len(primary_languages)} languages"
        f"{' + README' if readme_content else ''}"
    )
    return result


def _fetch_readme(username: str, headers: dict) -> Optional[str]:
    """Try to fetch the profile README (repo named same as username)."""
    # GitHub's special profile README repo
    url = f"{BASE_URL}/repos/{username}/{username}/readme"
    data = _safe_get(url, headers)
    
    if data and isinstance(data, dict) and "download_url" in data:
        # Use the raw download URL to get the actual text
        try:
            resp = requests.get(data["download_url"], timeout=10)
            if resp.status_code == 200:
                return resp.text
        except Exception as e:
            logger.warning(f"  GitHub README fetch failed: {e}")
    return None


def _fetch_repo_readme(username: str, repo_name: str, headers: dict) -> Optional[str]:
    """Fetch the README.md content from a specific repository."""
    url = f"{BASE_URL}/repos/{username}/{repo_name}/readme"
    data = _safe_get(url, headers)
    
    if data and isinstance(data, dict) and "download_url" in data:
        try:
            resp = requests.get(data["download_url"], timeout=10)
            if resp.status_code == 200:
                return resp.text
        except Exception as e:
            logger.warning(f"  GitHub repo README fetch failed for {repo_name}: {e}")
    return None
