import cv2
import requests
import threading
import base64
import time
import uuid

# URL to Mohsin's server
SERVER_URL = "http://localhost:8000/match"

state = {
    "status": "Idle. Press SPACE to scan face.",
    "data": None,
    "is_scanning": False,
    "scan_start_time": 0
}

def call_server_pipeline(frame, req_id):
    global state
    
    # Encode frame to base64
    _, buffer = cv2.imencode('.jpg', frame)
    img_b64 = base64.b64encode(buffer).decode('utf-8')
    
    payload = {
        "request_id": req_id,
        "timestamp": int(time.time() * 1000),
        "image": img_b64,
        "bbox": {}
    }
    
    try:
        # This will block for 5-15 seconds while Fraz's code crawls and AI summarizes
        resp = requests.post(SERVER_URL, json=payload)
        
        if resp.status_code == 200:
            result = resp.json()
            if result.get("matched"):
                state["status"] = f"Success! Took {round(time.time() - state['scan_start_time'], 1)}s"
                state["data"] = result
            else:
                state["status"] = "No match found in database."
                state["data"] = None
        else:
            state["status"] = f"Server Error: {resp.status_code}"
    except Exception as e:
        state["status"] = f"Connection error. Is server running? ({e})"
    finally:
        state["is_scanning"] = False

def wrap_text(text, max_chars=60):
    """Simple text wrapper to fit AI summary on the screen."""
    if not text: return []
    words = text.split(' ')
    lines, current =[], ""
    for word in words:
        if len(current) + len(word) > max_chars:
            lines.append(current)
            current = word + " "
        else:
            current += word + " "
    lines.append(current)
    return lines

def main():
    print("Starting VR Simulator... Press SPACE to scan, Q to quit.")
    cap = cv2.VideoCapture(0)
    
    while True:
        ret, frame = cap.read()
        if not ret: break
        
        overlay = frame.copy()
        
        # 1. Draw Status Bar
        if state["is_scanning"]:
            elapsed = int(time.time() - state["scan_start_time"])
            display_status = f"Matching & Crawling LinkedIn... ({elapsed}s elapsed)"
        else:
            display_status = state["status"]
            
        cv2.rectangle(overlay, (0, 0), (640, 40), (0, 0, 0), -1)
        cv2.putText(overlay, display_status, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
        
        # 2. Draw Enriched Data Overlay if a match was returned
        data = state["data"]
        if data and not state["is_scanning"]:
            # Dark transparent background box for AR UI
            cv2.rectangle(overlay, (10, 50), (630, 400), (20, 20, 20), -1)
            
            y_offset = 80
            cv2.putText(overlay, f"NAME: {data.get('name')} (Conf: {data.get('confidence'):.2f})", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            
            y_offset += 30
            cv2.putText(overlay, f"EDU:  {data.get('degree')}", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            
            y_offset += 30
            skills = ", ".join(data.get("skills", [])[:4])
            cv2.putText(overlay, f"SKILLS: {skills}", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            
            if data.get('github_url'):
                y_offset += 30
                cv2.putText(overlay, f"GITHUB: {data.get('github_url')}", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 200, 100), 1)

            y_offset += 40
            cv2.putText(overlay, "AI SUMMARY:", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)
            y_offset += 25
            
            summary_lines = wrap_text(data.get("summary", "No summary generated."))
            for line in summary_lines:
                cv2.putText(overlay, line, (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
                y_offset += 20
        
        # Blend overlay for AR glass effect
        alpha = 0.8
        cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)
        cv2.imshow("Meta Quest 3S - Simulator", frame)
        
        key = cv2.waitKey(1)
        if key == ord('q'): 
            break
        elif key == ord(' '):
            if not state["is_scanning"]:
                state["is_scanning"] = True
                state["data"] = None
                state["scan_start_time"] = time.time()
                # Spawn background thread to hit the API without freezing webcam
                threading.Thread(target=call_server_pipeline, args=(frame.copy(), str(uuid.uuid4()))).start()

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()