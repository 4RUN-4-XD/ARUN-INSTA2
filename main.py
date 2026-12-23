from flask import Flask, request, render_template, jsonify, url_for, session, redirect
import re, json, random, hashlib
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
LAST_CONFIG = {"recipient": "", "haters_name": "", "interval": 8, "cookies_file": "", "message_file": "", "recipient_display": ""}
CLIENT_POOL = {}
POOL_LOCK = threading.Lock()
ALL_TASKS = {}

def get_sid_hash(cookies_raw):
    c = parse_cookies(cookies_raw)
    sid = c.get("sessionid", "")
    return hashlib.md5(sid.encode()).hexdigest()[:12]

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

def get_clients_for_task(cookies_list, job_id):
    clients = []
    # ✅ NAYA - ID Status ke liye - Kaunsi ID Login nahi hui uska Naam bhi
    if job_id in jobs:
        jobs[job_id].setdefault('id_status', {})
    for idx, cookies_raw in enumerate(cookies_list):
        try:
            cookies = parse_cookies(cookies_raw)
            if "sessionid" not in cookies:
                continue
            sid_hash = get_sid_hash(cookies_raw)
            with POOL_LOCK:
                if sid_hash in CLIENT_POOL:
                    CLIENT_POOL[sid_hash]["refcount"] += 1
                    CLIENT_POOL[sid_hash]["tasks"].add(job_id)
                    clients.append((CLIENT_POOL[sid_hash]["cl"], CLIENT_POOL[sid_hash]["username"]))
                    with jobs_lock:
                        jobs[job_id]['message'] = f'Pehle se Login ID use kar rahe hai: {CLIENT_POOL[sid_hash]["username"]} - Dobara Login nahi'
                        jobs[job_id].setdefault('id_status', {})[CLIENT_POOL[sid_hash]["username"]] = "✅ Chal rahi hai"
                    continue
            cl = Client()
            cl.set_settings({
                "cookies": cookies,
                "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
                "country": "IN",
                "country_code": 91,
                "locale": "en_IN",
                "timezone_offset": 19800
            })
            if idx > 0:
                wait = random.randint(5, 9)
                with jobs_lock:
                    jobs[job_id]['message'] = f"Safe Login - {idx+1}vi ID ke liye {wait} sec ruk rahe hai, taaki Hack na lage..."
                time.sleep(wait)
            cl.login_by_sessionid(cookies["sessionid"])
            info = cl.account_info()
            with POOL_LOCK:
                CLIENT_POOL[sid_hash] = {"cl": cl, "username": info.username, "refcount": 1, "tasks": {job_id}, "cookies_raw": cookies_raw}
            clients.append((cl, info.username))
            with jobs_lock:
                jobs[job_id]['message'] = f'{len(clients)} ID Safe Login ho gayi: ' + ', '.join([u for _, u in clients])
                jobs[job_id].setdefault('id_status', {})[info.username] = "✅ Chal rahi hai"
            time.sleep(2)
        except Exception as e:
            # ✅ NAYA - Kaunsi ID Login nahi hui, uska ds_user_id / Naam dikhao
            try:
                fail_cookies = parse_cookies(cookies_raw)
                fail_uid = fail_cookies.get("ds_user_id", f"ID-{idx+1}")
                fail_name = f"ID-{fail_uid}"
                with jobs_lock:
                    jobs[job_id]['message'] = f"Ek ID Login nahi hui ({fail_name}) - Cookie Expire ho sakti hai - Aage wali try kar rahe hai..."
                    jobs[job_id].setdefault('id_status', {})[fail_name] = "❌ Nahi chal rahi - Login nahi hui - Cookie Expire ho sakti hai"
            except:
                pass
            with jobs_lock:
                jobs[job_id]['message'] = f"Ek ID Login nahi hui, aage wali try kar rahe hai..."
            time.sleep(3)
            continue
    return clients

def release_clients_for_task(job_id, do_logout=False):
    task = ALL_TASKS.get(job_id, {})
    sid_list = task.get("sid_list", [])
    logged_out = []
    still_running = []
    with POOL_LOCK:
        for sid in sid_list:
            if sid not in CLIENT_POOL:
                continue
            CLIENT_POOL[sid]["tasks"].discard(job_id)
            CLIENT_POOL[sid]["refcount"] -= 1
            if do_logout and CLIENT_POOL[sid]["refcount"] <= 0:
                try:
                    CLIENT_POOL[sid]["cl"].logout()
                except Exception:
                    pass
                logged_out.append(CLIENT_POOL[sid]["username"])
                del CLIENT_POOL[sid]
            elif do_logout:
                still_running.append(CLIENT_POOL[sid]["username"])
    return logged_out, still_running
 
def send_messages_from_file(job_id, cookies_list, recipient, message_file, interval, haters_name):
    with jobs_lock:
        jobs[job_id]['status'] = 'running'
        jobs[job_id]['progress'] = 0
        jobs[job_id]['message'] = 'Safe Login shuru...'
        jobs[job_id]['id_status'] = {}
    clients = get_clients_for_task(cookies_list, job_id)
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
        try:
            t_info = clients[0][0].direct_thread_by_id(target_id)
            if t_info and t_info.title:
                recipient_display = t_info.title
                target_thread = t_info
            else:
                threads = clients[0][0].direct_threads(amount=30)
                for t in threads:
                    if str(getattr(t, 'id', '')) == str(target_id) or str(getattr(t, 'v2_id', '')) == str(target_id):
                        if t.title:
                            recipient_display = t.title
                        else:
                            try:
                                u = t.users[0] if t.users else None
                                recipient_display = u.full_name if u else f"{target_id}"
                            except:
                                recipient_display = f"{target_id}"
                        target_thread = t
                        break
                else:
                    recipient_display = f"{target_id}"
        except Exception:
            recipient_display = f"{target_id}"
        with jobs_lock:
            jobs[job_id]['message'] = f"Bhej rahe hai: {recipient_display}"
            jobs[job_id]['recipient_display'] = recipient_display
    else:
        try:
            target_mode = "username"
            target_id = clients[0][0].user_id_from_username(clean_recipient)
            try:
                u_info = clients[0][0].user_info(target_id)
                recipient_display = u_info.full_name
            except:
                recipient_display = clean_recipient
            with jobs_lock:
                jobs[job_id]['message'] = f"Bhej rahe hai: {recipient_display}"
                jobs[job_id]['recipient_display'] = recipient_display
        except Exception:
            target_thread = find_group_by_name(clients[0][0], clean_recipient)
            if target_thread:
                target_mode = "group"
                target_id = target_thread.id
                recipient_display = target_thread.title
                with jobs_lock:
                    jobs[job_id]['message'] = f"Bhej rahe hai: {recipient_display}"
                    jobs[job_id]['recipient_display'] = recipient_display
            else:
                with jobs_lock:
                    jobs[job_id]['status'] = 'error'
                    jobs[job_id]['message'] = 'Recipient nahi mila! Username / Group Name / UID check karo.'
                return
    ALL_TASKS[job_id]['recipient_display'] = recipient_display
    with open(message_file, 'r', encoding='utf-8') as f:
        messages = [line.strip() for line in f.readlines() if line.strip()]
    total = len(messages)
    if total == 0:
        with jobs_lock:
            jobs[job_id]['status'] = 'error'
            jobs[job_id]['message'] = 'Message file khali hai!'
        return
    count = 0
    # ✅ NAYA - ID STATUS - Har ID ka Status shuru me
    id_status = {}
    for _, u in clients:
        id_status[u] = "✅ Chal rahi hai"
    # Login me fail hui IDs bhi rakh lo
    if job_id in jobs and 'id_status' in jobs[job_id]:
        for k, v in jobs[job_id]['id_status'].items():
            if k not in id_status:
                id_status[k] = v
    ALL_TASKS[job_id]['id_status'] = id_status
    with jobs_lock:
        jobs[job_id]['id_status'] = id_status
    # ✅ Cookies ka Map - Refresh ke liye chahiye - username -> cookies_raw
    username_to_cookies = {}
    for idx, c_raw in enumerate(cookies_list):
        try:
            _c = parse_cookies(c_raw)
            # Pool se username nikal lo
            _sid = get_sid_hash(c_raw)
            if _sid in CLIENT_POOL:
                username_to_cookies[CLIENT_POOL[_sid]["username"]] = c_raw
        except:
            pass
    while True:
        if stop_flags.get(job_id):
            with jobs_lock:
                jobs[job_id]['status'] = 'stopped'
                jobs[job_id]['message'] = f'Stopped by user after {count} messages. Sirf ye Panel ruka hai, Baki chalte rahenge. IDs abhi bhi Login hai ✅ - Bhej rahe the: {recipient_display}'
            break
        for message in messages:
            if stop_flags.get(job_id):
                break
            cl, username = clients[count % len(clients)]
            # ✅ NAYA - Agar ye ID pehle se Expire hai to 1 baar Refresh karke try karo, nahi to skip
            if id_status.get(username, "").startswith("❌"):
                try:
                    _raw = username_to_cookies.get(username, "")
                    _sid = parse_cookies(_raw).get("sessionid", "") if _raw else ""
                    if _sid:
                        cl.login_by_sessionid(_sid)
                        id_status[username] = "✅ Chal rahi hai - Refresh ho gayi"
                        with jobs_lock:
                            jobs[job_id]['message'] = f"ID @{username} Refresh ho gayi, firse chal rahi hai ✅"
                            jobs[job_id]['id_status'] = id_status
                    else:
                        raise Exception("No cookies for refresh")
                except:
                    with jobs_lock:
                        jobs[job_id]['message'] = f"ID @{username} nahi chal rahi ❌ - Usko skip karke dusri ID se bhej rahe hai - Bhej rahe the: {recipient_display}"
                    count += 1
                    continue
            formatted_message = f"{haters_name} {message}".strip()
            count += 1
            try:
                send_universal(cl, formatted_message, target_mode, target_id, target_thread)
                id_status[username] = "✅ Chal rahi hai"
                with jobs_lock:
                    jobs[job_id]['message'] = f"Sent ({count}) by @{username} TO {recipient_display} - {formatted_message[:40]}"
                    jobs[job_id]['progress'] = 100 if total == 1 else int(((count - 1) % total + 1) / total * 100)
                    jobs[job_id]['recipient_display'] = recipient_display
                    jobs[job_id]['id_status'] = id_status
            except Exception as e:
                err = str(e).lower()
                # ✅ NAYA - COOKIE EXPIRE / LOGIN REQUIRED - Khud Refresh karke firse Run
                if "login" in err or "session" in err or "expire" in err or "unauthorized" in err or "challenge" in err or "checkpoint" in err or "logged" in err or "auth" in err:
                    id_status[username] = "❌ Nahi chal rahi - Cookie Expire - Refresh kar rahe hai..."
                    with jobs_lock:
                        jobs[job_id]['message'] = f"ID @{username} ki Cookie Expire lagi - Refresh karke firse try kar rahe hai..."
                        jobs[job_id]['id_status'] = id_status
                    try:
                        time.sleep(3)
                        _raw = username_to_cookies.get(username, "")
                        _sid = parse_cookies(_raw).get("sessionid", "") if _raw else ""
                        if not _sid:
                            raise Exception("No sessionid")
                        cl.login_by_sessionid(_sid)
                        id_status[username] = "✅ Chal rahi hai - Refresh ho gayi"
                        with jobs_lock:
                            jobs[job_id]['message'] = f"ID @{username} Refresh ho gayi, firse chal rahi hai ✅"
                            jobs[job_id]['id_status'] = id_status
                        try:
                            send_universal(cl, formatted_message, target_mode, target_id, target_thread)
                            with jobs_lock:
                                jobs[job_id]['message'] = f"Sent ({count}) by @{username} (Refresh ke baad) TO {recipient_display} - {formatted_message[:40]}"
                        except Exception as e2:
                            with jobs_lock:
                                jobs[job_id]['message'] = f"Failed ({count}) by @{username} TO {recipient_display}: {e2}"
                    except:
                        id_status[username] = f"❌ Nahi chal rahi - @{username} - Cookie Expire - Nayi Cookies daalo"
                        with jobs_lock:
                            jobs[job_id]['message'] = f"ID @{username} nahi chal rahi ❌ - Cookie Expire - Nayi Cookies daalo - Dusri IDs chal rahi hai"
                            jobs[job_id]['id_status'] = id_status
                else:
                    id_status[username] = f"⚠️ Fail hui - @{username} - {str(e)[:30]}"
                    with jobs_lock:
                        jobs[job_id]['message'] = f"Failed ({count}) by @{username} TO {recipient_display}: {e}"
                        jobs[job_id]['id_status'] = id_status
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

def get_tasks_list():
    with jobs_lock:
        return [{"job_id": jid, "recipient": ALL_TASKS.get(jid, {}).get("recipient", ""), "recipient_display": ALL_TASKS.get(jid, {}).get("recipient_display", ""), "status": jobs.get(jid, {}).get("status", ""), "message": jobs.get(jid, {}).get("message", "")} for jid in list(jobs.keys())]
 
@app.route("/", methods=["GET", "POST"])
def index():
    tasks_list = get_tasks_list()
    if request.method == "POST":
        recipient = request.form.get("recipient", "").strip()
        interval = int(request.form.get("interval", 8))
        haters_name = request.form.get("haters_name", "").strip()
        cookies_file = request.files.get("cookies_file")
        msg_file = request.files.get("message_file")
        if not recipient:
            return render_template("index.html", error="Recipient daalo - Username / Group Name / Thread UID - Is Panel ke liye Naya", last_config=LAST_CONFIG, tasks=tasks_list)
        new_cookies_given = cookies_file and cookies_file.filename != ""
        if new_cookies_given:
            if not allowed_file(cookies_file.filename):
                return render_template("index.html", error="Only .txt files allowed!", last_config=LAST_CONFIG, tasks=tasks_list)
            try:
                cookies_text = cookies_file.read().decode('utf-8')
            except:
                return render_template("index.html", error="Cookies File UTF-8 me honi chahiye!", last_config=LAST_CONFIG, tasks=tasks_list)
            LAST_CONFIG["cookies_file"] = cookies_file.filename
            with open(os.path.join(app.config['UPLOAD_FOLDER'], "last_cookies.txt"), 'w', encoding='utf-8') as f:
                f.write(cookies_text)
        else:
            if LAST_CONFIG.get("cookies_file"):
                try:
                    with open(os.path.join(app.config['UPLOAD_FOLDER'], "last_cookies.txt"), 'r', encoding='utf-8') as f:
                        cookies_text = f.read()
                except:
                    return render_template("index.html", error="Cookies File dobara daalo - Purani nahi mili!", last_config=LAST_CONFIG, tasks=tasks_list)
            else:
                return render_template("index.html", error="Cookies File daalo!", last_config=LAST_CONFIG, tasks=tasks_list)
        cookies_list = [line.strip() for line in cookies_text.splitlines() if line.strip() and "sessionid" in line]
        if not cookies_list:
            return render_template("index.html", error="Cookies File me sessionid nahi mila! 1 line me 1 ID ki cookies daalo.", last_config=LAST_CONFIG, tasks=tasks_list)
        if msg_file and msg_file.filename != "":
            filename = f"{uuid.uuid4().hex[:8]}_{secure_filename(msg_file.filename)}"
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            msg_file.save(file_path)
            LAST_CONFIG["message_file"] = filename
        else:
            return render_template("index.html", error="Message File daalo! - Har Panel ke liye Nayi File", last_config=LAST_CONFIG, tasks=tasks_list)
        LAST_CONFIG["recipient"] = recipient
        LAST_CONFIG["haters_name"] = haters_name
        LAST_CONFIG["interval"] = interval
        job_id = str(uuid.uuid4())
        sid_list = [get_sid_hash(c) for c in cookies_list]
        ALL_TASKS[job_id] = {"recipient": recipient, "recipient_display": recipient, "interval": interval, "haters_name": haters_name, "message_file": file_path, "sid_list": sid_list, "ids_count": len(cookies_list)}
        with jobs_lock:
            jobs[job_id] = {'status': 'queued', 'message': 'Job queued.', 'progress': 0, 'recipient_display': recipient, 'id_status': {}}
        stop_flags[job_id] = False
        thread = threading.Thread(target=send_messages_from_file, args=(job_id, cookies_list, recipient, file_path, interval, haters_name), daemon=True)
        thread.start()
        return redirect(f"/task/{job_id}")
    return render_template("index.html", last_config=LAST_CONFIG, tasks=tasks_list)

@app.route("/task/<job_id>")
def task_view(job_id):
    tasks_list = get_tasks_list()
    if job_id not in jobs:
        return redirect("/")
    status_url = url_for('job_status', job_id=job_id, _external=True)
    return render_template("index.html", job_id=job_id, status_url=status_url, last_config=ALL_TASKS.get(job_id, LAST_CONFIG), tasks=tasks_list)
 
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
            jobs[job_id]['message'] = 'Stopped by user. Sirf ye Panel ruka hai, Baki chalte rahenge. IDs abhi bhi Login hai ✅ - Logout nahi hui.'
    if request.method == "POST":
        return jsonify({"status": "stopped", "message": "Stopped by user. Sirf ye Panel ruka, Baki chalte rahenge. IDs abhi bhi Login hai."})
    return redirect(f"/task/{job_id}")

@app.route("/logout-task/<job_id>", methods=["POST"])
def logout_task(job_id):
    stop_flags[job_id] = True
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id]['status'] = 'stopped'
    logged_out, still = release_clients_for_task(job_id, do_logout=True)
    if logged_out and not still:
        msg = f"ID Logout ho gayi - {len(logged_out)} ID Logout hui: {', '.join(logged_out)}"
    elif logged_out and still:
        msg = f"ID Logout ho gayi - {len(logged_out)} ID Logout hui. {len(still)} ID abhi bhi dusre Panel me chal rahi hai, isliye Logout nahi hui: {', '.join(still)}"
    elif still:
        msg = f"ID Logout nahi hui - Ye IDs abhi dusre Panel me chal rahi hai, isliye Logout nahi ki: {', '.join(still)}"
    else:
        msg = "ID Logout ho gayi"
    return jsonify({"status": "logged_out", "message": msg})
 
@app.route("/logout-ids", methods=["POST"])
def logout_ids():
    global CLIENT_POOL
    count = len(CLIENT_POOL)
    with POOL_LOCK:
        for sid in list(CLIENT_POOL.keys()):
            try:
                CLIENT_POOL[sid]["cl"].logout()
            except Exception:
                pass
        CLIENT_POOL.clear()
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
