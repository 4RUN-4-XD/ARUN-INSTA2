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
# ✅ LAST CONFIG - Back karke Panel pe jayega to Files wahi rahengi
LAST_CONFIG = {"recipient": "", "haters_name": "", "interval": 8, "cookies_file": "", "message_file": "", "recipient_display": ""}
# ✅ LOGGED IN CLIENTS - STOP pe Logout nahi honge, Login hi rahenge
PERSISTENT_CLIENTS = []
PERSISTENT_COOKIES_HASH = ""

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
        # ✅ thread_v2_id hata diya - Ye version usko samajhta hi nahi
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
    global PERSISTENT_CLIENTS, PERSISTENT_COOKIES_HASH
    with jobs_lock:
        jobs[job_id]['status'] = 'running'
        jobs[job_id]['progress'] = 0
        jobs[job_id]['message'] = 'Safe Login shuru...'
    # ✅ AGAR PEHLE SE LOGIN HAI AUR COOKIES WAHI HAI TO DOBARA LOGIN NAHI - STOP ke baad bhi Login rahenge
    cookies_hash = str(hash(tuple(cookies_list)))
    if PERSISTENT_CLIENTS and PERSISTENT_COOKIES_HASH == cookies_hash:
        clients = PERSISTENT_CLIENTS
        with jobs_lock:
            jobs[job_id]['message'] = f'Pehle se Login hai {len(clients)} ID - Dobara Login nahi kar rahe, Seedha bhej rahe hai... IDs Login hai ✅'
    else:
        clients = []
        for idx, cookies_raw in enumerate(cookies_list):
            try:
                cookies = parse_cookies(cookies_raw)
                if "sessionid" not in cookies:
                    continue
                cl = Client()
                cl.set_settings({
                    "cookies": cookies,
                    "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
                    "country": "IN", "country_code": 91, "locale": "en_IN", "timezone_offset": 19800
                })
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
                time.sleep(2)
            except Exception:
                with jobs_lock:
                    jobs[job_id]['message'] = f"Ek ID Login nahi hui, aage wali try kar rahe hai..."
                time.sleep(3)
                continue
        PERSISTENT_CLIENTS = clients
        PERSISTENT_COOKIES_HASH = cookies_hash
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
    recipient_display = clean_recipient
    if clean_digits.isdigit():
        target_mode = "web_uid"
        target_id = int(clean_digits)
        # ✅ KISKE PAAS JA RAHA HAI - Naam nikalne ki koshish
        try:
            threads = clients[0][0].direct_threads(amount=30)
            for t in threads:
                if str(getattr(t, 'id', '')) == str(target_id) or str(getattr(t, 'v2_id', '')) == str(target_id):
                    recipient_display = (t.title if t.title else f"UID {target_id}") + " - Group / DM"
                    target_thread = t
                    break
            else:
                recipient_display = f"UID {target_id} - DM / Group"
        except Exception:
            recipient_display = f"UID {target_id} - DM / Group"
        LAST_CONFIG["recipient_display"] = recipient_display
        with jobs_lock:
            jobs[job_id]['message'] = f"UID mili: {clean_recipient} - Bhej rahe hai: {recipient_display}"
            jobs[job_id]['recipient_display'] = recipient_display
    else:
        try:
            target_mode = "username"
            target_id = clients[0][0].user_id_from_username(clean_recipient)
            recipient_display = f"@{clean_recipient} - DM"
            LAST_CONFIG["recipient_display"] = recipient_display
            with jobs_lock:
                jobs[job_id]['message'] = f"Username mil gaya: {clean_recipient}"
                jobs[job_id]['recipient_display'] = recipient_display
        except Exception:
            target_thread = find_group_by_name(clients[0][0], clean_recipient)
            if target_thread:
                target_mode = "group"
                target_id = target_thread.id
                recipient_display = f"{target_thread.title} - Group"
                LAST_CONFIG["recipient_display"] = recipient_display
                with jobs_lock:
                    jobs[job_id]['message'] = f"Group mil gaya: {target_thread.title}"
                    jobs[job_id]['recipient_display'] = recipient_display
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
    while True:
        if stop_flags.get(job_id):
            with jobs_lock:
                jobs[job_id]['status'] = 'stopped'
                # ✅ STOP pe Logout nahi, sirf Rukenge - IDs Login hi rahenge
                jobs[job_id]['message'] = f'Stopped by user after {count} messages. IDs abhi bhi Login hai ✅ - Bhej rahe the: {recipient_display}'
            break
        for message in messages:
            if stop_flags.get(job_id):
                break
            cl, username = clients[count % len(clients)]
            formatted_message = f"{haters_name} {message}".strip()
            count += 1
            try:
                send_universal(cl, formatted_message, target_mode, target_id, target_thread)
                with jobs_lock:
                    jobs[job_id]['message'] = f"Sent ({count}) by @{username} TO {recipient_display} - {formatted_message[:40]}"
                    jobs[job_id]['progress'] = 100 if total == 1 else int(((count - 1) % total + 1) / total * 100)
                    jobs[job_id]['recipient_display'] = recipient_display
            except Exception as e:
                with jobs_lock:
                    jobs[job_id]['message'] = f"Failed ({count}) by @{username} TO {recipient_display}: {e}"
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
        # ✅ Agar nayi file nahi dali to purani wali hi use karo
        cookies_file = request.files.get("cookies_file")
        msg_file = request.files.get("message_file")
        use_old_cookies = False
        if not recipient:
            recipient = LAST_CONFIG.get("recipient", "")
        if not recipient:
            return render_template("index.html", error="Recipient daalo - Username / Group Name / Thread UID", last_config=LAST_CONFIG)
        if cookies_file and cookies_file.filename != "":
            if not allowed_file(cookies_file.filename):
                return render_template("index.html", error="Only .txt files allowed!", last_config=LAST_CONFIG)
            try:
                cookies_text = cookies_file.read().decode('utf-8')
            except:
                return render_template("index.html", error="Cookies File UTF-8 me honi chahiye!", last_config=LAST_CONFIG)
            LAST_CONFIG["cookies_file"] = cookies_file.filename
        else:
            if LAST_CONFIG.get("cookies_file"):
                try:
                    with open(os.path.join(app.config['UPLOAD_FOLDER'], "last_cookies.txt"), 'r', encoding='utf-8') as f:
                        cookies_text = f.read()
                    use_old_cookies = True
                except:
                    return render_template("index.html", error="Cookies File dobara daalo - Purani nahi mili!", last_config=LAST_CONFIG)
            else:
                return render_template("index.html", error="Cookies File daalo!", last_config=LAST_CONFIG)
        cookies_list = [line.strip() for line in cookies_text.splitlines() if line.strip() and "sessionid" in line]
        if not cookies_list:
            return render_template("index.html", error="Cookies File me sessionid nahi mila! 1 line me 1 ID ki cookies daalo.", last_config=LAST_CONFIG)
        if not use_old_cookies:
            with open(os.path.join(app.config['UPLOAD_FOLDER'], "last_cookies.txt"), 'w', encoding='utf-8') as f:
                f.write(cookies_text)
        if msg_file and msg_file.filename != "":
            filename = secure_filename(msg_file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            msg_file.save(file_path)
            LAST_CONFIG["message_file"] = filename
        else:
            if LAST_CONFIG.get("message_file"):
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], LAST_CONFIG["message_file"])
                if not os.path.exists(file_path):
                    return render_template("index.html", error="Message File dobara daalo!", last_config=LAST_CONFIG)
            else:
                return render_template("index.html", error="Message File daalo!", last_config=LAST_CONFIG)
        LAST_CONFIG["recipient"] = recipient
        LAST_CONFIG["haters_name"] = haters_name
        LAST_CONFIG["interval"] = interval
        job_id = str(uuid.uuid4())
        with jobs_lock:
            jobs[job_id] = {'status': 'queued', 'message': 'Job queued.', 'progress': 0, 'recipient_display': LAST_CONFIG.get("recipient_display", "")}
        stop_flags[job_id] = False
        thread = threading.Thread(target=send_messages_from_file, args=(job_id, cookies_list, recipient, file_path, interval, haters_name), daemon=True)
        thread.start()
        status_url = url_for('job_status', job_id=job_id, _external=True)
        return render_template("index.html", job_id=job_id, status_url=status_url, message=f"Job started with {len(cookies_list)} IDs. Poll the status URL for updates.", last_config=LAST_CONFIG)
    return render_template("index.html", last_config=LAST_CONFIG)
 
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
            jobs[job_id]['message'] = 'Stopped by user. IDs abhi bhi Login hai ✅ - Logout nahi hui.'
    # ✅ STOP pe Panel pe nahi jayega, wahi rahega
    if request.method == "POST":
        return jsonify({"status": "stopped", "message": "Stopped by user. IDs abhi bhi Login hai."})
    return render_template("index.html", job_id=job_id, status_url=url_for('job_status', job_id=job_id, _external=True), message="Stopped by user. IDs abhi bhi Login hai.", last_config=LAST_CONFIG)

@app.route("/logout-ids", methods=["POST"])
def logout_ids():
    # ✅ LOGOUT IDs - Jab tu chahe tabhi Logout hogi, STOP pe nahi
    global PERSISTENT_CLIENTS, PERSISTENT_COOKIES_HASH
    count = len(PERSISTENT_CLIENTS)
    for cl, username in PERSISTENT_CLIENTS:
        try:
            cl.logout()
        except Exception:
            pass
    PERSISTENT_CLIENTS = []
    PERSISTENT_COOKIES_HASH = ""
    LAST_CONFIG["recipient_display"] = ""
    return jsonify({"status": "logged_out", "message": f"ID Logout ho gayi - {count} ID Logout hui."})
 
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
