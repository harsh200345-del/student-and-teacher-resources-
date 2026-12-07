import base64
import json
import mimetypes
import os
import re
import sqlite3
from functools import wraps
from urllib.parse import unquote

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template_string,
    request,
    session,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "students.db")

app = Flask(__name__)
app.secret_key = os.environ.get("EDUSPHERE_SECRET_KEY", "edusphere-campus-portal-dev-key-2026")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB upload limit


# =========================================================
# DATABASE HELPERS & INITIALIZATION
# =========================================================

def get_db():
    """Return a SQLite connection with row dictionary access."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create all required tables and seed initial sample records if empty."""
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fullname TEXT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            course TEXT NOT NULL,
            year TEXT NOT NULL,
            specialization TEXT NOT NULL,
            password TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS teachers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fullname TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            course TEXT NOT NULL,
            year TEXT NOT NULL,
            specialization TEXT NOT NULL,
            password TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            semester TEXT NOT NULL,
            code TEXT NOT NULL,
            subject_name TEXT NOT NULL,
            department TEXT NOT NULL,
            subject_type TEXT NOT NULL,
            lecture_link TEXT,
            notes_link TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS uploaded_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            mimetype TEXT NOT NULL,
            data BLOB NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            course TEXT NOT NULL DEFAULT 'ALL',
            branch TEXT NOT NULL DEFAULT 'ALL',
            year TEXT NOT NULL DEFAULT 'ALL',
            roll_no TEXT DEFAULT '',
            date_str TEXT NOT NULL,
            file_name TEXT DEFAULT '',
            file_url TEXT DEFAULT '',
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            exam_type TEXT NOT NULL,
            course TEXT NOT NULL,
            semester TEXT NOT NULL,
            subject TEXT NOT NULL,
            date_str TEXT NOT NULL,
            file_name TEXT DEFAULT '',
            file_url TEXT DEFAULT '',
            description TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS help_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_name TEXT NOT NULL,
            student_email TEXT NOT NULL,
            query_type TEXT NOT NULL,
            subject_name TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            portal_name TEXT NOT NULL,
            student_name TEXT NOT NULL,
            student_id TEXT DEFAULT '',
            course TEXT DEFAULT '',
            year TEXT DEFAULT '',
            branch TEXT DEFAULT '',
            rating TEXT DEFAULT '',
            notes_arrangement TEXT DEFAULT '',
            lec_arrangement TEXT DEFAULT '',
            teacher_content TEXT DEFAULT '',
            comments TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS report_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            roll_no TEXT UNIQUE NOT NULL,
            enroll_no TEXT DEFAULT '',
            name TEXT NOT NULL,
            hindi_name TEXT DEFAULT '-',
            father_name TEXT DEFAULT '',
            gender TEXT DEFAULT 'M',
            degree TEXT NOT NULL,
            year TEXT NOT NULL,
            semester TEXT NOT NULL,
            marks_json TEXT NOT NULL DEFAULT '{}',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS course_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fullname TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            program TEXT NOT NULL,
            branch TEXT NOT NULL,
            qualifications TEXT DEFAULT '',
            statement TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Submitted',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS kv_store (
            store_key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    seed_defaults(conn)
    conn.close()


def seed_defaults(conn):
    """Populate initial sample notices, exams, and report card if tables are empty."""
    cur = conn.cursor()

    if cur.execute("SELECT COUNT(*) FROM notices").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT INTO notices (title, category, course, branch, year, roll_no, date_str, file_name, file_url, content)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "AKTU Odd Semester Examination Schedule",
                    "Academic",
                    "ALL",
                    "ALL",
                    "ALL",
                    "",
                    "2026-08-18",
                    "",
                    "",
                    "All affiliated college students are informed that the end-semester examinations will begin next month. Check circular for details.",
                ),
                (
                    "TCS & Infosys Campus Drive for B.Tech CSE/IT",
                    "Placement",
                    "B.Tech",
                    "Computer Science & Engineering (CSE)",
                    "4th Year",
                    "",
                    "2026-08-17",
                    "",
                    "",
                    "Registration open for 4th-year B.Tech CSE and IT students through ERP login.",
                ),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM exams").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT INTO exams (title, exam_type, course, semester, subject, date_str, file_name, file_url, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "Data Structures Previous Year Question Paper (2024-25)",
                    "PYQ",
                    "B.Tech",
                    "Semester 3",
                    "Data Structures",
                    "2026-08-18",
                    "",
                    "",
                    "Official AKTU end-semester question paper covering Trees, Graphs, Sorting, and Dynamic Programming.",
                ),
                (
                    "Operating Systems Online Sessional Quiz",
                    "Quiz",
                    "B.Tech",
                    "Semester 4",
                    "Operating Systems",
                    "2026-08-17",
                    "",
                    "",
                    "Timed online quiz covering CPU scheduling algorithms (FCFS, SJF, Round Robin) and Deadlocks.",
                ),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM report_cards").fetchone()[0] == 0:
        sample_marks = {
            "BAS101": {"internal": 26, "external": 52},
            "BAS103": {"internal": 24, "external": 48},
            "BEC101": {"internal": 25, "external": 55},
            "BME101": {"internal": 27, "external": 50},
            "BAS151": {"internal": 28, "external": 42},
            "BEC151": {"internal": 26, "external": 45},
            "BAS202": {"internal": 23, "external": 46},
            "BAS203": {"internal": 25, "external": 50},
            "BEE201": {"internal": 22, "external": 44},
            "BCS201": {"internal": 28, "external": 60},
            "BAS292": {"internal": 27, "external": 45},
            "BEE251": {"internal": 26, "external": 44},
            "KCS301": {"internal": 25, "external": 58},
            "KCS302": {"internal": 24, "external": 52},
            "KAS301": {"internal": 26, "external": 56},
            "KOE031": {"internal": 27, "external": 50},
            "KCS351": {"internal": 28, "external": 44},
        }
        cur.execute(
            """
            INSERT INTO report_cards (roll_no, enroll_no, name, hindi_name, father_name, gender, degree, year, semester, marks_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "2501530100045",
                "R250153010045",
                "HARSH MANI PANDEY",
                "हर्ष मणि पांडेय",
                "RAKESH PANDEY",
                "M",
                "btech",
                "2",
                "3",
                json.dumps(sample_marks),
            ),
        )

    conn.commit()


init_db()


# =========================================================
# FILE UPLOAD & RESOLUTION HELPERS
# =========================================================

def save_uploaded_blob(filename, mimetype, raw_bytes):
    """Store an uploaded file in SQLite and return (file_id, safe_filename, url)."""
    safe_name = secure_filename(filename or "upload.bin") or "upload.bin"
    if not mimetype:
        mimetype = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO uploaded_files (filename, mimetype, data) VALUES (?, ?, ?)",
        (safe_name, mimetype, raw_bytes),
    )
    file_id = cur.lastrowid
    conn.commit()
    conn.close()
    return file_id, safe_name, f"/api/files/{file_id}/{safe_name}"


def save_data_url_if_present(file_name, file_data):
    """Persist a base64 data URL (if provided) into uploaded_files and return (file_name, file_url)."""
    if not file_data:
        return file_name or "", ""
    if file_data.startswith("/api/files/") or file_data.startswith("http"):
        return file_name or "", file_data
    match = re.match(r"^data:([^;]+);base64,(.+)$", file_data, re.S)
    if not match:
        return file_name or "", file_data
    mimetype = match.group(1)
    try:
        raw = base64.b64decode(match.group(2))
    except Exception:
        return file_name or "", ""
    _, safe_name, url = save_uploaded_blob(file_name or "attachment", mimetype, raw)
    return safe_name, url


def resolve_html_file(requested_name):
    """Resolve an HTML filename in BASE_DIR with exact, case-insensitive, and space-normalized fallback."""
    clean_name = unquote(requested_name).lstrip("/")
    if not clean_name or ".." in clean_name or "/" in clean_name or "\\" in clean_name:
        return None
    if not clean_name.lower().endswith(".html"):
        return None

    direct = os.path.join(BASE_DIR, clean_name)
    if os.path.isfile(direct):
        return direct

    target_lower = clean_name.lower()
    target_norm = re.sub(r"\s+", " ", target_lower).strip()
    for entry in os.listdir(BASE_DIR):
        full = os.path.join(BASE_DIR, entry)
        if not os.path.isfile(full):
            continue
        if entry.lower() == target_lower:
            return full
        if re.sub(r"\s+", " ", entry.lower()).strip() == target_norm:
            return full
    return None


def load_all_kv():
    """Fetch all persisted key-value JSON entries for page hydration."""
    conn = get_db()
    rows = conn.execute("SELECT store_key, value_json FROM kv_store").fetchall()
    conn.close()
    result = {}
    for row in rows:
        try:
            result[row["store_key"]] = json.loads(row["value_json"])
        except Exception:
            pass
    return result


def inject_portal_bridge(html_text, filename):
    """Inject SQLite KV hydration data and the portal-bridge script cleanly into an HTML page."""
    kv_json = json.dumps(load_all_kv()).replace("</", "<\\/")
    user_json = json.dumps(
        {
            "role": session.get("user_role"),
            "username": session.get("username"),
            "fullname": session.get("fullname"),
            "course": session.get("course"),
            "year": session.get("year"),
            "specialization": session.get("specialization"),
        }
    ).replace("</", "<\\/")
    bridge_head = (
        f"<script>window.__PORTAL_KV__={kv_json};"
        f"window.__PORTAL_USER__={user_json};"
        f"window.__PORTAL_PAGE__={json.dumps(filename)};</script>\n"
        f'<script src="/portal-bridge.js"></script>\n'
    )
    if re.search(r"<head[^>]*>", html_text, re.I):
        return re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + "\n" + bridge_head, html_text, count=1, flags=re.I)
    return bridge_head + html_text


# =========================================================
# AUTHENTICATION & USER ROUTES
# =========================================================

def _register_user(table_name):
    data = request.get_json(silent=True) or {}
    fullname = (data.get("fullname") or "").strip()
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip()
    course = (data.get("course") or "").strip()
    year = (data.get("year") or "").strip()
    specialization = (data.get("specialization") or "").strip()
    password = data.get("password") or ""

    if not all([fullname, username, email, course, year, specialization, password]):
        return jsonify({"success": False, "message": "All fields are required."}), 400

    hashed_password = generate_password_hash(password)
    conn = get_db()
    try:
        conn.execute(
            f"""
            INSERT INTO {table_name} (fullname, username, email, course, year, specialization, password)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (fullname, username, email, course, year, specialization, hashed_password),
        )
        conn.commit()
        return jsonify({"success": True, "message": "Registration successful!"})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "message": "ID or Email already exists."}), 400
    finally:
        conn.close()


def _login_user(table_name, role):
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    course = (data.get("course") or "").strip()
    year = (data.get("year") or "").strip()
    specialization = (data.get("specialization") or "").strip()
    password = data.get("password") or ""

    if not all([username, course, year, specialization, password]):
        return jsonify({"success": False, "message": "All fields are required."}), 400

    conn = get_db()
    user = conn.execute(f"SELECT * FROM {table_name} WHERE username = ?", (username,)).fetchone()
    conn.close()

    if not user or not check_password_hash(user["password"], password):
        return jsonify({"success": False, "message": "Invalid ID or Password."}), 401

    if user["course"] != course or user["year"] != year or user["specialization"] != specialization:
        return (
            jsonify(
                {
                    "success": False,
                    "message": (
                        f"Course, Year, or Specialization does not match your registered profile "
                        f"({user['course']} / {user['year']} / {user['specialization']})."
                    ),
                }
            ),
            400,
        )

    session["user_role"] = role
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["fullname"] = user["fullname"]
    session["email"] = user["email"]
    session["course"] = user["course"]
    session["year"] = user["year"]
    session["specialization"] = user["specialization"]

    return jsonify(
        {
            "success": True,
            "message": "Login successful!",
            "user": {
                "role": role,
                "username": user["username"],
                "fullname": user["fullname"],
                "email": user["email"],
                "course": user["course"],
                "year": user["year"],
                "specialization": user["specialization"],
            },
        }
    )


@app.route("/api/register", methods=["POST"])
def register_student():
    return _register_user("students")


@app.route("/api/login", methods=["POST"])
def login_student():
    return _login_user("students", "student")


@app.route("/api/teacher/register", methods=["POST"])
def register_teacher():
    return _register_user("teachers")


@app.route("/api/teacher/login", methods=["POST"])
def login_teacher():
    return _login_user("teachers", "teacher")


@app.route("/api/forgot-password", methods=["POST"])
def forgot_password():
    data = request.get_json(silent=True) or {}
    role = data.get("role", "student")
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip()
    new_password = data.get("new_password") or ""

    if not all([username, email, new_password]):
        return jsonify({"success": False, "message": "ID, registered email, and new password are required."}), 400

    table = "teachers" if role == "teacher" else "students"
    conn = get_db()
    user = conn.execute(
        f"SELECT id FROM {table} WHERE username = ? AND LOWER(email) = LOWER(?)",
        (username, email),
    ).fetchone()
    if not user:
        conn.close()
        return jsonify({"success": False, "message": "No matching account found for that ID and email."}), 404

    conn.execute(
        f"UPDATE {table} SET password = ? WHERE id = ?",
        (generate_password_hash(new_password), user["id"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Password updated successfully. You can now log in."})


@app.route("/api/me", methods=["GET"])
def current_user():
    if not session.get("user_role"):
        return jsonify({"authenticated": False, "user": None})
    return jsonify(
        {
            "authenticated": True,
            "user": {
                "role": session.get("user_role"),
                "username": session.get("username"),
                "fullname": session.get("fullname"),
                "email": session.get("email"),
                "course": session.get("course"),
                "year": session.get("year"),
                "specialization": session.get("specialization"),
            },
        }
    )


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"success": True, "message": "Logged out successfully."})


# =========================================================
# FILE UPLOAD & SERVING ROUTES
# =========================================================

@app.route("/api/upload", methods=["POST"])
def upload_file():
    if "file" in request.files and request.files["file"].filename:
        f = request.files["file"]
        raw = f.read()
        file_id, safe_name, url = save_uploaded_blob(f.filename, f.mimetype, raw)
        return jsonify({"success": True, "id": file_id, "filename": safe_name, "url": url})

    data = request.get_json(silent=True) or {}
    file_name = data.get("filename") or ""
    file_data = data.get("fileData") or ""
    if file_data:
        safe_name, url = save_data_url_if_present(file_name, file_data)
        if url:
            return jsonify({"success": True, "filename": safe_name, "url": url})
    return jsonify({"success": False, "message": "No file provided."}), 400


@app.route("/api/files/<int:file_id>/<path:filename>", methods=["GET"])
def serve_uploaded_file(file_id, filename):
    conn = get_db()
    row = conn.execute("SELECT filename, mimetype, data FROM uploaded_files WHERE id = ?", (file_id,)).fetchone()
    conn.close()
    if not row:
        abort(404)
    return Response(
        row["data"],
        mimetype=row["mimetype"],
        headers={"Content-Disposition": f'inline; filename="{row["filename"]}"'},
    )


def _pdf_escape(text):
    return (
        (text or "")
        .encode("latin-1", "replace")
        .decode("latin-1")
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def _wrap_lines(text, width=78):
    words = (text or "").split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= width:
            cur = f"{cur} {w}".strip()
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def build_study_guide_pdf(code, subject, unit, topic, branch="AKTU B.Tech"):
    """Generate a valid single-page PDF 1.4 study guide with exact xref byte offsets."""
    content_lines = [
        ("F2", 16, "EduSphere - AKTU Unit Study Notes"),
        ("F1", 10, f"Program / Branch: {branch}"),
        ("F2", 12, f"Subject: {code} - {subject}"),
        ("F2", 11, f"Module: {unit}"),
        ("F1", 10, "-" * 78),
        ("F2", 11, "Syllabus Topics Covered:"),
    ]
    for line in _wrap_lines(topic, 76):
        content_lines.append(("F1", 10, "  * " + line))

    content_lines.extend([
        ("F1", 10, ""),
        ("F2", 11, "Unit Preparation Summary:"),
        ("F1", 10, "  1. Review core definitions, mathematical formulations, and diagrams."),
        ("F1", 10, "  2. Practice AKTU previous year 2-mark and 10-mark questions for this unit."),
        ("F1", 10, "  3. Complete related lab exercises / implementation problems where applicable."),
        ("F1", 10, "  4. Use the Teacher Upload Center on this page to attach custom faculty PDFs."),
        ("F1", 10, ""),
        ("F1", 9, "Generated by EduSphere Academic Portal (student.py)"),
    ])

    stream_cmds = ["BT"]
    y = 755
    for font, size, txt in content_lines:
        if y < 60:
            break
        stream_cmds.append(f"/{font} {size} Tf")
        stream_cmds.append(f"1 0 0 1 50 {y} Tm")
        stream_cmds.append(f"({_pdf_escape(txt)}) Tj")
        y -= (size + 8)
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1") + stream_bytes + b"\nendstream\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_start = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


@app.route("/api/notes/pdf", methods=["GET"])
def serve_unit_study_pdf():
    code = (request.args.get("code") or "AKTU").strip()
    subject = (request.args.get("subject") or "Subject Notes").strip()
    unit = (request.args.get("unit") or "Unit 1").strip()
    topic = (request.args.get("topic") or "Syllabus unit overview and key concepts.").strip()
    branch = (request.args.get("branch") or "AKTU B.Tech").strip()
    pdf_bytes = build_study_guide_pdf(code, subject, unit, topic, branch)
    safe_fname = secure_filename(f"{code}_{unit}_Notes.pdf") or "Unit_Notes.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_fname}"'},
    )


# =========================================================
# NOTICES API
# =========================================================

@app.route("/api/notices", methods=["GET", "POST"])
def notices_collection():
    conn = get_db()
    if request.method == "GET":
        rows = conn.execute("SELECT * FROM notices ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify(
            {
                "success": True,
                "notices": [
                    {
                        "id": r["id"],
                        "title": r["title"],
                        "category": r["category"],
                        "course": r["course"],
                        "branch": r["branch"],
                        "year": r["year"],
                        "rollNo": r["roll_no"],
                        "date": r["date_str"],
                        "fileName": r["file_name"],
                        "fileData": r["file_url"],
                        "content": r["content"],
                    }
                    for r in rows
                ],
            }
        )

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    category = (data.get("category") or "Academic").strip()
    course = (data.get("course") or "ALL").strip()
    branch = (data.get("branch") or "ALL").strip()
    year = (data.get("year") or "ALL").strip()
    roll_no = (data.get("rollNo") or "").strip()
    date_str = (data.get("date") or "").strip()
    content = (data.get("content") or "").strip()
    file_name, file_url = save_data_url_if_present(data.get("fileName", ""), data.get("fileData", ""))

    if not title or not content:
        conn.close()
        return jsonify({"success": False, "message": "Title and content are required."}), 400

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO notices (title, category, course, branch, year, roll_no, date_str, file_name, file_url, content)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (title, category, course, branch, year, roll_no, date_str, file_name, file_url, content),
    )
    new_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify(
        {
            "success": True,
            "notice": {
                "id": new_id,
                "title": title,
                "category": category,
                "course": course,
                "branch": branch,
                "year": year,
                "rollNo": roll_no,
                "date": date_str,
                "fileName": file_name,
                "fileData": file_url,
                "content": content,
            },
        }
    )


@app.route("/api/notices/<int:notice_id>", methods=["DELETE"])
def delete_notice(notice_id):
    conn = get_db()
    conn.execute("DELETE FROM notices WHERE id = ?", (notice_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


# =========================================================
# EXAM PORTAL API
# =========================================================

@app.route("/api/exams", methods=["GET", "POST"])
def exams_collection():
    conn = get_db()
    if request.method == "GET":
        rows = conn.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify(
            {
                "success": True,
                "exams": [
                    {
                        "id": r["id"],
                        "title": r["title"],
                        "type": r["exam_type"],
                        "course": r["course"],
                        "semester": r["semester"],
                        "subject": r["subject"],
                        "date": r["date_str"],
                        "fileName": r["file_name"],
                        "fileData": r["file_url"],
                        "desc": r["description"],
                    }
                    for r in rows
                ],
            }
        )

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    exam_type = (data.get("type") or "PYQ").strip()
    course = (data.get("course") or "").strip()
    semester = (data.get("semester") or "").strip()
    subject = (data.get("subject") or "").strip()
    date_str = (data.get("date") or "").strip()
    desc = (data.get("desc") or "").strip()
    file_name, file_url = save_data_url_if_present(data.get("fileName", ""), data.get("fileData", ""))

    if not all([title, course, semester, subject]):
        conn.close()
        return jsonify({"success": False, "message": "Title, course, semester, and subject are required."}), 400

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO exams (title, exam_type, course, semester, subject, date_str, file_name, file_url, description)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (title, exam_type, course, semester, subject, date_str, file_name, file_url, desc),
    )
    new_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify(
        {
            "success": True,
            "exam": {
                "id": new_id,
                "title": title,
                "type": exam_type,
                "course": course,
                "semester": semester,
                "subject": subject,
                "date": date_str,
                "fileName": file_name,
                "fileData": file_url,
                "desc": desc,
            },
        }
    )


@app.route("/api/exams/<int:exam_id>", methods=["DELETE"])
def delete_exam(exam_id):
    conn = get_db()
    conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


# =========================================================
# HELP DESK TICKETS API
# =========================================================

@app.route("/api/tickets", methods=["GET", "POST"])
def tickets_collection():
    conn = get_db()
    if request.method == "GET":
        rows = conn.execute("SELECT * FROM help_tickets ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify({"success": True, "tickets": [dict(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    student_name = (data.get("studentName") or "").strip()
    student_email = (data.get("studentEmail") or "").strip()
    query_type = (data.get("queryType") or "").strip()
    subject_name = (data.get("subjectName") or "").strip()
    message = (data.get("message") or "").strip()

    if not all([student_name, student_email, query_type, subject_name, message]):
        conn.close()
        return jsonify({"success": False, "message": "All ticket fields are required."}), 400

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO help_tickets (student_name, student_email, query_type, subject_name, message)
        VALUES (?, ?, ?, ?, ?)
        """,
        (student_name, student_email, query_type, subject_name, message),
    )
    ticket_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"success": True, "ticket_id": ticket_id, "message": "Support ticket saved successfully."})


@app.route("/api/tickets/<int:ticket_id>", methods=["PATCH"])
def update_ticket_status(ticket_id):
    data = request.get_json(silent=True) or {}
    status = (data.get("status") or "Resolved").strip()
    conn = get_db()
    conn.execute("UPDATE help_tickets SET status = ? WHERE id = ?", (status, ticket_id))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "status": status})


# =========================================================
# FEEDBACK API
# =========================================================

@app.route("/api/feedback", methods=["GET", "POST"])
def feedback_collection():
    conn = get_db()
    if request.method == "GET":
        rows = conn.execute("SELECT * FROM feedback ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify({"success": True, "feedback": [dict(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    portal_name = (data.get("portalName") or "General").strip()
    student_name = (data.get("studentName") or data.get("name") or "Anonymous").strip()
    student_id = (data.get("studentId") or "").strip()
    course = (data.get("course") or "").strip()
    year = (data.get("year") or "").strip()
    branch = (data.get("branch") or "").strip()
    rating = str(data.get("rating") or data.get("overallRating") or "").strip()
    notes_arr = (data.get("notesArrangement") or "").strip()
    lec_arr = (data.get("lecArrangement") or "").strip()
    teacher_content = (data.get("teacherContent") or "").strip()
    comments = (data.get("suggestion") or data.get("comments") or "").strip()

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO feedback (
            portal_name, student_name, student_id, course, year, branch,
            rating, notes_arrangement, lec_arrangement, teacher_content, comments
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            portal_name,
            student_name,
            student_id,
            course,
            year,
            branch,
            rating,
            notes_arr,
            lec_arr,
            teacher_content,
            comments,
        ),
    )
    fid = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"success": True, "id": fid, "message": "Feedback saved successfully."})


# =========================================================
# REPORT CARDS API
# =========================================================

def _row_to_student_card(row):
    return {
        "rollNo": row["roll_no"],
        "enrollNo": row["enroll_no"],
        "name": row["name"],
        "hindiName": row["hindi_name"],
        "fatherName": row["father_name"],
        "gender": row["gender"],
        "degree": row["degree"],
        "year": row["year"],
        "semester": row["semester"],
        "marks": json.loads(row["marks_json"] or "{}"),
    }


@app.route("/api/report-cards", methods=["GET", "POST"])
def report_cards_collection():
    conn = get_db()
    if request.method == "GET":
        roll_no = (request.args.get("rollNo") or "").strip()
        if roll_no:
            row = conn.execute("SELECT * FROM report_cards WHERE roll_no = ?", (roll_no,)).fetchone()
            conn.close()
            if not row:
                return jsonify({"success": False, "message": "Student record not found."}), 404
            return jsonify({"success": True, "student": _row_to_student_card(row)})

        rows = conn.execute("SELECT * FROM report_cards ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify({"success": True, "students": [_row_to_student_card(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    roll_no = (data.get("rollNo") or "").strip()
    name = (data.get("name") or "").strip()
    degree = (data.get("degree") or "btech").strip()
    year = str(data.get("year") or "1").strip()
    semester = str(data.get("semester") or "1").strip()
    if not roll_no or not name:
        conn.close()
        return jsonify({"success": False, "message": "Roll number and name are required."}), 400

    enroll_no = (data.get("enrollNo") or f"R{roll_no}").strip()
    hindi_name = (data.get("hindiName") or "-").strip()
    father_name = (data.get("fatherName") or "").strip()
    gender = (data.get("gender") or "M").strip()
    marks_json = json.dumps(data.get("marks") or {})

    conn.execute(
        """
        INSERT INTO report_cards (roll_no, enroll_no, name, hindi_name, father_name, gender, degree, year, semester, marks_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(roll_no) DO UPDATE SET
            enroll_no=excluded.enroll_no,
            name=excluded.name,
            hindi_name=excluded.hindi_name,
            father_name=excluded.father_name,
            gender=excluded.gender,
            degree=excluded.degree,
            year=excluded.year,
            semester=excluded.semester,
            marks_json=excluded.marks_json,
            updated_at=CURRENT_TIMESTAMP
        """,
        (roll_no, enroll_no, name, hindi_name, father_name, gender, degree, year, semester, marks_json),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Report card saved successfully."})


# =========================================================
# COURSE APPLICATIONS API
# =========================================================

@app.route("/api/applications", methods=["GET", "POST"])
def applications_collection():
    conn = get_db()
    if request.method == "GET":
        rows = conn.execute("SELECT * FROM course_applications ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify({"success": True, "applications": [dict(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    fullname = (data.get("fullname") or "").strip()
    email = (data.get("email") or "").strip()
    phone = (data.get("phone") or "").strip()
    program = (data.get("program") or "MBA").strip()
    branch = (data.get("branch") or "").strip()
    qualifications = (data.get("qualifications") or "").strip()
    statement = (data.get("statement") or "").strip()

    if not all([fullname, email, phone, branch]):
        conn.close()
        return jsonify({"success": False, "message": "Name, email, phone, and specialization are required."}), 400

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO course_applications (fullname, email, phone, program, branch, qualifications, statement)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (fullname, email, phone, program, branch, qualifications, statement),
    )
    app_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"success": True, "id": app_id, "message": "Application submitted successfully!"})


# =========================================================
# SUBJECTS & KV SYNC API (Connects all 30+ branch/attendance portals)
# =========================================================

@app.route("/api/subjects", methods=["GET", "POST"])
def subjects_collection():
    conn = get_db()
    if request.method == "GET":
        rows = conn.execute("SELECT * FROM subjects ORDER BY id DESC").fetchall()
        conn.close()
        return jsonify({"success": True, "subjects": [dict(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO subjects (semester, code, subject_name, department, subject_type, lecture_link, notes_link)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data.get("semester", ""),
            data.get("code", ""),
            data.get("subject_name", ""),
            data.get("department", ""),
            data.get("subject_type", "Theory"),
            data.get("lecture_link", ""),
            data.get("notes_link", ""),
        ),
    )
    sid = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"success": True, "id": sid})


@app.route("/api/kv", methods=["GET"])
def kv_list():
    return jsonify({"success": True, "data": load_all_kv()})


@app.route("/api/kv/<path:store_key>", methods=["GET", "PUT", "DELETE"])
def kv_item(store_key):
    conn = get_db()
    if request.method == "GET":
        row = conn.execute("SELECT value_json FROM kv_store WHERE store_key = ?", (store_key,)).fetchone()
        conn.close()
        if not row:
            return jsonify({"success": True, "value": None})
        return jsonify({"success": True, "value": json.loads(row["value_json"])})

    if request.method == "DELETE":
        conn.execute("DELETE FROM kv_store WHERE store_key = ?", (store_key,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})

    data = request.get_json(silent=True) or {}
    value = data.get("value")
    if value is None:
        conn.close()
        return jsonify({"success": False, "message": "Missing value"}), 400
    value_json = value if isinstance(value, str) else json.dumps(value)
    conn.execute(
        """
        INSERT INTO kv_store (store_key, value_json, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(store_key) DO UPDATE SET value_json=excluded.value_json, updated_at=CURRENT_TIMESTAMP
        """,
        (store_key, value_json),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True})


# =========================================================
# SHARED CLIENT BRIDGE SCRIPT
# =========================================================

PORTAL_BRIDGE_JS = r"""
(function () {
  if (window.__PORTAL_BRIDGE_LOADED__) return;
  window.__PORTAL_BRIDGE_LOADED__ = true;

  // 1. Hydrate localStorage synchronously from SQLite snapshot injected by Flask
  try {
    const kv = window.__PORTAL_KV__ || {};
    Object.keys(kv).forEach((k) => {
      const val = typeof kv[k] === 'string' ? kv[k] : JSON.stringify(kv[k]);
      Storage.prototype.setItem.call(window.localStorage, k, val);
    });
  } catch (e) {}

  // 2. Sync localStorage writes back to SQLite (/api/kv/<key>)
  const origSetItem = Storage.prototype.setItem;
  const origRemoveItem = Storage.prototype.removeItem;
  const syncTimers = {};

  Storage.prototype.setItem = function (key, value) {
    origSetItem.call(this, key, value);
    if (this === window.localStorage && key && !key.startsWith('__')) {
      clearTimeout(syncTimers[key]);
      syncTimers[key] = setTimeout(() => {
        fetch('/api/kv/' + encodeURIComponent(key), {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ value: String(value) }),
        }).catch(() => {});
      }, 150);
    }
  };

  Storage.prototype.removeItem = function (key) {
    origRemoveItem.call(this, key);
    if (this === window.localStorage && key) {
      fetch('/api/kv/' + encodeURIComponent(key), { method: 'DELETE' }).catch(() => {});
    }
  };

  // 3. Auto-connect feedback forms and subject upload forms once DOM is ready
  document.addEventListener('DOMContentLoaded', () => {
    const pageName = (window.__PORTAL_PAGE__ || '').toLowerCase();

    // Inject compact EduSphere quick navigation bar (if not already present)
    if (!document.getElementById('edusphere-quick-nav') && pageName !== 'student portal.html') {
      const bar = document.createElement('div');
      bar.id = 'edusphere-quick-nav';
      bar.style.cssText = [
        'position:sticky', 'top:0', 'z-index:9999',
        'background:rgba(15,23,42,0.95)', 'backdrop-filter:blur(10px)',
        'border-bottom:1px solid #334155', 'padding:8px 16px',
        'display:flex', 'flex-wrap:wrap', 'align-items:center',
        'justify-content:space-between', 'gap:8px',
        'font-family:Segoe UI,system-ui,sans-serif', 'font-size:13px', 'color:#f8fafc'
      ].join(';');

      const user = window.__PORTAL_USER__ || {};
      const dashHref = user.role === 'teacher' ? '/dashboard.html' : (user.role === 'student' ? '/student_dashboard.html' : '/student.html');
      const dashLabel = user.role ? ('Dashboard (' + (user.username || user.role) + ')') : 'Student Login';

      bar.innerHTML = `
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
          <a href="/" style="color:#38bdf8;font-weight:800;text-decoration:none;font-size:14px;">🎓 EduSphere</a>
          <a href="/courses.html" style="color:#cbd5e1;text-decoration:none;">Courses</a>
          <a href="/btech branch.html" style="color:#cbd5e1;text-decoration:none;">B.Tech</a>
          <a href="/MTECH HOME PAGE.HTML" style="color:#cbd5e1;text-decoration:none;">M.Tech</a>
          <a href="/notice portal .html" style="color:#cbd5e1;text-decoration:none;">Notices</a>
          <a href="/exam portal .html" style="color:#cbd5e1;text-decoration:none;">Exams</a>
          <a href="/student report card.html" style="color:#cbd5e1;text-decoration:none;">Report Card</a>
          <a href="/HELP DESK.HTML" style="color:#cbd5e1;text-decoration:none;">Help Desk</a>
        </div>
        <div style="display:flex;align-items:center;gap:10px;">
          <a href="${dashHref}" style="background:#2563eb;color:#fff;padding:4px 10px;border-radius:999px;text-decoration:none;font-weight:600;font-size:12px;">${dashLabel}</a>
          <a href="/teacher login.html" style="background:#334155;color:#e2e8f0;padding:4px 10px;border-radius:999px;text-decoration:none;font-weight:600;font-size:12px;">Teacher Portal</a>
        </div>
      `;
      document.body.insertBefore(bar, document.body.firstChild);
    }

    // Remove stray/broken duplicate inline bottom nav blocks if hidden inside invalid tags
    if (pageName.includes('feedback') || pageName.includes('thank you')) {
      const forms = document.querySelectorAll('form');
      forms.forEach((form) => {
        if (form.dataset.apiBound) return;
        form.dataset.apiBound = '1';
        form.addEventListener('submit', () => {
          const val = (selectors) => {
            for (const s of selectors) {
              const el = form.querySelector(s) || document.getElementById(s.replace('#', ''));
              if (el && el.value !== undefined) return el.value;
            }
            return '';
          };
          const checkedVal = (name) => {
            const el = form.querySelector(`input[name="${name}"]:checked`);
            return el ? el.value : '';
          };
          const payload = {
            portalName: document.title || pageName,
            studentName: val(['#studentName', '#name']),
            studentId: val(['#studentId']),
            course: val(['#course']),
            year: val(['#year', '#btechYear', '#bcaYear', '#bcomYear', '#bbaYear', '#mtechYear', '#bpharmYear']),
            branch: val(['#branch', '#btechBranch', '#bcaBranch', '#bcomBranch', '#bbaBranch', '#mtechBranch', '#bpharmBranch']),
            rating: checkedVal('rating') || val(['#overallRating']),
            notesArrangement: checkedVal('notesArrangement'),
            lecArrangement: checkedVal('lecArrangement'),
            teacherContent: checkedVal('teacherContent'),
            suggestion: val(['#suggestionBox', '#suggestion', '#comments']),
          };
          fetch('/api/feedback', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          }).catch(() => {});
        });
      });
    }

    // Persist file uploads & video links on static subject pages (like ECE 2nd Year)
    if (typeof window.handleUpload === 'function' && window.handleUpload.length === 2) {
      const storageKey = 'page_uploads_' + pageName;
      const saved = JSON.parse(window.localStorage.getItem(storageKey) || '[]');
      const applyUploadToRow = (entry) => {
        const row = document.querySelector(`tr[data-code="${entry.code}"]`);
        if (!row) return;
        const unitList = row.querySelector('.unit-list');
        if (!unitList) return;
        if (entry.unit && !isNaN(parseInt(entry.unit))) {
          const items = unitList.querySelectorAll('.unit-item');
          const targetItem = items[parseInt(entry.unit) - 1];
          if (targetItem) {
            const linksSpan = targetItem.querySelector('.unit-links');
            if (linksSpan) {
              linksSpan.innerHTML = `<a href="${entry.videoUrl}" target="_blank" rel="noopener">Video</a> | <a href="${entry.fileUrl || '#'}" target="_blank" rel="noopener">Notes (${entry.fileName})</a>`;
            }
          }
        } else {
          const newUnit = document.createElement('div');
          newUnit.className = 'unit-item';
          newUnit.innerHTML = `<span>Updated Lab Resource</span><span class="unit-links"><a href="${entry.videoUrl}" target="_blank" rel="noopener">Video Playlist</a> | <a href="${entry.fileUrl || '#'}" target="_blank" rel="noopener">Manual (${entry.fileName})</a></span>`;
          unitList.appendChild(newUnit);
        }
      };
      saved.forEach(applyUploadToRow);

      const origHandleUpload = window.handleUpload;
      window.handleUpload = async function (event, form) {
        event.preventDefault();
        const row = form.closest('tr');
        const code = row ? (row.dataset.code || '') : '';
        const select = form.querySelector('select');
        const unit = select ? select.value : '';
        const textInput = form.querySelector('input[type="text"]');
        const fileInput = form.querySelector('input[type="file"]');
        const videoUrl = textInput ? textInput.value : '';
        let fileName = 'Uploaded File';
        let fileUrl = '#';
        if (fileInput && fileInput.files && fileInput.files[0]) {
          const fd = new FormData();
          fd.append('file', fileInput.files[0]);
          try {
            const res = await fetch('/api/upload', { method: 'POST', body: fd });
            const data = await res.json();
            if (data.success) {
              fileName = data.filename;
              fileUrl = data.url;
            }
          } catch (e) {}
        }
        const entry = { code, unit, videoUrl, fileName, fileUrl };
        saved.push(entry);
        window.localStorage.setItem(storageKey, JSON.stringify(saved));
        applyUploadToRow(entry);
        alert(`Successfully uploaded & saved content for ${code || 'Subject'}!`);
        form.reset();
      };
    }
  });
})();
"""


@app.route("/portal-bridge.js")
def portal_bridge_js():
    return Response(PORTAL_BRIDGE_JS, mimetype="application/javascript")


# =========================================================
# DASHBOARDS & APPLICATION PAGE
# =========================================================

COURSE_PAGE_MAP = {
    "BTech": "/btech branch.html",
    "B.Tech": "/btech branch.html",
    "MTech": "/MTECH HOME PAGE.HTML",
    "M.Tech": "/MTECH HOME PAGE.HTML",
    "BCA": "/bca.html",
    "BBA": "/bba.html",
    "MBA": "/mba.html",
    "BCom": "/bcom.html",
    "B.Com": "/bcom.html",
    "B Pharma": "/B PHARAMA COURSE.HTML",
    "B.Pharma": "/B PHARAMA COURSE.HTML",
}

ATTENDANCE_PAGE_MAP = {
    "BTech": "/Attendece 1st year portal .HTML",
    "MTech": "/attendence tracer of mtech 1st year.html",
    "BCA": "/attendence tracker of bca.html",
    "BBA": "/attendence tracker of bba.html",
    "BCom": "/attendence tracker of bcom.html",
    "B.Com": "/attendence tracker of bcom.html",
    "B Pharma": "/attendence tracker of b pharma.html",
    "MBA": "/mba.html",
}

STUDENT_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Student Dashboard - EduSphere</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen font-sans">
  <nav class="bg-slate-900/90 border-b border-slate-800 px-6 py-4 flex flex-wrap justify-between items-center gap-4">
    <div class="flex items-center gap-4">
      <a href="/" class="text-xl font-extrabold text-sky-400">🎓 EduSphere</a>
      <span class="text-xs px-2.5 py-1 rounded-full bg-sky-500/15 text-sky-300 border border-sky-500/30 font-semibold">Student Dashboard</span>
    </div>
    <div class="flex items-center gap-3">
      <a href="/" class="text-sm text-slate-300 hover:text-white">Home</a>
      <a href="/courses.html" class="text-sm text-slate-300 hover:text-white">Courses</a>
      {% if user %}
      <button onclick="logout()" class="bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold px-4 py-2 rounded-lg transition">Logout</button>
      {% else %}
      <a href="/student.html" class="bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold px-4 py-2 rounded-lg transition">Log In</a>
      {% endif %}
    </div>
  </nav>

  <main class="max-w-6xl mx-auto px-6 py-8 space-y-8">
    {% if user %}
    <section class="bg-gradient-to-r from-blue-900/60 to-indigo-900/60 border border-blue-500/30 rounded-2xl p-6 flex flex-wrap justify-between items-center gap-4">
      <div>
        <p class="text-xs uppercase tracking-wider text-sky-300 font-bold">Welcome Back</p>
        <h1 class="text-2xl sm:text-3xl font-extrabold mt-1">{{ user.fullname }}</h1>
        <p class="text-slate-300 text-sm mt-1">
          ID: <strong class="text-white">{{ user.username }}</strong> ·
          {{ user.course }} ({{ user.year }}) · {{ user.specialization }}
        </p>
      </div>
      <div class="flex flex-wrap gap-3">
        <a href="{{ course_link }}" class="bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-sm px-4 py-2.5 rounded-xl transition">📚 My Course Portal</a>
        <a href="{{ attendance_link }}" class="bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-sm px-4 py-2.5 rounded-xl transition">📅 Attendance</a>
      </div>
    </section>
    {% else %}
    <section class="bg-amber-950/50 border border-amber-500/40 rounded-2xl p-6 flex flex-wrap justify-between items-center gap-4">
      <div>
        <h1 class="text-xl font-bold text-amber-200">You are browsing in Guest Preview Mode</h1>
        <p class="text-amber-100/80 text-sm mt-1">Sign in with your registered Student Roll Number / ID to personalize your dashboard.</p>
      </div>
      <a href="/student.html" class="bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-sm px-5 py-2.5 rounded-xl transition">Go to Student Login</a>
    </section>
    {% endif %}

    <section class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
      <a href="{{ course_link }}" class="bg-slate-900 border border-slate-800 hover:border-sky-500/60 rounded-2xl p-5 transition block">
        <div class="text-2xl mb-2">📚</div>
        <h2 class="font-bold text-lg">Subjects & Unit Notes</h2>
        <p class="text-slate-400 text-sm mt-1">Access unit-wise PDFs, lab manuals, and curated video lectures.</p>
      </a>
      <a href="{{ attendance_link }}" class="bg-slate-900 border border-slate-800 hover:border-emerald-500/60 rounded-2xl p-5 transition block">
        <div class="text-2xl mb-2">✅</div>
        <h2 class="font-bold text-lg">Attendance Tracker</h2>
        <p class="text-slate-400 text-sm mt-1">Check subject-wise attendance percentage and daily logs.</p>
      </a>
      <a href="/exam portal .html" class="bg-slate-900 border border-slate-800 hover:border-indigo-500/60 rounded-2xl p-5 transition block">
        <div class="text-2xl mb-2">📝</div>
        <h2 class="font-bold text-lg">Exam & PYQ Portal</h2>
        <p class="text-slate-400 text-sm mt-1">Download previous year question papers and attempt sessional quizzes.</p>
      </a>
      <a href="/notice portal .html" class="bg-slate-900 border border-slate-800 hover:border-amber-500/60 rounded-2xl p-5 transition block">
        <div class="text-2xl mb-2">📢</div>
        <h2 class="font-bold text-lg">Notice & Placement Board</h2>
        <p class="text-slate-400 text-sm mt-1">Stay updated with university circulars and campus placement drives.</p>
      </a>
      <a href="/student report card.html" class="bg-slate-900 border border-slate-800 hover:border-purple-500/60 rounded-2xl p-5 transition block">
        <div class="text-2xl mb-2">📊</div>
        <h2 class="font-bold text-lg">Student Report Card</h2>
        <p class="text-slate-400 text-sm mt-1">View semester marksheets, SGPA, and grades by roll number.</p>
      </a>
      <a href="/HELP DESK.HTML" class="bg-slate-900 border border-slate-800 hover:border-rose-500/60 rounded-2xl p-5 transition block">
        <div class="text-2xl mb-2">🆘</div>
        <h2 class="font-bold text-lg">Help Desk & Feedback</h2>
        <p class="text-slate-400 text-sm mt-1">Submit support tickets or share feedback on notes and lectures.</p>
      </a>
    </section>

    <section class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6">
        <div class="flex justify-between items-center mb-4">
          <h3 class="font-bold text-lg">Latest Academic & Placement Notices</h3>
          <a href="/notice portal .html" class="text-xs text-sky-400 hover:underline">View All →</a>
        </div>
        <div class="space-y-3">
          {% for n in notices %}
          <div class="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
            <div class="flex justify-between items-center text-xs text-slate-400 mb-1">
              <span class="font-semibold text-sky-400">{{ n.category }} · {{ n.course }}</span>
              <span>{{ n.date_str }}</span>
            </div>
            <h4 class="font-semibold text-sm">{{ n.title }}</h4>
            <p class="text-xs text-slate-400 mt-1">{{ n.content }}</p>
          </div>
          {% endfor %}
        </div>
      </div>

      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6">
        <div class="flex justify-between items-center mb-4">
          <h3 class="font-bold text-lg">Recent Exams & Question Papers</h3>
          <a href="/exam portal .html" class="text-xs text-sky-400 hover:underline">View All →</a>
        </div>
        <div class="space-y-3">
          {% for ex in exams %}
          <div class="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
            <div class="flex justify-between items-center text-xs text-slate-400 mb-1">
              <span class="font-semibold text-emerald-400">{{ ex.exam_type }} · {{ ex.course }} ({{ ex.semester }})</span>
              <span>{{ ex.date_str }}</span>
            </div>
            <h4 class="font-semibold text-sm">{{ ex.title }}</h4>
            <p class="text-xs text-slate-400 mt-1">{{ ex.subject }} — {{ ex.description }}</p>
          </div>
          {% endfor %}
        </div>
      </div>
    </section>
  </main>

  <script>
    async function logout() {
      await fetch('/api/logout', { method: 'POST' });
      window.location.href = '/student.html';
    }
  </script>
</body>
</html>"""

TEACHER_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Faculty Dashboard - EduSphere</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen font-sans">
  <nav class="bg-slate-900/90 border-b border-slate-800 px-6 py-4 flex flex-wrap justify-between items-center gap-4">
    <div class="flex items-center gap-4">
      <a href="/" class="text-xl font-extrabold text-emerald-400">🎓 EduSphere Faculty</a>
      <span class="text-xs px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-semibold">Faculty Dashboard</span>
    </div>
    <div class="flex items-center gap-3">
      <a href="/" class="text-sm text-slate-300 hover:text-white">Home</a>
      <a href="/courses.html" class="text-sm text-slate-300 hover:text-white">Courses</a>
      {% if user %}
      <button onclick="logout()" class="bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold px-4 py-2 rounded-lg transition">Logout</button>
      {% else %}
      <a href="/teacher login.html" class="bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold px-4 py-2 rounded-lg transition">Faculty Login</a>
      {% endif %}
    </div>
  </nav>

  <main class="max-w-7xl mx-auto px-6 py-8 space-y-8">
    {% if user %}
    <section class="bg-gradient-to-r from-emerald-900/50 to-teal-900/50 border border-emerald-500/30 rounded-2xl p-6 flex flex-wrap justify-between items-center gap-4">
      <div>
        <p class="text-xs uppercase tracking-wider text-emerald-300 font-bold">Faculty Control Center</p>
        <h1 class="text-2xl sm:text-3xl font-extrabold mt-1">{{ user.fullname }}</h1>
        <p class="text-slate-300 text-sm mt-1">
          Faculty ID: <strong class="text-white">{{ user.username }}</strong> ·
          {{ user.course }} ({{ user.year }}) · {{ user.specialization }}
        </p>
      </div>
      <div class="flex flex-wrap gap-3">
        <a href="/notice portal .html" class="bg-indigo-500 hover:bg-indigo-400 text-white font-bold text-xs px-4 py-2.5 rounded-xl transition">📢 Publish Notice</a>
        <a href="/exam portal .html" class="bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-xs px-4 py-2.5 rounded-xl transition">📝 Publish Exam / PYQ</a>
        <a href="/student report card.html" class="bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs px-4 py-2.5 rounded-xl transition">📊 Update Marks</a>
      </div>
    </section>
    {% else %}
    <section class="bg-amber-950/50 border border-amber-500/40 rounded-2xl p-6 flex flex-wrap justify-between items-center gap-4">
      <div>
        <h1 class="text-xl font-bold text-amber-200">Faculty Preview Mode</h1>
        <p class="text-amber-100/80 text-sm mt-1">Sign in via the Faculty Portal to manage classes, tickets, and academic records.</p>
      </div>
      <a href="/teacher login.html" class="bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-sm px-5 py-2.5 rounded-xl transition">Go to Teacher Login</a>
    </section>
    {% endif %}

    <section class="grid grid-cols-2 sm:grid-cols-4 gap-4">
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5">
        <div class="text-xs text-slate-400 uppercase font-bold">Registered Students</div>
        <div class="text-3xl font-extrabold text-sky-400 mt-1">{{ stats.students }}</div>
      </div>
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5">
        <div class="text-xs text-slate-400 uppercase font-bold">Help Desk Tickets</div>
        <div class="text-3xl font-extrabold text-rose-400 mt-1">{{ stats.tickets }}</div>
      </div>
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5">
        <div class="text-xs text-slate-400 uppercase font-bold">Feedback Entries</div>
        <div class="text-3xl font-extrabold text-emerald-400 mt-1">{{ stats.feedback }}</div>
      </div>
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5">
        <div class="text-xs text-slate-400 uppercase font-bold">Course Applications</div>
        <div class="text-3xl font-extrabold text-amber-400 mt-1">{{ stats.applications }}</div>
      </div>
    </section>

    <section class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6">
        <h2 class="font-bold text-lg mb-4">Recent Help Desk Tickets</h2>
        <div class="space-y-3 max-h-96 overflow-y-auto">
          {% for t in tickets %}
          <div class="bg-slate-950/70 border border-slate-800 rounded-xl p-4 flex justify-between items-start gap-3">
            <div>
              <div class="text-xs text-slate-400">{{ t.student_name }} ({{ t.student_email }}) · <span class="text-sky-400">{{ t.query_type }}</span></div>
              <div class="font-semibold text-sm mt-1">{{ t.subject_name }}</div>
              <p class="text-xs text-slate-400 mt-1">{{ t.message }}</p>
            </div>
            <button onclick="toggleTicket({{ t.id }}, '{{ t.status }}')" class="shrink-0 text-xs font-bold px-3 py-1.5 rounded-lg {{ 'bg-emerald-500/20 text-emerald-300' if t.status == 'Resolved' else 'bg-amber-500/20 text-amber-300' }}">
              {{ t.status }}
            </button>
          </div>
          {% else %}
          <p class="text-sm text-slate-500">No help desk tickets submitted yet.</p>
          {% endfor %}
        </div>
      </div>

      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6">
        <h2 class="font-bold text-lg mb-4">Recent Student Feedback</h2>
        <div class="space-y-3 max-h-96 overflow-y-auto">
          {% for fb in feedbacks %}
          <div class="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
            <div class="flex justify-between text-xs text-slate-400">
              <span><strong class="text-white">{{ fb.student_name }}</strong> · {{ fb.portal_name }}</span>
              {% if fb.rating %}<span class="text-amber-400 font-bold">★ {{ fb.rating }}/5</span>{% endif %}
            </div>
            <div class="text-xs text-sky-400 mt-1">{{ fb.course }} {{ fb.year }} {{ fb.branch }}</div>
            {% if fb.comments %}<p class="text-xs text-slate-300 mt-1">{{ fb.comments }}</p>{% endif %}
          </div>
          {% else %}
          <p class="text-sm text-slate-500">No feedback submitted yet.</p>
          {% endfor %}
        </div>
      </div>
    </section>
  </main>

  <script>
    async function toggleTicket(id, currentStatus) {
      const next = currentStatus === 'Resolved' ? 'Open' : 'Resolved';
      await fetch('/api/tickets/' + id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: next })
      });
      window.location.reload();
    }
    async function logout() {
      await fetch('/api/logout', { method: 'POST' });
      window.location.href = '/teacher login.html';
    }
  </script>
</body>
</html>"""

APPLY_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Program Application - EduSphere</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen flex items-center justify-center p-6">
  <div class="max-w-lg w-full bg-slate-900 border border-slate-800 rounded-2xl p-8 shadow-2xl">
    <div class="mb-6">
      <a href="/mba.html" class="text-xs text-sky-400 hover:underline">← Back to MBA Specializations</a>
      <h1 class="text-2xl font-extrabold mt-2">MBA Specialization Application</h1>
      <p class="text-slate-400 text-sm mt-1">Submit your academic details to enroll or request counseling.</p>
    </div>
    <div id="applySuccess" class="hidden mb-4 p-4 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-sm font-semibold"></div>
    <div id="applyError" class="hidden mb-4 p-4 rounded-xl bg-rose-500/15 border border-rose-500/40 text-rose-300 text-sm font-semibold"></div>
    <form id="applyForm" class="space-y-4">
      <div>
        <label class="block text-xs font-bold uppercase text-slate-400 mb-1">Full Name</label>
        <input id="fullname" type="text" required placeholder="Enter your full name" class="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm outline-none focus:border-sky-500">
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label class="block text-xs font-bold uppercase text-slate-400 mb-1">Email</label>
          <input id="email" type="email" required placeholder="you@example.com" class="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm outline-none focus:border-sky-500">
        </div>
        <div>
          <label class="block text-xs font-bold uppercase text-slate-400 mb-1">Phone</label>
          <input id="phone" type="tel" required placeholder="+91 9876543210" class="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm outline-none focus:border-sky-500">
        </div>
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-slate-400 mb-1">Specialization Branch</label>
        <select id="branch" required class="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm outline-none focus:border-sky-500">
          <option value="finance">Finance</option>
          <option value="marketing">Marketing</option>
          <option value="hr">Human Resources (HR)</option>
          <option value="operations">Operations & Supply Chain</option>
        </select>
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-slate-400 mb-1">Academic Qualification</label>
        <input id="qualifications" type="text" placeholder="e.g. BBA / B.Tech (78%)" class="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm outline-none focus:border-sky-500">
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-slate-400 mb-1">Statement of Purpose / Notes</label>
        <textarea id="statement" rows="3" placeholder="Tell us about your career goals..." class="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm outline-none focus:border-sky-500"></textarea>
      </div>
      <button type="submit" class="w-full bg-blue-600 hover:bg-blue-500 text-white font-bold py-3 rounded-xl transition text-sm">Submit Application</button>
    </form>
  </div>
  <script>
    const params = new URLSearchParams(window.location.search);
    const branchParam = (params.get('branch') || '').toLowerCase();
    if (branchParam) {
      const sel = document.getElementById('branch');
      if ([...sel.options].some(o => o.value === branchParam)) sel.value = branchParam;
    }
    document.getElementById('applyForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = document.getElementById('applyError');
      const ok = document.getElementById('applySuccess');
      err.classList.add('hidden');
      ok.classList.add('hidden');
      const res = await fetch('/api/applications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          fullname: document.getElementById('fullname').value.trim(),
          email: document.getElementById('email').value.trim(),
          phone: document.getElementById('phone').value.trim(),
          program: 'MBA',
          branch: document.getElementById('branch').value,
          qualifications: document.getElementById('qualifications').value.trim(),
          statement: document.getElementById('statement').value.trim()
        })
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        err.textContent = data.message || 'Submission failed.';
        err.classList.remove('hidden');
        return;
      }
      ok.textContent = '✓ Application #' + data.id + ' submitted successfully!';
      ok.classList.remove('hidden');
      e.target.reset();
    });
  </script>
</body>
</html>"""


@app.route("/")
def home():
    path = resolve_html_file("student portal.html")
    if not path:
        return redirect("/student.html")
    html_text = open(path, "r", encoding="utf-8", errors="ignore").read()
    return Response(inject_portal_bridge(html_text, "student portal.html"), mimetype="text/html")


@app.route("/login")
def login_alias():
    return redirect("/student.html")


@app.route("/teacher-login")
def teacher_login_alias():
    return redirect("/teacher login.html")


@app.route("/student_dashboard.html")
def student_dashboard():
    user = None
    if session.get("user_role") == "student":
        user = {
            "fullname": session.get("fullname"),
            "username": session.get("username"),
            "course": session.get("course"),
            "year": session.get("year"),
            "specialization": session.get("specialization"),
        }
    course_key = (user or {}).get("course", "BTech")
    course_link = COURSE_PAGE_MAP.get(course_key, "/courses.html")
    attendance_link = ATTENDANCE_PAGE_MAP.get(course_key, "/Attendece 1st year portal .HTML")

    conn = get_db()
    notices = conn.execute("SELECT * FROM notices ORDER BY id DESC LIMIT 4").fetchall()
    exams = conn.execute("SELECT * FROM exams ORDER BY id DESC LIMIT 4").fetchall()
    conn.close()

    return render_template_string(
        STUDENT_DASHBOARD_HTML,
        user=user,
        course_link=course_link,
        attendance_link=attendance_link,
        notices=notices,
        exams=exams,
    )


@app.route("/dashboard.html")
def teacher_dashboard():
    user = None
    if session.get("user_role") == "teacher":
        user = {
            "fullname": session.get("fullname"),
            "username": session.get("username"),
            "course": session.get("course"),
            "year": session.get("year"),
            "specialization": session.get("specialization"),
        }
    conn = get_db()
    stats = {
        "students": conn.execute("SELECT COUNT(*) FROM students").fetchone()[0],
        "tickets": conn.execute("SELECT COUNT(*) FROM help_tickets").fetchone()[0],
        "feedback": conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0],
        "applications": conn.execute("SELECT COUNT(*) FROM course_applications").fetchone()[0],
    }
    tickets = conn.execute("SELECT * FROM help_tickets ORDER BY id DESC LIMIT 20").fetchall()
    feedbacks = conn.execute("SELECT * FROM feedback ORDER BY id DESC LIMIT 20").fetchall()
    conn.close()
    return render_template_string(
        TEACHER_DASHBOARD_HTML,
        user=user,
        stats=stats,
        tickets=tickets,
        feedbacks=feedbacks,
    )


@app.route("/apply.html")
def apply_page():
    return Response(APPLY_HTML, mimetype="text/html")


@app.route("/<path:filename>")
def serve_html_page(filename):
    resolved = resolve_html_file(filename)
    if not resolved:
        abort(404)
    html_text = open(resolved, "r", encoding="utf-8", errors="ignore").read()
    return Response(inject_portal_bridge(html_text, os.path.basename(resolved)), mimetype="text/html")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    is_render = bool(os.environ.get("RENDER"))
    host = "0.0.0.0" if is_render else "127.0.0.1"
    debug = os.environ.get("FLASK_DEBUG", "0" if is_render else "1") == "1"
    app.run(host=host, port=port, debug=debug)
