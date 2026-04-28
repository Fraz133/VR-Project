"""
diagnose.py — Run this to find out exactly why face recognition is failing.

Does NOT need the server running. Runs everything directly.

Usage:
    # Test with webcam (press SPACE to capture, Q to quit):
    python diagnose.py

    # Test with a photo file:
    python diagnose.py --photo mohsin1.jpg

What it tells you:
    - Is InsightFace detecting your face at all?
    - What embedding is being generated?
    - What are the top 3 matches from the DB and their scores?
    - Why is it not matching (score too low? wrong person on top?)
"""

import sys
import argparse
import cv2
import numpy as np
from pathlib import Path

# ── Load config and DB directly ───────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from server_config import settings
from database import VectorDB

import insightface
from insightface.app import FaceAnalysis


def load_model():
    print(f"\n[1/4] Loading InsightFace model: {settings.INSIGHTFACE_MODEL}")
    app = FaceAnalysis(name=settings.INSIGHTFACE_MODEL)
    app.prepare(ctx_id=0, det_size=(640, 640))
    print(f"      Model loaded OK.")
    return app


def load_db():
    print(f"\n[2/4] Connecting to Qdrant DB...")
    db = VectorDB()
    db.ensure_collection()
    count = db.count()
    print(f"      DB loaded. People registered: {count}")
    if count == 0:
        print("      *** DB IS EMPTY — nobody is registered! ***")
    return db


def test_image(app, db, img):
    print(f"\n[3/4] Running InsightFace on image (shape={img.shape})...")
    faces = app.get(img)

    if not faces:
        print("      *** NO FACE DETECTED in this image ***")
        print("      Tips:")
        print("        - Make sure your face is clearly visible and well lit")
        print("        - Face should take up a reasonable portion of the frame")
        print("        - Avoid backlight (don't sit in front of a window)")
        return

    print(f"      Faces detected: {len(faces)}")
    for i, face in enumerate(faces):
        bbox = [int(v) for v in face.bbox]
        print(f"      Face {i+1}: bbox={bbox}, det_score={face.det_score:.3f}")

    # Use largest face
    best = max(faces, key=lambda f: (f.bbox[2]-f.bbox[0])*(f.bbox[3]-f.bbox[1]))
    emb = best.embedding
    emb = emb / np.linalg.norm(emb)
    print(f"\n      Using largest face. Embedding dim: {len(emb)}")

    print(f"\n[4/4] Searching DB for top 3 matches...")
    results = db.search(emb, top_k=3)

    if not results:
        print("      *** DB returned no results (is it empty?) ***")
        return

    print(f"\n{'='*55}")
    print(f"  TOP MATCHES")
    print(f"{'='*55}")
    for i, r in enumerate(results):
        name = r['payload'].get('name', 'Unknown')
        score = r['score']
        threshold = settings.CONFIDENCE_THRESHOLD
        status = "[MATCH]" if score >= threshold else "[below threshold]"
        print(f"  #{i+1}  {name:<25} score={score:.4f}  {status}")

    print(f"\n  Threshold: {threshold}")
    top_score = results[0]['score']
    top_name  = results[0]['payload'].get('name', '?')

    print(f"\n{'='*55}")
    if top_score >= settings.CONFIDENCE_THRESHOLD:
        print(f"  RESULT: Would match as '{top_name}' (score {top_score:.4f})")
    else:
        print(f"  RESULT: NO MATCH (best score {top_score:.4f} < threshold {threshold})")
        print(f"\n  DIAGNOSIS:")
        if top_score > 0.45:
            print(f"  Score is close ({top_score:.4f}). Try:")
            print(f"    1. Lower threshold: set CONFIDENCE_THRESHOLD=0.45 in .env")
            print(f"    2. Better lighting when testing")
            print(f"    3. Re-register with better photos (more angles)")
        elif top_score > 0.3:
            print(f"  Score is low ({top_score:.4f}). Likely causes:")
            print(f"    1. Your face photo wasn't used during DB population")
            print(f"    2. Shamil used a different photo of you (low quality/different angle)")
            print(f"    3. Model mismatch between DB population and server")
            print(f"    FIX: Register yourself manually:")
            print(f"         python register_from_linkedin.py --name 'Mohsin Fawad' \\")
            print(f"           --linkedin 'https://www.linkedin.com/in/mohsin-fawad-525422305/' \\")
            print(f"           --photo your_photo.jpg")
        else:
            print(f"  Score is very low ({top_score:.4f}). Your face is not in the DB.")
            print(f"  FIX: Register yourself manually:")
            print(f"       python register_from_linkedin.py --name 'Mohsin Fawad' \\")
            print(f"         --linkedin 'https://www.linkedin.com/in/mohsin-fawad-525422305/' \\")
            print(f"         --photo your_photo.jpg")
    print(f"{'='*55}\n")


def run_webcam(app, db):
    print("\nWebcam mode — press SPACE to capture and test, Q to quit.")
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("ERROR: Could not open webcam.")
        return

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        cv2.putText(frame, "Press SPACE to test | Q to quit",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.imshow("Diagnose — Face Recognition", frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord(' '):
            print("\n--- Captured frame ---")
            test_image(app, db, frame.copy())

    cap.release()
    cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description="Diagnose face recognition issues")
    parser.add_argument("--photo", help="Path to a photo file to test (instead of webcam)")
    args = parser.parse_args()

    print("=" * 55)
    print("  VR Face Recognition — Diagnostic Tool")
    print("=" * 55)
    print(f"  Model     : {settings.INSIGHTFACE_MODEL}")
    print(f"  Threshold : {settings.CONFIDENCE_THRESHOLD}")
    print(f"  DB path   : {settings.QDRANT_LOCAL_PATH}")

    app = load_model()
    db  = load_db()

    if args.photo:
        img = cv2.imread(args.photo)
        if img is None:
            print(f"ERROR: Could not read photo: {args.photo}")
            sys.exit(1)
        print(f"\n--- Testing photo: {args.photo} ---")
        test_image(app, db, img)
    else:
        run_webcam(app, db)


if __name__ == "__main__":
    main()