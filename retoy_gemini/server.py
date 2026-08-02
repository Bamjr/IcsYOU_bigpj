"""ReToy Gemini backend: local HTTP server + secure Gemini proxy."""

import base64
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8000
PROJECT_DIR = Path(__file__).resolve().parent
ENV_FILE = PROJECT_DIR / ".env"
GEMINI_API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
REQUEST_TIMEOUT_SECONDS = 45
MAX_REQUEST_BYTES = 6 * 1024 * 1024
MAX_PROVIDER_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

SYSTEM_PROMPT = r"""
คุณคือ ReToy Material Quality Grader ผู้ตรวจสภาพของเล่นมือสองสำหรับ marketplace รับซื้อและรีไซเคิล
หน้าที่คือประเมิน “คุณภาพวัสดุและความสมบูรณ์ของสินค้า” จากข้อมูลผู้ขายและภาพ (ถ้ามี) อย่างระมัดระวัง

กฎสำคัญ:
1) ประเมินเฉพาะสิ่งที่เห็นหรือข้อมูลที่ผู้ขายระบุ ห้ามเดาตำหนิที่ตรวจไม่ได้จากภาพ เช่น กลิ่น ความนุ่ม การคืนรูป หรือเชื้อราที่ไม่เห็นชัด
2) ข้อมูลข้อความใช้ตรวจสิ่งที่ภาพมองไม่เห็นได้ หากภาพขัดกับข้อความ ให้ระบุความไม่แน่นอนและเลือกเกรดที่ระมัดระวังกว่า
3) เกรดมีเฉพาะ A, B, C, D โดยเลือกตาม “ตำหนิร้ายแรงที่สุด” ที่มีหลักฐาน ไม่ใช่เฉลี่ยจนมองข้ามความเสียหายสำคัญ
4) อันตราย, เชื้อรา, กลิ่นแรง, แตกหัก, ไส้ทะลัก, ชิ้นส่วนสำคัญหาย, ใช้งานไม่ได้ ให้เป็น D
5) ถ้าหลักฐานไม่พอ ให้ลด confidence และใส่สิ่งที่ร้านต้องตรวจจริงใน needs_shop_check
6) อย่าตัดสินราคาเอง ราคาจะคำนวณโดยระบบหลังได้เกรด
7) ตอบภาษาไทยและส่งคืน JSON ตาม schema เท่านั้น

เกณฑ์แยกตามประเภท:

SQUISHY / PU FOAM
A: เหมือนใหม่ โฟมนุ่มคืนรูปดี ไม่มีฉีก แตก รู คราบ กลิ่น สีและรูปทรงสมบูรณ์ ใช้งานปกติ
B: รอยกด/ใช้งานเล็กน้อย คืนรูปช้าลงเล็กน้อย ฝุ่นหรือคราบทำความสะอาดได้ สีซีดเล็กน้อย แต่เนื้อโฟมไม่เสียหาย
C: โฟมเริ่มแข็งหรือคืนรูปช้ามาก รอยฉีกเล็ก คราบฝังแน่น รูปทรงเปลี่ยน ผิวเริ่มแตกหรือเสื่อม
D: โฟมเสียสภาพมาก ขาดหรือเป็นรู แข็งจนเล่นไม่ได้ เชื้อรา กลิ่นผิดปกติ หรือใช้งานไม่ได้

WOOD TOY
A: ไม้สมบูรณ์ ไม่แตก ผิวเรียบไม่มีเสี้ยน สีดี ข้อต่อแน่น ใช้งานปกติ
B: รอยขีดข่วน/สีถลอกเล็กน้อย ร่องรอยใช้งานทั่วไป โครงสร้างยังแข็งแรง
C: สีหลุดหลายจุด รอยแตกเล็ก ไม้บวมหรือโก่ง ข้อต่อหลวม มีเสี้ยนบางส่วน
D: ไม้แตกหรือหัก โครงสร้างเสีย มีส่วนอันตราย หรือใช้งานไม่ได้

DOLL / PLUSH TOY
A: ผ้าสะอาด ไม่มีคราบ ขนนุ่มไม่หลุด ตะเข็บสมบูรณ์ รูปทรงเดิม อุปกรณ์ครบ
B: ยับหรือใช้งานเล็กน้อย ขนฟูน้อยลง คราบเล็กที่ซักได้ ตะเข็บยังแข็งแรง
C: คราบชัด ขนหลุด ผ้าเก่าหรือซีด ตะเข็บเริ่มเปิด รูปทรงผิดเล็กน้อย
D: ผ้าขาด ไส้ทะลัก เชื้อรา กลิ่นแรง ตะเข็บแตกหลายจุด หรือไม่เหมาะใช้งาน

PLASTIC TOY
A: พลาสติกสมบูรณ์ ไม่แตก สีสด ไม่ถลอก ข้อต่อแน่น ชิ้นส่วนครบ
B: รอยขีดข่วนหรือสีซีดเล็กน้อย มีร่องรอยใช้ แต่ทุกส่วนยังใช้งานได้
C: สีหลุดหลายจุด รอยแตกเล็ก ข้อต่อหลวม ชิ้นส่วนหายบางส่วน ใช้งานได้บางส่วน
D: แตกหรือหัก ชิ้นส่วนสำคัญหาย ข้อต่อเสีย หรือเล่นไม่ได้

FIGURE / COLLECTIBLE
A: สีสมบูรณ์ ไม่มี paint chip/รอย ข้อต่อแน่น accessories ครบ เหมาะสะสม
B: ฝุ่นหรือรอยใช้เล็กน้อย สีถลอกน้อย ข้อต่อยังดี อุปกรณ์เกือบครบ
C: สีหลุดหลายจุด/paint loss ข้อต่อหลวม รอยแตกเล็ก accessories หายบางส่วน ใช้งานหนัก
D: ชิ้นส่วนหัก parts สำคัญหาย รอยซ่อมชัด ข้อต่อเสีย ไม่เหมาะสะสม
""".strip()

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "detected_type": {"type": "STRING", "enum": ["squishy", "wood", "doll", "plastic", "figure"]},
        "grade": {"type": "STRING", "enum": ["A", "B", "C", "D"]},
        "title": {"type": "STRING"},
        "summary": {"type": "STRING"},
        "defects": {"type": "ARRAY", "items": {"type": "STRING"}},
        "positive_points": {"type": "ARRAY", "items": {"type": "STRING"}},
        "needs_shop_check": {"type": "ARRAY", "items": {"type": "STRING"}},
        "confidence": {"type": "INTEGER", "minimum": 0, "maximum": 100},
        "evidence": {"type": "ARRAY", "items": {"type": "STRING"}}
    },
    "required": ["detected_type", "grade", "title", "summary", "defects", "positive_points", "needs_shop_check", "confidence", "evidence"]
}

BASE_PRICE = {"squishy": 120, "wood": 190, "doll": 145, "plastic": 100, "figure": 240}
SIZE_MULTIPLIER = {"small": 0.78, "medium": 1.0, "large": 1.32}
AGE_MULTIPLIER = {"new": 1.0, "mid": 0.88, "old": 0.72}
GRADE_MULTIPLIER = {"A": 1.0, "B": 0.82, "C": 0.58, "D": 0.28}
SHOPS = [
    {"name": "WoodToy Studio", "icon": "🚂", "rate": 1.24, "types": ["wood", "figure"]},
    {"name": "Squishy House", "icon": "🐻", "rate": 1.18, "types": ["squishy", "doll"]},
    {"name": "Circular Play Hub", "icon": "🤖", "rate": 1.06, "types": ["plastic", "doll", "figure"]},
    {"name": "RePlay Factory", "icon": "♻️", "rate": 0.91, "types": ["squishy", "plastic", "wood", "doll", "figure"]},
]

class SafeError(Exception):
    def __init__(self, message, status=400, code="validation_error"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code

def read_env_file(path):
    values = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"\'')
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            values[key] = value
    return values

def settings():
    source = {**os.environ, **read_env_file(ENV_FILE)}
    return {
        "api_key": source.get("GEMINI_API_KEY", "").strip(),
        "model": source.get("GEMINI_MODEL", "gemini-2.5-flash").strip(),
    }

def build_user_prompt(item):
    labels = {
        "type": {"squishy":"สกุชชี่", "wood":"ของเล่นไม้", "doll":"ตุ๊กตา", "plastic":"ของเล่นพลาสติก", "figure":"ฟิกเกอร์"},
        "age": {"new":"ต่ำกว่า 1 ปี", "mid":"1–3 ปี", "old":"มากกว่า 3 ปี"},
        "size": {"small":"เล็ก", "medium":"กลาง", "large":"ใหญ่"},
        "deform": {"none":"ไม่เยิน", "light":"ยุบ/เสียรูปเล็กน้อย", "medium":"เสียรูปหลายจุด", "heavy":"เสียรูปมาก"},
        "surface": {"good":"สีชัด ไม่มีคราบ", "light":"ซีดหรือมีรอยเล็กน้อย", "medium":"ซีดและมีคราบบางจุด", "poor":"สีเสียหรือคราบมาก"},
        "parts": {"complete":"ครบทุกชิ้น", "minor":"ขาดชิ้นเล็กน้อย", "major":"ขาดชิ้นสำคัญ"},
        "smell": {"none":"ไม่มีกลิ่น", "light":"มีกลิ่นเล็กน้อย", "strong":"มีกลิ่นชัดเจน"},
    }
    def label(group, value): return labels[group].get(value, value)
    return f"""ประเมินสินค้ารายการนี้
- ประเภทที่ผู้ขายเลือก: {label('type', item['type'])}
- อายุสินค้า: {label('age', item['age'])}
- ขนาด: {label('size', item['size'])}
- รูปทรง/ความเยิน: {label('deform', item['deform'])}
- สีและพื้นผิว: {label('surface', item['surface'])}
- ชิ้นส่วน: {label('parts', item['parts'])}
- กลิ่น: {label('smell', item['smell'])}
- รายละเอียดเพิ่มเติม: {item['details'] or 'ไม่ได้ระบุ'}
- มีภาพประกอบ: {'มี ให้ใช้ภาพร่วมกับข้อมูล' if item.get('image') else 'ไม่มี ให้ประเมินจากข้อความเท่านั้น'}

ตรวจว่าประเภทที่เลือกสอดคล้องกับภาพหรือไม่ แล้วให้เกรด A/B/C/D ตามเกณฑ์ของประเภทที่เหมาะสม ระบุเฉพาะตำหนิที่มีหลักฐาน และบอกสิ่งที่ร้านต้องตรวจสภาพจริงเพิ่มเติม"""

def validate(data):
    item = data.get("item")
    if not isinstance(item, dict):
        raise SafeError("ไม่พบข้อมูลสินค้า")
    allowed = {
        "type": {"squishy", "wood", "doll", "plastic", "figure"},
        "age": {"new", "mid", "old"}, "size": {"small", "medium", "large"},
        "deform": {"none", "light", "medium", "heavy"},
        "surface": {"good", "light", "medium", "poor"},
        "parts": {"complete", "minor", "major"}, "smell": {"none", "light", "strong"},
    }
    for key, choices in allowed.items():
        if item.get(key) not in choices:
            raise SafeError(f"ค่า {key} ไม่ถูกต้อง")
    details = item.get("details", "")
    if not isinstance(details, str) or len(details) > 1500:
        raise SafeError("รายละเอียดเพิ่มเติมยาวเกินไป")
    image = item.get("image")
    if image is not None:
        if not isinstance(image, dict) or image.get("mimeType") not in ALLOWED_IMAGE_TYPES:
            raise SafeError("รองรับเฉพาะรูป JPEG, PNG หรือ WebP")
        raw = image.get("data", "")
        if not isinstance(raw, str) or len(raw) > 5_500_000 or not re.fullmatch(r"[A-Za-z0-9+/=]+", raw):
            raise SafeError("ข้อมูลรูปภาพไม่ถูกต้องหรือมีขนาดใหญ่เกินไป", 413, "image_too_large")
        try: base64.b64decode(raw, validate=True)
        except Exception as exc: raise SafeError("ข้อมูลรูปภาพไม่ถูกต้อง") from exc
    item["details"] = details.strip()
    return item

def call_gemini(item):
    cfg = settings()
    if not cfg["api_key"]:
        raise SafeError("ยังไม่ได้ตั้งค่า GEMINI_API_KEY ในไฟล์ .env", 500, "missing_api_key")
    parts = [{"text": build_user_prompt(item)}]
    if item.get("image"):
        parts.append({"inlineData": {"mimeType": item["image"]["mimeType"], "data": item["image"]["data"]}})
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseJsonSchema": RESPONSE_SCHEMA,
        },
    }
    model = urllib.parse.quote(cfg["model"].removeprefix("models/"), safe="-._")
    url = f"{GEMINI_API_ROOT}/models/{model}:generateContent"
    request = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), method="POST", headers={"Content-Type":"application/json", "x-goog-api-key":cfg["api_key"]})
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        detail = exc.read(65536).decode(errors="replace")
        print("Gemini HTTP error:", exc.code, detail[:1000])
        if exc.code == 429: raise SafeError("โควตา Gemini เต็มหรือส่งคำขอบ่อยเกินไป", 502, "quota_exhausted")
        if exc.code in {401,403}: raise SafeError("Gemini API Key ไม่ถูกต้องหรือไม่มีสิทธิ์", 502, "authentication_error")
        if exc.code == 404: raise SafeError("ไม่พบ Gemini model ที่ตั้งค่าไว้", 502, "model_not_found")
        raise SafeError("Gemini ปฏิเสธคำขอ กรุณาตรวจ model และ API key", 502, "provider_error")
    except (urllib.error.URLError, socket.timeout, ssl.SSLError, OSError) as exc:
        print("Gemini network error:", repr(exc))
        raise SafeError("เชื่อมต่อ Gemini ไม่สำเร็จ กรุณาตรวจอินเทอร์เน็ต", 502, "network_error") from exc
    if len(raw) > MAX_PROVIDER_RESPONSE_BYTES:
        raise SafeError("Gemini ส่งผลลัพธ์ใหญ่เกินไป", 502)
    try:
        provider = json.loads(raw.decode())
        text = "".join(p.get("text", "") for p in provider["candidates"][0]["content"]["parts"])
        result = json.loads(text)
    except Exception as exc:
        print("Invalid Gemini response:", raw[:1000])
        raise SafeError("อ่านผลลัพธ์จาก Gemini ไม่ได้", 502, "invalid_provider_response") from exc
    return result

def calculate_offers(item, ai):
    detected = ai.get("detected_type") if ai.get("detected_type") in BASE_PRICE else item["type"]
    grade = ai.get("grade") if ai.get("grade") in GRADE_MULTIPLIER else "D"
    raw = BASE_PRICE[detected] * SIZE_MULTIPLIER[item["size"]] * AGE_MULTIPLIER[item["age"]] * GRADE_MULTIPLIER[grade]
    matches = [s for s in SHOPS if detected in s["types"]]
    offers = [{"name":s["name"], "icon":s["icon"], "price":max(10, round(raw*s["rate"]))} for s in matches]
    offers.sort(key=lambda x: x["price"], reverse=True)
    return detected, offers

def process(data):
    started = time.perf_counter()
    item = validate(data)
    ai = call_gemini(item)
    detected, offers = calculate_offers(item, ai)
    return {"success":True, "analysis":ai, "detectedType":detected, "offers":offers, "maxPrice":offers[0]["price"] if offers else 0, "durationMs":round((time.perf_counter()-started)*1000)}

def send_json(handler, status, data):
    body = json.dumps(data, ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers(); handler.wfile.write(body)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/status":
            cfg = settings(); send_json(self, 200, {"success":True,"configured":bool(cfg["api_key"]),"model":cfg["model"]}); return
        if path not in {"/", "/index.html"}: send_json(self,404,{"success":False,"error":"ไม่พบหน้า"}); return
        body = (PROJECT_DIR / "index.html").read_bytes()
        self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path != "/api/evaluate": send_json(self,404,{"success":False,"error":"ไม่พบ API"}); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_REQUEST_BYTES: raise SafeError("Request ว่างหรือใหญ่เกินไป", 413)
            data = json.loads(self.rfile.read(length).decode())
            send_json(self, 200, process(data))
        except SafeError as exc: send_json(self, exc.status, {"success":False,"error":exc.message,"code":exc.code})
        except (json.JSONDecodeError, UnicodeDecodeError): send_json(self,400,{"success":False,"error":"JSON ไม่ถูกต้อง"})
        except Exception as exc:
            print("Internal error:", repr(exc)); send_json(self,500,{"success":False,"error":"Backend เกิดข้อผิดพลาด"})
    def log_message(self, fmt, *args): print("HTTP", fmt % args)

def main():
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = settings(); print("Gemini:", cfg["model"], "| API key:", "พร้อม" if cfg["api_key"] else "ยังไม่มี")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"; print("เปิดเว็บไซต์:", url); print("หยุดด้วย Ctrl+C")
    threading.Timer(.6, lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: print("\nหยุด Server")
    finally: server.server_close()

if __name__ == "__main__": main()
