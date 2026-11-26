"""
SmartStudy Planner - Flask Backend
Run: python app.py
API runs at http://localhost:5000
"""

from flask import Flask, request, jsonify, render_template, session
import json, os, hashlib, sqlite3
from datetime import datetime, date
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY environment variable is not set")

DB_PATH = os.path.join(os.path.dirname(__file__), "smartstudy.db")

# ─── Database ────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            xp INTEGER DEFAULT 0,
            level INTEGER DEFAULT 1,
            streak INTEGER DEFAULT 0,
            last_login DATE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            subject TEXT DEFAULT 'General',
            completed INTEGER DEFAULT 0,
            xp_reward INTEGER DEFAULT 10,
            due_date DATE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS badges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            badge_name TEXT NOT NULL,
            earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS study_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            minutes INTEGER DEFAULT 0,
            subject TEXT DEFAULT 'General',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    """)
    conn.commit()
    conn.close()

def hash_pw(pw):
    return generate_password_hash(pw)

def xp_to_level(xp):
    return max(1, xp // 100 + 1)

def award_badges(user_id, conn):
    c = conn.cursor()
    user = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    task_count = c.execute("SELECT COUNT(*) FROM tasks WHERE user_id=? AND completed=1", (user_id,)).fetchone()[0]
    existing = {r["badge_name"] for r in c.execute("SELECT badge_name FROM badges WHERE user_id=?", (user_id,)).fetchall()}
    new_badges = []
    rules = [
        ("🏆 First Quest", task_count >= 1),
        ("⚔️ Study Warrior", task_count >= 10),
        ("💎 XP Hunter", user["xp"] >= 500),
        ("🌟 Level 5 Achiever", user["level"] >= 5),
        ("🔥 Streak Master", user["streak"] >= 7),
        ("🎯 Century Club", task_count >= 100),
    ]
    for name, cond in rules:
        if cond and name not in existing:
            c.execute("INSERT INTO badges (user_id, badge_name) VALUES (?,?)", (user_id, name))
            new_badges.append(name)
    conn.commit()
    return new_badges

# ─── Auth ─────────────────────────────────────────────────────────────────────

@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.json or {}
    username = data.get("username", "").strip()
    email = data.get("email", "").strip()
    password = data.get("password", "")
    if not all([username, email, password]):
        return jsonify({"error": "All fields required"}), 400
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO users (username, email, password_hash, last_login) VALUES (?,?,?,?)",
            (username, email, hash_pw(password), date.today())
        )
        conn.commit()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        session["user_id"] = user["id"]
        return jsonify({"message": "Account created!", "user": {"id": user["id"], "username": username, "xp": 0, "level": 1, "streak": 0}})
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username or email already exists"}), 409
    finally:
        conn.close()

@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    email = data.get("email", "").strip()
    password = data.get("password", "")
    conn = get_db()
user = conn.execute("SELECT * FROM users WHERE email=?",
                    (email,)).fetchone()

if not user or not check_password_hash(user["password_hash"], password):
    conn.close()
    return jsonify({"error": "Invalid email or password"}), 401

    today = date.today()
    last = user["last_login"]
    streak = user["streak"]
    if last:
        delta = (today - date.fromisoformat(str(last))).days
        streak = streak + 1 if delta == 1 else (streak if delta == 0 else 1)
    conn.execute("UPDATE users SET last_login=?, streak=? WHERE id=?", (today, streak, user["id"]))
    conn.commit()
    session["user_id"] = user["id"]
    conn.close()
    return jsonify({"message": f"Welcome back, {user['username']}!",
                    "user": {"id": user["id"], "username": user["username"],
                             "xp": user["xp"], "level": user["level"], "streak": streak}})

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})

@app.route("/api/me", methods=["GET"])
def me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    badges = conn.execute("SELECT badge_name, earned_at FROM badges WHERE user_id=? ORDER BY earned_at DESC", (uid,)).fetchall()
    conn.close()
    return jsonify({
        "id": user["id"], "username": user["username"], "email": user["email"],
        "xp": user["xp"], "level": user["level"], "streak": user["streak"],
        "badges": [{"name": b["badge_name"], "earned_at": b["earned_at"]} for b in badges]
    })

# ─── Tasks ────────────────────────────────────────────────────────────────────

@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    tasks = conn.execute("SELECT * FROM tasks WHERE user_id=? ORDER BY completed ASC, created_at DESC", (uid,)).fetchall()
    conn.close()
    return jsonify([dict(t) for t in tasks])

@app.route("/api/tasks", methods=["POST"])
def add_task():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    data = request.json or {}
    title = data.get("title", "").strip()
    if not title:
        return jsonify({"error": "Title required"}), 400
    conn = get_db()
    conn.execute("INSERT INTO tasks (user_id, title, subject, due_date) VALUES (?,?,?,?)",
                 (uid, title, data.get("subject", "General"), data.get("due_date")))
    conn.commit()
    task = conn.execute("SELECT * FROM tasks WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    conn.close()
    return jsonify(dict(task)), 201

@app.route("/api/tasks/<int:task_id>/complete", methods=["POST"])
def complete_task(task_id):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    task = conn.execute("SELECT * FROM tasks WHERE id=? AND user_id=?", (task_id, uid)).fetchone()
    if not task:
        conn.close()
        return jsonify({"error": "Task not found"}), 404
    if task["completed"]:
        conn.close()
        return jsonify({"error": "Already completed"}), 400
    xp = task["xp_reward"]
    conn.execute("UPDATE tasks SET completed=1 WHERE id=?", (task_id,))
    conn.execute("UPDATE users SET xp = xp + ? WHERE id=?", (xp, uid))
    user_xp = conn.execute("SELECT xp FROM users WHERE id=?", (uid,)).fetchone()[0]
    new_level = xp_to_level(user_xp)
    conn.execute("UPDATE users SET level=? WHERE id=?", (new_level, uid))
    conn.commit()
    new_badges = award_badges(uid, conn)
    conn.close()
    return jsonify({"xp_earned": xp, "new_badges": new_badges, "new_level": new_level, "total_xp": user_xp})

@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    conn.execute("DELETE FROM tasks WHERE id=? AND user_id=?", (task_id, uid))
    conn.commit()
    conn.close()
    return jsonify({"message": "Task deleted"})

# ─── Leaderboard ─────────────────────────────────────────────────────────────

@app.route("/api/leaderboard", methods=["GET"])
def leaderboard():
    conn = get_db()
    rows = conn.execute("SELECT username, xp, level, streak FROM users ORDER BY xp DESC LIMIT 10").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

# ─── Study Sessions ──────────────────────────────────────────────────────────

@app.route("/api/sessions", methods=["POST"])
def log_session():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    data = request.json or {}
    minutes = int(data.get("minutes", 0))
    subject = data.get("subject", "General")
    if minutes <= 0:
        return jsonify({"error": "Minutes must be > 0"}), 400
    xp = (minutes // 5) * 5
    conn = get_db()
    conn.execute("INSERT INTO study_sessions (user_id, minutes, subject) VALUES (?,?,?)", (uid, minutes, subject))
    conn.execute("UPDATE users SET xp = xp + ? WHERE id=?", (xp, uid))
    user_xp = conn.execute("SELECT xp FROM users WHERE id=?", (uid,)).fetchone()[0]
    new_level = xp_to_level(user_xp)
    conn.execute("UPDATE users SET level=? WHERE id=?", (new_level, uid))
    conn.commit()
    new_badges = award_badges(uid, conn)
    conn.close()
    return jsonify({"xp_earned": xp, "new_badges": new_badges, "new_level": new_level})

@app.route("/api/stats", methods=["GET"])
def stats():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    total_minutes = conn.execute("SELECT COALESCE(SUM(minutes),0) FROM study_sessions WHERE user_id=?", (uid,)).fetchone()[0]
    done_tasks = conn.execute("SELECT COUNT(*) FROM tasks WHERE user_id=? AND completed=1", (uid,)).fetchone()[0]
    badge_count = conn.execute("SELECT COUNT(*) FROM badges WHERE user_id=?", (uid,)).fetchone()[0]
    conn.close()
    return jsonify({"total_minutes": total_minutes, "completed_tasks": done_tasks, "badges": badge_count})

# ─── Serve Frontend ──────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/login")
def login_page():
    return render_template("login.html")


@app.route("/signup")
def signup_page():
    return render_template("signup.html")


@app.route("/dashboard")
def dashboard_page():
    return render_template("dashboard.html")


@app.route("/leaderboard")
def leaderboard_page():
    return render_template("leaderboard.html")


@app.route("/badges")
def achievements_page():
    return render_template("badges.html")


@app.route("/contact")
def contact_page():
    return render_template("contact.html")

@app.route("/features")
def features_page():
    return render_template("features.html")


@app.route("/free")
def free_page():
    return render_template("free.html")


@app.route("/pricing")
def pricing_page():
    return render_template("pricing.html")


if __name__ == "__main__":
    init_db()
    print("\n🎮 SmartStudy backend running at http://localhost:5000\n")
    app.run(debug=True, port=5000)
