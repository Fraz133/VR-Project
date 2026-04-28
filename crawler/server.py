"""
FastAPI Server — Exposes the scraping pipeline as an HTTP endpoint.
Mohsin's face-matching server calls POST /api/scrape with a LinkedIn URL
and receives the full enriched profile JSON back.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from config.settings import SERVER_HOST, SERVER_PORT
from models import ProfileData
from orchestrator import scrape_and_summarize

logger = logging.getLogger(__name__)


# ── Request / Response Models ─────────────────────────────────────────────
class ScrapeRequest(BaseModel):
    linkedin_url: str = Field(
        ...,
        description="Full LinkedIn profile URL (e.g. https://linkedin.com/in/john-doe)",
        examples=["https://www.linkedin.com/in/john-doe/"],
    )


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "linkedin-scraper"
    version: str = "1.0.0"


# ── App Lifecycle ─────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 LinkedIn Scraper API starting up...")
    yield
    logger.info("🛑 LinkedIn Scraper API shutting down...")


# ── FastAPI App ───────────────────────────────────────────────────────────
app = FastAPI(
    title="LinkedIn Profile Scraper & AI Summarizer",
    description=(
        "Takes a LinkedIn URL as input and returns enriched profile data "
        "with GitHub repos, social links, and an AI-generated summary. "
        "Built for the VR Semester Project."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allow all origins for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Endpoints ─────────────────────────────────────────────────────────────

@app.get("/api/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint — verify the service is running."""
    return HealthResponse()


@app.post("/api/scrape", response_model=ProfileData)
async def scrape_profile(request: ScrapeRequest):
    """
    Scrape a LinkedIn profile and return enriched data with AI summary.
    
    **Input**: `{ "linkedin_url": "https://linkedin.com/in/..." }`  
    **Output**: Full ProfileData JSON with name, skills, repos, summary, etc.
    """
    url = request.linkedin_url.strip()
    
    # Basic validation
    if "linkedin.com/in/" not in url.lower():
        raise HTTPException(
            status_code=400,
            detail="Invalid LinkedIn URL. Must contain 'linkedin.com/in/'",
        )
    
    # Ensure URL starts with https
    if not url.startswith("http"):
        url = f"https://{url}"
    
    try:
        logger.info(f"📥 Incoming scrape request: {url}")
        result = scrape_and_summarize(url)
        logger.info(f"📤 Returning profile: {result.name}")
        return result
    
    except Exception as e:
        logger.error(f"💥 Unhandled error: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Scraping pipeline error: {str(e)[:200]}",
        )


# ── Run with: python server.py ────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    
    print(f"""
╔══════════════════════════════════════════════════════════╗
║     LinkedIn Scraper & AI Summarizer — API Server       ║
║                                                         ║
║  Endpoints:                                             ║
║    GET  /api/health     → Health check                  ║
║    POST /api/scrape     → Scrape a LinkedIn profile     ║
║    GET  /docs           → Swagger UI                    ║
║                                                         ║
║  Running on: http://{SERVER_HOST}:{SERVER_PORT}              ║
╚══════════════════════════════════════════════════════════╝
    """)
    
    uvicorn.run(
        "server:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        reload=True,
    )
