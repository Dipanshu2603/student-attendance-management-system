"""Smoke tests: crawls every link/form per role and exercises the main flows.
Run:  python test_app.py
"""
import os
import re
import tempfile
from datetime import date, timedelta

os.environ["ATTENDANCE_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
import app as A  # noqa: E402

failures = []


def tq(sql, args=(), one=False):
    with A.app.app_context():
        rows = [dict(r) for r in A.q(sql, args)]
    return (rows[0] if rows else None) if one else rows


def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        failures.append(label)


def csrf(html):
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    return m.group(1) if m else ""


def login(user, pw):
    c = A.app.test_client()
    tok = csrf(c.get("/login").get_data(as_text=True))
    r = c.post("/login", data={"username": user, "password": pw, "csrf": tok}, follow_redirects=True)
    return c, r


def post(c, url, page, data=None, follow=True):
    tok = csrf(c.get(page).get_data(as_text=True))
    return c.post(url, data={**(data or {}), "csrf": tok}, follow_redirects=follow)


def crawl(c, start, label):
    seen, queue, bad = set(), [start], []
    while queue:
        url = queue.pop()
        if url in seen:
            continue
        seen.add(url)
        r = c.get(url, follow_redirects=True)
        if r.status_code != 200:
            bad.append((url, r.status_code))
            continue
        if "text/html" in r.content_type:
            for href in re.findall(r'href="([^"#]+)"', r.get_data(as_text=True)):
                if href.startswith("/") and not href.startswith("/static") and "/delete" not in href and "date=" not in href:
                    queue.append(href.replace("&amp;", "&"))
    check(not bad, f"{label}: crawled {len(seen)} pages, all links return 200 {bad or ''}")


# auth
c, r = login("admin", "wrong")
check("Incorrect username or password" in r.get_data(as_text=True), "bad login rejected")
check(A.app.test_client().get("/dashboard").status_code == 302, "dashboard requires login")
check(A.app.test_client().post("/login", data={"username": "admin", "password": "admin123"}).status_code == 400,
      "POST without CSRF token rejected")

# admin
admin, r = login("admin", "admin123")
check("All courses" in r.get_data(as_text=True), "admin login works")
crawl(admin, "/dashboard", "admin")
post(admin, "/admin/users/new", "/admin/users/new?role=student",
     {"role": "student", "name": "Test Student", "username": "tst1", "roll_no": "21cs099",
      "semester": "5", "password": "secret1", "email": "t@x.edu"})
check(tq("SELECT 1 FROM users WHERE username='tst1' AND roll_no='21CS099'", one=True) is not None, "admin adds student")
r = post(admin, "/admin/users/new", "/admin/users/new?role=student",
         {"role": "student", "name": "Dup", "username": "tst1", "roll_no": "21CS100", "password": "secret1"})
check("already taken" in r.get_data(as_text=True), "duplicate username rejected")
sid = tq("SELECT id FROM users WHERE username='tst1'", one=True)["id"]
post(admin, f"/admin/users/{sid}/edit", f"/admin/users/{sid}/edit", {"name": "Test Renamed", "username": "tst1",
     "roll_no": "21CS099", "semester": "6", "password": "", "email": ""})
check(tq("SELECT name FROM users WHERE id=?", (sid,), one=True)["name"] == "Test Renamed", "admin edits student")
post(admin, "/admin/users/new", "/admin/users/new?role=teacher",
     {"role": "teacher", "name": "New Teacher", "username": "nt", "password": "secret1"})
tid = tq("SELECT id FROM users WHERE username='nt'", one=True)["id"]
check(tid is not None, "admin adds teacher")
r = post(admin, "/admin/courses/new", "/admin/courses/new", {"code": "cs599", "name": "Compilers", "teacher_id": tid})
cid = tq("SELECT id FROM courses WHERE code='CS599'", one=True)["id"]
check("Enroll students in CS599" in r.get_data(as_text=True), "admin creates course, lands on enrollment")
post(admin, f"/admin/courses/{cid}/enroll", f"/admin/courses/{cid}/enroll", {"student": [str(sid)]})
check(tq("SELECT COUNT(*) c FROM enrollments WHERE course_id=?", (cid,), one=True)["c"] == 1, "admin enrolls student")
crawl(admin, "/admin/courses", "admin courses")

# teacher
teacher, r = login("sharma", "teacher123")
check("Your courses" in r.get_data(as_text=True), "teacher login works")
crawl(teacher, "/dashboard", "teacher")
mine = tq("SELECT id FROM courses WHERE teacher_id=(SELECT id FROM users WHERE username='sharma') LIMIT 1", one=True)["id"]
other = tq("SELECT id FROM courses WHERE teacher_id=(SELECT id FROM users WHERE username='singh') LIMIT 1", one=True)["id"]
check(teacher.get(f"/course/{other}/attendance").status_code == 403, "teacher blocked from another teacher's course")
check(teacher.get(f"/course/{other}/report").status_code == 403, "teacher blocked from another course's report")
check(teacher.get("/admin/students").status_code == 403, "teacher blocked from admin pages")
students = tq("SELECT student_id FROM enrollments WHERE course_id=? ORDER BY student_id", (mine,))
day = (date.today() - timedelta(days=40)).isoformat()
data = {"date": day, **{f"status_{s['student_id']}": "P" for s in students}}
data[f"status_{students[0]['student_id']}"] = "A"
data[f"status_{students[1]['student_id']}"] = "L"
post(teacher, f"/course/{mine}/attendance?date={day}", f"/course/{mine}/attendance?date={day}", data)
rows = {r["student_id"]: r["status"] for r in tq("SELECT student_id, status FROM attendance WHERE course_id=? AND date=?", (mine, day))}
check(len(rows) == len(students) and rows[students[0]["student_id"]] == "A" and rows[students[1]["student_id"]] == "L",
      "teacher saves attendance")
data[f"status_{students[0]['student_id']}"] = "P"
post(teacher, f"/course/{mine}/attendance?date={day}", f"/course/{mine}/attendance?date={day}", data)
check(tq("SELECT COUNT(*) c FROM attendance WHERE course_id=? AND date=?", (mine, day), one=True)["c"] == len(students)
      and tq("SELECT status FROM attendance WHERE course_id=? AND date=? AND student_id=?", (mine, day, students[0]["student_id"]), one=True)["status"] == "P",
      "re-saving updates instead of duplicating")
future = (date.today() + timedelta(days=3)).isoformat()
r = post(teacher, f"/course/{mine}/attendance", f"/course/{mine}/attendance", {"date": future})
check(tq("SELECT COUNT(*) c FROM attendance WHERE date=?", (future,), one=True)["c"] == 0, "future date rejected")
csv = teacher.get(f"/course/{mine}/export.csv")
check(csv.status_code == 200 and "Roll No" in csv.get_data(as_text=True) and "csv" in csv.content_type, "CSV export works")

# student
stu, r = login("21cs003", "student123")
html = r.get_data(as_text=True)
check("Your courses" in html and "Attend the next" in html, "student sees dashboard and low-attendance warning")
crawl(stu, "/dashboard", "student")
sid3 = tq("SELECT id FROM users WHERE username='21cs003'", one=True)["id"]
check(stu.get(f"/course/{mine}/student/{sid3}").status_code == 200, "student opens own course history")
check(stu.get(f"/course/{mine}/student/{sid}").status_code == 403, "student cannot open another student's history")
check(stu.get(f"/course/{mine}/attendance").status_code == 403, "student cannot mark attendance")
check(stu.get(f"/course/{mine}/report").status_code == 403, "student cannot open class report")
check(stu.get("/nope").status_code == 404, "404 page works")

# password change + logout
r = post(stu, "/account/password", "/account/password", {"current": "student123", "new": "newpass1", "again": "newpass1"})
check("Password updated" in r.get_data(as_text=True), "password change works")
post(stu, "/logout", "/dashboard")
c2, r = login("21cs003", "newpass1")
check("Your courses" in r.get_data(as_text=True), "log out and log in with new password")

# cascade deletes
post(admin, f"/admin/courses/{cid}/delete", "/admin/courses")
check(tq("SELECT 1 FROM courses WHERE id=?", (cid,), one=True) is None, "admin deletes course")
post(admin, f"/admin/users/{sid}/delete", "/admin/students")
check(tq("SELECT 1 FROM users WHERE id=?", (sid,), one=True) is None, "admin deletes student")
post(admin, f"/admin/users/{tid}/delete", "/admin/teachers")
check(tq("SELECT 1 FROM users WHERE id=?", (tid,), one=True) is None, "admin deletes teacher")

print("\n%d failure(s)" % len(failures))
raise SystemExit(1 if failures else 0)
