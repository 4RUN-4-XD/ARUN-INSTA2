from flask import Flask, request, render_template, jsonify, url_for, session, redirect
import re, json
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
 
def check_cookies_login(cookies_raw):
    try:
        cookies = parse_cookies(cookies_raw)
        if "sessionid" not in cookies:
            return False, "Cookies me sessionid nahi mila!"
        cl = Client()
        cl.set_settings({"cookies": cookies, "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1", "country": "IN", "country_code": 91, "locale": "en_IN", "timezone_offset": 19800})
        cl.login_by_sessionid(cookies["sessionid"])
        info = cl.account_info()
        return True, info.username
    except Exception as e:
        err = str(e).lower()
        if "login_required" in err or "challenge" in err:
            return False, "Cookies Expire Ho Gayi!"
        return False, "Login Fail: " + str(e)[:100]
 
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
 
def send_messages_from_file(job_id, cookies_list, recipient, message_file, interval, haters_name):
    with jobs_lock:
        jobs[job_id]['status'] = 'running'
        jobs[job_id]['progress'] = 0
        jobs[job_id]['message'] = 'Starting Multi-ID...'
    # ✅ MULTI-ID - Jitni line Cookies File me, utne client banao
    clients = []
    for cookies_raw in cookies_list:
        try:
            cookies = parse_cookies(cookies_raw)
            if "sessionid" not in cookies:
                continue
            cl = Client()
            cl.set_settings({"cookies": cookies, "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"})
            cl.login_by_sessionid(cookies["sessionid"])
            info = cl.account_info()
            clients.append((cl, info.username))
        except Exception:
            continue
    if not clients:
        with jobs_lock:
            jobs[job_id]['status'] = 'error'
            jobs[job_id]['message'] = 'Koi bhi ID Login nahi hui! Cookies File check karo - Nayi Cookies daalo.'
        return
    with jobs_lock:
        jobs[job_id]['message'] = f'{len(clients)} ID Login ho gayi: ' + ', '.join([u for _, u in clients])

    # ✅ DIRECT - Pehle hi pehchan lega kya daala hai, Try nahi karega
    clean_recipient = recipient.strip()
    target_mode = ""  # username / group / web_uid
    target_id = None
    target_user_ids = None

    if clean_recipient.isdigit():
        # ✅ Number hai to Web UID hai - DM ho ya GC ho
        target_mode = "web_uid"
        target_id = int(clean_recipient)
        with jobs_lock:
            jobs[job_id]['message'] = f"Web UID mili: {clean_recipient} - Thread khol rahe hai..."
        # Web UID ke liye Thread kholo aur uske Users nikal lo - 1 baar me
        try:
            thread = clients[0][0].direct_thread_by_id(target_id)
            target_user_ids = [u.pk for u in thread.users]
            with jobs_lock:
                jobs[job_id]['message'] = f"Thread mil gayi, Users: {len(target_user_ids)} - Bhej rahe hai..."
        except Exception as e:
            with jobs_lock:
                jobs[job_id]['status'] = 'error'
                jobs[job_id]['message'] = f"Web UID wali Thread nahi mili! ID us DM/GC me hai ya nahi check karo. Error: {e}"
            return
    else:
        # ✅ Naam hai to pehle Username se try karo
        try:
            target_mode = "username"
            target_id = clients[0][0].user_id_from_username(clean_recipient)
            target_user_ids = [target_id]
            with jobs_lock:
                jobs[job_id]['message'] = f"Username mil gaya: {clean_recipient}"
        except Exception:
            # Username se na mile to Group Name hai
            try:
                target_mode = "group"
                target_id = clients[0][0].chat_id_from_name(clean_recipient)
                with jobs_lock:
                    jobs[job_id]['message'] = f"Group mil gaya: {clean_recipient}"
            except Exception:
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
    # ✅ LOOP - 1 msg hai to STOP tak bar-bar, har baar alag ID se
    while True:
        if stop_flags.get(job_id):
            with jobs_lock:
                jobs[job_id]['status'] = 'stopped'
                jobs[job_id]['message'] = f'Stopped by user after {count} messages.'
            break
        for message in messages:
            if stop_flags.get(job_id):
                break
            # ✅ ROUND ROBIN - Har msg ke liye alag ID, ek ke baad ek
            cl, username = clients[count % len(clients)]
            formatted_message = f"{haters_name} {message}".strip()
            count += 1
            try:
                # ✅ DIRECT SEND - Jo mode pehchana hai, usi se bhejo, Try nahi
                if target_mode == "web_uid":
                    cl.direct_send(formatted_message, user_ids=target_user_ids)
                elif target_mode == "username":
                    cl.direct_send(formatted_message, [target_id])
                elif target_mode == "group":
                    cl.chat_send_message(target_id, formatted_message)
                with jobs_lock:
                    jobs[job_id]['message'] = f"Sent ({count}) by @{username} - {formatted_message[:40]}"
                    jobs[job_id]['progress'] = 100 if total == 1 else int(((count - 1) % total + 1) / total * 100)
            except Exception as e:
                with jobs_lock:
                    jobs[job_id]['message'] = f"Failed ({count}) by @{username}: {e}"
            time.sleep(interval)
        # ✅ Agar 1 se zyada msg hai aur 1 hi ID hai to 1 baar me khatam, warna loop chalega STOP tak
        if total > 1 and len(clients) == 1:
            break
        if total > 1 and len(clients) > 1:
            # Multi-ID + Multi-Msg hai to bhi STOP tak chalega, kyunki tune loop bola tha
            continue
    if not stop_flags.get(job_id):
        with jobs_lock:
            jobs[job_id]['status'] = 'done'
            jobs[job_id]['message'] = 'All messages processed.'
            jobs[job_id]['progress'] = 100
 
@app.route("/", methods=["GET", "POST"])
def index():
    # ✅ LOGIN CHECK HATA DIYA - Ab seedha Sender khulega, Paste Cookies nahi chahiye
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
    # ✅ Purana Login ab use nahi hota, par rakha hai taaki error na aaye
    return redirect("/")
 
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")
 
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 9000))
    app.run(debug=False, host="0.0.0.0", port=port)
