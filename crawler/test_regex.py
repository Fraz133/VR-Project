import re
import json

with open("playwright_debug_text.txt", encoding="utf-8") as f:
    page_text = f.read()

urls = re.findall(r'https?://[^\s<>"]+', page_text)
print("Regex URLs:", urls)

with open("test_output.json", encoding="utf-8") as f:
    out = json.load(f)
print("Skills in output:", len(out.get("skills", [])))
print("Errors in output:", out.get("errors"))
