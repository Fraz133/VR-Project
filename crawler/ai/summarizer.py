"""
Gemini AI Summarizer
Uses Google's Gemini 2.0 Flash to generate a concise 2-3 sentence
professional summary for display in the VR overlay.
"""

import json
import logging
from typing import Optional

from config.settings import GEMINI_API_KEY

logger = logging.getLogger(__name__)

# System instruction for the AI
_SYSTEM_PROMPT = (
    "You are summarizing a person's professional profile for display "
    "in a VR overlay. Keep it under 3 sentences. Be factual and concise. "
    "Focus on their current role, key skills, and notable achievements. "
    "Do not include any disclaimers or meta-commentary."
)


def summarize_profile(profile_data: dict) -> str:
    """
    Generate an AI summary of the profile using Gemini 2.0 Flash.
    
    Args:
        profile_data: Dictionary of all scraped profile fields
        
    Returns:
        2-3 sentence summary string, or error message if API fails
    """
    if not GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY not set in .env")
        return "Summary unavailable -- Gemini API key not configured."
    
    try:
        from google import genai
    except ImportError:
        logger.error("google-genai not installed. Run: pip install google-genai")
        return "Summary unavailable -- google-genai package not installed."
    
    # ── Build a clean payload (remove nulls and empty lists) ─────
    clean_data = {}
    for key, value in profile_data.items():
        if key in ("summary", "scrape_strategy_used", "errors", "linkedin_url"):
            continue  # skip meta fields
        if value is None or value == [] or value == "":
            continue
        # Convert Pydantic models to dicts
        if hasattr(value, "model_dump"):
            value = value.model_dump()
        elif isinstance(value, list) and value and hasattr(value[0], "model_dump"):
            value = [v.model_dump() if hasattr(v, "model_dump") else v for v in value]
        clean_data[key] = value
    
    if not clean_data:
        return "No profile data available to summarize."
    
    # ── Prepare the prompt ───────────────────────────────────────
    user_prompt = f"Summarize this person's professional profile:\n\n{json.dumps(clean_data, indent=2, default=str)}"
    
    # ── Call Gemini API (with retry for rate limits) ──────────────
    import time
    client = genai.Client(api_key=GEMINI_API_KEY)
    
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=user_prompt,
                config={
                    "system_instruction": _SYSTEM_PROMPT,
                    "temperature": 0.3,       # low temp for factual output
                },
            )
            
            summary = response.text.strip()
            
            if not summary:
                return "Summary unavailable — empty response from AI."
            
            logger.info(f"  [AI] Generated summary ({len(summary)} chars)")
            return summary
        
        except Exception as e:
            error_msg = str(e)
            logger.error(f"  [AI] Gemini API error (attempt {attempt+1}/3): {error_msg[:150]}")
            
            if "quota" in error_msg.lower() or "rate" in error_msg.lower() or "429" in error_msg:
                if attempt < 2:
                    wait = 20 * (attempt + 1)
                    logger.info(f"  [AI] Rate limited, retrying in {wait}s...")
                    time.sleep(wait)
                    continue
                return "Summary unavailable — API rate limit reached. Try again in a minute."
            if "api key" in error_msg.lower() or "401" in error_msg or "403" in error_msg:
                return "Summary unavailable — invalid Gemini API key."
            
            return f"Summary unavailable — AI error: {error_msg[:100]}"
