import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
import uuid
import base64
import hashlib
import struct
import zlib
import random
from pathlib import Path
from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    session,
    send_from_directory,
    Response,
    redirect,
)
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "nit-film-ai-secret-key-2026")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500MB max upload

BASE_DIR = Path(__file__).parent
UPLOAD_DIR = BASE_DIR / "uploads"
VIDEO_DIR = UPLOAD_DIR / "videos"
POSTER_DIR = UPLOAD_DIR / "posters"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
POSTER_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = BASE_DIR / "nit_film.db"

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "nit999")

DEFAULT_SETTINGS = {
    "site_name": "NIT FILM AI",
    "hero_title": "ពិភពសម្រាយរឿង AI",
    "hero_subtitle": "ភាពយន្តថ្មីៗត្រូវបានបន្ថែមជារៀងរាល់ថ្ងៃ។ ស្វែងរករឿងដើម្បីចាប់ផ្ដើមទស្សនា។",
    "sponsor_text": "មានទទួលដាក់ Sponsor ផ្សព្វផ្សាយ • ទំនាក់ទំនង Admin ដើម្បីដាក់បដា ឬបញ្ចូលកាក់!",
    "payment_note": "សូមស្កេន QR ខាងក្រោមដើម្បីបង់ប្រាក់ រួចបញ្ចូលលេខយោង ឬភ្ជាប់រូបវិក្កយបត្រ។ Admin នឹងពិនិត្យ និងអនុញ្ញាតកាក់ជូនភ្លាម!",
    "logo_url": "/static/logo.png",
    "khqr_url": "",
    "welcome_coins": "0",
    "packages_json": json.dumps([
        {"usd": 1, "coins": 100},
        {"usd": 3, "coins": 350},
        {"usd": 5, "coins": 650},
        {"usd": 10, "coins": 1500},
    ]),
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_pw(pw: str) -> str:
    return hashlib.sha256(f"nitfilm:{pw}".encode("utf-8")).hexdigest()


def init_db():
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider TEXT NOT NULL,
                provider_uid TEXT NOT NULL,
                name TEXT NOT NULL,
                phone TEXT DEFAULT '',
                password_hash TEXT DEFAULT '',
                avatar TEXT DEFAULT '',
                coins INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                UNIQUE(provider, provider_uid)
            );

            CREATE TABLE IF NOT EXISTS movies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                category TEXT DEFAULT 'រឿងថ្មីៗ',
                year TEXT DEFAULT '2026',
                rating TEXT DEFAULT '9.0',
                views INTEGER NOT NULL DEFAULT 0,
                coin_cost INTEGER NOT NULL DEFAULT 0,
                poster_url TEXT DEFAULT '',
                video_url TEXT DEFAULT '',
                is_featured INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS unlocked_movies (
                user_id INTEGER NOT NULL,
                movie_id INTEGER NOT NULL,
                unlocked_at INTEGER NOT NULL,
                PRIMARY KEY (user_id, movie_id)
            );

            CREATE TABLE IF NOT EXISTS favorites (
                user_id INTEGER NOT NULL,
                movie_id INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (user_id, movie_id)
            );

            CREATE TABLE IF NOT EXISTS topup_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                user_name TEXT NOT NULL,
                amount_usd REAL NOT NULL,
                coins INTEGER NOT NULL,
                payment_method TEXT NOT NULL,
                ref_code TEXT DEFAULT '',
                receipt_url TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                val TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS active_sessions (
                sid TEXT PRIMARY KEY,
                last_seen INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS stats (
                key TEXT PRIMARY KEY,
                val INTEGER NOT NULL
            );
            """
        )
        # Safe migration if upgrading from v1
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "password_hash" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT DEFAULT ''")

        conn.execute("INSERT OR IGNORE INTO stats (key, val) VALUES ('total_visits', 0)")
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings (key, val) VALUES (?, ?)", (k, v))

        if conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0] == 0:
            now = int(time.time())
            sample_vid = "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4"
            samples = [
                ("រឿង៖ ការសងសឹកនៅថ្ងៃមង្គលការ", "ភាពយន្ត AI សម្រាយជាភាសាខ្មែរច្បាស់ត្រជាក់ភ្នែក — ការសងសឹកដ៏ក្ដៅគគុក។", "សងសឹក • ដ្រាម៉ា", "2026", "9.2", 128, 0, "https://images.unsplash.com/photo-1518709268805-4e9042af9f23?w=600&q=80", sample_vid, 1, now),
                ("រឿង៖ អ្នកព្យាបាលសត្វនាគ ដុតខ្លួនឯងដើម្បីសងសឹក", "គ្រូពេទ្យសត្វនាគអាថ៌កំបាំងប្រើអំណាចភ្លើងក្រហមដើម្បីការពារយុត្តិធម៌។", "ក្បាច់គុន • Fantasy", "2026", "9.0", 95, 5, "https://images.unsplash.com/photo-1534447677768-be436bb09401?w=600&q=80", sample_vid, 1, now - 100),
                ("រឿង៖ អាថ៌កំបាំងនៃការឡើងគ្រងរាជ្យ", "សង្គ្រាមដណ្ដើមរាជបល្ល័ង្ក និងល្បិចកលក្នុងព្រះបរមរាជវាំង។", "ប្រវត្តិសាស្ត្រ", "2026", "8.9", 74, 10, "https://images.unsplash.com/photo-1509198397868-475647b2a1e5?w=600&q=80", sample_vid, 0, now - 200),
            ]
            conn.executemany(
                "INSERT INTO movies (title, description, category, year, rating, views, coin_cost, poster_url, video_url, is_featured, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                samples,
            )
        conn.commit()


init_db()


def get_setting(key: str, default: str = "") -> str:
    with get_db() as conn:
        row = conn.execute("SELECT val FROM settings WHERE key = ?", (key,)).fetchone()
        return row["val"] if row else default


def save_uploaded_file(file_storage, target_dir: Path, prefix: str) -> str:
    if not file_storage or not file_storage.filename:
        return ""
    orig = secure_filename(file_storage.filename)
    ext = os.path.splitext(orig)[1].lower() or ".bin"
    fname = f"{prefix}_{uuid.uuid4().hex[:10]}{ext}"
    file_storage.save(target_dir / fname)
    return fname


def is_admin_authed() -> bool:
    if session.get("is_admin"):
        return True
    pwd = request.headers.get("X-Admin-Password") or ""
    return bool(pwd and pwd == ADMIN_PASSWORD)


def notify_telegram(text: str):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass


def upsert_oauth_user(provider: str, uid: str, name: str, avatar: str = "") -> int:
    welcome = int(get_setting("welcome_coins", "0") or 0)
    now = int(time.time())
    with get_db() as conn:
        row = conn.execute("SELECT id FROM users WHERE provider = ? AND provider_uid = ?", (provider, uid)).fetchone()
        if row:
            conn.execute("UPDATE users SET name = ?, avatar = ? WHERE id = ?", (name, avatar, row["id"]))
            conn.commit()
            return row["id"]
        cur = conn.execute(
            "INSERT INTO users (provider, provider_uid, name, phone, avatar, coins, created_at) VALUES (?, ?, ?, '', ?, ?, ?)",
            (provider, uid, name, avatar, welcome, now),
        )
        conn.commit()
        return cur.lastrowid


@app.after_request
def add_cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Admin-Password"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    return resp


@app.before_request
def handle_options():
    if request.method == "OPTIONS":
        return Response("", 204)


@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200



def _get_site_settings_dict():
    data = dict(DEFAULT_SETTINGS)
    with get_db() as conn:
        rows = conn.execute("SELECT key, val FROM settings").fetchall()
    for r in rows:
        data[r["key"]] = r["val"]
    return data


def _make_fallback_icon_png(size: int = 180) -> bytes:
    """Pure-Python 180x180 dark/red 'N' fallback PNG icon when no custom logo is uploaded."""
    rows = []
    cx = cy = size / 2.0
    r_outer = size * 0.44
    r_inner = size * 0.39
    for y in range(size):
        row = bytearray([0])  # filter type 0
        for x in range(size):
            dx, dy = x - cx, y - cy
            dist = (dx * dx + dy * dy) ** 0.5
            r, g, b, a = 7, 3, 5, 255  # #070305
            if r_inner <= dist <= r_outer:
                r, g, b = 255, 30, 56  # #ff1e38 ring
            elif dist < r_inner:
                # Draw bold white 'N' inside [0.30..0.70] box
                nx = x / size
                ny = y / size
                in_n = False
                if 0.28 <= ny <= 0.72:
                    if 0.30 <= nx <= 0.38:
                        in_n = True
                    elif 0.62 <= nx <= 0.70:
                        in_n = True
                    elif 0.35 <= nx <= 0.65:
                        diag_y = 0.28 + (nx - 0.34) / 0.32 * 0.44
                        if abs(ny - diag_y) <= 0.055:
                            in_n = True
                if in_n:
                    r, g, b = 255, 255, 255
                else:
                    r, g, b = 18, 6, 10
            row.extend((r, g, b, a))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


@app.route("/")
def index():
    s = _get_site_settings_dict()
    logo_url = (s.get("logo_url") or "").strip()
    icon_ver = hashlib.md5(logo_url.encode("utf-8")).hexdigest()[:8] if logo_url else "1"
    site_name = (s.get("site_name") or "NIT FILM AI").strip()
    return render_template("index.html", site_name=site_name, icon_ver=icon_ver)


@app.route("/apple-touch-icon.png")
@app.route("/apple-touch-icon-precomposed.png")
@app.route("/favicon.png")
@app.route("/favicon.ico")
def serve_site_icon():
    s = _get_site_settings_dict()
    logo_url = (s.get("logo_url") or "").strip()
    if logo_url.startswith("/media/posters/"):
        fname = logo_url.split("/media/posters/", 1)[1].split("?", 1)[0]
        target = POSTER_DIR / fname
        if target.exists() and target.is_file():
            resp = send_from_directory(POSTER_DIR, fname)
            resp.headers["Cache-Control"] = "public, max-age=300"
            return resp
    if logo_url.startswith("http://") or logo_url.startswith("https://"):
        return redirect(logo_url)
    return Response(_make_fallback_icon_png(), mimetype="image/png", headers={"Cache-Control": "public, max-age=300"})


@app.route("/manifest.json")
def web_manifest():
    s = _get_site_settings_dict()
    logo_url = (s.get("logo_url") or "").strip()
    icon_ver = hashlib.md5(logo_url.encode("utf-8")).hexdigest()[:8] if logo_url else "1"
    site_name = (s.get("site_name") or "NIT FILM AI").strip()
    return jsonify({
        "name": site_name,
        "short_name": site_name,
        "start_url": "/",
        "display": "standalone",
        "background_color": "#070305",
        "theme_color": "#ff1e38",
        "icons": [
            {
                "src": f"/apple-touch-icon.png?v={icon_ver}",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            }
        ],
    })


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


@app.route("/media/videos/<path:filename>")
def serve_video(filename):
    path = VIDEO_DIR / filename
    if not path.exists():
        return "Not found", 404
    file_size = path.stat().st_size
    range_header = request.headers.get("Range")
    mime = "video/webm" if path.suffix.lower() == ".webm" else "video/mp4"
    if range_header:
        m = re.search(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            byte1 = int(m.group(1))
            byte2 = min(int(m.group(2)) if m.group(2) else file_size - 1, file_size - 1)
            length = byte2 - byte1 + 1
            with open(path, "rb") as f:
                f.seek(byte1)
                data = f.read(length)
            rv = Response(data, 206, mimetype=mime, direct_passthrough=True)
            rv.headers["Content-Range"] = f"bytes {byte1}-{byte2}/{file_size}"
            rv.headers["Accept-Ranges"] = "bytes"
            rv.headers["Content-Length"] = str(length)
            return rv
    return send_from_directory(VIDEO_DIR, filename, mimetype=mime, conditional=True)


@app.route("/media/posters/<path:filename>")
def serve_poster(filename):
    return send_from_directory(POSTER_DIR, filename)


@app.route("/api/stats", methods=["POST"])
def api_stats():
    data = request.get_json(silent=True) or {}
    sid = (data.get("sid") or str(uuid.uuid4()))[:64]
    is_new = bool(data.get("isNew", False))
    now = int(time.time())
    with get_db() as conn:
        if is_new:
            conn.execute("UPDATE stats SET val = val + 1 WHERE key = 'total_visits'")
        conn.execute("INSERT OR REPLACE INTO active_sessions (sid, last_seen) VALUES (?, ?)", (sid, now))
        conn.execute("DELETE FROM active_sessions WHERE last_seen < ?", (now - 90,))
        total = conn.execute("SELECT val FROM stats WHERE key = 'total_visits'").fetchone()[0]
        online = conn.execute("SELECT COUNT(*) FROM active_sessions").fetchone()[0]
        conn.commit()
    return jsonify({"total_visits": total, "online_now": max(1, online)})


@app.route("/api/settings", methods=["GET"])
def get_settings():
    with get_db() as conn:
        rows = conn.execute("SELECT key, val FROM settings").fetchall()
    data = {r["key"]: r["val"] for r in rows}
    data["google_enabled"] = bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))
    data["facebook_enabled"] = bool(os.environ.get("FACEBOOK_APP_ID") and os.environ.get("FACEBOOK_APP_SECRET"))
    data["sms_otp_enabled"] = bool(os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_PHONE_NUMBER"))
    return jsonify(data)


# --- REAL OAUTH: GOOGLE ---
@app.route("/auth/google")
def auth_google():
    cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    if not cid:
        return redirect("/?auth_err=google_not_configured")
    redirect_uri = request.url_root.rstrip("/") + "/auth/google/callback"
    if redirect_uri.startswith("http://") and "up.railway.app" in redirect_uri:
        redirect_uri = "https://" + redirect_uri[7:]
    params = urllib.parse.urlencode({
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "prompt": "select_account",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@app.route("/auth/google/callback")
def auth_google_callback():
    code = request.args.get("code")
    if not code:
        return redirect("/?auth_err=google_cancelled")
    cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = request.url_root.rstrip("/") + "/auth/google/callback"
    if redirect_uri.startswith("http://") and "up.railway.app" in redirect_uri:
        redirect_uri = "https://" + redirect_uri[7:]

    try:
        token_data = urllib.parse.urlencode({
            "code": code, "client_id": cid, "client_secret": secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code",
        }).encode("utf-8")
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=token_data)
        with urllib.request.urlopen(req, timeout=10) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
        ureq = urllib.request.Request(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {tok['access_token']}"},
        )
        with urllib.request.urlopen(ureq, timeout=10) as uresp:
            uinfo = json.loads(uresp.read().decode("utf-8"))
        uid = upsert_oauth_user("google", str(uinfo["id"]), uinfo.get("name") or uinfo.get("email") or "Google User", uinfo.get("picture", ""))
        session["user_id"] = uid
        return redirect("/?login=success")
    except Exception:
        return redirect("/?auth_err=google_failed")


# --- REAL OAUTH: FACEBOOK ---
@app.route("/auth/facebook")
def auth_facebook():
    app_id = os.environ.get("FACEBOOK_APP_ID", "").strip()
    if not app_id:
        return redirect("/?auth_err=facebook_not_configured")
    redirect_uri = request.url_root.rstrip("/") + "/auth/facebook/callback"
    if redirect_uri.startswith("http://") and "up.railway.app" in redirect_uri:
        redirect_uri = "https://" + redirect_uri[7:]
    params = urllib.parse.urlencode({
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "scope": "public_profile",
    })
    return redirect(f"https://www.facebook.com/v19.0/dialog/oauth?{params}")


@app.route("/auth/facebook/callback")
def auth_facebook_callback():
    code = request.args.get("code")
    if not code:
        return redirect("/?auth_err=facebook_cancelled")
    app_id = os.environ.get("FACEBOOK_APP_ID", "").strip()
    secret = os.environ.get("FACEBOOK_APP_SECRET", "").strip()
    redirect_uri = request.url_root.rstrip("/") + "/auth/facebook/callback"
    if redirect_uri.startswith("http://") and "up.railway.app" in redirect_uri:
        redirect_uri = "https://" + redirect_uri[7:]

    try:
        tparams = urllib.parse.urlencode({
            "client_id": app_id, "redirect_uri": redirect_uri,
            "client_secret": secret, "code": code,
        })
        with urllib.request.urlopen(f"https://graph.facebook.com/v19.0/oauth/access_token?{tparams}", timeout=10) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
        uparams = urllib.parse.urlencode({"fields": "id,name,picture.type(large)", "access_token": tok["access_token"]})
        with urllib.request.urlopen(f"https://graph.facebook.com/me?{uparams}", timeout=10) as uresp:
            uinfo = json.loads(uresp.read().decode("utf-8"))
        pic = (uinfo.get("picture") or {}).get("data", {}).get("url", "")
        uid = upsert_oauth_user("facebook", str(uinfo["id"]), uinfo.get("name") or "Facebook User", pic)
        session["user_id"] = uid
        return redirect("/?login=success")
    except Exception:
        return redirect("/?auth_err=facebook_failed")


# --- REAL PHONE ACCOUNT (REGISTER + LOGIN WITH PASSWORD) ---
def normalize_kh_phone(raw: str) -> str:
    p = re.sub(r"[^0-9+]", "", (raw or "").strip())
    if p.startswith("0"):
        p = "+855" + p[1:]
    elif not p.startswith("+"):
        p = "+855" + p
    return p


@app.route("/api/auth/send_sms_otp", methods=["POST"])
def send_sms_otp():
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.environ.get("TWILIO_PHONE_NUMBER", "").strip()
    if not (sid and token and from_num):
        return jsonify({"error": "Admin មិនទាន់ដាក់ TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_PHONE_NUMBER ក្នុង Railway ទេ!"}), 400

    data = request.get_json(silent=True) or {}
    phone = normalize_kh_phone(data.get("phone") or "")
    if len(phone) < 10:
        return jsonify({"error": "សូមបញ្ចូលលេខទូរស័ព្ទឱ្យបានត្រឹមត្រូវ!"}), 400

    otp = str(random.randint(100000, 999999))
    session["sms_phone"] = phone
    session["sms_otp"] = otp
    session["sms_exp"] = int(time.time()) + 300

    try:
        auth_b64 = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
        body = urllib.parse.urlencode({
            "To": phone,
            "From": from_num,
            "Body": f"NIT FILM AI: លេខកូដ OTP របស់អ្នកគឺ {otp} (ផុតកំណត់ក្នុង 5 នាទី)",
        }).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data=body,
            headers={"Authorization": f"Basic {auth_b64}"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status >= 400:
                return jsonify({"error": "មិនអាចផ្ញើ SMS បានទេ!"}), 500
        return jsonify({"ok": True, "message": f"បានផ្ញើលេខកូដ OTP ទៅកាន់ {phone} ហើយ!"})
    except Exception as e:
        return jsonify({"error": f"ផ្ញើ SMS មិនបានសម្រេច: {str(e)}"}), 500


@app.route("/api/auth/verify_sms_otp", methods=["POST"])
def verify_sms_otp():
    data = request.get_json(silent=True) or {}
    phone = normalize_kh_phone(data.get("phone") or "")
    otp = (data.get("otp") or "").strip()
    name = (data.get("name") or "").strip()

    if not otp or otp != session.get("sms_otp") or phone != session.get("sms_phone"):
        return jsonify({"error": "លេខកូដ OTP មិនត្រឹមត្រូវទេ!"}), 400
    if int(time.time()) > int(session.get("sms_exp") or 0):
        return jsonify({"error": "លេខកូដ OTP ផុតកំណត់ហើយ! សូមផ្ញើម្ដងទៀត។"}), 400

    session.pop("sms_otp", None)
    welcome = int(get_setting("welcome_coins", "0") or 0)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE provider = 'phone' AND provider_uid = ?", (phone,)).fetchone()
        if row:
            user_id = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO users (provider, provider_uid, name, phone, password_hash, avatar, coins, created_at) VALUES ('phone', ?, ?, ?, '', '', ?, ?)",
                (phone, name or f"User {phone[-4:]}", phone, welcome, int(time.time())),
            )
            conn.commit()
            user_id = cur.lastrowid
        user = dict(conn.execute("SELECT id, provider, name, phone, avatar, coins FROM users WHERE id = ?", (user_id,)).fetchone())

    session["user_id"] = user_id
    return jsonify({"user": user})


@app.route("/api/auth/phone", methods=["POST"])
def auth_phone():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "login")
    phone = re.sub(r"\s+", "", (data.get("phone") or "").strip())
    password = (data.get("password") or "").strip()
    name = (data.get("name") or "").strip()

    if len(phone) < 8:
        return jsonify({"error": "សូមបញ្ចូលលេខទូរស័ព្ទឱ្យបានត្រឹមត្រូវ!"}), 400
    if len(password) < 4:
        return jsonify({"error": "សូមបញ្ចូលលេខសម្ងាត់យ៉ាងតិច 4 ខ្ទង់!"}), 400

    pw_hash = hash_pw(password)
    welcome = int(get_setting("welcome_coins", "0") or 0)

    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE provider = 'phone' AND provider_uid = ?", (phone,)).fetchone()
        if mode == "register":
            if row:
                return jsonify({"error": "លេខទូរស័ព្ទនេះបានចុះឈ្មោះរួចហើយ! សូមចុច ចូលប្រើ (Login)។"}), 400
            cur = conn.execute(
                "INSERT INTO users (provider, provider_uid, name, phone, password_hash, avatar, coins, created_at) VALUES ('phone', ?, ?, ?, ?, '', ?, ?)",
                (phone, name or f"User {phone[-4:]}", phone, pw_hash, welcome, int(time.time())),
            )
            conn.commit()
            user_id = cur.lastrowid
        else:
            if not row:
                return jsonify({"error": "មិនទាន់មានគណនីនេះទេ! សូមចុច «ចុះឈ្មោះថ្មី» ជាមុនសិន។"}), 404
            if row["password_hash"] and row["password_hash"] != pw_hash:
                return jsonify({"error": "លេខសម្ងាត់មិនត្រឹមត្រូវទេ!"}), 403
            user_id = row["id"]

        user = dict(conn.execute("SELECT id, provider, name, phone, avatar, coins FROM users WHERE id = ?", (user_id,)).fetchone())

    session["user_id"] = user_id
    return jsonify({"user": user})


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"user": None})
    with get_db() as conn:
        row = conn.execute("SELECT id, provider, name, phone, avatar, coins FROM users WHERE id = ?", (uid,)).fetchone()
    return jsonify({"user": dict(row) if row else None})


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.pop("user_id", None)
    return jsonify({"ok": True})


# --- MOVIES & COINS ---
@app.route("/api/movies", methods=["GET"])
def list_movies():
    uid = session.get("user_id")
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM movies ORDER BY is_featured DESC, id DESC").fetchall()
        unlocked_ids, fav_ids = set(), set()
        if uid:
            unlocked_ids = {r["movie_id"] for r in conn.execute("SELECT movie_id FROM unlocked_movies WHERE user_id = ?", (uid,)).fetchall()}
            fav_ids = {r["movie_id"] for r in conn.execute("SELECT movie_id FROM favorites WHERE user_id = ?", (uid,)).fetchall()}

    movies, categories = [], set()
    for r in rows:
        m = dict(r)
        if m["category"]:
            categories.add(m["category"])
        m["unlocked"] = (m["coin_cost"] == 0) or (m["id"] in unlocked_ids)
        m["is_favorite"] = m["id"] in fav_ids
        if not m["unlocked"]:
            m["video_url"] = ""
        movies.append(m)
    return jsonify({"movies": movies, "categories": sorted(categories)})


@app.route("/api/movies/<int:movie_id>/unlock", methods=["POST"])
def unlock_movie(movie_id):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "សូមចូលគណនី (Login) ជាមុនសិន!", "need_login": True}), 401
    with get_db() as conn:
        movie = conn.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
        if not movie:
            return jsonify({"error": "រកមិនឃើញរឿងនេះទេ!"}), 404
        already = conn.execute("SELECT 1 FROM unlocked_movies WHERE user_id = ? AND movie_id = ?", (uid, movie_id)).fetchone()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if already or movie["coin_cost"] == 0:
            return jsonify({"ok": True, "coins": user["coins"], "video_url": movie["video_url"]})
        cost = int(movie["coin_cost"])
        if user["coins"] < cost:
            return jsonify({"error": f"កាក់មិនគ្រប់គ្រាន់ (ត្រូវការ {cost} កាក់)! សូមបញ្ចូលកាក់តាម QR។", "need_topup": True}), 402
        new_balance = user["coins"] - cost
        conn.execute("UPDATE users SET coins = ? WHERE id = ?", (new_balance, uid))
        conn.execute("INSERT OR IGNORE INTO unlocked_movies (user_id, movie_id, unlocked_at) VALUES (?, ?, ?)", (uid, movie_id, int(time.time())))
        conn.commit()
    return jsonify({"ok": True, "coins": new_balance, "video_url": movie["video_url"]})


@app.route("/api/movies/<int:movie_id>/view", methods=["POST"])
def view_movie(movie_id):
    with get_db() as conn:
        conn.execute("UPDATE movies SET views = views + 1 WHERE id = ?", (movie_id,))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/movies/<int:movie_id>/favorite", methods=["POST"])
def toggle_favorite(movie_id):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "សូមចូលគណនីជាមុនសិន!", "need_login": True}), 401
    with get_db() as conn:
        exists = conn.execute("SELECT 1 FROM favorites WHERE user_id = ? AND movie_id = ?", (uid, movie_id)).fetchone()
        if exists:
            conn.execute("DELETE FROM favorites WHERE user_id = ? AND movie_id = ?", (uid, movie_id))
            fav = False
        else:
            conn.execute("INSERT INTO favorites (user_id, movie_id, created_at) VALUES (?, ?, ?)", (uid, movie_id, int(time.time())))
            fav = True
        conn.commit()
    return jsonify({"ok": True, "is_favorite": fav})


# --- TOP-UP (PENDING UNTIL ADMIN APPROVES) ---
@app.route("/api/topup", methods=["POST"])
def create_topup():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "សូមចូលគណនីជាមុនសិន!", "need_login": True}), 401
    amount_usd = float(request.form.get("amount_usd") or 1)
    coins = int(request.form.get("coins") or 100)
    method = (request.form.get("payment_method") or "QR Payment").strip()
    ref_code = (request.form.get("ref_code") or "").strip()

    receipt_url = ""
    if "receipt" in request.files and request.files["receipt"].filename:
        saved = save_uploaded_file(request.files["receipt"], POSTER_DIR, "receipt")
        if saved:
            receipt_url = f"/media/posters/{saved}"

    with get_db() as conn:
        user = conn.execute("SELECT name FROM users WHERE id = ?", (uid,)).fetchone()
        conn.execute(
            "INSERT INTO topup_requests (user_id, user_name, amount_usd, coins, payment_method, ref_code, receipt_url, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (uid, user["name"], amount_usd, coins, method, ref_code, receipt_url, int(time.time())),
        )
        conn.commit()

    notify_telegram(f"💰 សំណើបញ្ចូលកាក់ថ្មី!\n👤 អ្នកប្រើ: {user['name']}\n💵 ចំនួន: ${amount_usd} -> {coins} កាក់\n🏦 វិធី: {method}\n🔖 Ref: {ref_code or '-'}\nសូមចូល /admin ដើម្បីអនុម័ត!")
    return jsonify({"ok": True, "message": "បានផ្ញើសំណើរួចរាល់! កាក់នឹងចូលគណនីភ្លាមពេល Admin ពិនិត្យលុយចូល និងចុចអនុញ្ញាត។"})


@app.route("/api/topup/history", methods=["GET"])
def topup_history():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"requests": []})
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM topup_requests WHERE user_id = ? ORDER BY id DESC LIMIT 15", (uid,)).fetchall()
    return jsonify({"requests": [dict(r) for r in rows]})


# --- PRIVATE ADMIN APIs (/admin) ---
@app.route("/api/admin/session", methods=["GET", "POST", "DELETE"])
def admin_session():
    if request.method == "GET":
        return jsonify({"authenticated": bool(session.get("is_admin"))})
    if request.method == "DELETE":
        session.pop("is_admin", None)
        return jsonify({"ok": True})
    data = request.get_json(silent=True) or {}
    if (data.get("password") or "") == ADMIN_PASSWORD:
        session["is_admin"] = True
        return jsonify({"ok": True})
    return jsonify({"error": "លេខសម្ងាត់ Admin មិនត្រឹមត្រូវទេ!"}), 403


@app.route("/api/admin/movies", methods=["GET", "POST"])
def admin_movies():
    if not is_admin_authed():
        return jsonify({"error": "Unauthorized"}), 403
    if request.method == "GET":
        with get_db() as conn:
            rows = conn.execute("SELECT * FROM movies ORDER BY id DESC").fetchall()
        return jsonify({"movies": [dict(r) for r in rows]})

    title = (request.form.get("title") or "").strip()
    if not title:
        return jsonify({"error": "សូមបញ្ចូលចំណងជើងរឿង!"}), 400
    description = (request.form.get("description") or "").strip()
    category = (request.form.get("category") or "រឿងថ្មីៗ").strip()
    year = (request.form.get("year") or "2026").strip()
    rating = (request.form.get("rating") or "9.0").strip()
    coin_cost = max(0, int(request.form.get("coin_cost") or 0))
    is_featured = 1 if request.form.get("is_featured") in ("1", "true", "on") else 0

    poster_url = (request.form.get("poster_url") or "").strip()
    if "poster_file" in request.files and request.files["poster_file"].filename:
        fname = save_uploaded_file(request.files["poster_file"], POSTER_DIR, "poster")
        if fname:
            poster_url = f"/media/posters/{fname}"

    video_url = (request.form.get("video_url") or "").strip()
    if "video_file" in request.files and request.files["video_file"].filename:
        fname = save_uploaded_file(request.files["video_file"], VIDEO_DIR, "movie")
        if fname:
            video_url = f"/media/videos/{fname}"

    if not video_url:
        return jsonify({"error": "សូម Upload វីដេអូ ឬដាក់តំណភ្ជាប់វីដេអូ!"}), 400

    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO movies (title, description, category, year, rating, views, coin_cost, poster_url, video_url, is_featured, created_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
            (title, description, category, year, rating, coin_cost, poster_url, video_url, is_featured, int(time.time())),
        )
        conn.commit()
    return jsonify({"ok": True, "id": cur.lastrowid})


@app.route("/api/admin/movies/<int:movie_id>", methods=["PUT", "DELETE"])
def admin_movie_detail(movie_id):
    if not is_admin_authed():
        return jsonify({"error": "Unauthorized"}), 403
    with get_db() as conn:
        if request.method == "DELETE":
            conn.execute("DELETE FROM movies WHERE id = ?", (movie_id,))
            conn.commit()
            return jsonify({"ok": True})
        existing = conn.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Not found"}), 404
        title = (request.form.get("title") or existing["title"]).strip()
        description = (request.form.get("description") or "").strip()
        category = (request.form.get("category") or "រឿងថ្មីៗ").strip()
        year = (request.form.get("year") or "2026").strip()
        rating = (request.form.get("rating") or "9.0").strip()
        coin_cost = max(0, int(request.form.get("coin_cost") or 0))
        is_featured = 1 if request.form.get("is_featured") in ("1", "true", "on") else 0

        poster_url = (request.form.get("poster_url") or existing["poster_url"]).strip()
        if "poster_file" in request.files and request.files["poster_file"].filename:
            fname = save_uploaded_file(request.files["poster_file"], POSTER_DIR, "poster")
            if fname:
                poster_url = f"/media/posters/{fname}"

        video_url = (request.form.get("video_url") or existing["video_url"]).strip()
        if "video_file" in request.files and request.files["video_file"].filename:
            fname = save_uploaded_file(request.files["video_file"], VIDEO_DIR, "movie")
            if fname:
                video_url = f"/media/videos/{fname}"

        conn.execute(
            "UPDATE movies SET title=?, description=?, category=?, year=?, rating=?, coin_cost=?, poster_url=?, video_url=?, is_featured=? WHERE id=?",
            (title, description, category, year, rating, coin_cost, poster_url, video_url, is_featured, movie_id),
        )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/topups", methods=["GET"])
def admin_topups():
    if not is_admin_authed():
        return jsonify({"error": "Unauthorized"}), 403
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM topup_requests ORDER BY id DESC LIMIT 60").fetchall()
        users = conn.execute("SELECT id, name, provider, phone, coins FROM users ORDER BY id DESC LIMIT 60").fetchall()
    return jsonify({"requests": [dict(r) for r in rows], "users": [dict(u) for u in users]})


@app.route("/api/admin/topups/<int:req_id>/<action>", methods=["POST"])
def admin_topup_action(req_id, action):
    if not is_admin_authed():
        return jsonify({"error": "Unauthorized"}), 403
    if action not in ("approve", "reject"):
        return jsonify({"error": "Invalid action"}), 400
    with get_db() as conn:
        req_row = conn.execute("SELECT * FROM topup_requests WHERE id = ?", (req_id,)).fetchone()
        if not req_row:
            return jsonify({"error": "Not found"}), 404
        if req_row["status"] != "pending":
            return jsonify({"error": "សំណើនេះត្រូវបានដោះស្រាយរួចហើយ!"}), 400
        conn.execute("UPDATE topup_requests SET status = ? WHERE id = ?", ("approved" if action == "approve" else "rejected", req_id))
        if action == "approve":
            conn.execute("UPDATE users SET coins = coins + ? WHERE id = ?", (req_row["coins"], req_row["user_id"]))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/users/<int:user_id>/coins", methods=["POST"])
def admin_add_coins(user_id):
    if not is_admin_authed():
        return jsonify({"error": "Unauthorized"}), 403
    data = request.get_json(silent=True) or {}
    delta = int(data.get("coins") or 0)
    with get_db() as conn:
        conn.execute("UPDATE users SET coins = MAX(0, coins + ?) WHERE id = ?", (delta, user_id))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/settings", methods=["POST"])
def admin_save_settings():
    if not is_admin_authed():
        return jsonify({"error": "Unauthorized"}), 403
    fields = ["site_name", "hero_title", "hero_subtitle", "sponsor_text", "payment_note", "welcome_coins", "packages_json", "khqr_url", "logo_url"]
    with get_db() as conn:
        for k in fields:
            val = request.form.get(k)
            if val is not None and val.strip() != "":
                conn.execute("INSERT OR REPLACE INTO settings (key, val) VALUES (?, ?)", (k, val.strip()))
        if "khqr_file" in request.files and request.files["khqr_file"].filename:
            fname = save_uploaded_file(request.files["khqr_file"], POSTER_DIR, "khqr")
            if fname:
                conn.execute("INSERT OR REPLACE INTO settings (key, val) VALUES ('khqr_url', ?)", (f"/media/posters/{fname}",))
        if "logo_file" in request.files and request.files["logo_file"].filename:
            fname = save_uploaded_file(request.files["logo_file"], POSTER_DIR, "logo")
            if fname:
                conn.execute("INSERT OR REPLACE INTO settings (key, val) VALUES ('logo_url', ?)", (f"/media/posters/{fname}",))
        conn.commit()
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
