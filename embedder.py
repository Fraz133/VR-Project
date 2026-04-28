"""
FaceEmbedder — wraps InsightFace buffalo_l to:
  1. Detect faces in an image
  2. Return normalized 512-dim ArcFace embeddings + bounding boxes

PDF Spec: Must use buffalo_l — the same model Shamil uses to populate the DB.
"""

import logging
import cv2
import numpy as np
import insightface
from insightface.app import FaceAnalysis

from server_config import settings

log = logging.getLogger("embedder")


class FaceEmbedder:
    def __init__(self):
        self.model_name = settings.INSIGHTFACE_MODEL
        log.info(f"Loading InsightFace model: {self.model_name} (ctx_id={settings.CTX_ID})")
        self._app = FaceAnalysis(name=self.model_name)
        self._app.prepare(ctx_id=settings.CTX_ID, det_size=(640, 640))
        log.info("InsightFace model loaded.")

    # ── Public API ────────────────────────────────────────────────────────

    def get_face_objects(self, img: np.ndarray) -> list[dict]:
        """
        Returns a list of dicts, one per detected face:
          { "embedding": np.ndarray (512,), "bbox": [x1, y1, x2, y2] }
        Sorted by bounding box area descending (largest = closest person first).
        """
        img = self._resize(img)
        faces = self._app.get(img)
        result = []
        for face in faces:
            emb = face.embedding
            emb = emb / np.linalg.norm(emb)          # L2 normalize
            x1, y1, x2, y2 = [int(v) for v in face.bbox]
            result.append({
                "embedding": emb,
                "bbox": [x1, y1, x2, y2],
            })
        # Sort by face area (largest first = closest person)
        result.sort(
            key=lambda f: (f["bbox"][2] - f["bbox"][0]) * (f["bbox"][3] - f["bbox"][1]),
            reverse=True,
        )
        return result

    def get_embeddings(self, img: np.ndarray) -> list[np.ndarray]:
        """Convenience wrapper — returns just the embedding arrays."""
        return [f["embedding"] for f in self.get_face_objects(img)]

    # ── Private ───────────────────────────────────────────────────────────

    def _resize(self, img: np.ndarray) -> np.ndarray:
        """Resize so longest edge ≤ MAX_IMAGE_SIZE (preserves aspect ratio)."""
        max_side = settings.MAX_IMAGE_SIZE
        h, w = img.shape[:2]
        if max(h, w) <= max_side:
            return img
        scale = max_side / max(h, w)
        new_w, new_h = int(w * scale), int(h * scale)
        return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
