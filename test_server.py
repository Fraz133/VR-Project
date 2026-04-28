"""
Automated tests — run with:  pytest test_server.py -v

All external dependencies (InsightFace, Qdrant) are mocked.
No camera, no GPU, no DB needed.
"""

import asyncio
import base64
import json
import numpy as np
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from fastapi.testclient import TestClient


# ── Helpers ──────────────────────────────────────────────────────────────────

def _make_black_image_b64(width=160, height=160) -> str:
    """Tiny black JPEG as base64 — no real face, used for error path tests."""
    import cv2
    img = np.zeros((height, width, 3), dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    return base64.b64encode(buf).decode("utf-8")


def _make_fake_embedding() -> np.ndarray:
    emb = np.random.rand(512).astype(np.float32)
    return emb / np.linalg.norm(emb)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def client():
    """
    Test client with mocked embedder, DB, and crawl client.
    Isolates Mohsin's server logic from all external dependencies.
    """
    fake_emb = _make_fake_embedding()

    mock_embedder = MagicMock()
    mock_embedder.model_name = "mocked_buffalo_l"
    mock_embedder.get_embeddings.return_value = [fake_emb]
    mock_embedder.get_face_objects.return_value = [
        {"embedding": fake_emb, "bbox": [10, 10, 100, 100]}
    ]

    mock_db = MagicMock()
    mock_db.count.return_value = 5
    mock_db.search.return_value = [
        {
            "person_id": "uuid-abc-123",
            "score": 0.88,
            "payload": {
                "name": "Ali Khan",
                "university": "ITU Lahore",
                "degree": "BS CS 2025",
                "linkedin_url": "https://linkedin.com/in/ali-khan",
                "github_url": "https://github.com/ali-khan",
                "skills": ["Python", "ML", "FastAPI", "React", "Git"],
                "headline": "Final Year CS Student",
                "about": "Passionate about AI and software engineering.",
            },
        }
    ]
    mock_db.list_all.return_value = [
        {"person_id": "uuid-abc-123", "name": "Ali Khan", "university": "ITU Lahore"}
    ]
    mock_db.ensure_collection.return_value = None

    mock_crawl = AsyncMock(return_value={
        "name": "Ali Khan",
        "education": "BS CS 2025, ITU Lahore",
        "skills": ["Python", "ML", "FastAPI", "React", "Git"],
        "github_url": "https://github.com/ali-khan",
        "github_repos": [{"name": "ml-project", "description": "ML experiments", "language": "Python"}],
        "extra_links": [],
        "raw_about": "Passionate about AI.",
        "raw_summary": "Ali is a final-year CS student at ITU specializing in ML and backend development.",
    })

    with patch("server.embedder", mock_embedder), \
         patch("server.db", mock_db), \
         patch("server.enrich", mock_crawl):
        from server import app
        yield TestClient(app)


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert "model" in data
    assert "db_count" in data


def test_list_people(client):
    r = client.get("/people")
    assert r.status_code == 200
    people = r.json()
    assert isinstance(people, list)
    assert len(people) > 0


def test_register_no_face(client):
    """Blank image with no face → 400 error."""
    blank = _make_black_image_b64()
    with patch("server.embedder") as m:
        m.get_embeddings.return_value = []    # no face detected
        r = client.post("/register", json={
            "name": "Ghost",
            "images_b64": [blank],
        })
    assert r.status_code == 400


def test_match_rest_matched(client):
    """POST /match returns Contract B response with matched=True when confidence >= 0.6."""
    img_b64 = _make_black_image_b64()
    r = client.post("/match", json={
        "request_id": "test-req-001",
        "timestamp": 1700000000000,
        "image": img_b64,
        "bbox": {},
    })
    assert r.status_code == 200
    data = r.json()
    # Contract B fields must all be present
    assert data["request_id"] == "test-req-001"
    assert data["matched"] is True
    assert data["confidence"] >= 0.6
    assert data["name"] == "Ali Khan"
    assert "university" in data
    assert "degree" in data
    assert "linkedin_url" in data
    assert "github_url" in data
    assert isinstance(data["skills"], list)
    assert "summary" in data


def test_match_rest_no_match_below_threshold(client):
    """When confidence < 0.6, return matched=False and never return a name."""
    img_b64 = _make_black_image_b64()
    with patch("server.db") as mock_db:
        mock_db.search.return_value = [
            {"person_id": "xyz", "score": 0.45, "payload": {"name": "Someone"}}
        ]
        r = client.post("/match", json={
            "request_id": "test-req-002",
            "timestamp": 1700000000000,
            "image": img_b64,
            "bbox": {},
        })
    assert r.status_code == 200
    data = r.json()
    assert data["matched"] is False
    assert data["name"] == ""   # PDF spec: never return wrong name


def test_match_rest_no_face_detected(client):
    """No face in image → matched=False immediately."""
    img_b64 = _make_black_image_b64()
    with patch("server.embedder") as m:
        m.get_face_objects.return_value = []   # no face
        r = client.post("/match", json={
            "request_id": "test-req-003",
            "timestamp": 1700000000000,
            "image": img_b64,
            "bbox": {},
        })
    assert r.status_code == 200
    data = r.json()
    assert data["matched"] is False


def test_match_request_id_echo(client):
    """Server must echo back the same request_id — critical for Quest overlay sync."""
    img_b64 = _make_black_image_b64()
    my_id = "my-unique-quest-request-id-12345"
    r = client.post("/match", json={
        "request_id": my_id,
        "timestamp": 1700000000000,
        "image": img_b64,
        "bbox": {},
    })
    assert r.status_code == 200
    assert r.json()["request_id"] == my_id


def test_websocket_recognize(client):
    """WebSocket round-trip returns all Contract B fields."""
    img_b64 = _make_black_image_b64()
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({
            "request_id": "ws-test-001",
            "timestamp": 1700000000000,
            "image": img_b64,
            "bbox": {},
        }))
        raw = ws.receive_text()
        data = json.loads(raw)

    assert "request_id" in data
    assert "matched" in data
    assert "confidence" in data
    assert "name" in data
    assert "university" in data
    assert "degree" in data
    assert "linkedin_url" in data
    assert "github_url" in data
    assert "skills" in data
    assert "summary" in data


def test_websocket_bad_message(client):
    """Malformed WebSocket message returns error without crashing server."""
    with client.websocket_connect("/ws") as ws:
        ws.send_text("not valid json at all {{{{")
        raw = ws.receive_text()
        data = json.loads(raw)
    assert "error" in data


def test_websocket_missing_image_field(client):
    """Missing 'image' key returns error."""
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"request_id": "x", "timestamp": 0}))
        raw = ws.receive_text()
        data = json.loads(raw)
    assert "error" in data
