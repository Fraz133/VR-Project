"""
Live WebSocket test using your PC webcam.
Simulates what the Quest 3S does — sends frames, displays overlay.
Press Q to quit.

Usage:
    python test_webcam.py
    python test_webcam.py --server ws://192.168.1.x:8000/ws
"""

import argparse
import asyncio
import base64
import json
import time
import uuid

import cv2
import websockets


def encode_frame(frame) -> str:
    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buf).decode("utf-8")


def draw_overlay(frame, result: dict):
    """Draw Contract B response as an overlay — mimics what Quest would render."""
    if not result.get("matched"):
        return frame

    name       = result.get("name", "")
    confidence = result.get("confidence", 0.0)
    university = result.get("university", "")
    degree     = result.get("degree", "")
    skills     = result.get("skills", [])
    summary    = result.get("summary", "")
    linkedin   = result.get("linkedin_url", "")
    github     = result.get("github_url", "")

    # Semi-transparent overlay panel on the right
    h, w = frame.shape[:2]
    panel = frame.copy()
    cv2.rectangle(panel, (w - 380, 10), (w - 10, h - 10), (30, 30, 30), -1)
    frame = cv2.addWeighted(frame, 0.6, panel, 0.4, 0)

    x = w - 370
    y = 40
    green = (50, 220, 50)
    white = (240, 240, 240)
    gray  = (170, 170, 170)

    cv2.putText(frame, name,        (x, y),      cv2.FONT_HERSHEY_SIMPLEX, 0.75, green, 2)
    y += 25
    cv2.putText(frame, f"Conf: {confidence:.0%}", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, gray, 1)
    y += 30
    cv2.putText(frame, university,  (x, y),      cv2.FONT_HERSHEY_SIMPLEX, 0.5, white, 1)
    y += 22
    cv2.putText(frame, degree,      (x, y),      cv2.FONT_HERSHEY_SIMPLEX, 0.45, gray, 1)
    y += 30
    cv2.putText(frame, "Skills:",   (x, y),      cv2.FONT_HERSHEY_SIMPLEX, 0.5, green, 1)
    y += 22
    for skill in skills[:5]:
        cv2.putText(frame, f"  • {skill}", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.42, white, 1)
        y += 18
    y += 10
    if linkedin:
        cv2.putText(frame, "LinkedIn: " + linkedin[-30:], (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.38, gray, 1)
        y += 18
    if github:
        cv2.putText(frame, "GitHub: " + github[-30:], (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.38, gray, 1)
        y += 18

    # Wrap summary text
    y += 10
    words = summary.split()
    line, lines = "", []
    for w_str in words:
        if len(line) + len(w_str) < 38:
            line += w_str + " "
        else:
            lines.append(line.strip())
            line = w_str + " "
    if line:
        lines.append(line.strip())
    for line in lines[:4]:
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.38, gray, 1)
        y += 16

    return frame


async def run(server_url: str):
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("[ERROR] Could not open webcam.")
        return

    print(f"Connecting to {server_url} ...")
    async with websockets.connect(server_url, max_size=5 * 1024 * 1024) as ws:
        print("Connected. Press Q in the video window to quit.\n")

        last_result = {}
        pending = False

        async def sender():
            nonlocal pending
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                if not pending:
                    pending = True
                    msg = json.dumps({
                        "request_id": str(uuid.uuid4()),
                        "timestamp": int(time.time() * 1000),
                        "image": encode_frame(frame),
                        "bbox": {},   # let server detect face
                    })
                    await ws.send(msg)
                await asyncio.sleep(0.1)   # ~10 fps to server

        async def receiver():
            nonlocal last_result, pending
            async for raw in ws:
                data = json.loads(raw)
                if "error" in data:
                    print(f"  Server error: {data['error']}")
                else:
                    last_result = data
                    ms = data.get("_ms", "?")
                    matched = data.get("matched", False)
                    name = data.get("name", "Unknown")
                    conf = data.get("confidence", 0)
                    print(f"  matched={matched}  name={name!r}  conf={conf:.3f}  [{ms} ms]")
                pending = False

        sender_task   = asyncio.create_task(sender())
        receiver_task = asyncio.create_task(receiver())

        while True:
            ret, frame = cap.read()
            if not ret:
                break
            annotated = draw_overlay(frame.copy(), last_result)
            cv2.imshow("VR Face Recognition — Webcam Test", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
            await asyncio.sleep(0.001)

        sender_task.cancel()
        receiver_task.cancel()

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default="ws://localhost:8000/ws")
    args = parser.parse_args()
    asyncio.run(run(args.server))
