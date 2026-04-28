"""
Register a person into the face database.

Usage:
    python register_person.py \\
        --name "Ali Khan" \\
        --linkedin "https://linkedin.com/in/ali-khan" \\
        --university "ITU Lahore" \\
        --degree "BS CS 2025" \\
        --skills "Python" "Machine Learning" "FastAPI" \\
        --images face1.jpg face2.jpg face3.jpg

Tips:
  - Provide 3–5 images per person for best accuracy
  - Different angles: front, slight left, slight right
  - Good lighting matters more than image resolution
  - Use the SAME images you'll be tested against (registration photos ≠ passport photos)
"""

import argparse
import base64
import sys
import requests
from pathlib import Path


def load_image_b64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description="Register a person into the VR face DB")
    parser.add_argument("--name",       required=True,  help="Full name")
    parser.add_argument("--linkedin",   default="",     help="LinkedIn profile URL")
    parser.add_argument("--university", default="ITU Lahore", help="University name")
    parser.add_argument("--degree",     default="",     help="Degree and year e.g. 'BS CS 2025'")
    parser.add_argument("--headline",   default="",     help="LinkedIn headline / current role")
    parser.add_argument("--github",     default=None,   help="GitHub profile URL (optional)")
    parser.add_argument("--skills",     nargs="*", default=[], help="List of skills")
    parser.add_argument("--images",     nargs="+", required=True, help="Image file paths (3–5 recommended)")
    parser.add_argument("--server",     default="http://localhost:8000", help="Server base URL")
    args = parser.parse_args()

    # Validate files
    for img_path in args.images:
        if not Path(img_path).exists():
            print(f"[ERROR] File not found: {img_path}")
            sys.exit(1)

    print(f"\nRegistering: {args.name}")
    print(f"  LinkedIn   : {args.linkedin or '(none)'}")
    print(f"  University : {args.university}")
    print(f"  Degree     : {args.degree or '(none)'}")
    print(f"  GitHub     : {args.github or '(none)'}")
    print(f"  Skills     : {args.skills}")
    print(f"  Images     : {args.images}")

    images_b64 = [load_image_b64(p) for p in args.images]

    payload = {
        "name":         args.name,
        "linkedin_url": args.linkedin,
        "headline":     args.headline,
        "university":   args.university,
        "degree":       args.degree,
        "github_url":   args.github,
        "skills":       args.skills,
        "images_b64":   images_b64,
    }

    try:
        resp = requests.post(f"{args.server}/register", json=payload, timeout=60)
    except requests.ConnectionError:
        print(f"\n[ERROR] Cannot connect to server at {args.server}")
        print("Is the server running? Try: python main.py")
        sys.exit(1)

    if resp.status_code == 200:
        data = resp.json()
        print(f"\n✓ Registered successfully!")
        print(f"  Person ID: {data['person_id']}")
    else:
        print(f"\n✗ Registration failed ({resp.status_code})")
        print(resp.text)


if __name__ == "__main__":
    main()
