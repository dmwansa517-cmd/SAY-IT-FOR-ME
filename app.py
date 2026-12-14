import os
import secrets
import sqlite3
from pathlib import Path
from urllib.parse import quote

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "say_it_for_me.db"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,
)

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS invitations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                public_code TEXT UNIQUE NOT NULL,
                owner_code TEXT UNIQUE NOT NULL,
                sender_name TEXT NOT NULL,
                invitation_type TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invitation_id INTEGER NOT NULL,
                recipient_name TEXT NOT NULL,
                answer TEXT NOT NULL,
                date_idea TEXT NOT NULL DEFAULT '',
                reply_message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(invitation_id) REFERENCES invitations(id)
            )
        """)

def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]

@app.context_processor
def inject_helpers():
    return {"csrf": csrf_token}

@app.get("/")
def home():
    return render_template("home.html")

@app.post("/create")
def create_invitation():
    if request.form.get("website"):  # simple honeypot
        abort(400)
    if request.form.get("csrf") != session.get("csrf"):
        abort(400)

    sender = request.form.get("sender_name", "").strip()[:60]
    kind = request.form.get("invitation_type", "A little confession").strip()
    message = request.form.get("message", "").strip()[:1200]

    allowed = {
        "A little confession", "A date invitation",
        "A relationship invitation", "An apology", "A second chance"
    }
    if kind not in allowed or not message:
        flash("Please choose an invitation type and write your message.")
        return redirect(url_for("home"))

    public_code = secrets.token_urlsafe(9)
    owner_code = secrets.token_urlsafe(24)

    with db() as conn:
        conn.execute(
            """INSERT INTO invitations
               (public_code, owner_code, sender_name, invitation_type, message)
               VALUES (?, ?, ?, ?, ?)""",
            (public_code, owner_code, sender or "Someone", kind, message),
        )

    return redirect(url_for("created", public_code=public_code, owner_code=owner_code))

@app.get("/created/<public_code>/<owner_code>")
def created(public_code, owner_code):
    with db() as conn:
        invitation = conn.execute(
            "SELECT * FROM invitations WHERE public_code=? AND owner_code=?",
            (public_code, owner_code),
        ).fetchone()
    if not invitation:
        abort(404)
    public_link = url_for("invitation", public_code=public_code, _external=True)
    inbox_link = url_for("inbox", owner_code=owner_code, _external=True)
    share_text = f"You've received a little invitation. Open it here: {public_link}"
    whatsapp_link = "https://wa.me/?text=" + quote(share_text)
    return render_template(
        "created.html",
        public_link=public_link,
        inbox_link=inbox_link,
        whatsapp_link=whatsapp_link,
    )

@app.get("/i/<public_code>")
def invitation(public_code):
    with db() as conn:
        item = conn.execute(
            "SELECT * FROM invitations WHERE public_code=?", (public_code,)
        ).fetchone()
    if not item:
        abort(404)
    return render_template("invitation.html", item=item)

@app.post("/i/<public_code>/respond")
def respond(public_code):
    if request.form.get("website"):
        abort(400)
    if request.form.get("csrf") != session.get("csrf"):
        abort(400)

    with db() as conn:
        item = conn.execute(
            "SELECT * FROM invitations WHERE public_code=?", (public_code,)
        ).fetchone()
        if not item:
            abort(404)

        recipient = request.form.get("recipient_name", "").strip()[:60] or "A visitor"
        answer = request.form.get("answer", "")
        date_idea = request.form.get("date_idea", "").strip()[:100]
        reply = request.form.get("reply_message", "").strip()[:800]

        if answer not in {"Yes, I'd like to", "Let's get to know each other first",
                          "I'm not ready", "No, thank you"}:
            abort(400)

        conn.execute(
            """INSERT INTO responses
               (invitation_id, recipient_name, answer, date_idea, reply_message)
               VALUES (?, ?, ?, ?, ?)""",
            (item["id"], recipient, answer, date_idea, reply),
        )

    return render_template("thanks.html")

@app.get("/inbox/<owner_code>")
def inbox(owner_code):
    with db() as conn:
        item = conn.execute(
            "SELECT * FROM invitations WHERE owner_code=?", (owner_code,)
        ).fetchone()
        if not item:
            abort(404)
        responses = conn.execute(
            """SELECT * FROM responses WHERE invitation_id=?
               ORDER BY created_at DESC""",
            (item["id"],),
        ).fetchall()
    return render_template("inbox.html", item=item, responses=responses)

@app.errorhandler(404)
def not_found(_error):
    return render_template("not_found.html"), 404

if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
