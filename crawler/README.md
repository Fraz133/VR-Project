# TDM-PUF LinkedIn Scraper Pipeline

This repository contains a robust, anti-ban LinkedIn scraping pipeline designed to extract comprehensive professional data, discover hidden GitHub/Twitter profiles, and generate AI-powered summaries.

## For Mohsin: How to Integrate with the Server

To integrate this scraping pipeline into the backend server (e.g., FastAPI, Express, or Flask), you can directly import the main orchestrator function.

### 1. Installation & Environment setup

Ensure you have the required packages installed (see `requirements.txt`).
You must have an `.env` file in the root directory with the following keys:
```env
APIFY_API_TOKEN=your_apify_token_here
GEMINI_API_KEY=your_gemini_api_key_here
```

### How to get the API Tokens:

**1. Apify API Token (Free $5/month credits)**
- Go to [Apify.com](https://apify.com/) and create a free account.
- Once logged in, go to your **Settings** -> **Integrations**.
- Under the "API" tab, you will see your "Personal API token". Copy this and paste it into your `.env` file.
- The scraper uses the community `harvestapi/linkedin-profile-scraper` actor which is extremely cheap and works perfectly on the free tier.

**2. Google Gemini API Key (Free Tier)**
- Go to [Google AI Studio](https://aistudio.google.com/).
- Click on "Get API Key" in the left sidebar and generate a new key.
- Paste it into your `.env` file. We use the `gemini-2.5-flash` model which provides generous free quotas.

### 2. Calling the Scraper

Import `scrape_and_summarize` from `orchestrator.py`. This function takes a LinkedIn URL and returns a comprehensive `LinkedInData` Pydantic model containing all extracted information.

```python
from orchestrator import scrape_and_summarize

# Example backend endpoint
def handle_linkedin_extraction(linkedin_url: str):
    try:
        # Run the full pipeline (Scrape -> Crawl Github -> AI Summary)
        result = scrape_and_summarize(linkedin_url)
        
        # Convert the Pydantic model to a clean JSON dictionary
        # We exclude the 'errors' field from the final output payload
        clean_json_output = result.model_dump(exclude={"errors"})
        
        return clean_json_output
    except Exception as e:
        return {"error": str(e)}
```

### Output Format

The output is a structured JSON dictionary containing:
* `name`, `headline`, `education`, `experience`, `skills`
* `github_url`, `github_repos`, `github_languages` (Automatically crawled)
* `twitter_url`
* `extra_links` (Websites)
* `raw_about` (The raw about section)
* `summary` (A 2-3 sentence AI-generated professional summary using Gemini 2.5 Flash)

## Testing the Pipeline Manually

If you just want to run a quick test from the command line:

```bash
python test_scraper.py "https://www.linkedin.com/in/fraz-liaqat-968b52268/"
```

This will run the pipeline and save the output directly to `test_output.json` for inspection.
