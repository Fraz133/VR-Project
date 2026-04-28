# VR Face Recognition Server — Mohsin's Component

FastAPI · InsightFace (buffalo_l) · Qdrant · WebSockets

---

## What This Is

This is **Mohsin's backend** — the central hub of the VR Face Recognition system.

It receives camera frames from Ahmad's Quest 3S app, runs face matching against
Shamil's Qdrant database, calls Fraz's crawl module for enriched profile data,
and returns a structured JSON overlay response to the Quest.

**Fraz's module and Shamil's DB are simulated** until they connect — flip
two config flags when they're ready (see "Connecting Teammates" below).

---

## Project Structure

```
mohsin_server/
├── server.py           ← FastAPI app — all endpoints + pipeline
├── embedder.py         ← InsightFace buffalo_l wrapper
├── database.py         ← Qdrant vector DB wrapper
├── crawl_client.py     ← Fraz's crawl module interface (+ simulation)
├── config.py           ← All settings (override via .env)
├── main.py             ← Entry point: python main.py
├── register_person.py  ← CLI to register faces into the DB
├── test_webcam.py      ← Live webcam test via WebSocket
├── test_server.py      ← Automated tests (no camera/GPU needed)
├── requirements.txt
├── .env                ← Config overrides
└── data/
    └── qdrant_storage/ ← Face DB persists here between restarts
```

---

## 1 — Prerequisites (Windows 11)

### Python 3.11
Download from https://www.python.org/downloads/
✅ Check **"Add python.exe to PATH"** during install.

### Visual C++ Build Tools
InsightFace needs a C++ compiler.
Download: https://visualstudio.microsoft.com/visual-cpp-build-tools/
Install: **Desktop development with C++** workload.

---

## 2 — Setup

Open the project folder in VS Code, then open the integrated terminal (`Ctrl+``):

```powershell
# Create virtual environment
python -m venv venv

# Activate it
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

> First run installs InsightFace models automatically (~500 MB, be patient).

---

## 3 — Run the Server

```powershell
python main.py
```

You should see:
```
Starting VR Face Recognition Server (Mohsin)
  Model          : buffalo_l
  Threshold      : 0.6
  Crawl mode     : DUMMY (simulate Fraz)
  Redis          : disabled (single-user mode)
Loading InsightFace model...
InsightFace model loaded.
Qdrant running in local mode — storage: './data/qdrant_storage'
Server ready ✓
Uvicorn running on http://0.0.0.0:8000
```

**API docs:** http://localhost:8000/docs

---

## 4 — Register People (for testing before Shamil connects)

```powershell
python register_person.py `
  --name "Ali Khan" `
  --linkedin "https://linkedin.com/in/ali-khan" `
  --university "ITU Lahore" `
  --degree "BS CS 2025" `
  --skills "Python" "Machine Learning" "FastAPI" `
  --images face1.jpg face2.jpg face3.jpg
```

Verify:
```powershell
curl http://localhost:8000/people
```

---

## 5 — Test with Webcam

```powershell
python test_webcam.py
```

A window opens with your webcam feed.
- Matched face → overlay panel with name, university, skills, summary
- Unrecognized face → no overlay (per PDF spec: never show wrong name)

---

## 6 — Run Automated Tests (no camera or GPU needed)

```powershell
pytest test_server.py -v
```

All external dependencies are mocked. Tests verify:
- Contract B fields are all present
- request_id is echoed back correctly
- confidence < 0.6 returns matched=false
- No face detected returns matched=false
- Bad WebSocket message returns error without crashing

---

## 7 — WebSocket Protocol (for Ahmad — Quest 3S)

**Endpoint:** `ws://<server-ip>:8000/ws`

Find your PC's IP:
```powershell
ipconfig
# Look for IPv4 Address under your WiFi adapter, e.g. 192.168.1.45
# Quest connects to: ws://192.168.1.45:8000/ws
```

### Ahmad → Mohsin (Contract A)
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "timestamp": 1712345678000,
  "image": "<base64-encoded JPG>",
  "bbox": { "x": 120, "y": 80, "w": 160, "h": 200 }
}
```
`bbox` is optional — if omitted, server detects faces itself.

### Mohsin → Ahmad (Contract B)
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "matched": true,
  "confidence": 0.87,
  "name": "Ali Khan",
  "university": "ITU Lahore",
  "degree": "BS CS 2025",
  "linkedin_url": "https://linkedin.com/in/ali-khan",
  "github_url": "https://github.com/ali-khan",
  "skills": ["Python", "ML", "FastAPI", "React", "Git"],
  "summary": "Ali is a final-year CS student at ITU..."
}
```

No match:
```json
{
  "request_id": "...",
  "matched": false,
  "confidence": 0.0,
  "name": "", "university": "", "degree": "",
  "linkedin_url": "", "github_url": null,
  "skills": [], "summary": ""
}
```

---

## 8 — REST Endpoint (same as WebSocket, useful for testing)

```powershell
curl -X POST http://localhost:8000/match `
  -H "Content-Type: application/json" `
  -d '{"request_id":"test-001","timestamp":0,"image":"<base64>","bbox":{}}'
```

---

## 9 — Connecting Teammates

### When Shamil's DB is ready
Shamil runs Qdrant with his `university_faces` collection populated.
In `.env`, point to his Qdrant instance:
```env
# Switch from local file mode to Shamil's Qdrant Docker instance:
# Edit database.py __init__: change QdrantClient(path=...) to QdrantClient(host="shamil-ip", port=6333)
QDRANT_COLLECTION=university_faces
```
The collection name is already set correctly (`university_faces`).

### When Fraz's crawl module is ready
Fraz runs his `crawl.py` module with an HTTP endpoint at port 9000.
In `.env`:
```env
CRAWL_DUMMY_MODE=False
CRAWL_MODULE_URL=http://fraz-machine-ip:9000/enrich
```
That's it. The server will now call his real `enrich()` function instead of the simulation.

---

## 10 — Configuration Reference

| Setting | Default | Description |
|---------|---------|-------------|
| `CONFIDENCE_THRESHOLD` | `0.6` | Below this → matched: false (PDF spec) |
| `INSIGHTFACE_MODEL` | `buffalo_l` | Must match Shamil's DB model |
| `CTX_ID` | `0` | 0=CPU, positive int=GPU |
| `CRAWL_DUMMY_MODE` | `True` | Flip to False when Fraz connects |
| `CRAWL_MODULE_URL` | `http://localhost:9000/enrich` | Fraz's endpoint |
| `CRAWL_TIMEOUT_SECONDS` | `15` | PDF spec: Fraz target < 15s |
| `USE_REDIS` | `False` | Enable for multi-person concurrent demo |

---

## 11 — Performance

| Hardware | Approx latency per frame |
|----------|--------------------------|
| CPU only | 80–150 ms |
| NVIDIA GPU (CUDA) | 10–20 ms |

For GPU: replace `onnxruntime` with `onnxruntime-gpu` in requirements.txt
and set `CTX_ID=0` in `.env`.

---

## Troubleshooting

**"Microsoft Visual C++ 14.0 is required"**
→ Install Visual C++ Build Tools.

**Model downloads on first run are slow**
→ Normal. InsightFace downloads ~500 MB to `C:\Users\<you>\.insightface\`.

**Everyone shows as Unknown**
→ Lower `CONFIDENCE_THRESHOLD` to `0.5` in `.env` and restart.
→ Registration photos may have poor lighting or wrong angle.

**Port 8000 in use**
→ Change `PORT=8001` in `.env`.
