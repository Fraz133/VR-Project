"""
Test Script — Manual Testing of the Scraping Pipeline
Run this to test the full pipeline with a real LinkedIn URL.

Usage:
    python test_scraper.py
    python test_scraper.py "https://linkedin.com/in/some-profile"
"""

import sys
import json
import time
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)

from orchestrator import scrape_and_summarize


def main():
    # Default test URL — replace with any public LinkedIn profile
    default_url = "https://www.linkedin.com/in/tiangolo/"
    
    # Accept URL from command line
    if len(sys.argv) > 1:
        linkedin_url = sys.argv[1]
    else:
        print("\n" + "="*60)
        print("  LinkedIn Scraper — Test Script")
        print("="*60)
        linkedin_url = input(
            f"\nEnter LinkedIn URL (press Enter for default):\n"
            f"Default: {default_url}\n\n> "
        ).strip()
        if not linkedin_url:
            linkedin_url = default_url
    
    print(f"\n[SEARCH] Scraping: {linkedin_url}\n")
    
    start_time = time.time()
    
    # Run the full pipeline
    result = scrape_and_summarize(linkedin_url)
    
    elapsed = time.time() - start_time
    
    # Pretty print the result
    print("============================================================")
    print("  RESULTS")
    print("============================================================")
    
    result_json = result.model_dump(exclude={"errors"})
    print(json.dumps(result_json, indent=2, default=str, ensure_ascii=True))
    
    print("\n[TIME] Total time: {:.1f}s".format(result_json.get("total_time_seconds", 0)))
    print(f"[STRATEGY] Strategy used: {result.scrape_strategy_used}")
    print(f"[ERRORS] Errors: {len(result.errors)}")
    if result.errors:
        for i, err in enumerate(result.errors, 1):
            print(f"   {i}. {err}")
    
    # Save to file for inspection
    output_file = "test_output.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result_json, f, indent=2, default=str, ensure_ascii=False)
    print(f"\n[FILE] Full output saved to: {output_file}")


if __name__ == "__main__":
    main()
