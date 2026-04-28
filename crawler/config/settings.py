"""
Configuration loader — reads .env and exposes all settings as module-level constants.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# ── Load .env from project root ──────────────────────────────────────────
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path)

# ── LinkedIn Credentials ─────────────────────────────────────────────────
LINKEDIN_EMAIL: str = os.getenv("LINKEDIN_EMAIL", "")
LINKEDIN_PASSWORD: str = os.getenv("LINKEDIN_PASSWORD", "")
LINKEDIN_COOKIE_LI_AT: str = os.getenv("LINKEDIN_COOKIE_LI_AT", "")

# ── API Keys ──────────────────────────────────────────────────────────────
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
PROXYCURL_API_KEY: str = os.getenv("PROXYCURL_API_KEY", "")
GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")
APIFY_API_TOKEN: str = os.getenv("APIFY_API_TOKEN", "")

# ── Scraping Behaviour ───────────────────────────────────────────────────
REQUEST_DELAY_MIN: float = 2.0          # minimum seconds between requests
REQUEST_DELAY_MAX: float = 5.0          # maximum seconds between requests
MAX_RETRIES: int = 2                    # retries per strategy before fallback
PAGE_LOAD_TIMEOUT: int = 30_000         # Playwright timeout in ms
GITHUB_REPOS_LIMIT: int = 10            # max repos to fetch from GitHub
SKILLS_LIMIT: int = 10                  # max skills to extract

# ── Server ────────────────────────────────────────────────────────────────
SERVER_HOST: str = os.getenv("SERVER_HOST", "0.0.0.0")
SERVER_PORT: int = int(os.getenv("SERVER_PORT", "8000"))
