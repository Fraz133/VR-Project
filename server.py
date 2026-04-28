"""
AR Face Recognition Server — Mohsin's Component
FastAPI + WebSocket + InsightFace + Qdrant

PDF Spec (Section 4):
  - Receive camera frames from Quest 3S via WebSocket
  - Detect + crop face from received frame
  - Generate InsightFace buffalo_l embedding
  - Query Qdrant DB (top-3, return highest if score >= 0.6)
  - If match found: call Fraz's crawl module with LinkedIn URL
  - If no match: return matched: false immediately
  - Return structured JSON to Quest with request_id echoed back
  - Handle multiple simultaneous requests (async + Redis-ready)

Contract A (Quest → Server):  { request_id, timestamp, image, bbox }
Contract B (Server → Quest):  { request_id, matched, confidence, name,
                                  university, degree, linkedin_url, github_url,
                                  skills, summary }
"""

import asyncio
import base64
import json
import logging
import time
import uuid
from io import BytesIO

import cv2
import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from embedder import FaceEmbedder
from database import VectorDB
from crawl_client import enrich
from server_config import settings

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("server")

# ─── App ─────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="VR Face Recognition Server",
    description="Mohsin's backend — face matching pipeline for Meta Quest 3S AR overlay.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Globals (loaded once at startup) ────────────────────────────────────────
embedder: FaceEmbedder = None
db: VectorDB = None


@app.on_event("startup")
async def startup():
    global embedder, db
    log.info("=" * 60)
    log.info("Starting VR Face Recognition Server (Mohsin)")
    log.info(f"  Model          : {settings.INSIGHTFACE_MODEL}")
    log.info(f"  Threshold      : {settings.CONFIDENCE_THRESHOLD}")
    log.info(f"  Crawl mode     : {'DUMMY (simulate Fraz)' if settings.CRAWL_DUMMY_MODE else 'REAL → ' + settings.CRAWL_MODULE_URL}")
    log.info(f"  Redis          : {'enabled' if settings.USE_REDIS else 'disabled (single-user mode)'}")
    log.info("=" * 60)

    log.info("Loading InsightFace model...")
    embedder = FaceEmbedder()

    log.info("Connecting to Qdrant...")
    db = VectorDB()
    db.ensure_collection()

    log.info("Server ready ✓")


# ═══════════════════════════════════════════════════════════════════════════
#  REST ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════

# ── Health ────────────────────────────────────────────────────────────────

@app.get("/health", tags=["Utility"])
def health():
    """Quick liveness check. Quest app can ping this to confirm server is up."""
    return {
        "status": "ok",
        "model": embedder.model_name if embedder else "not loaded",
        "db_count": db.count() if db else 0,
        "crawl_mode": "dummy" if settings.CRAWL_DUMMY_MODE else "real",
    }


# ── POST /match  (REST version of Quest → Server, Contract A) ────────────

class MatchRequest(BaseModel):
    """Contract A — payload sent from Quest 3S (or test client)."""
    request_id: str   # UUID string, unique per capture event
    timestamp: int    # Unix timestamp in milliseconds
    image: str        # Base64-encoded JPG of full camera frame
    bbox: dict        # Optional pre-detected bbox: {x, y, w, h} in pixels
                      # If provided, server crops to this region before embedding.
                      # If omitted or empty, server detects faces itself.


@app.post("/match", tags=["Recognition"])
async def match_rest(req: MatchRequest):
    """
    REST version of the recognition endpoint (Contract A/B).
    Use this for testing without WebSocket.

    Quest app uses /ws (WebSocket) for lower latency in production,
    but this endpoint is identical in behaviour and useful for debugging.
    """
    t0 = time.perf_counter()
    img = _b64_to_cv2(req.image)
    if img is None:
        raise HTTPException(400, "Invalid base64 image.")

    # If Quest pre-detected the face and sent a bbox, crop to it first.
    # This saves server-side detection time (Quest passthrough camera detected it).
    if req.bbox and all(k in req.bbox for k in ("x", "y", "w", "h")):
        x, y, w, h = int(req.bbox["x"]), int(req.bbox["y"]), int(req.bbox["w"]), int(req.bbox["h"])
        img_for_embed = img[y:y+h, x:x+w]
    else:
        img_for_embed = img   # server will detect face itself

    result = await _run_pipeline(req.request_id, img_for_embed)

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    log.info(
        f"[{req.request_id[:8]}] POST /match | matched={result['matched']} "
        f"conf={result.get('confidence', 0):.3f} | {elapsed_ms} ms"
    )
    return result


# ── Registration endpoints (for Shamil / team to register faces) ──────────

class RegisterRequest(BaseModel):
    name: str
    linkedin_url: str = ""
    headline: str = ""
    university: str = "ITU Lahore"
    degree: str = ""
    about: str = ""
    github_url: str | None = None
    skills: list[str] = []
    images_b64: list[str]   # 3–5 base64-encoded JPEG/PNG strings


@app.post("/register", tags=["Database"])
async def register_person(req: RegisterRequest):
    """
    Register a person into the face DB.
    Provide 3–5 images for best accuracy (different angles, lighting).

    This is used by Shamil's pipeline to populate the university_faces DB.
    Mohsin's team can also use this for quick manual testing.
    """
    embeddings = []
    for img_b64 in req.images_b64:
        img = _b64_to_cv2(img_b64)
        if img is None:
            continue
        embs = embedder.get_embeddings(img)
        if embs:
            embeddings.append(embs[0])   # take best face per image

    if not embeddings:
        raise HTTPException(400, "No valid faces detected in any provided image.")

    # Average across all provided embeddings for robustness
    avg_embedding = np.mean(embeddings, axis=0)
    avg_embedding = avg_embedding / np.linalg.norm(avg_embedding)

    person_id = str(uuid.uuid4())
    payload = {
        "name": req.name,
        "linkedin_url": req.linkedin_url,
        "headline": req.headline,
        "university": req.university,
        "degree": req.degree,
        "about": req.about,
        "github_url": req.github_url,
        "skills": req.skills,
        "registered_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    db.upsert(person_id, avg_embedding.tolist(), payload)
    log.info(f"Registered: {req.name} (id={person_id})")
    return {"status": "registered", "person_id": person_id, "name": req.name}


@app.get("/people", tags=["Database"])
def list_people():
    """Return all registered people (no vectors, just metadata)."""
    return db.list_all()


@app.delete("/people/{person_id}", tags=["Database"])
def delete_person(person_id: str):
    db.delete(person_id)
    return {"status": "deleted", "person_id": person_id}


# ═══════════════════════════════════════════════════════════════════════════
#  WEBSOCKET ENDPOINT (primary Quest 3S interface — Contract A/B)
# ═══════════════════════════════════════════════════════════════════════════

@app.websocket("/ws")
async def ws_recognize(websocket: WebSocket):
    """
    Primary real-time interface for Quest 3S.

    Protocol (Contract A → B):

    Client → Server (send per captured frame):
      {
        "request_id": "<UUID>",
        "timestamp": <unix ms>,
        "image": "<base64 JPG>",
        "bbox": { "x": 0, "y": 0, "w": 0, "h": 0 }   // optional
      }

    Server → Client (Contract B):
      {
        "request_id": "<same UUID>",
        "matched": true/false,
        "confidence": 0.87,
        "name": "Ali Khan",
        "university": "ITU, CS Department",
        "degree": "BS CS 2025",
        "linkedin_url": "https://linkedin.com/in/...",
        "github_url": "https://github.com/...",
        "skills": ["Python", "ML", "FastAPI", "React", "Git"],
        "summary": "Ali is a final-year CS student..."
      }

    Error response:
      { "request_id": "<UUID>", "error": "description" }
    """
    await websocket.accept()
    client_addr = websocket.client
    log.info(f"WebSocket connected: {client_addr}")

    try:
        while True:
            raw = await websocket.receive_text()
            t0 = time.perf_counter()

            # ── Parse incoming frame ──────────────────────────────────────
            try:
                msg = json.loads(raw)
                request_id = msg.get("request_id", str(uuid.uuid4()))
                img_b64 = msg["image"]
                bbox = msg.get("bbox", {})
            except (KeyError, json.JSONDecodeError) as e:
                await websocket.send_text(json.dumps({"error": f"Bad message format: {e}"}))
                continue

            # ── Decode image ──────────────────────────────────────────────
            img = _b64_to_cv2(img_b64)
            if img is None:
                await websocket.send_text(json.dumps({
                    "request_id": request_id,
                    "error": "invalid image data",
                }))
                continue

            # ── Optional: crop to Quest-detected bbox ─────────────────────
            if bbox and all(k in bbox for k in ("x", "y", "w", "h")):
                x, y, w, h = int(bbox["x"]), int(bbox["y"]), int(bbox["w"]), int(bbox["h"])
                img_for_embed = img[y:y+h, x:x+w]
            else:
                img_for_embed = img

            # ── Run pipeline async (doesn't block other WebSocket connections) ──
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: asyncio.run(_run_pipeline(request_id, img_for_embed))
            )

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            result["_ms"] = elapsed_ms   # internal timing, not in spec but useful

            # ── Log per PDF spec (Section 4.5) ────────────────────────────
            log.info(
                f"[{request_id[:8]}] WS | matched={result['matched']} "
                f"conf={result.get('confidence', 0):.3f} "
                f"name={result.get('name', '-')!r} | {elapsed_ms} ms"
            )

            await websocket.send_text(json.dumps(result))

    except WebSocketDisconnect:
        log.info(f"WebSocket disconnected: {client_addr}")
    except Exception as e:
        log.exception(f"WebSocket error: {e}")


# ═══════════════════════════════════════════════════════════════════════════
#  CORE PIPELINE
# ═══════════════════════════════════════════════════════════════════════════

async def _run_pipeline(request_id: str, img: np.ndarray) -> dict:
    """
    Full face-matching pipeline (PDF spec Section 4.2):

      1. Detect face(s) in image using InsightFace
      2. Generate 512-dim ArcFace embedding
      3. Query Qdrant top-3 candidates by cosine similarity
      4. If highest score >= 0.6 → match found
         - Call Fraz's crawl module to get enriched data
         - Return Contract B response with matched: true
      5. If no face or score < 0.6 → return matched: false immediately
    """

    # ── Step 1: Detect + embed ────────────────────────────────────────────
    face_objects = await asyncio.get_event_loop().run_in_executor(
        None, embedder.get_face_objects, img
    )

    if not face_objects:
        log.info(f"[{request_id[:8]}] No face detected in frame.")
        return _no_match_response(request_id)

    # Use the largest (closest) face
    best_face = face_objects[0]
    embedding = best_face["embedding"]

    # ── Step 2: Query Qdrant (top-3 candidates) ───────────────────────────
    candidates = await asyncio.get_event_loop().run_in_executor(
        None, lambda: db.search(embedding, top_k=settings.TOP_K)
    )

    if not candidates:
        log.info(f"[{request_id[:8]}] DB empty or no candidates returned.")
        return _no_match_response(request_id)

    top_hit = candidates[0]   # highest cosine similarity
    confidence = top_hit["score"]
    payload = top_hit["payload"]

    # ── Step 3: Threshold check (PDF spec: 0.6) ───────────────────────────
    if confidence < settings.CONFIDENCE_THRESHOLD:
        log.info(
            f"[{request_id[:8]}] Below threshold: "
            f"best={top_hit['payload'].get('name', '?')} conf={confidence:.3f} < {settings.CONFIDENCE_THRESHOLD}"
        )
        return _no_match_response(request_id)

    # ── Step 4: Match found — call Fraz's crawl module ────────────────────
    log.info(
        f"[{request_id[:8]}] Match: {payload.get('name')} conf={confidence:.3f} → calling crawl module"
    )

    linkedin_url = payload.get("linkedin_url", "")
    github_url = payload.get("github_url")
    skills = payload.get("skills", [])
    education = _build_education_string(payload)

    try:
        crawl_data = await enrich(
            linkedin_url=linkedin_url,
            request_id=request_id,
            name=payload.get("name", ""),
            education=education,
            skills=skills,
            github_url=github_url,
        )
    except Exception as e:
        log.error(f"[{request_id[:8]}] Crawl module error: {e}. Using DB data only.")
        crawl_data = {}

    # ── Step 5: Assemble Contract B response ─────────────────────────────
    return _build_match_response(request_id, confidence, payload, crawl_data)


# ─── Response builders ────────────────────────────────────────────────────

def _no_match_response(request_id: str) -> dict:
    """Contract B — no match (PDF spec: matched: false, never return wrong name)."""
    return {
        "request_id": request_id,
        "matched": False,
        "confidence": 0.0,
        "name": "",
        "university": "",
        "degree": "",
        "linkedin_url": "",
        "github_url": None,
        "skills": [],
        "summary": "",
    }


def _build_match_response(
    request_id: str,
    confidence: float,
    db_payload: dict,
    crawl_data: dict,
) -> dict:
    """
    Contract B — successful match response.
    Merges DB metadata (Shamil's data) with enriched crawl data (Fraz's data).
    Crawl data takes priority for fields it provides (more up-to-date).
    """
    # Skills: prefer crawl (live LinkedIn) over DB snapshot
    skills = crawl_data.get("skills") or db_payload.get("skills", [])
    skills = skills[:5]   # Contract B: array of top 5

    # Summary: always from crawl module (AI generated)
    summary = crawl_data.get("raw_summary") or crawl_data.get("summary", "")

    # Education: prefer crawl, fall back to DB
    education = crawl_data.get("education") or _build_education_string(db_payload)

    # GitHub: crawl may have discovered it even if not in DB
    github_url = crawl_data.get("github_url") or db_payload.get("github_url")

    return {
        # ── Contract B required fields ────────────────────────────────────
        "request_id": request_id,
        "matched": True,
        "confidence": round(confidence, 4),
        "name": db_payload.get("name", ""),
        "university": db_payload.get("university", ""),
        "degree": education,
        "linkedin_url": db_payload.get("linkedin_url", ""),
        "github_url": github_url,
        "skills": skills,
        "summary": summary,

        # ── Extra fields (useful for Quest UI, not in spec but harmless) ──
        "headline": db_payload.get("headline", ""),
        "github_repos": crawl_data.get("github_repos", []),
        "extra_links": crawl_data.get("extra_links", []),
    }


def _build_education_string(payload: dict) -> str:
    """Combine degree + university into a single display string."""
    degree = payload.get("degree", "")
    university = payload.get("university", "")
    if degree and university:
        return f"{degree}, {university}"
    return degree or university or ""


# ─── Image helpers ────────────────────────────────────────────────────────

def _b64_to_cv2(b64_str: str) -> np.ndarray | None:
    """Decode a base64 JPEG/PNG string to an OpenCV BGR image."""
    try:
        if "," in b64_str:   # strip data URI prefix (data:image/jpeg;base64,...)
            b64_str = b64_str.split(",", 1)[1]
        data = base64.b64decode(b64_str)
        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return img
    except Exception:
        return None
