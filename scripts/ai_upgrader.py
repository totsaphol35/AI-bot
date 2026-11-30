import os
import sys
import time
import py_compile
import requests

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_USER_ID = os.getenv("LINE_USER_ID", "")
ISSUE_TITLE = os.getenv("ISSUE_TITLE", "")
ISSUE_BODY = os.getenv("ISSUE_BODY", "")
ISSUE_NUM = os.getenv("ISSUE_NUM", "0")
TARGET_FILE = "app.py"

def notify_line(message):
    """ส่งแจ้งเตือนเข้า LINE ทันทีเมื่อเกิดปัญหาหรือสถานะสำคัญ"""
    if not LINE_CHANNEL_ACCESS_TOKEN or not LINE_USER_ID:
        print("Skip LINE notify: missing token or user_id")
        return
    try:
        headers = {
            "Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}",
            "Content-Type": "application/json"
        }
        payload = {
            "to": LINE_USER_ID,
            "messages": [{"type": "text", "text": message[:4900]}]
        }
        requests.post("https://api.line.me/v2/bot/message/push", json=payload, headers=headers, timeout=15)
    except Exception as e:
        print(f"LINE notify error: {e}")

if not GEMINI_API_KEY:
    err_msg = f"❌ อัปเกรด Issue #{ISSUE_NUM} ล้มเหลว\nสาเหตุ: ไม่พบ GEMINI_API_KEY ใน GitHub Secrets"
    print(err_msg)
    notify_line(err_msg)
    sys.exit(1)

with open(TARGET_FILE, "r", encoding="utf-8") as f:
    original_code = f.read()

def call_gemini(prompt_text, temp=0.15):
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {"temperature": temp}
    }
    models = ["gemini-3.8-flash"]
    try:
        m_res = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}", timeout=15)
        if m_res.ok:
            for m in m_res.json().get("models", []):
                m_name = m["name"].replace("models/", "")
                if "generateContent" in m.get("supportedGenerationMethods", []) and ("flash" in m_name or "pro" in m_name):
                    if m_name not in models:
                        models.append(m_name)
    except Exception:
        pass

    last_api_err = "Unknown API Error"
    for model_name in models[:4]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
        print(f"Trying model: {model_name}...")
        for attempt in range(1, 5):
            try:
                res = requests.post(url, json=payload, timeout=300)
                if res.ok:
                    return res.json()["candidates"][0]["content"]["parts"][0]["text"].strip(), None
                last_api_err = f"{model_name} HTTP {res.status_code}"
                if res.status_code in (429, 500, 503, 504) and attempt < 4:
                    time.sleep(attempt * 8)
                else:
                    break
            except Exception as e:
                last_api_err = f"{model_name} Exception: {e}"
                time.sleep(8)
    return None, last_api_err

def extract_summary_and_code(raw_text):
    if "===CODE_START===" in raw_text:
        summary_text, new_code = raw_text.split("===CODE_START===", 1)
        summary_text = summary_text.strip()
        new_code = new_code.strip()
    else:
        summary_text = "- จุดที่เปลี่ยน: อัปเดตโค้ดตามคำสั่ง\n- ส่วนอื่นที่กระทบ: ไม่มี\n- เหตุผล: ดำเนินการตาม Issue"
        new_code = raw_text

    ticks = chr(96) * 3
    if new_code.startswith(ticks):
        lines = new_code.splitlines()
        if lines[0].startswith(ticks):
            lines = lines[1:]
        if lines and lines[-1].startswith(ticks):
            lines = lines[:-1]
        new_code = "\n".join(lines)
    return summary_text, new_code

def validate_code(code_text, temp_file="app_test_compile.py"):
    """ตรวจสอบทั้ง Syntax และเช็คว่าไม่เผลอลบฟังก์ชันสำคัญทิ้ง"""
    with open(temp_file, "w", encoding="utf-8") as f:
        f.write(code_text)
    try:
        py_compile.compile(temp_file, doraise=True)
    except py_compile.PyCompileError as e:
        return False, f"Syntax Error: {e}"

    required_tokens = ["def handle_message", "def callback", "/upgrade", "/merge", "MODEL_VERSION"]
    missing = [t for t in required_tokens if t not in code_text]
    if missing:
        return False, f"QC Failed: โค้ดใหม่ลบส่วนสำคัญทิ้ง ({', '.join(missing)})"

    return True, "OK"

# กลยุทธ์ 3 ระดับ (เปลี่ยนแนวคิดใหม่ทุกรอบ ไม่ใช้วิธีเดิมซ้ำ)
strategies = [
    {
        "name": "รอบที่ 1: Direct Engineering",
        "temp": 0.1,
        "instruction": "แก้ไขโค้ดตามคำสั่งให้สมบูรณ์ โดยรักษาฟีเจอร์และคำสั่งเดิมทั้งหมดไว้"
    },
    {
        "name": "รอบที่ 2: Alternative Architecture (เปลี่ยนแนวคิดใหม่)",
        "temp": 0.3,
        "instruction": "แนวทางรอบก่อนหน้าล้มเหลว ห้ามใช้วิธีเขียนแบบเดิมเด็ดขาด ให้เปลี่ยนโครงสร้างหรือแยกฟังก์ชันช่วยใหม่ทั้งหมดเพื่อให้ทำงานได้ตามเป้าหมายอย่างเสถียร"
    },
    {
        "name": "รอบที่ 3: Minimal Safe Fallback (โครงสร้างเรียบง่ายปลอดภัยสูงสุด)",
        "temp": 0.1,
        "instruction": "2 แนวทางก่อนหน้าล้มเหลว ให้เปลี่ยนมาใช้แนวทางที่เรียบง่ายที่สุด (Minimal & Safe) ลดความซับซ้อนที่ไม่จำเป็น แต่ต้องทำงานตามคำสั่งได้จริงและผ่านการตรวจสอบ 100%"
    }
]

failed_history = []
success = False
final_error = ""

for idx, strat in enumerate(strategies, start=1):
    print(f"--- เริ่ม {strat['name']} ---")
    history_block = ""
    if failed_history:
        history_block = "\nประวัติความผิดพลาดของรอบก่อนหน้า (ห้ามทำซ้ำเด็ดขาด):\n" + "\n".join(failed_history) + "\n"

    prompt = (
        f"คุณคือทีม Senior IT Support & QC Engineer ผู้ดูแลระบบ Axion Quant Core\n"
        f"กลยุทธ์รอบนี้: {strat['name']}\n"
        f"แนวทางบังคับ: {strat['instruction']}\n"
        f"{history_block}\n"
        f"คำสั่งอัปเกรดจากเจ้าของระบบ (Issue #{ISSUE_NUM}):\n"
        f"หัวข้อ: {ISSUE_TITLE}\n"
        f"รายละเอียด: {ISSUE_BODY}\n\n"
        f"โค้ดต้นฉบับที่ทำงานได้ปกติของไฟล์ {TARGET_FILE}:\n"
        f"{original_code}\n\n"
        f"กฎเหล็ก:\n"
        f"1. ห้ามลบคำสั่งเดิม (/upgrade, /merge, /ping, /version, /scan, /dashboard ฯลฯ) ทิ้งเด็ดขาด\n"
        f"2. อัปเดตตัวแปร MODEL_VERSION ด้านบนสุดให้มีรหัสเวอร์ชันใหม่และอ้างอิง Issue #{ISSUE_NUM}\n"
        f"3. ตอบกลับตามรูปแบบด้านล่างนี้เป๊ะๆ เท่านั้น:\n"
        f"ส่วนที่ 1: สรุปภาษาไทยแบบกระชับ 3 หัวข้อ (จุดที่เปลี่ยน, ส่วนอื่นที่กระทบ, เหตุผล)\n"
        f"จากนั้นขึ้นบรรทัดใหม่แล้วพิมพ์คำว่า ===CODE_START===\n"
        f"ส่วนที่ 2: โค้ด Python ฉบับเต็ม ห้ามใส่เครื่องหมาย Markdown code block ครอบ\n"
    )

    raw_text, api_err = call_gemini(prompt, temp=strat["temp"])
    if not raw_text:
        final_error = f"เชื่อมต่อ AI ไม่สำเร็จ ({api_err})"
        failed_history.append(f"- {strat['name']}: {final_error}")
        continue

    summary_text, new_code = extract_summary_and_code(raw_text)
    is_valid, val_msg = validate_code(new_code)

    if is_valid:
        os.replace("app_test_compile.py", TARGET_FILE)
        with open("upgrade_summary.txt", "w", encoding="utf-8") as sf:
            sf.write(f"[ผ่านด้วย {strat['name']}]\n{summary_text}")
        print(f"QC & Syntax check passed on {strat['name']}!")
        success = True
        break
    else:
        final_error = val_msg
        print(f"{strat['name']} ล้มเหลว: {val_msg}")
        failed_history.append(f"- {strat['name']}: ล้มเหลวเพราะ {val_msg}")
        if os.path.exists("app_test_compile.py"):
            os.remove("app_test_compile.py")

if not success:
    # Rollback คืนค่าเดิมทันที และแจ้งเตือนเข้า LINE
    with open(TARGET_FILE, "w", encoding="utf-8") as f:
        f.write(original_code)
    fail_report = (
        f"❌ อัปเกรด Issue #{ISSUE_NUM} ไม่สำเร็จ (ลองเปลี่ยนแนวคิด 3 รอบแล้ว)\n"
        f"ระบบได้ Rollback คืนโค้ดเดิมเพื่อความปลอดภัยแล้ว\n\n"
        f"สรุปสาเหตุ:\n" + "\n".join(failed_history)
    )
    print(fail_report)
    notify_line(fail_report)
    sys.exit(1)
