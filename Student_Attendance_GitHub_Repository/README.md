# Student Attendance Management System

A role-based web application for managing student attendance, developed using **Python, Flask, SQLite, HTML, CSS, JavaScript and Jinja templates**.

## Student details

- **Name:** Dipanshu Sharma
- **CRN:** 2415339
- **URN:** 2514246
- **Department:** Computer Science and Engineering
- **Institution:** Guru Nanak Dev Engineering College, Ludhiana

## Features

- **Administrator:** manage student and teacher accounts, create courses, assign teachers, enrol students and view reports.
- **Teacher:** mark and update attendance for assigned courses, view class reports and download CSV files.
- **Student:** view course-wise attendance percentage and daily attendance history.
- Attendance statuses: Present, Late and Absent. Late is counted as attended.
- Configurable attendance threshold (75% by default).
- Password hashing, CSRF-token checks, role-based route authorization and parameterized SQL queries.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask |
| Database | SQLite |
| Frontend | HTML, CSS, JavaScript |
| Templates | Jinja |
| Security utilities | Werkzeug password hashing |

## Run locally

1. Install Python.
2. Open a terminal in this repository folder.
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Start the application:

   ```bash
   python app.py
   ```

5. Open `http://127.0.0.1:5000` in your browser.

The application creates and seeds its SQLite database on first start.

## Demo accounts

| Role | Username | Password |
|---|---|---|
| Admin | `admin` | `admin123` |
| Teacher | `sharma` | `teacher123` |
| Student | `21cs001` | `student123` |

**Security:** These are demonstration credentials. Do not deploy the application publicly with these credentials. Set a strong `SECRET_KEY`, change demo passwords and use HTTPS with a production WSGI server before deployment.

## Project structure

```text
app.py                 Flask routes, database and application logic
templates/             Jinja HTML templates
static/style.css       Interface styling
static/app.js          Browser-side interactions
requirements.txt       Python dependencies
test_app.py            Automated smoke-test script
docs/DAILY_TRAINING_DIARY.md
                       Editable day-wise training diary draft
```

## Testing

Run the supplied smoke-test script from the project directory:

```bash
python test_app.py
```

Install the dependencies first. Record the actual test output in your project notes; do not report tests as passed unless they have run successfully.

## Daily training diary

The `docs/DAILY_TRAINING_DIARY.md` file contains a day-wise project learning diary from **1 July 2026 through 15 August 2026**. It is a draft based on the supplied project files and must be edited to reflect the work actually performed.

## Academic note

The supplied project is implemented in Flask and SQLite. If the formal training domain recorded by the college/company was MERN Stack, describe that distinction honestly in the training report rather than labelling this Flask project as a MERN implementation.
