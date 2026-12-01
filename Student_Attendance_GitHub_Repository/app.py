"""Student Attendance Management System - Flask + SQLite.

Roles: admin (manages everything), teacher (marks attendance for own courses),
student (views own attendance). Run with:  python app.py
"""
import csv
import io
import os
import random
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps
from secrets import token_hex

from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("ATTENDANCE_DB", os.path.join(BASE_DIR, "attendance.db"))
THRESHOLD = 75  # minimum attendance percentage; late counts as attended
STATUSES = {"P": "Present", "L": "Late", "A": "Absent"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-in-production")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    email TEXT,
    role TEXT NOT NULL CHECK (role IN ('admin','teacher','student')),
    roll_no TEXT UNIQUE,
    department TEXT,
    semester INTEGER
);
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS enrollments (
    course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (course_id, student_id)
);
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('P','A','L')),
    marked_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    UNIQUE (course_id, student_id, date)
);
"""


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def q(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def run(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur


def init_db(seed=True):
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    empty = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    db.commit()
    db.close()
    if seed and empty:
        seed_demo_data()


def seed_demo_data():
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    ph = generate_password_hash

    def add_user(username, pw, name, role, email=None, roll=None, dept=None, sem=None):
        return db.execute(
            "INSERT INTO users (username,password_hash,name,email,role,roll_no,department,semester)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (username, ph(pw), name, email, role, roll, dept, sem)).lastrowid

    add_user("admin", "admin123", "System Admin", "admin", "admin@college.edu")
    t1 = add_user("sharma", "teacher123", "Dr. Anita Sharma", "teacher", "sharma@college.edu")
    t2 = add_user("singh", "teacher123", "Prof. Rajveer Singh", "teacher", "singh@college.edu")
    names = ["Aarav Mehta", "Diya Kapoor", "Harpreet Kaur", "Ishaan Verma",
             "Kavya Nair", "Manpreet Gill", "Neha Bansal", "Rohan Joshi"]
    students = []
    for i, n in enumerate(names, 1):
        roll = f"21CS{i:03d}"
        students.append(add_user(roll.lower(), "student123", n, "student",
                                 f"{roll.lower()}@college.edu", roll, "Computer Science", 5))
    courses = [("CS501", "Database Management Systems", t1),
               ("CS502", "Operating Systems", t2),
               ("CS503", "Web Technologies", t1)]
    cids = [db.execute("INSERT INTO courses (code,name,teacher_id) VALUES (?,?,?)", c).lastrowid
            for c in courses]
    for c in cids:
        for s in students:
            db.execute("INSERT INTO enrollments VALUES (?,?)", (c, s))
    rng = random.Random(7)
    day, count = date.today(), 0
    while count < 12:
        day -= timedelta(days=1)
        if day.weekday() >= 5:
            continue
        count += 1
        for c, teacher in zip(cids, [t1, t2, t1]):
            for i, s in enumerate(students):
                p_absent = 0.45 if i == 2 else 0.12  # one student with low attendance
                r = rng.random()
                status = "A" if r < p_absent else ("L" if r < p_absent + 0.06 else "P")
                db.execute("INSERT INTO attendance (course_id,student_id,date,status,marked_by)"
                           " VALUES (?,?,?,?,?)", (c, s, day.isoformat(), status, teacher))
    db.commit()
    db.close()


# ------------------------------------------------------------ auth / csrf
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token
app.jinja_env.globals["STATUSES"] = STATUSES
app.jinja_env.globals["THRESHOLD"] = THRESHOLD


@app.before_request
def load_user():
    g.user = None
    if session.get("uid"):
        g.user = q("SELECT * FROM users WHERE id=?", (session["uid"],), one=True)
        if g.user is None:
            session.clear()
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not sent or sent != session.get("csrf"):
            abort(400)


def login_required(*roles):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **kw):
            if g.user is None:
                return redirect(url_for("login", next=request.path))
            if roles and g.user["role"] not in roles:
                abort(403)
            return f(*a, **kw)
        return wrapper
    return deco


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def error_page(e):
    msgs = {400: "That request could not be processed. Reload the page and try again.",
            403: "You do not have permission to open this page.",
            404: "This page does not exist."}
    return render_template("error.html", code=e.code, message=msgs.get(e.code, "Error")), e.code


# ------------------------------------------------------------------ helpers
def decorate(row):
    """Add attendance numbers to a row holding p, l, a counts."""
    d = dict(row)
    attended = d["p"] + d["l"]
    total = attended + d["a"]
    d["attended"], d["total"] = attended, total
    d["pct"] = round(attended * 100 / total, 1) if total else None
    d["low"] = d["pct"] is not None and d["pct"] < THRESHOLD
    # integer maths for a 75% threshold: (A+x)/(T+x) >= 3/4  ->  x >= 3T-4A
    d["need"] = max(0, 3 * total - 4 * attended) if d["low"] else 0
    d["can_miss"] = max(0, (4 * attended) // 3 - total) if total and not d["low"] else 0
    return d


COURSE_LIST_SQL = """
SELECT c.*, t.name AS teacher_name,
  (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS enrolled,
  (SELECT MAX(date) FROM attendance a WHERE a.course_id=c.id) AS last_date
FROM courses c LEFT JOIN users t ON t.id=c.teacher_id {where} ORDER BY c.code"""


def course_or_404(cid):
    course = q("SELECT c.*, t.name AS teacher_name FROM courses c "
               "LEFT JOIN users t ON t.id=c.teacher_id WHERE c.id=?", (cid,), one=True)
    if course is None:
        abort(404)
    if g.user["role"] == "teacher" and course["teacher_id"] != g.user["id"]:
        abort(403)
    if g.user["role"] == "student":
        abort(403)
    return course


def course_summary(cid):
    rows = q("""SELECT u.id, u.name, u.roll_no,
        COALESCE(SUM(a.status='P'),0) AS p, COALESCE(SUM(a.status='L'),0) AS l,
        COALESCE(SUM(a.status='A'),0) AS a
        FROM enrollments e JOIN users u ON u.id=e.student_id
        LEFT JOIN attendance a ON a.student_id=u.id AND a.course_id=e.course_id
        WHERE e.course_id=? GROUP BY u.id ORDER BY u.roll_no""", (cid,))
    return [decorate(r) for r in rows]


def parse_date(text):
    try:
        d = datetime.strptime(text or "", "%Y-%m-%d").date()
    except ValueError:
        return None
    return d


# -------------------------------------------------------------- public pages
@app.route("/")
def index():
    return redirect(url_for("dashboard" if g.user else "login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        user = q("SELECT * FROM users WHERE username=?",
                 (request.form.get("username", "").strip().lower(),), one=True)
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["uid"] = user["id"]
            nxt = request.args.get("next", "")
            if nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("dashboard"))
        flash("Incorrect username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/account/password", methods=["GET", "POST"])
@login_required()
def change_password():
    if request.method == "POST":
        cur, new, again = (request.form.get(k, "") for k in ("current", "new", "again"))
        if not check_password_hash(g.user["password_hash"], cur):
            flash("Current password is incorrect.", "error")
        elif len(new) < 6:
            flash("New password must be at least 6 characters.", "error")
        elif new != again:
            flash("The new passwords do not match.", "error")
        else:
            run("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), g.user["id"]))
            flash("Password updated.", "ok")
            return redirect(url_for("dashboard"))
    return render_template("password.html")


# ---------------------------------------------------------------- dashboard
def build_trend(rows, w=440, h=150, pad=18):
    """Turn (date, pct) rows (newest first) into SVG points for a small line chart (scale 50-100%)."""
    rows = list(reversed(rows))
    lo, n = 50.0, len(rows)
    ypos = lambda pct: h - pad - (h - 2 * pad) * (max(float(pct), lo) - lo) / (100 - lo)
    pts = []
    for i, r in enumerate(rows):
        x = pad + (w - 2 * pad) * (i / (n - 1) if n > 1 else 0.5)
        label = datetime.strptime(r["date"], "%Y-%m-%d").strftime("%d %b")
        pts.append({"x": round(x, 1), "y": round(ypos(r["pct"]), 1), "pct": r["pct"], "label": label})
    return {"w": w, "h": h, "points": pts, "path": " ".join(f"{p['x']},{p['y']}" for p in pts),
            "limit_y": round(ypos(THRESHOLD), 1), "top_y": round(ypos(100), 1), "pad": pad}


def insight_data(teacher_id=None):
    """Charts and at-risk list for the admin (whole college) or one teacher's courses."""
    where = "WHERE c.teacher_id=?" if teacher_id else ""
    args = (teacher_id,) if teacher_id else ()
    by_course = q(f"""SELECT c.id, c.code, c.name, COUNT(a.id) AS total,
        ROUND(100.0*COALESCE(SUM(a.status IN ('P','L')),0)/NULLIF(COUNT(a.id),0),1) AS pct
        FROM courses c LEFT JOIN attendance a ON a.course_id=c.id {where} GROUP BY c.id ORDER BY c.code""", args)
    trend_rows = q(f"""SELECT a.date, ROUND(100.0*SUM(a.status IN ('P','L'))/COUNT(*),1) AS pct
        FROM attendance a JOIN courses c ON c.id=a.course_id {where}
        GROUP BY a.date ORDER BY a.date DESC LIMIT 10""", args)
    risk_rows = q(f"""SELECT u.id AS sid, u.name, u.roll_no, c.id AS cid, c.code,
        SUM(a.status IN ('P','L')) AS att, COUNT(*) AS total
        FROM attendance a JOIN users u ON u.id=a.student_id JOIN courses c ON c.id=a.course_id
        JOIN enrollments e ON e.course_id=a.course_id AND e.student_id=a.student_id {where}
        GROUP BY a.student_id, a.course_id
        HAVING att*100.0/total < ? ORDER BY att*1.0/total, u.roll_no""", args + (THRESHOLD,))
    overall = q(f"""SELECT ROUND(100.0*SUM(a.status IN ('P','L'))/COUNT(*),1) AS pct
        FROM attendance a JOIN courses c ON c.id=a.course_id {where}""", args, one=True)["pct"]
    risk = [{**dict(r), "pct": round(r["att"] * 100 / r["total"], 1), "need": max(0, 3 * r["total"] - 4 * r["att"])}
            for r in risk_rows]
    return {"by_course": by_course, "trend": build_trend(trend_rows) if trend_rows else None,
            "risk": risk, "overall": overall}


@app.route("/dashboard")
@login_required()
def dashboard():
    role = g.user["role"]
    today_label = date.today().strftime("%A, %d %B %Y")
    if role == "admin":
        count = lambda r: q("SELECT COUNT(*) c FROM users WHERE role=?", (r,), one=True)["c"]
        today = q("SELECT COALESCE(SUM(status IN ('P','L')),0) a, COUNT(*) n FROM attendance WHERE date=?",
                  (date.today().isoformat(),), one=True)
        stats = {"students": count("student"), "teachers": count("teacher"),
                 "courses": q("SELECT COUNT(*) c FROM courses", one=True)["c"],
                 "today": round(today["a"] * 100 / today["n"]) if today["n"] else None}
        return render_template("dashboard.html", stats=stats, today_label=today_label, insights=insight_data(),
                               courses=q(COURSE_LIST_SQL.format(where="")))
    if role == "teacher":
        return render_template("dashboard.html", today_label=today_label, insights=insight_data(g.user["id"]),
                               courses=q(COURSE_LIST_SQL.format(where="WHERE c.teacher_id=?"), (g.user["id"],)))
    rows = q("""SELECT c.id, c.code, c.name, t.name AS teacher_name,
        COALESCE(SUM(a.status='P'),0) AS p, COALESCE(SUM(a.status='L'),0) AS l,
        COALESCE(SUM(a.status='A'),0) AS a
        FROM enrollments e JOIN courses c ON c.id=e.course_id
        LEFT JOIN users t ON t.id=c.teacher_id
        LEFT JOIN attendance a ON a.course_id=c.id AND a.student_id=e.student_id
        WHERE e.student_id=? GROUP BY c.id ORDER BY c.code""", (g.user["id"],))
    summaries = [decorate(r) for r in rows]
    att, tot = sum(x["attended"] for x in summaries), sum(x["total"] for x in summaries)
    return render_template("dashboard.html", today_label=today_label, summaries=summaries,
                           overall=round(att * 100 / tot, 1) if tot else None,
                           n_low=sum(1 for x in summaries if x["low"]))


# -------------------------------------------------------- admin: users
ROLE_PLURAL = {"student": "students", "teacher": "teachers"}


@app.route("/admin/students", endpoint="students")
@app.route("/admin/teachers", endpoint="teachers")
@login_required("admin")
def users_list():
    role = "teacher" if request.path.endswith("teachers") else "student"
    term = request.args.get("q", "").strip()
    like = f"%{term}%"
    rows = q("""SELECT u.*, (SELECT COUNT(*) FROM enrollments e WHERE e.student_id=u.id) AS n_courses,
                (SELECT COUNT(*) FROM courses c WHERE c.teacher_id=u.id) AS n_teaching
                FROM users u WHERE role=? AND (name LIKE ? OR username LIKE ? OR COALESCE(roll_no,'') LIKE ?)
                ORDER BY COALESCE(roll_no, name)""", (role, like, like, like))
    return render_template("users_list.html", role=role, users=rows, term=term)



def read_user_form(role, existing=None):
    f = request.form
    data = {"name": f.get("name", "").strip(), "username": f.get("username", "").strip().lower(),
            "email": f.get("email", "").strip(), "roll_no": f.get("roll_no", "").strip().upper() or None,
            "department": f.get("department", "").strip() or None,
            "semester": f.get("semester", "").strip()}
    pw = f.get("password", "")
    errors = []
    if not data["name"]:
        errors.append("Name is required.")
    if not data["username"]:
        errors.append("Username is required.")
    if role == "student" and not data["roll_no"]:
        errors.append("Roll number is required.")
    if data["semester"]:
        if data["semester"].isdigit() and 1 <= int(data["semester"]) <= 12:
            data["semester"] = int(data["semester"])
        else:
            errors.append("Semester must be a number from 1 to 12.")
            data["semester"] = None
    else:
        data["semester"] = None
    if existing is None and len(pw) < 6:
        errors.append("Password must be at least 6 characters.")
    if existing is not None and pw and len(pw) < 6:
        errors.append("New password must be at least 6 characters.")
    me = existing["id"] if existing else 0
    if data["username"] and q("SELECT 1 FROM users WHERE username=? AND id!=?", (data["username"], me), one=True):
        errors.append("That username is already taken.")
    if role == "student" and data["roll_no"] and q("SELECT 1 FROM users WHERE roll_no=? AND id!=?",
                                                    (data["roll_no"], me), one=True):
        errors.append("That roll number already exists.")
    if role == "teacher":
        data["roll_no"] = None
    return data, pw, errors


@app.route("/admin/users/new", methods=["GET", "POST"])
@login_required("admin")
def user_new():
    role = request.values.get("role", "student")
    if role not in ROLE_PLURAL:
        abort(404)
    form = {}
    if request.method == "POST":
        form, pw, errors = read_user_form(role)
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            run("INSERT INTO users (username,password_hash,name,email,role,roll_no,department,semester)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (form["username"], generate_password_hash(pw), form["name"], form["email"], role,
                 form["roll_no"], form["department"], form["semester"]))
            flash(f"{form['name']} added.", "ok")
            return redirect(url_for(ROLE_PLURAL[role]))
    return render_template("user_form.html", role=role, user=form, editing=False)


@app.route("/admin/users/<int:uid>/edit", methods=["GET", "POST"])
@login_required("admin")
def user_edit(uid):
    user = q("SELECT * FROM users WHERE id=? AND role IN ('student','teacher')", (uid,), one=True)
    if user is None:
        abort(404)
    role, form = user["role"], dict(user)
    if request.method == "POST":
        form, pw, errors = read_user_form(role, user)
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            run("UPDATE users SET username=?,name=?,email=?,roll_no=?,department=?,semester=? WHERE id=?",
                (form["username"], form["name"], form["email"], form["roll_no"], form["department"],
                 form["semester"], uid))
            if pw:
                run("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(pw), uid))
            flash("Changes saved.", "ok")
            return redirect(url_for(ROLE_PLURAL[role]))
    return render_template("user_form.html", role=role, user=form, editing=True, uid=uid)


@app.route("/admin/users/<int:uid>/delete", methods=["POST"])
@login_required("admin")
def user_delete(uid):
    user = q("SELECT * FROM users WHERE id=? AND role IN ('student','teacher')", (uid,), one=True)
    if user is None:
        abort(404)
    run("DELETE FROM users WHERE id=?", (uid,))
    flash(f"{user['name']} deleted along with their attendance records.", "ok")
    return redirect(url_for(ROLE_PLURAL[user["role"]]))


# ------------------------------------------------------- admin: courses
@app.route("/admin/courses")
@login_required("admin")
def courses():
    return render_template("courses_list.html", courses=q(COURSE_LIST_SQL.format(where="")))


def course_form_handler(course=None):
    teachers = q("SELECT id, name FROM users WHERE role='teacher' ORDER BY name")
    form = dict(course) if course else {}
    if request.method == "POST":
        form = {"code": request.form.get("code", "").strip().upper(),
                "name": request.form.get("name", "").strip(),
                "teacher_id": request.form.get("teacher_id") or None}
        me = course["id"] if course else 0
        errors = []
        if not form["code"] or not form["name"]:
            errors.append("Course code and name are required.")
        if form["code"] and q("SELECT 1 FROM courses WHERE code=? AND id!=?", (form["code"], me), one=True):
            errors.append("That course code already exists.")
        if form["teacher_id"] and not q("SELECT 1 FROM users WHERE id=? AND role='teacher'",
                                        (form["teacher_id"],), one=True):
            errors.append("Choose a valid teacher.")
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            if course:
                run("UPDATE courses SET code=?, name=?, teacher_id=? WHERE id=?",
                    (form["code"], form["name"], form["teacher_id"], me))
                flash("Course updated.", "ok")
                return redirect(url_for("courses"))
            cid = run("INSERT INTO courses (code,name,teacher_id) VALUES (?,?,?)",
                      (form["code"], form["name"], form["teacher_id"])).lastrowid
            flash("Course created. Now choose which students are enrolled.", "ok")
            return redirect(url_for("course_enroll", cid=cid))
    return render_template("course_form.html", course=form, teachers=teachers, editing=course is not None)


@app.route("/admin/courses/new", methods=["GET", "POST"])
@login_required("admin")
def course_new():
    return course_form_handler()


@app.route("/admin/courses/<int:cid>/edit", methods=["GET", "POST"])
@login_required("admin")
def course_edit(cid):
    course = q("SELECT * FROM courses WHERE id=?", (cid,), one=True)
    if course is None:
        abort(404)
    return course_form_handler(course)


@app.route("/admin/courses/<int:cid>/delete", methods=["POST"])
@login_required("admin")
def course_delete(cid):
    course = q("SELECT * FROM courses WHERE id=?", (cid,), one=True)
    if course is None:
        abort(404)
    run("DELETE FROM courses WHERE id=?", (cid,))
    flash(f"{course['code']} deleted along with its attendance records.", "ok")
    return redirect(url_for("courses"))


@app.route("/admin/courses/<int:cid>/enroll", methods=["GET", "POST"])
@login_required("admin")
def course_enroll(cid):
    course = q("SELECT * FROM courses WHERE id=?", (cid,), one=True)
    if course is None:
        abort(404)
    if request.method == "POST":
        chosen = {int(x) for x in request.form.getlist("student") if x.isdigit()}
        valid = {r["id"] for r in q("SELECT id FROM users WHERE role='student'")}
        chosen &= valid
        db = get_db()
        db.execute("DELETE FROM enrollments WHERE course_id=?", (cid,))
        db.executemany("INSERT INTO enrollments VALUES (?,?)", [(cid, s) for s in chosen])
        db.commit()
        flash(f"{len(chosen)} students enrolled in {course['code']}.", "ok")
        return redirect(url_for("courses"))
    students = q("""SELECT u.*, EXISTS(SELECT 1 FROM enrollments e WHERE e.course_id=? AND e.student_id=u.id) AS enrolled
                    FROM users u WHERE role='student' ORDER BY roll_no""", (cid,))
    return render_template("course_enroll.html", course=course, students=students)


# ---------------------------------------------- attendance: mark / report
@app.route("/course/<int:cid>/attendance", methods=["GET", "POST"])
@login_required("admin", "teacher")
def mark_attendance(cid):
    course = course_or_404(cid)
    day = parse_date(request.values.get("date")) or date.today()
    if day > date.today():
        flash("You cannot mark attendance for a future date.", "error")
        if request.method == "POST":
            return redirect(url_for("mark_attendance", cid=cid))
        day = date.today()
    students = q("SELECT u.id, u.name, u.roll_no FROM enrollments e JOIN users u ON u.id=e.student_id "
                 "WHERE e.course_id=? ORDER BY u.roll_no", (cid,))
    if request.method == "POST":
        db = get_db()
        for s in students:
            status = request.form.get(f"status_{s['id']}", "P")
            if status not in STATUSES:
                status = "P"
            db.execute("""INSERT INTO attendance (course_id,student_id,date,status,marked_by) VALUES (?,?,?,?,?)
                          ON CONFLICT(course_id,student_id,date)
                          DO UPDATE SET status=excluded.status, marked_by=excluded.marked_by""",
                       (cid, s["id"], day.isoformat(), status, g.user["id"]))
        db.commit()
        flash(f"Attendance saved for {day.strftime('%d %b %Y')}.", "ok")
        return redirect(url_for("mark_attendance", cid=cid, date=day.isoformat()))
    existing = {r["student_id"]: r["status"] for r in
                q("SELECT student_id, status FROM attendance WHERE course_id=? AND date=?", (cid, day.isoformat()))}
    return render_template("mark.html", course=course, students=students, existing=existing,
                           day=day.isoformat(), today=date.today().isoformat(),
                           prev_day=(day - timedelta(days=1)).isoformat(),
                           next_day=(day + timedelta(days=1)).isoformat() if day < date.today() else None,
                           saved=bool(existing))


@app.route("/course/<int:cid>/report")
@login_required("admin", "teacher")
def report(cid):
    course = course_or_404(cid)
    rows = course_summary(cid)
    sessions = q("SELECT COUNT(DISTINCT date) c FROM attendance WHERE course_id=?", (cid,), one=True)["c"]
    return render_template("report.html", course=course, rows=rows, sessions=sessions)


@app.route("/course/<int:cid>/export.csv")
@login_required("admin", "teacher")
def export_csv(cid):
    course = course_or_404(cid)
    dates = [r["date"] for r in q("SELECT DISTINCT date FROM attendance WHERE course_id=? ORDER BY date", (cid,))]
    marks = {(r["student_id"], r["date"]): r["status"]
             for r in q("SELECT student_id, date, status FROM attendance WHERE course_id=?", (cid,))}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Roll No", "Name", *dates, "Present", "Late", "Absent", "Attendance %"])
    for s in course_summary(cid):
        w.writerow([s["roll_no"], s["name"], *[marks.get((s["id"], d), "") for d in dates],
                    s["p"], s["l"], s["a"], "" if s["pct"] is None else s["pct"]])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={course['code']}-attendance.csv"})


@app.route("/course/<int:cid>/student/<int:sid>")
@login_required()
def student_course(cid, sid):
    if g.user["role"] == "student" and g.user["id"] != sid:
        abort(403)
    if g.user["role"] == "teacher":
        course_or_404(cid)
    course = q("SELECT c.*, t.name AS teacher_name FROM courses c LEFT JOIN users t ON t.id=c.teacher_id "
               "WHERE c.id=?", (cid,), one=True)
    student = q("SELECT * FROM users WHERE id=? AND role='student'", (sid,), one=True)
    if course is None or student is None or not q(
            "SELECT 1 FROM enrollments WHERE course_id=? AND student_id=?", (cid, sid), one=True):
        abort(404)
    records = q("SELECT date, status FROM attendance WHERE course_id=? AND student_id=? ORDER BY date DESC",
                (cid, sid))
    counts = {"p": 0, "l": 0, "a": 0}
    for r in records:
        counts[r["status"].lower()] += 1
    return render_template("student_course.html", course=course, student=student, records=records,
                           summary=decorate(counts))


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
else:
    init_db()
