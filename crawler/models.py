"""
Pydantic models defining the structured JSON output.
These models are shared across all scrapers and the API endpoint.
"""

from pydantic import BaseModel, Field
from typing import Optional


class GitHubRepo(BaseModel):
    """A single GitHub repository."""
    name: str = ""
    description: Optional[str] = None
    language: Optional[str] = None
    readme: Optional[str] = None


class SocialProfile(BaseModel):
    """A discovered social / portfolio link."""
    platform: str = ""          # e.g. "twitter", "instagram", "portfolio", "other"
    url: str = ""
    title: Optional[str] = None         # page title if we could fetch it
    description: Optional[str] = None   # meta description if available


class GitHubData(BaseModel):
    """Aggregated GitHub profile data."""
    username: Optional[str] = None
    display_name: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    repos: list[GitHubRepo] = Field(default_factory=list)
    primary_languages: list[str] = Field(default_factory=list)
    readme_content: Optional[str] = None


class LinkedInData(BaseModel):
    """Raw data extracted from LinkedIn."""
    name: Optional[str] = None
    headline: Optional[str] = None
    education: Optional[str] = None
    experience: Optional[str] = None
    skills: list[str] = Field(default_factory=list)
    raw_about: Optional[str] = None
    github_url: Optional[str] = None
    contact_emails: list[str] = Field(default_factory=list)
    contact_phones: list[str] = Field(default_factory=list)
    websites: list[str] = Field(default_factory=list)
    twitter_url: Optional[str] = None
    resume_url: Optional[str] = None


class ProfileData(BaseModel):
    """
    Final output sent to Mohsin's server.
    Matches the spec from Section 5.6 of the project brief.
    """
    name: Optional[str] = None
    headline: Optional[str] = None
    education: Optional[str] = None
    experience: Optional[str] = None
    skills: list[str] = Field(default_factory=list)
    github_url: Optional[str] = None
    github_repos: list[GitHubRepo] = Field(default_factory=list)
    github_bio: Optional[str] = None
    github_languages: list[str] = Field(default_factory=list)
    github_readme: Optional[str] = None
    extra_links: list[SocialProfile] = Field(default_factory=list)
    raw_about: Optional[str] = None
    resume_url: Optional[str] = None
    summary: Optional[str] = None      # AI-generated summary

    # Metadata
    linkedin_url: Optional[str] = None
    scrape_strategy_used: Optional[str] = None
    errors: list[str] = Field(default_factory=list)
