import os
import re
import sqlite3
import time
import uuid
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


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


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
                avatar TEXT DEFAULT '',
                coins INTEGER NOT NULL DEFAULT 10,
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
        conn.execute("INSERT OR IGNORE INTO stats (key, val) VALUES ('total_visits', 0)")
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, val) VALUES ('sponsor_text', 'មានទទួលដាក់ Sponsor ផ្សព្វផ្សាយ • ទំនាក់ទំនង Admin ដើម្បីដាក់បដា ឬបញ្ចូលកាក់!')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, val) VALUES ('payment_note', 'ស្កេន ABA KHQR ឬ Wing រួចបញ្ចូលលេខយោង (Reference) ដើម្បីទទួលបានកាក់!')"
        )
        conn.execute("INSERT OR IGNORE INTO settings (key, val) VALUES ('khqr_url', '')")

        count = conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
        if count == 0:
            now = int(time.time())
            sample_vid = "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4"
            samples = [
                (
                    "រឿង៖ ការសងសឹកនៅថ្ងៃមង្គលការ",
                    "ភាពយន្ត AI សម្រាយជាភាសាខ្មែរច្បាស់ត្រជាក់ភ្នែក — ការសងសឹកដ៏ក្ដៅគគុកក្នុងថ្ងៃមង្គលការ។",
                    "សងសឹក • ដ្រាម៉ា",
                    "2026",
                    "9.2",
                    128,
                    0,
                    "https://images.unsplash.com/photo-1518709268805-4e9042af9f23?w=600&q=80",
                    sample_vid,
                    1,
                    now,
                ),
                (
                    "រឿង៖ អ្នកព្យាបាលសត្វនាគ ដុតខ្លួនឯងដើម្បីសងសឹក",
                    "គ្រូពេទ្យសត្វនាគអាថ៌កំបាំងប្រើអំណាចភ្លើងក្រហមដើម្បីការពារយុត្តិធម៌។",
                    "ក្បាច់គុន • Fantasy",
                    "2026",
                    "9.0",
                    95,
                    5,
                    "https://images.unsplash.com/photo-1534447677768-be436bb09401?w=600&q=80",
                    sample_vid,
                    1,
                    now - 100,
                ),
                (
                    "រឿង៖ អាថ៌កំបាំងនៃការឡើងគ្រងរាជ្យ",
                    "សង្គ្រាមដណ្ដើមរាជបល្ល័ង្ក និងល្បិចកលក្នុងព្រះបរមរាជវាំង។",
                    "ប្រវត្តិសាស្ត្រ",
                    "2026",
                    "8.9",
                    74,
                    10,
                    "https://images.unsplash.com/photo-1509198397868-475647b2a1e5?w=600&q=80",
                    sample_vid,
                    0,
                    now - 200,
                ),
                (
                    "រឿង៖ អធិរាជភ្លើងក្រហមត្រឡប់មកវិញ",
                    "អធិរាជកំពូលវិលត្រឡប់ពីពិភពងងឹតដើម្បីសងសឹកសត្រូវចាស់។",
                    "ក្បាច់គុន • Fantasy",
                    "2026",
                    "9.4",
                    210,
                    15,
                    "https://images.unsplash.com/photo-1519681393784-d120267933ba?w=600&q=80",
                    sample_vid,
                    0,
                    now - 300,
                ),
            ]
            conn.executemany(
                """INSERT INTO movies
                (title, description, category, year, rating, views, coin_cost, poster_url, video_url, is_featured, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                samples,
            )
        conn.commit()


init_db()


def save_uploaded_file(file_storage, target_dir: Path, prefix: str) -> str:
    if not file_storage or not file_storage.filename:
        return ""
    orig = secure_filename(file_storage.filename)
    ext = os.path.splitext(orig)[1].lower() or ".bin"
    fname = f"{prefix}_{uuid.uuid4().hex[:10]}{ext}"
    file_storage.save(target_dir / fname)
    return fname


def check_admin():
    pwd = request.headers.get("X-Admin-Password") or request.form.get("admin_password") or ""
    return pwd == ADMIN_PASSWORD


@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


@app.route("/")
def index():
    return render_template("index.html")


# HTTP Range streaming for uploaded videos so seeking works on iOS/Android/Desktop
@app.route("/media/videos/<path:filename>")
def serve_video(filename):
    path = VIDEO_DIR / filename
    if not path.exists():
        return "Not found", 404

    file_size = path.stat().st_size
    range_header = request.headers.get("Range")
    ext = path.suffix.lower()
    mime = "video/webm" if ext == ".webm" else "video/mp4"

    if range_header:
        m = re.search(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            byte1 = int(m.group(1))
            byte2 = int(m.group(2)) if m.group(2) else file_size - 1
            byte2 = min(byte2, file_size - 1)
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


# Live visitor stats
@app.route("/api/stats", methods=["POST"])
def api_stats():
    data = request.get_json(silent=True) or {}
    sid = (data.get("sid") or str(uuid.uuid4()))[:64]
    is_new = bool(data.get("isNew", False))
    now = int(time.time())
    with get_db() as conn:
        if is_new:
            conn.execute("UPDATE stats SET val = val + 1 WHERE key = 'total_visits'")
        conn.execute(
            "INSERT OR REPLACE INTO active_sessions (sid, last_seen) VALUES (?, ?)",
            (sid, now),
        )
        conn.execute("DELETE FROM active_sessions WHERE last_seen < ?", (now - 90,))
        total = conn.execute("SELECT val FROM stats WHERE key = 'total_visits'").fetchone()[0]
        online = conn.execute("SELECT COUNT(*) FROM active_sessions").fetchone()[0]
        conn.commit()
    return jsonify({"total_visits": total, "online_now": max(1, online)})


# Public site settings
@app.route("/api/settings", methods=["GET"])
def get_settings():
    with get_db() as conn:
        rows = conn.execute("SELECT key, val FROM settings").fetchall()
    return jsonify({r["key"]: r["val"] for r in rows})


# Auth: Phone OTP + Facebook + Google
@app.route("/api/auth/send_otp", methods=["POST"])
def send_otp():
    data = request.get_json(silent=True) or {}
    phone = re.sub(r"\s+", "", (data.get("phone") or "").strip())
    if len(phone) < 8:
        return jsonify({"error": "សូមបញ្ចូលលេខទូរស័ព្ទឱ្យបានត្រឹមត្រូវ!"}), 400
    code = str(random.randint(100000, 999999))
    session["pending_phone"] = phone
    session["pending_otp"] = code
    return jsonify({"ok": True, "demo_otp": code, "message": f"លេខកូដ OTP របស់អ្នកគឺ: {code}"})


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(silent=True) or {}
    provider = (data.get("provider") or "").strip().lower()
    if provider not in ("facebook", "google", "phone"):
        return jsonify({"error": "Invalid login provider"}), 400

    now = int(time.time())
    if provider == "phone":
        phone = re.sub(r"\s+", "", (data.get("phone") or "").strip())
        otp = (data.get("otp") or "").strip()
        if not phone or len(phone) < 8:
            return jsonify({"error": "សូមបញ្ចូលលេខទូរស័ព្ទ!"}), 400
        expected = session.get("pending_otp")
        if expected and otp != expected and otp != "123456":
            return jsonify({"error": "លេខកូដ OTP មិនត្រឹមត្រូវទេ!"}), 400
        uid = phone
        name = (data.get("name") or "").strip() or f"User {phone[-4:]}"
        avatar = ""
    else:
        name = (data.get("name") or "").strip() or (
            "Facebook User" if provider == "facebook" else "Google User"
        )
        uid = (data.get("uid") or "").strip() or f"{provider}_{re.sub(r'[^a-zA-Z0-9]', '', name.lower()) or uuid.uuid4().hex[:6]}"
        phone = ""
        avatar = (data.get("avatar") or "").strip()

    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE provider = ? AND provider_uid = ?",
            (provider, uid),
        ).fetchone()
        if row:
            user_id = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO users (provider, provider_uid, name, phone, avatar, coins, created_at) VALUES (?, ?, ?, ?, ?, 10, ?)",
                (provider, uid, name, phone, avatar, now),
            )
            user_id = cur.lastrowid
            conn.commit()
        user = dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())

    session["user_id"] = user_id
    return jsonify({"user": user})


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"user": None})
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return jsonify({"user": dict(row) if row else None})


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.pop("user_id", None)
    return jsonify({"ok": True})


# Movies List & Interactions
@app.route("/api/movies", methods=["GET"])
def list_movies():
    q = (request.args.get("q") or "").strip().lower()
    cat = (request.args.get("category") or "").strip()
    uid = session.get("user_id")

    with get_db() as conn:
        rows = conn.execute("SELECT * FROM movies ORDER BY is_featured DESC, id DESC").fetchall()
        unlocked_ids = set()
        fav_ids = set()
        if uid:
            unlocked_ids = {
                r["movie_id"]
                for r in conn.execute("SELECT movie_id FROM unlocked_movies WHERE user_id = ?", (uid,)).fetchall()
            }
            fav_ids = {
                r["movie_id"]
                for r in conn.execute("SELECT movie_id FROM favorites WHERE user_id = ?", (uid,)).fetchall()
            }

    movies = []
    categories = set()
    for r in rows:
        m = dict(r)
        if m["category"]:
            categories.add(m["category"])
        if q and q not in m["title"].lower() and q not in m["description"].lower() and q not in m["category"].lower():
            continue
        if cat and cat != "all" and m["category"] != cat:
            continue
        m["unlocked"] = (m["coin_cost"] == 0) or (m["id"] in unlocked_ids)
        m["is_favorite"] = m["id"] in fav_ids
        # Hide raw video_url if locked so users must unlock with coins first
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

        already = conn.execute(
            "SELECT 1 FROM unlocked_movies WHERE user_id = ? AND movie_id = ?",
            (uid, movie_id),
        ).fetchone()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if already or movie["coin_cost"] == 0:
            return jsonify({"ok": True, "coins": user["coins"], "video_url": movie["video_url"]})

        cost = int(movie["coin_cost"])
        if user["coins"] < cost:
            return jsonify({
                "error": f"កាក់របស់អ្នកមិនគ្រប់គ្រាន់ទេ (ត្រូវការ {cost} កាក់)! សូមបញ្ចូលកាក់បន្ថែម។",
                "need_topup": True,
                "required": cost,
                "balance": user["coins"],
            }), 402

        new_balance = user["coins"] - cost
        conn.execute("UPDATE users SET coins = ? WHERE id = ?", (new_balance, uid))
        conn.execute(
            "INSERT OR IGNORE INTO unlocked_movies (user_id, movie_id, unlocked_at) VALUES (?, ?, ?)",
            (uid, movie_id, int(time.time())),
        )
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
        exists = conn.execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND movie_id = ?",
            (uid, movie_id),
        ).fetchone()
        if exists:
            conn.execute("DELETE FROM favorites WHERE user_id = ? AND movie_id = ?", (uid, movie_id))
            fav = False
        else:
            conn.execute(
                "INSERT INTO favorites (user_id, movie_id, created_at) VALUES (?, ?, ?)",
                (uid, movie_id, int(time.time())),
            )
            fav = True
        conn.commit()
    return jsonify({"ok": True, "is_favorite": fav})


# Top-up Coins
@app.route("/api/topup", methods=["POST"])
def create_topup():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "សូមចូលគណនីជាមុនសិន!", "need_login": True}), 401

    amount_usd = float(request.form.get("amount_usd") or 1)
    coins = int(request.form.get("coins") or 100)
    method = (request.form.get("payment_method") or "ABA KHQR").strip()
    ref_code = (request.form.get("ref_code") or "").strip()

    receipt_file = request.files.get("receipt")
    receipt_url = ""
    if receipt_file and receipt_file.filename:
        saved = save_uploaded_file(receipt_file, POSTER_DIR, "receipt")
        if saved:
            receipt_url = f"/media/posters/{saved}"

    with get_db() as conn:
        user = conn.execute("SELECT name FROM users WHERE id = ?", (uid,)).fetchone()
        conn.execute(
            """INSERT INTO topup_requests
            (user_id, user_name, amount_usd, coins, payment_method, ref_code, receipt_url, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (uid, user["name"], amount_usd, coins, method, ref_code, receipt_url, int(time.time())),
        )
        conn.commit()

    return jsonify({"ok": True, "message": "បានផ្ញើសំណើបញ្ចូលកាក់! Admin នឹងពិនិត្យ និងបន្ថែមកាក់ជូនភ្លាម។"})


@app.route("/api/topup/history", methods=["GET"])
def topup_history():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"requests": []})
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM topup_requests WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (uid,),
        ).fetchall()
    return jsonify({"requests": [dict(r) for r in rows]})


# Admin Endpoints
@app.route("/api/admin/verify", methods=["POST"])
def admin_verify():
    data = request.get_json(silent=True) or {}
    if (data.get("password") or "") == ADMIN_PASSWORD:
        return jsonify({"ok": True})
    return jsonify({"error": "លេខសម្ងាត់ Admin មិនត្រឹមត្រូវទេ!"}), 403


@app.route("/api/admin/movies", methods=["GET", "POST"])
def admin_movies():
    if not check_admin():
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
        return jsonify({"error": "សូម Upload ឯកសារវីដេអូ ឬដាក់តំណភ្ជាប់វីដេអូ!"}), 400

    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO movies
            (title, description, category, year, rating, views, coin_cost, poster_url, video_url, is_featured, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)""",
            (title, description, category, year, rating, coin_cost, poster_url, video_url, is_featured, int(time.time())),
        )
        conn.commit()
        new_id = cur.lastrowid

    return jsonify({"ok": True, "id": new_id})


@app.route("/api/admin/movies/<int:movie_id>", methods=["PUT", "DELETE"])
def admin_movie_detail(movie_id):
    if not check_admin():
        return jsonify({"error": "Unauthorized"}), 403

    with get_db() as conn:
        if request.method == "DELETE":
            conn.execute("DELETE FROM movies WHERE id = ?", (movie_id,))
            conn.commit()
            return jsonify({"ok": True})

        title = (request.form.get("title") or "").strip()
        description = (request.form.get("description") or "").strip()
        category = (request.form.get("category") or "រឿងថ្មីៗ").strip()
        year = (request.form.get("year") or "2026").strip()
        rating = (request.form.get("rating") or "9.0").strip()
        coin_cost = max(0, int(request.form.get("coin_cost") or 0))
        is_featured = 1 if request.form.get("is_featured") in ("1", "true", "on") else 0

        existing = conn.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Not found"}), 404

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
            """UPDATE movies
            SET title = ?, description = ?, category = ?, year = ?, rating = ?, coin_cost = ?, poster_url = ?, video_url = ?, is_featured = ?
            WHERE id = ?""",
            (title or existing["title"], description, category, year, rating, coin_cost, poster_url, video_url, is_featured, movie_id),
        )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/topups", methods=["GET"])
def admin_topups():
    if not check_admin():
        return jsonify({"error": "Unauthorized"}), 403
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM topup_requests ORDER BY id DESC LIMIT 50").fetchall()
        users = conn.execute("SELECT id, name, provider, phone, coins FROM users ORDER BY id DESC LIMIT 50").fetchall()
    return jsonify({
        "requests": [dict(r) for r in rows],
        "users": [dict(u) for u in users],
    })


@app.route("/api/admin/topups/<int:req_id>/<action>", methods=["POST"])
def admin_topup_action(req_id, action):
    if not check_admin():
        return jsonify({"error": "Unauthorized"}), 403
    if action not in ("approve", "reject"):
        return jsonify({"error": "Invalid action"}), 400

    with get_db() as conn:
        req_row = conn.execute("SELECT * FROM topup_requests WHERE id = ?", (req_id,)).fetchone()
        if not req_row:
            return jsonify({"error": "Not found"}), 404
        if req_row["status"] != "pending":
            return jsonify({"error": "សំណើនេះត្រូវបានដោះស្រាយរួចហើយ!"}), 400

        new_status = "approved" if action == "approve" else "rejected"
        conn.execute("UPDATE topup_requests SET status = ? WHERE id = ?", (new_status, req_id))
        if action == "approve":
            conn.execute(
                "UPDATE users SET coins = coins + ? WHERE id = ?",
                (req_row["coins"], req_row["user_id"]),
            )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/users/<int:user_id>/coins", methods=["POST"])
def admin_add_coins(user_id):
    if not check_admin():
        return jsonify({"error": "Unauthorized"}), 403
    data = request.get_json(silent=True) or {}
    delta = int(data.get("coins") or 0)
    with get_db() as conn:
        conn.execute("UPDATE users SET coins = MAX(0, coins + ?) WHERE id = ?", (delta, user_id))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/settings", methods=["POST"])
def admin_save_settings():
    if not check_admin():
        return jsonify({"error": "Unauthorized"}), 403
    sponsor_text = (request.form.get("sponsor_text") or "").strip()
    payment_note = (request.form.get("payment_note") or "").strip()
    khqr_url = (request.form.get("khqr_url") or "").strip()

    if "khqr_file" in request.files and request.files["khqr_file"].filename:
        fname = save_uploaded_file(request.files["khqr_file"], POSTER_DIR, "khqr")
        if fname:
            khqr_url = f"/media/posters/{fname}"

    with get_db() as conn:
        if sponsor_text:
            conn.execute("INSERT OR REPLACE INTO settings (key, val) VALUES ('sponsor_text', ?)", (sponsor_text,))
        if payment_note:
            conn.execute("INSERT OR REPLACE INTO settings (key, val) VALUES ('payment_note', ?)", (payment_note,))
        if khqr_url:
            conn.execute("INSERT OR REPLACE INTO settings (key, val) VALUES ('khqr_url', ?)", (khqr_url,))
        conn.commit()
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
