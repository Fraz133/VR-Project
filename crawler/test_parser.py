import sys
import os

# Add parent dir to path so we can import scrapers
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '.')))

from scrapers.linkedin_playwright import _parse_profile_text

with open("playwright_debug_text.txt", encoding="utf-8") as f:
    page_text = f.read()

parsed = _parse_profile_text(page_text, "Bill Gates | LinkedIn")
print("Parsed websites_from_text:", parsed.get("websites_from_text"))
print("Parsed experience:", parsed.get("experience"))
print("Parsed headline:", parsed.get("headline"))
