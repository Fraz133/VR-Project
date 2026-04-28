"""
VectorDB — thin wrapper around Qdrant.

Supports two modes:
  - Local file mode (no Docker): stores to ./data/qdrant_storage
  - Remote Docker mode: connects to Qdrant at localhost:6333

Collection schema matches Shamil's database (PDF spec Section 3.5):
  Collection name : university_faces
  Vector size     : 512  (InsightFace buffalo_l)
  Distance metric : Cosine
  Payload fields  : name, linkedin_url, headline, university, degree,
                    about, github_url, skills
"""

import logging
import os
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    PointIdsList,
)

from server_config import settings

log = logging.getLogger("database")

VECTOR_DIM = 512   # ArcFace / buffalo_l embedding size


class VectorDB:
    def __init__(self):
        """
        Connect to Qdrant.
        Tries local file mode first (no Docker needed for dev/testing).
        Switch to remote by changing QDRANT_LOCAL_PATH to empty string
        and pointing QDRANT_HOST to the Docker container.
        """
        os.makedirs(settings.QDRANT_LOCAL_PATH, exist_ok=True)
        self._client = QdrantClient(path=settings.QDRANT_LOCAL_PATH)
        log.info(f"Qdrant running in local mode — storage: '{settings.QDRANT_LOCAL_PATH}'")

    # ── Collection management ─────────────────────────────────────────────

    def ensure_collection(self):
        """Create the university_faces collection if it doesn't already exist."""
        existing = [c.name for c in self._client.get_collections().collections]
        if settings.QDRANT_COLLECTION not in existing:
            self._client.create_collection(
                collection_name=settings.QDRANT_COLLECTION,
                vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
            )
            log.info(f"Created Qdrant collection: '{settings.QDRANT_COLLECTION}'")
        else:
            log.info(f"Qdrant collection '{settings.QDRANT_COLLECTION}' already exists — count: {self.count()}")

    def count(self) -> int:
        try:
            info = self._client.get_collection(settings.QDRANT_COLLECTION)
            return info.points_count or 0
        except Exception:
            return 0

    # ── CRUD ──────────────────────────────────────────────────────────────

    def upsert(self, person_id: str, vector: list[float], payload: dict):
        """Insert or update a person record. person_id must be a UUID string."""
        self._client.upsert(
            collection_name=settings.QDRANT_COLLECTION,
            points=[
                PointStruct(
                    id=person_id,
                    vector=vector,
                    payload=payload,
                )
            ],
        )

    def delete(self, person_id: str):
        self._client.delete(
            collection_name=settings.QDRANT_COLLECTION,
            points_selector=PointIdsList(points=[person_id]),
        )

    def list_all(self) -> list[dict]:
        """Return all payloads (no vectors) — for the /people endpoint."""
        results, _next = self._client.scroll(
            collection_name=settings.QDRANT_COLLECTION,
            with_payload=True,
            with_vectors=False,
            limit=1000,
        )
        return [
            {"person_id": str(r.id), **r.payload}
            for r in results
        ]

    # ── Search ────────────────────────────────────────────────────────────

    def search(self, embedding, top_k: int = 3) -> list[dict]:
        """
        Cosine similarity search.
        Returns list of { "person_id", "score", "payload" } dicts,
        sorted by score descending.

        PDF spec: retrieve top 3 candidates, return only the highest
        if above the confidence threshold.
        """
        vector = embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
        hits = self._client.search(
            collection_name=settings.QDRANT_COLLECTION,
            query_vector=vector,
            limit=top_k,
            with_payload=True,
        )
        return [
            {
                "person_id": str(h.id),
                "score": h.score,          # cosine similarity 0–1
                "payload": h.payload,
            }
            for h in hits
        ]
