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
            return False, "Cookies me sessionid nahi mila! Pura Cookies paste karo."
        cl = Client()
        cl.set_settings({"cookies": cookies, "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1", "country": "IN", "country_code": 91, "locale": "en_IN", "timezone_offset": 19800})
        cl.login_by_sessionid(cookies["sessionid"])
        info = cl.account_info()
        return True, info.username
    except Exception as e:
        err = str(e).lower()
        if "login_required" in err or "challenge" in err:
            return False, "Cookies Expire Ho Gayi! Nayi Cookies Daalo."
        return False, "Login Fail: " + str(e)[:100]

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def send_messages_from_file(job_id, cookies_raw, recipient, message_file, interval, haters_name):
    with jobs_lock:
        jobs[job_id]['status'] = 'running'
        jobs[job_id]['progress'] = 0
        jobs[job_id]['message'] = 'Starting...'
    cl = Client()
    try:
        with jobs_lock:
            jobs[job_id]['message'] = 'Logging in with Cookies...'
        cookies = parse_cookies(cookies_raw)
        cl.set_settings({"cookies": cookies, "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"})
        cl.login_by_sessionid(cookies["sessionid"])
        with jobs_lock:
            jobs[job_id]['message'] = 'Logged in successfully with Cookies.'
        recipient_id = None
        is_group = False
        thread_id = None
        clean_recipient = recipient.strip()
        # ✅ NAYA - Agar sirf number hai to ye Thread UID / GC UID / DM UID hai
        if clean_recipient.isdigit():
            thread_id = clean_recipient
            is_group = True
            with jobs_lock:
                jobs[job_id]['message'] = f"UID se bhej rahe hai: {thread_id}"
        else:
            try:
                recipient_id = cl.user_id_from_username(recipient)
                if recipient_id:
                    with jobs_lock:
                        jobs[job_id]['message'] = f"Recipient username found: {recipient}"
            except Exception:
                recipient_id = None
            if not recipient_id:
                try:
                    recipient_id = cl.chat_id_from_name(recipient)
                    is_group = True
                    with jobs_lock:
                        jobs[job_id]['message'] = f"Group found: {recipient}"
                except Exception:
                    with jobs_lock:
                        jobs[job_id]['status'] = 'error'
                        jobs[job_id]['message'] = 'Recipient username or group not found!'
                    return
        with open(message_file, 'r', encoding='utf-8') as f:
            messages = [line.strip() for line in f.readlines() if line.strip()]
        total = len(messages)
        if total == 0:
            with jobs_lock:
                jobs[job_id]['status'] = 'error'
                jobs[job_id]['message'] = 'Uploaded file contains no messages.'
            return
        count = 0
        while True:
            if stop_flags.get(job_id):
                with jobs_lock:
                    jobs[job_id]['status'] = 'stopped'
                    jobs[job_id]['message'] = f'Stopped by user after {count} messages.'
                break
            for message in messages:
                if stop_flags.get(job_id):
                    break
                formatted_message = f"{haters_name} {message}".strip()
                count += 1
                try:
                    if thread_id:
                        cl.direct_send(formatted_message, thread_ids=[int(thread_id)])
                    elif is_group:
                        cl.chat_send_message(recipient_id, formatted_message)
                    else:
                        cl.direct_send(formatted_message, [recipient_id])
                    with jobs_lock:
                        jobs[job_id]['message'] = f"Sent ({count}) - {formatted_message[:40]}"
                        jobs[job_id]['progress'] = 100 if total == 1 else int(((count - 1) % total + 1) / total * 100)
                except Exception as e:
                    with jobs_lock:
                        jobs[job_id]['message'] = f"Failed ({count}): {e}"
                time.sleep(interval)
            if total > 1:
                break
        if not stop_flags.get(job_id):
            with jobs_lock:
                jobs[job_id]['status'] = 'done'
                jobs[job_id]['message'] = 'All messages processed.'
                jobs[job_id]['progress'] = 100
    except Exception as e:
        with jobs_lock:
            jobs[job_id]['status'] = 'error'
            jobs[job_id]['message'] = str(e)

@app.route("/", methods=["GET", "POST"])
def index():
    if not session.get("arun_logged"):
        return render_template("index.html")
    if request.method == "POST":
        cookies_raw = session.get("ig_cookies", "")
        recipient = request.form.get("recipient", "").strip()
        interval = int(request.form.get("interval", 5))
        haters_name = request.form.get("haters_name", "").strip()
        if not cookies_raw or not recipient:
            return render_template("index.html", error="Pehle Cookies se Login karo, fir Recipient daalo.")
        if "message_file" not in request.files:
            return render_template("index.html", error="No message file uploaded!")
        file = request.files["message_file"]
        if file.filename == "":
            return render_template("index.html", error="No selected file!")
        if not allowed_file(file.filename):
            return render_template("index.html", error="Only .txt files are allowed.")
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)
        job_id = str(uuid.uuid4())
        with jobs_lock:
            jobs[job_id] = {'status': 'queued', 'message': 'Job queued.', 'progress': 0}
        stop_flags[job_id] = False
        thread = threading.Thread(target=send_messages_from_file, args=(job_id, cookies_raw, recipient, file_path, interval, haters_name), daemon=True)
        thread.start()
        status_url = url_for('job_status', job_id=job_id, _external=True)
        return render_template("index.html", job_id=job_id, status_url=status_url, message="Job started. Poll the status URL for updates.")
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
    cookies_raw = request.form.get("cookies", "").strip()
    if not cookies_raw:
        return render_template("index.html", error="Cookies Daalo Pehle!")
    ok, result = check_cookies_login(cookies_raw)
    if ok:
        session["arun_logged"] = True
        session["ig_username"] = result
        session["ig_cookies"] = cookies_raw
        return redirect("/")
    else:
        return render_template("index.html", error=result)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 9000))
    app.run(debug=False, host="0.0.0.0", port=port)
