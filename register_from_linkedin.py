"""
register_from_linkedin.py — Register a person into the face DB.

Usage:
    python register_from_linkedin.py --name "Mohsin Fawad" --photo m1.jpg m2.jpg m3.jpg
    python register_from_linkedin.py --linkedin "https://linkedin.com/in/ali-khan" --photo ali.jpg
    python register_from_linkedin.py --linkedin "https://linkedin.com/in/ali-khan" --auto-photo
"""

import argparse
import sys
import uuid
import logging
import requests
import tempfile
from pathlib import Path

import cv2
import numpy as np

# ── CRITICAL: import our modules FIRST before any crawler path manipulation ───
# If crawler/ is added to sys.path before this, Python picks up crawler/config/
# instead of our config.py and crashes with AttributeError.
sys.path.insert(0, str(Path(__file__).parent))
from server_config import settings
from database import VectorDB

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("register")

CRAWLER_DIR = Path(__file__).parent / "crawler"


def _setup_crawler_path() -> bool:
    if not CRAWLER_DIR.exists():
        log.warning("crawler/ not found — LinkedIn scraping unavailable. Use --photo only.")
        return False
    crawler_str = str(CRAWLER_DIR)
    if crawler_str not in sys.path:
        sys.path.append(crawler_str)  # append (not insert) — keeps our config.py first
    return True


def _teardown_crawler_path():
    crawler_str = str(CRAWLER_DIR)
    if crawler_str in sys.path:
        sys.path.remove(crawler_str)


def scrape_linkedin_profile(linkedin_url: str) -> dict:
    if not _setup_crawler_path():
        return {}
    try:
        from orchestrator import scrape_and_summarize
        log.info(f"Scraping: {linkedin_url} (10-60 seconds...)")
        profile = scrape_and_summarize(linkedin_url)
        return {
            "name":         profile.name or "",
            "headline":     profile.headline or "",
            "education":    profile.education or "",
            "experience":   getattr(profile, "experience", "") or "",
            "skills":       (profile.skills or [])[:10],
            "github_url":   profile.github_url,
            "raw_about":    profile.raw_about or "",
            "summary":      profile.summary or "",
            "linkedin_url": linkedin_url,
        }
    except Exception as e:
        log.error(f"Scraper failed: {e}")
        return {}
    finally:
        _teardown_crawler_path()


def try_download_photo_from_apify(linkedin_url: str) -> str | None:
    env_path = CRAWLER_DIR / ".env"
    apify_token = None
    if env_path.exists():
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("APIFY_API_TOKEN="):
                    apify_token = line.split("=", 1)[1].strip()
                    break
    if not apify_token:
        log.warning("No APIFY_API_TOKEN in crawler/.env")
        return None
    try:
        resp = requests.post(
            "https://api.apify.com/v2/acts/harvestapi~linkedin-profile-scraper/run-sync-get-dataset-items",
            json={"profileUrls": [linkedin_url], "proxyCountryCode": "US"},
            params={"token": apify_token},
            timeout=60,
        )
        resp.raise_for_status()
        items = resp.json()
        if not items:
            return None
        item = items[0]
        photo_url = (item.get("profilePicture") or item.get("profilePictureUrl")
                     or item.get("picture") or item.get("photoUrl"))
        if not photo_url:
            log.warning("No photo URL in Apify response. Fields: " + str(list(item.keys())))
            return None
        img_resp = requests.get(photo_url, timeout=20)
        img_resp.raise_for_status()
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        tmp.write(img_resp.content)
        tmp.close()
        return tmp.name
    except Exception as e:
        log.warning(f"Auto-download failed: {e}")
        return None


def generate_embedding_from_photos(photo_paths: list[str]) -> np.ndarray | None:
    """Uses settings.INSIGHTFACE_MODEL — MUST match the model used to build the DB."""
    from insightface.app import FaceAnalysis

    model = settings.INSIGHTFACE_MODEL   # reads buffalo_sc from .env
    log.info(f"Loading InsightFace model: {model}")
    app = FaceAnalysis(name=model)
    app.prepare(ctx_id=settings.CTX_ID, det_size=(640, 640))

    embeddings = []
    for path in photo_paths:
        img = cv2.imread(path)
        if img is None:
            log.warning(f"Cannot read: {path}")
            continue
        faces = app.get(img)
        if not faces:
            log.warning(f"No face in: {path}")
            continue
        face = max(faces, key=lambda f: (f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1]))
        emb = face.embedding / np.linalg.norm(face.embedding)
        embeddings.append(emb)
        log.info(f"  ✓ {Path(path).name}")

    if not embeddings:
        log.error("No faces detected in any photo.")
        return None

    avg = np.mean(embeddings, axis=0)
    avg = avg / np.linalg.norm(avg)
    log.info(f"Embedding ready. dim={len(avg)}, photos_used={len(embeddings)}")
    return avg


def store_in_qdrant(embedding: np.ndarray, profile: dict, args: argparse.Namespace):
    name       = args.name       or profile.get("name", "")
    university = args.university or "ITU Lahore"
    degree     = args.degree     or profile.get("education", "")
    linkedin   = args.linkedin   or profile.get("linkedin_url", "")
    github     = args.github     or profile.get("github_url")
    skills     = profile.get("skills", [])

    if not name:
        log.error("No name. Provide --name.")
        sys.exit(1)

    payload = {
        "name": name, "linkedin_url": linkedin, "headline": profile.get("headline", ""),
        "university": university, "degree": degree, "about": profile.get("raw_about", ""),
        "github_url": github, "skills": skills,
        "registered_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
    }

    db = VectorDB()
    db.ensure_collection()
    person_id = str(uuid.uuid4())
    db.upsert(person_id, embedding.tolist(), payload)

    log.info("=" * 55)
    log.info("  REGISTERED SUCCESSFULLY")
    log.info(f"  Name      : {name}")
    log.info(f"  Person ID : {person_id}")
    log.info(f"  Model     : {settings.INSIGHTFACE_MODEL}")
    log.info(f"  DB total  : {db.count()} people")
    log.info("=" * 55)
    return person_id


def main():
    parser = argparse.ArgumentParser(description="Register a person into the VR face DB.")
    parser.add_argument("--linkedin",   default="",   help="LinkedIn profile URL")
    parser.add_argument("--photo",      nargs="*",    help="Photo file(s) — 3-5 recommended")
    parser.add_argument("--auto-photo", action="store_true", help="Auto-download photo via Apify")
    parser.add_argument("--name",       default="",   help="Full name")
    parser.add_argument("--university", default="",   help="University")
    parser.add_argument("--degree",     default="",   help="Degree e.g. 'BS CS 2023'")
    parser.add_argument("--github",     default=None, help="GitHub URL")
    args = parser.parse_args()

    if not args.linkedin and not args.name:
        parser.error("Provide --linkedin or --name.")
    if not args.photo and not args.auto_photo:
        parser.error("Provide --photo face.jpg  OR  --auto-photo")

    print(f"\n{'='*55}\n  VR Face Registration  |  model: {settings.INSIGHTFACE_MODEL}\n{'='*55}")

    profile = {}
    if args.linkedin:
        log.info("STEP 1/4: Scraping LinkedIn...")
        profile = scrape_linkedin_profile(args.linkedin)
        if profile.get("name"):
            log.info(f"  Got: {profile['name']}")
    else:
        log.info("STEP 1/4: Skipping LinkedIn scrape.")

    photo_paths = []
    if args.photo:
        log.info("STEP 2/4: Using supplied photo(s).")
        for p in args.photo:
            if not Path(p).exists():
                log.error(f"File not found: {p}")
                sys.exit(1)
        photo_paths = list(args.photo)
    elif args.auto_photo:
        log.info("STEP 2/4: Auto-downloading photo via Apify...")
        downloaded = try_download_photo_from_apify(args.linkedin)
        if downloaded:
            photo_paths = [downloaded]
        else:
            log.error("Auto-download failed. Use --photo instead.")
            sys.exit(1)

    log.info(f"STEP 3/4: Generating embedding ({len(photo_paths)} photo(s))...")
    embedding = generate_embedding_from_photos(photo_paths)
    if embedding is None:
        sys.exit(1)

    log.info("STEP 4/4: Storing in Qdrant...")
    store_in_qdrant(embedding, profile, args)
    print("\nDone! Verify with: python diagnose.py --photo <your_photo.jpg>\n")


if __name__ == "__main__":
    main()
