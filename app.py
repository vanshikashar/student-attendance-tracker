from flask import Flask, render_template, request, redirect, url_for, send_file
import sqlite3
from datetime import date
import pandas as pd
import os
import qrcode

app = Flask(__name__)

def get_db():
    conn = sqlite3.connect("attendance.db")
    conn.row_factory = sqlite3.Row
    return conn

@app.route("/")
def home():
    return render_template("index.html")

# ---------- Students ----------
@app.route("/add-student", methods=["GET", "POST"])
def add_student():
    if request.method == "POST":
        name = request.form["name"].strip()
        roll_no = request.form["roll_no"].strip()
        if not name or not roll_no:
            return redirect(url_for("add_student"))
        conn = get_db()
        try:
            conn.execute("INSERT INTO students (name, roll_no) VALUES (?, ?)", (name, roll_no))
            conn.commit()
        except sqlite3.IntegrityError:
            # roll_no must be unique
            pass
        finally:
            conn.close()
        return redirect(url_for("home"))
    return render_template("add_student.html")

# ---------- Mark Attendance (with date selection) ----------
@app.route("/mark-attendance", methods=["GET", "POST"])
def mark_attendance():
    conn = get_db()
    students = conn.execute("SELECT * FROM students ORDER BY roll_no").fetchall()
    if request.method == "POST":
        selected_date = request.form.get("date") or date.today().strftime("%Y-%m-%d")
        for s in students:
            status = request.form.get(f"status_{s['id']}") or "Absent"
            # Upsert: if (student_id,date) exists, update; else insert
            conn.execute("""
                INSERT INTO attendance (student_id, date, status)
                VALUES (?, ?, ?)
                ON CONFLICT(student_id, date) DO UPDATE SET status=excluded.status
            """, (s["id"], selected_date, status))
        conn.commit()
        conn.close()
        return redirect(url_for("view_attendance"))
    conn.close()
    return render_template("mark_attendance.html", students=students, today=date.today().strftime("%Y-%m-%d"))

# ---------- View all ----------
@app.route("/view-attendance")
def view_attendance():
    conn = get_db()
    data = conn.execute("""
        SELECT students.name, students.roll_no, attendance.date, attendance.status
        FROM attendance
        JOIN students ON attendance.student_id = students.id
        ORDER BY attendance.date DESC, students.roll_no
    """).fetchall()
    conn.close()
    return render_template("view_attendance.html", data=data)

# ---------- Search by name/roll ----------
@app.route("/search", methods=["GET", "POST"])
def search():
    results = []
    query = ""
    if request.method == "POST":
        query = request.form["query"].strip()
        conn = get_db()
        results = conn.execute("""
            SELECT students.name, students.roll_no, attendance.date, attendance.status
            FROM attendance
            JOIN students ON attendance.student_id = students.id
            WHERE students.name LIKE ? OR students.roll_no LIKE ?
            ORDER BY attendance.date DESC
        """, (f"%{query}%", f"%{query}%")).fetchall()
        conn.close()
    return render_template("search.html", results=results, query=query)

# ---------- Filter by date ----------
@app.route("/filter", methods=["GET", "POST"])
def filter_by_date():
    records = []
    selected_date = ""
    if request.method == "POST":
        selected_date = request.form["date"]
        conn = get_db()
        records = conn.execute("""
            SELECT students.name, students.roll_no, attendance.date, attendance.status
            FROM attendance
            JOIN students ON attendance.student_id = students.id
            WHERE attendance.date = ?
            ORDER BY students.roll_no
        """, (selected_date,)).fetchall()
        conn.close()
    return render_template("filter.html", records=records, selected_date=selected_date)

# ---------- Export to Excel ----------
@app.route("/export")
def export_excel():
    conn = get_db()
    data = conn.execute("""
        SELECT students.name AS Name,
               students.roll_no AS "Roll No",
               attendance.date AS Date,
               attendance.status AS Status
        FROM attendance
        JOIN students ON attendance.student_id = students.id
        ORDER BY attendance.date DESC, students.roll_no
    """).fetchall()
    conn.close()
    if not data:
        return "No data to export yet."
    df = pd.DataFrame(data, columns=["Name","Roll No","Date","Status"])
    out_path = "attendance_export.xlsx"
    df.to_excel(out_path, index=False)
    return send_file(out_path, as_attachment=True)

# ---------- QR code generation ----------
def _base_url():
    # Works on localhost and when bound to 0.0.0.0
    from flask import request as _req
    return _req.host_url.rstrip("/")

@app.route("/generate-qr/<int:student_id>")
def generate_qr(student_id):
    # QR encodes a URL that marks the student present for TODAY
    today_str = date.today().strftime("%Y-%m-%d")
    url = f"{_base_url()}/mark-present/{student_id}/{today_str}"
    img = qrcode.make(url)
    os.makedirs("static/qr", exist_ok=True)
    img_path = f"static/qr/qr_{student_id}.png"
    img.save(img_path)
    return render_template("show_qr.html", img_path=img_path, target=url)

@app.route("/qr-all")
def qr_all():
    # Page listing QR codes for all students (for printing)
    conn = get_db()
    students = conn.execute("SELECT id, name, roll_no FROM students ORDER BY roll_no").fetchall()
    conn.close()
    cards = []
    base = _base_url()
    os.makedirs("static/qr", exist_ok=True)
    for s in students:
        today_str = date.today().strftime("%Y-%m-%d")
        url = f"{base}/mark-present/{s['id']}/{today_str}"
        path = f"static/qr/qr_{s['id']}.png"
        if not os.path.exists(path):
            img = qrcode.make(url)
            img.save(path)
        cards.append({"name": s["name"], "roll": s["roll_no"], "path": path})
    return render_template("qr_all.html", cards=cards)

@app.route("/mark-present/<int:student_id>/<string:date_str>")
def mark_present(student_id, date_str):
    # Called by scanning the QR
    conn = get_db()
    conn.execute("""
        INSERT INTO attendance (student_id, date, status)
        VALUES (?, ?, 'Present')
        ON CONFLICT(student_id, date) DO UPDATE SET status='Present'
    """, (student_id, date_str))
    conn.commit()
    conn.close()
    return "Attendance marked successfully!"

if __name__ == "__main__":
    # Set host to 0.0.0.0 to allow phones on same Wi-Fi to access (for QR scans)
    app.run(host="0.0.0.0", port=5000, debug=True)

@app.route("/view_attendance")
def view_attendance():
    return "View Attendance Page (QR code feature coming soon)"
