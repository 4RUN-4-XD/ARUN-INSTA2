from flask import Flask, request, render_template, jsonify, url_for, session, redirect
import re, json, random
from instagrapi import Client
from werkzeug.utils import secure_filename
import os
import time
import threading
import uuid
 
app = Flask(__name__)
app.secret_key = "arun-cookies-secret-2026"
UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'txt'}
 
jobs = {}
jobs_lock = threading.Lock()
stop_flags = {}
 
def parse_cookies(raw):
    cookies = {}
    if not raw:
        return cookies
    raw = raw.strip()
    if raw.startswith("[") or raw.startswith("{"):
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                for c in data:
                    if isinstance(c, dict) and "name" in c and "value" in c:
                        cookies[c["name"]] = str(c["value"])
                if "sessionid" in cookies:
                    return cookies
        except:
            pass
    for part in re.split(r'[;\n]', raw):
        part = part.strip()
        if not part or part.startswith("#"):
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip().split()[-1]
            v = v.strip().strip('"').strip("'")
            if k and v and k not in ["Domain", "Path", "Expires", "HttpOnly", "Secure", "SameSite"]:
                cookies[k] = v
    return cookies
 
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def send_universal(cl, msg, target_mode, target_id, target_thread):
    if target_mode == "web_uid":
        # ✅ THIK KIYA - thread_v2_id hata diya, ye version usko samajhta hi nahi
        # Ab sirf thread_ids se bhejega - Koi bhi UID ho, Group / DM / Web / Direct
        return cl.direct_send(msg, thread_ids=[target_id])
    elif target_mode == "username":
        return cl.direct_send(msg, [target_id])
    elif target_mode == "group":
        if target_thread:
            return cl.direct_send(msg, thread_ids=[target_thread.id])
        return cl.direct_send(msg, [target_id])
    return cl.direct_send(msg, [target_id])

def find_group_by_name(cl, group_name):
    try:
        threads = cl.direct_threads(amount=30)
        for t in threads:
            if t.title and t.title.strip().lower() == group_name.strip().lower():
                return t
        for t in threads:
            if t.title and group_name.strip().lower() in t.title.strip().lower():
                return t
    except Exception:
        pass
    return None

def keep_alive(clients, job_id):
    while not stop_flags.get(job_id):
        time.sleep(120)
        if stop_flags.get(job_id):
            break
        for cl, username in clients:
            try:
                cl.account_info()
            except Exception:
                pass
 
def send_messages_from_file(job_id, cookies_list, recipient, message_file, interval, haters_name):
    with jobs_lock:
        jobs[job_id]['status'] = 'running'
        jobs[job_id]['progress'] = 0
        jobs[job_id]['message'] = 'Safe Login shuru...'
    # ✅ SIRF LOGIN SAFE KIYA HAI - Msg wala sab purana hi hai
    clients = []
    for idx, cookies_raw in enumerate(cookies_list):
        try:
            cookies = parse_cookies(cookies_raw)
            if "sessionid" not in cookies:
                continue
            cl = Client()
            # ✅ SAME DEVICE HAR ID KE LIYE - Device badla to Hack lagega, isliye same rakha
            cl.set_settings({
                "cookies": cookies,
                "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
                "country": "IN",
                "country_code": 91,
                "locale": "en_IN",
                "timezone_offset": 19800
            })
            # ✅ EK SAATH LOGIN NAHI - Pehli ke baad har ID se pehle 5-9 sec rukenge
            if idx > 0:
                wait = random.randint(5, 9)
                with jobs_lock:
                    jobs[job_id]['message'] = f"Safe Login - {idx+1}vi ID ke liye {wait} sec ruk rahe hai, taaki Hack na lage..."
                time.sleep(wait)
            cl.login_by_sessionid(cookies["sessionid"])
            info = cl.account_info()
            clients.append((cl, info.username))
            with jobs_lock:
                jobs[job_id]['message'] = f'{len(clients)} ID Safe Login ho gayi: ' + ', '.join([u for _, u in clients])
            # ✅ Login ke baad 2 sec rukenge - Turant Msg nahi, Human jaisa
            time.sleep(2)
        except Exception as e:
            # ✅ Ek ID fail ho to dusri rukegi nahi, chalu rahegi
            with jobs_lock:
                jobs[job_id]['message'] = f"Ek ID Login nahi hui, aage wali try kar rahe hai..."
            time.sleep(3)
            continue
    if not clients:
        with jobs_lock:
            jobs[job_id]['status'] = 'error'
            jobs[job_id]['message'] = 'Koi bhi ID Login nahi hui! Cookies File check karo - Nayi Cookies daalo.'
        return
    with jobs_lock:
        jobs[job_id]['message'] = f'{len(clients)} ID Login ho gayi: ' + ', '.join([u for _, u in clients])
 
    keep_thread = threading.Thread(target=keep_alive, args=(clients, job_id), daemon=True)
    keep_thread.start()
 
    clean_recipient = recipient.strip()
    if "direct/t/" in clean_recipient:
        clean_recipient = clean_recipient.split("direct/t/")[-1].split("/")[0].split("?")[0].strip()
    clean_digits = clean_recipient.replace("_", "").replace("-", "")
    target_mode = ""
    target_id = None
    target_thread = None
 
    if clean_digits.isdigit():
        target_mode = "web_uid"
        target_id = int(clean_digits)
        with jobs_lock:
            jobs[job_id]['message'] = f"UID mili: {clean_recipient} - Seedha isi se bhej rahe hai..."
    else:
        try:
            target_mode = "username"
            target_id = clients[0][0].user_id_from_username(clean_recipient)
            with jobs_lock:
                jobs[job_id]['message'] = f"Username mil gaya: {clean_recipient}"
        except Exception:
            target_thread = find_group_by_name(clients[0][0], clean_recipient)
            if target_thread:
                target_mode = "group"
                target_id = target_thread.id
                with jobs_lock:
                    jobs[job_id]['message'] = f"Group mil gaya: {target_thread.title}"
            else:
                with jobs_lock:
                    jobs[job_id]['status'] = 'error'
                    jobs[job_id]['message'] = 'Recipient nahi mila! Username / Group Name / UID check karo.'
                return
 
    with open(message_file, 'r', encoding='utf-8') as f:
        messages = [line.strip() for line in f.readlines() if line.strip()]
    total = len(messages)
    if total == 0:
        with jobs_lock:
            jobs[job_id]['status'] = 'error'
            jobs[job_id]['message'] = 'Message file khali hai!'
        return
    count = 0
    # ✅ MSG WALA SAB PURANA HI HAI - KUCH NAHI BADLA
    while True:
        if stop_flags.get(job_id):
            with jobs_lock:
                jobs[job_id]['status'] = 'stopped'
                jobs[job_id]['message'] = f'Stopped by user after {count} messages.'
            break
        for message in messages:
            if stop_flags.get(job_id):
                break
            # ✅ ROUND ROBIN - Har msg ke liye alag ID, ek ke baad ek - PURANA HI
            cl, username = clients[count % len(clients)]
            formatted_message = f"{haters_name} {message}".strip()
            count += 1
            try:
                send_universal(cl, formatted_message, target_mode, target_id, target_thread)
                with jobs_lock:
                    jobs[job_id]['message'] = f"Sent ({count}) by @{username} - {formatted_message[:40]}"
                    jobs[job_id]['progress'] = 100 if total == 1 else int(((count - 1) % total + 1) / total * 100)
            except Exception as e:
                with jobs_lock:
                    jobs[job_id]['message'] = f"Failed ({count}) by @{username}: {e}"
            # ✅ INTERVAL BILKUL WAHI - Jitna tu Panel pe rakhega, utna hi - Koi random nahi
            time.sleep(interval)
        if total > 1 and len(clients) == 1:
            break
        if total > 1 and len(clients) > 1:
            continue
    if not stop_flags.get(job_id):
        with jobs_lock:
            jobs[job_id]['status'] = 'done'
            jobs[job_id]['message'] = 'All messages processed.'
            jobs[job_id]['progress'] = 100
 
@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        recipient = request.form.get("recipient", "").strip()
        interval = int(request.form.get("interval", 8))
        haters_name = request.form.get("haters_name", "").strip()
        if not recipient:
            return render_template("index.html", error="Recipient daalo - Username / Group Name / Thread UID")
        if "cookies_file" not in request.files or "message_file" not in request.files:
            return render_template("index.html", error="Dono file daalo - Cookies File + Message File")
        cookies_file = request.files["cookies_file"]
        msg_file = request.files["message_file"]
        if cookies_file.filename == "" or msg_file.filename == "":
            return render_template("index.html", error="Dono file select karo!")
        if not allowed_file(cookies_file.filename) or not allowed_file(msg_file.filename):
            return render_template("index.html", error="Only .txt files allowed!")
        try:
            cookies_text = cookies_file.read().decode('utf-8')
        except:
            return render_template("index.html", error="Cookies File UTF-8 me honi chahiye!")
        cookies_list = [line.strip() for line in cookies_text.splitlines() if line.strip() and "sessionid" in line]
        if not cookies_list:
            return render_template("index.html", error="Cookies File me sessionid nahi mila! 1 line me 1 ID ki cookies daalo.")
        filename = secure_filename(msg_file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        msg_file.save(file_path)
        job_id = str(uuid.uuid4())
        with jobs_lock:
            jobs[job_id] = {'status': 'queued', 'message': 'Job queued.', 'progress': 0}
        stop_flags[job_id] = False
        thread = threading.Thread(target=send_messages_from_file, args=(job_id, cookies_list, recipient, file_path, interval, haters_name), daemon=True)
        thread.start()
        status_url = url_for('job_status', job_id=job_id, _external=True)
        return render_template("index.html", job_id=job_id, status_url=status_url, message=f"Job started with {len(cookies_list)} IDs. Poll the status URL for updates.")
    return render_template("index.html")
 
@app.route("/status/<job_id>", methods=["GET"])
def job_status(job_id):
    with jobs_lock:
        info = jobs.get(job_id)
        if not info:
            return jsonify({"error": "job not found"}), 404
        return jsonify(info)
 
@app.route("/stop/<job_id>", methods=["GET", "POST"])
def stop_job(job_id):
    stop_flags[job_id] = True
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id]['status'] = 'stopped'
            jobs[job_id]['message'] = 'Stopped by user.'
    return redirect("/")
 
@app.route("/login", methods=["POST"])
def login():
    return redirect("/")
 
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")
 
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 9000))
    app.run(debug=False, host="0.0.0.0", port=port)
