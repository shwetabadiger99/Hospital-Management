import os
from flask import Flask, render_template, request, redirect, session, flash, jsonify, make_response
import mysql.connector
import smtplib
import schedule
import time
import secrets
import io
import hashlib
import random
from datetime import datetime, timedelta, date as date_type
import threading
from email.mime.text import MIMEText
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "secret123"

# ── Medical report upload config ──────────────────────────────
UPLOAD_FOLDER      = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'gif', 'bmp', 'tiff', 'webp', 'doc', 'docx'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024   # 16 MB max

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def is_ajax():
    """True when the request was made by fetch() with our custom header."""
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"

# ---------------- DATABASE ----------------
def get_db():
    """Return a fresh DB connection. Reconnects if the old one dropped."""
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="Root@123",
        database="hospital_db"
    )

db = get_db()

def get_cursor():
    """Always return a working cursor, reconnecting if needed."""
    global db
    try:
        db.ping(reconnect=True, attempts=3, delay=2)
    except Exception:
        db = get_db()
    return db.cursor(buffered=True)

# ---------------- EMAIL FUNCTION ----------------
def send_email(to_email, doctor, date, time):
    sender_email = "dproject680@gmail.com"
    app_password = "cqhp mcgu ghbs aqjo"

    subject = "Appointment Confirmed"
    body = f"""
Hello,

Your appointment has been booked successfully!

Doctor: {doctor}
Date: {date}
Time: {time}

Thank you!
"""

    msg = MIMEText(body)
    msg['Subject'] = subject
    msg['From'] = sender_email
    msg['To'] = to_email

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(sender_email, app_password)
        server.send_message(msg)
        server.quit()
    except Exception as e:
        print("Email Error:", e)

# ---------------- HOME ----------------
@app.route('/')
def home():
    return render_template('index.html')

# ---------------- REGISTER ----------------
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        name     = request.form.get('name', '').strip()
        email    = request.form.get('email', '').strip()
        phone    = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        import re
        errors = []
        if len(name) < 2:
            errors.append("Full name must be at least 2 characters.")
        if not re.match(r'^[^@]+@[^@]+\.[^@]+$', email):
            errors.append("Please enter a valid email address.")
        if not re.match(r'^\d{10}$', phone):
            errors.append("Phone number must be exactly 10 digits.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if not re.search(r'[A-Z]', password):
            errors.append("Password must contain at least one uppercase letter.")
        if not re.search(r'[a-z]', password):
            errors.append("Password must contain at least one lowercase letter.")
        if not re.search(r'[0-9]', password):
            errors.append("Password must contain at least one number.")
        if not re.search(r'[^A-Za-z0-9]', password):
            errors.append("Password must contain at least one special character (!@#$%^&* etc.).")
        if password != confirm:
            errors.append("Passwords do not match.")

        if errors:
            for e in errors:
                flash(f"❌ {e}", "danger")
            return render_template('register.html',
                                   form_name=name, form_email=email, form_phone=phone)

        cursor = get_cursor()
        cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
        if cursor.fetchone():
            flash("❌ Email already registered! Please login.", "danger")
            return render_template('register.html',
                                   form_name=name, form_email=email, form_phone=phone)

        try:
            hashed = generate_password_hash(password)
        except Exception as e:
            flash(f"❌ Password hashing error: {e}", "danger")
            return render_template('register.html',
                                   form_name=name, form_email=email, form_phone=phone)

        try:
            cursor.execute(
                "INSERT INTO users (name,email,phone,password) VALUES (%s,%s,%s,%s)",
                (name, email, phone, hashed)
            )
            db.commit()
        except Exception as e:
            db.rollback()
            err_msg = str(e)
            if "too long" in err_msg.lower() or "1406" in err_msg:
                # Column still too narrow — try to fix it live
                try:
                    fix_cur = get_cursor()
                    fix_cur.execute("ALTER TABLE users MODIFY COLUMN password VARCHAR(255) NOT NULL")
                    db.commit()
                    cursor.execute(
                        "INSERT INTO users (name,email,phone,password) VALUES (%s,%s,%s,%s)",
                        (name, email, phone, hashed)
                    )
                    db.commit()
                except Exception as e2:
                    flash(f"❌ Database error: {e2}. Run: ALTER TABLE users MODIFY COLUMN password VARCHAR(255);", "danger")
                    return render_template('register.html',
                                           form_name=name, form_email=email, form_phone=phone)
            else:
                flash(f"❌ Registration failed: {err_msg}", "danger")
                return render_template('register.html',
                                       form_name=name, form_email=email, form_phone=phone)

        flash("✅ Registration successful! Please login.", "success")
        return redirect('/')

    return render_template('register.html', form_name='', form_email='', form_phone='')

# ---------------- LOGIN ----------------
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')

        # ADMIN
        if email == "admin@gmail.com" and password == "admin123":
            session.clear()
            session['admin'] = True
            return redirect('/admin_dashboard')

        cursor = get_cursor()

        # DOCTOR
        cursor.execute("SELECT * FROM doctors WHERE email=%s AND password=%s", (email, password))
        doctor = cursor.fetchone()
        if doctor:
            session.clear()
            session['doctor'] = doctor[1]
            return redirect('/doctor_dashboard')

        # PHARMACY
        if email == "pharmacy@gmail.com" and password == "pharmacy123":
            session.clear()
            session['pharmacy'] = True
            return redirect('/pharmacy_dashboard')

        # PATIENT
        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user_row = cursor.fetchone()
        user = None
        if user_row:
            stored_pw = user_row[4] if len(user_row) > 4 else ""
            stored_pw = stored_pw or ""
            matched = False
            # Try werkzeug hash check first (handles pbkdf2, scrypt, bcrypt)
            if stored_pw.startswith(("pbkdf2:", "scrypt:", "bcrypt:", "$2b$", "$2a$")):
                try:
                    matched = check_password_hash(stored_pw, password)
                except Exception:
                    matched = False
            else:
                # Legacy plain-text password
                matched = (stored_pw == password)
            if matched:
                user = user_row
        if user:
            session.clear()
            session['user'] = user[1]
            session['email'] = user[2]
            return redirect('/dashboard')

        # Only reached on POST with bad credentials
        flash("❌ Invalid Login", "danger")
        return redirect('/')

    # GET request — just show the login page with no flash
    return redirect('/')

# ---------------- PATIENT DASHBOARD ----------------
@app.route('/dashboard')
def dashboard():
    if 'user' not in session:
        return redirect('/')

    cursor = get_cursor()

    cursor.execute("SELECT name FROM doctors")
    doctors = cursor.fetchall()

    cursor.execute("SELECT * FROM messages WHERE sender=%s", (session['user'],))
    messages = cursor.fetchall()

    cursor.execute("SELECT * FROM appointments WHERE patient_name=%s", (session['user'],))
    appointments = cursor.fetchall()

    return render_template(
        'dashboard.html',
        user=session['user'],
        doctors=doctors,
        messages=messages,
        appointments=appointments
    )

# ---------------- GET DOCTORS ----------------
@app.route('/get_doctors/<specialization>')
def get_doctors(specialization):
    cursor = get_cursor()
    cursor.execute("SELECT name FROM doctors WHERE specialization=%s", (specialization,))
    doctors = cursor.fetchall()
    return {"doctors": [d[0] for d in doctors]}


# ✅ CORE FUNCTION: get_blocked_slots(doctor, date)
# Single source of truth for ALL slot availability checks.
# Used by: patient booking, doctor reschedule, slot fetch APIs.
# A slot is BLOCKED if any of the following is true:
#   1. ORIGINAL slot: an appointment row exists where
#        doctor_name = doctor  AND  date = given_date  AND  time = slot
#        AND status IN ('Booked', 'Rescheduled', 'Pending Reschedule')
#   2. RESCHEDULE TARGET: an appointment row exists where
#        doctor_name = doctor  AND  rescheduled_date = given_date
#        AND rescheduled_time = slot
#        AND status NOT IN ('Cancelled')
# A slot is FREE only when status = 'Cancelled'.
# Status lifecycle:
#   Patient books        → Booked
#   Doctor cancels       → Pending Reschedule   ← holds the slot until
#   Doctor reschedules   → Rescheduled           the new slot is chosen
#   Doctor cancels final → Cancelled             ← only then slot is freed
#   Patient cancels      → Cancelled             ← slot freed immediately
def get_blocked_slots(doctor, date):
    # Returns deduplicated list of HH:MM strings blocked for doctor on date.
    cursor = get_cursor()

    cursor.execute("""
        SELECT TIME_FORMAT(time, '%H:%i') FROM appointments
        WHERE doctor_name = %s
          AND date        = %s
          AND status NOT IN ('Cancelled')
    """, (doctor, date))
    original = [str(r[0]) for r in cursor.fetchall() if r[0] is not None]

    cursor.execute("""
        SELECT TIME_FORMAT(rescheduled_time, '%H:%i') FROM appointments
        WHERE doctor_name      = %s
          AND rescheduled_date = %s
          AND rescheduled_time IS NOT NULL
          AND status NOT IN ('Cancelled')
    """, (doctor, date))
    rescheduled = [str(r[0]) for r in cursor.fetchall() if r[0] is not None]

    return list(set(original + rescheduled))


# ✅ HELPER: get_all_slots(doctor)
# Returns the doctor's fixed daily slot list.
# Centralised here so patient + doctor views are always in sync.
def get_all_slots(doctor):
    # Returns doctor's fixed daily slot list from DB slots column, or 6 default morning slots.
    try:
        c = get_cursor()
        c.execute("SELECT slots FROM doctors WHERE name = %s", (doctor,))
        row = c.fetchone()
        if row and row[0]:
            return [s.strip() for s in str(row[0]).split(",") if s.strip()]
    except Exception:
        pass
    return ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30"]


# ---------------- PATIENT BOOK APPOINTMENT ----------------
@app.route('/appointment', methods=['POST'])
def appointment():
    if 'user' not in session:
        return redirect('/')

    doctor   = request.form['doctor']
    date     = request.form['date']
    time     = request.form['time']
    email    = session['email']

    # ── Block past dates ────────────────────────────────────────────────
    if date < str(date_type.today()):
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Cannot select past date"}), 400
        flash("❌ Cannot select past date", "danger")
        return redirect('/dashboard')

    # ── Use get_blocked_slots to prevent double-booking ─────────────────
    blocked = get_blocked_slots(doctor, date)

    if time in blocked:
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Slot already booked! Choose another time."}), 409
        flash("❌ Slot already booked! Choose another time.", "danger")
        return redirect('/dashboard')

    # ── Validate slot belongs to this doctor's fixed list ───────────────
    if time not in get_all_slots(doctor):
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Invalid slot selected."}), 400
        flash("❌ Invalid slot selected.", "danger")
        return redirect('/dashboard')

    cursor = get_cursor()
    cursor.execute("""
        INSERT INTO appointments
            (patient_name, doctor_name, date, time, status, email)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (session['user'], doctor, date, time, "Booked", email))
    db.commit()

    send_email(email, doctor, date, time)

    if is_ajax():
        return jsonify({"ok": True, "msg": "✅ Appointment booked successfully!"})
    flash("✅ Appointment booked successfully!", "success")
    return redirect('/dashboard')


# ---------------- PATIENT: GET AVAILABLE SLOTS ----------------
@app.route('/get_slots/<doctor>/<date>')
def get_slots(doctor, date):
    all_slots     = get_all_slots(doctor)
    blocked_slots = get_blocked_slots(doctor, date)

    return jsonify({
        "all_slots":    all_slots,
        "booked_slots": blocked_slots          # front-end disables these
    })


# ---------------- DOCTOR: GET AVAILABLE SLOTS FOR RESCHEDULE ----------------
@app.route('/get_slots_for_doctor/<date>')
def get_slots_for_doctor(date):
    if 'doctor' not in session:
        return jsonify({"all_slots": [], "booked_slots": []})

    doctor        = session['doctor']
    all_slots     = get_all_slots(doctor)
    blocked_slots = get_blocked_slots(doctor, date)

    return jsonify({
        "all_slots":    all_slots,
        "booked_slots": blocked_slots          # front-end disables these
    })


# ✅ DOCTOR: RESCHEDULE APPOINTMENT
# Key rules enforced here (server-side, not just front-end):
#   • The new (date + time) must NOT already be in blocked slots.
#   • The doctor cannot reschedule to the appointment's OWN
#     original (date + time) — that slot is already in blocked_slots
#     because the appointment itself is non-Cancelled, so this is
#     covered automatically.
#   • After a successful reschedule the old original slot is freed
#     (it keeps the row but status = 'Rescheduled', and blocked_slots
#     now uses rescheduled_date/time instead of date/time for this row).
@app.route('/reschedule/<int:id>', methods=['POST'])
def reschedule(id):
    if 'doctor' not in session:
        return redirect('/')

    new_date = request.form['new_date']
    new_time = request.form['new_time']
    doctor   = session['doctor']

    # ── Fetch the appointment being rescheduled ──────────────────────────
    cursor = get_cursor()
    cursor.execute("""
        SELECT id, doctor_name, date, time, rescheduled_date, rescheduled_time, status
        FROM appointments
        WHERE id = %s
    """, (id,))
    appt = cursor.fetchone()

    if not appt:
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Appointment not found."}), 404
        flash("❌ Appointment not found.", "danger")
        return redirect('/doctor_dashboard')

    # ── Guard: only this doctor's appointments ───────────────────────────
    if appt[1] != doctor:
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Not authorised."}), 403
        flash("❌ Not authorised.", "danger")
        return redirect('/doctor_dashboard')

    # ── Block past target dates ──────────────────────────────────────────
    if new_date < str(date_type.today()):
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Cannot reschedule to a past date."}), 400
        flash("❌ Cannot reschedule to a past date.", "danger")
        return redirect('/doctor_dashboard')

    # ── Build blocked list for the target date, excluding THIS appointment ─
    # Must use NOT IN ('Cancelled') consistent with get_blocked_slots().
    # We exclude the current appt id so the doctor can reschedule to a
    # slot it previously held on the same date without a false conflict.
    cursor.execute("""
        SELECT time FROM appointments
        WHERE doctor_name = %s
          AND date        = %s
          AND status NOT IN ('Cancelled')
          AND id         != %s
    """, (doctor, new_date, id))
    original_others = [str(r[0])[:5] for r in cursor.fetchall()]

    cursor.execute("""
        SELECT rescheduled_time FROM appointments
        WHERE doctor_name      = %s
          AND rescheduled_date = %s
          AND rescheduled_time IS NOT NULL
          AND status NOT IN ('Cancelled')
          AND id              != %s
    """, (doctor, new_date, id))
    rescheduled_others = [str(r[0])[:5] for r in cursor.fetchall()]

    blocked_for_target = list(set(original_others + rescheduled_others))

    if new_time in blocked_for_target:
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ That slot is already taken. Please choose another."}), 409
        flash("❌ That slot is already taken on the selected date. Please choose another.", "danger")
        return redirect('/doctor_dashboard')

    if new_time not in get_all_slots(doctor):
        if is_ajax(): return jsonify({"ok": False, "msg": "❌ Invalid slot selected."}), 400
        flash("❌ Invalid slot selected.", "danger")
        return redirect('/doctor_dashboard')

    cursor.execute("""
        UPDATE appointments
        SET rescheduled_date = %s,
            rescheduled_time = %s,
            status           = 'Rescheduled'
        WHERE id = %s
    """, (new_date, new_time, id))
    db.commit()

    cursor.execute("SELECT email, doctor_name FROM appointments WHERE id=%s", (id,))
    data = cursor.fetchone()
    if data and data[0]:
        send_reschedule_email(data[0].strip(), data[1], new_date, new_time)

    if is_ajax():
        return jsonify({"ok": True, "msg": "✅ Appointment rescheduled successfully!", "new_status": "Rescheduled", "rescheduled_date": new_date, "rescheduled_time": new_time})
    flash("✅ Appointment rescheduled successfully!", "success")
    return redirect('/doctor_dashboard')


# ---------------- DOCTOR AVAILABILITY ----------------
@app.route('/get_doctor_availability')
def get_doctor_availability():
    # Returns availability status for each doctor based on today's booked slots.
    cursor = get_cursor()
    cursor.execute("SELECT name, specialization FROM doctors")
    doctors = cursor.fetchall()

    today = str(date_type.today())
    data  = []
    for doc in doctors:
        name          = doc[0]
        spec          = doc[1]
        all_slots     = get_all_slots(name)
        blocked_today = get_blocked_slots(name, today)
        total_slots   = len(all_slots)
        free_count    = max(0, total_slots - len(set(blocked_today)))
        status        = "Busy" if free_count <= 0 else "Available"
        data.append({
            "name":        name,
            "spec":        spec,
            "status":      status,
            "free_slots":  free_count,
            "total_slots": total_slots,
        })

    return {"doctors": data}


# ---------------- SEND MESSAGE ----------------
@app.route('/send_message', methods=['POST'])
def send_message():
    if 'user' not in session:
        return redirect('/')

    doctor  = request.form['doctor']
    message = request.form['message']

    cursor = get_cursor()
    cursor.execute(
        "INSERT INTO messages (sender, receiver, message) VALUES (%s,%s,%s)",
        (session['user'], doctor, message)
    )
    db.commit()

    flash("Message sent to doctor", "info")
    return redirect('/dashboard')


# ---------------- PATIENT CANCEL ----------------
@app.route('/user_cancel/<int:id>')
def user_cancel(id):
    if 'user' not in session:
        return redirect('/')

    cursor = get_cursor()
    cursor.execute(
        "UPDATE appointments SET status='Cancelled' WHERE id=%s AND patient_name=%s",
        (id, session['user'])
    )
    db.commit()

    if is_ajax():
        return jsonify({"ok": True, "msg": "❌ Appointment cancelled successfully!"})
    flash("❌ Appointment cancelled successfully!", "warning")
    return redirect('/dashboard')


# ---------------- GET PATIENT APPOINTMENTS (JSON) ----------------
@app.route('/get_my_appointments')
def get_my_appointments():
    if 'user' not in session:
        return jsonify([]), 401
    cursor = get_cursor()
    cursor.execute("SELECT * FROM appointments WHERE patient_name=%s", (session['user'],))
    rows = cursor.fetchall()
    result = []
    for a in rows:
        result.append({
            "id":               a[0],
            "patient_name":     a[1],
            "doctor_name":      a[2],
            "date":             str(a[3]),
            "time":             str(a[4])[:5],
            "status":           a[5],
            "rescheduled_date": str(a[6]) if a[6] else None,
            "rescheduled_time": str(a[7])[:5] if a[7] else None,
        })
    return jsonify(result)


# ---------------- DOCTOR DASHBOARD ----------------
@app.route('/doctor_dashboard')
def doctor_dashboard():
    if 'doctor' not in session:
        return redirect('/')

    cursor = get_cursor()

    cursor.execute("SELECT * FROM appointments WHERE doctor_name=%s", (session['doctor'],))
    appointments = cursor.fetchall()

    cursor.execute("SELECT * FROM messages WHERE receiver=%s", (session['doctor'],))
    messages = cursor.fetchall()

    return render_template(
        'doctor_dashboard.html',
        doctor=session['doctor'],
        appointments=appointments,
        messages=messages,
        current_date=str(date_type.today())   # ✅ pass today for min-date in template
    )


# ---------------- REPLY MESSAGE ----------------
@app.route('/reply/<int:id>', methods=['POST'])
def reply(id):
    reply_msg = request.form['reply']
    cursor = get_cursor()
    cursor.execute("UPDATE messages SET reply=%s WHERE id=%s", (reply_msg, id))
    db.commit()
    return redirect('/doctor_dashboard')


# ---------------- SEND PRESCRIPTION ----------------
@app.route('/send_prescription', methods=['POST'])
def send_prescription():
    patient   = request.form['patient']
    doctor    = session.get('doctor', 'Unknown')

    medicines  = request.form.getlist('medicine[]')
    dosages    = request.form.getlist('dosage[]')
    timings    = request.form.getlist('timing[]')
    days       = request.form.getlist('days[]')
    quantities = request.form.getlist('quantity[]')

    cursor = get_cursor()
    cursor.execute(
        "INSERT INTO prescriptions (patient_name, doctor_name, date) VALUES (%s, %s, NOW())",
        (patient, doctor)
    )
    db.commit()
    prescription_id = cursor.lastrowid

    for i in range(len(medicines)):
        cursor.execute("""
            INSERT INTO prescription_details
                (prescription_id, medicine, dosage, timing, days, quantity)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (prescription_id, medicines[i], dosages[i], timings[i], days[i], quantities[i]))

    db.commit()

    if is_ajax():
        return jsonify({"ok": True, "prescription_id": prescription_id,
                        "msg": "✅ Prescription saved! You can now download the PDF."})
    flash(f"✅ Prescription saved! <a href='/generate_prescription/{prescription_id}' "
          f"style='color:#1a2942;font-weight:bold;'>Download PDF</a>", "success")
    return redirect('/doctor_dashboard')


# ---------------- PHARMACY DASHBOARD ----------------
@app.route('/pharmacy_dashboard')
def pharmacy_dashboard():
    if 'pharmacy' not in session:
        return redirect('/')

    cursor = get_cursor()
    # Try to fetch price column; fall back gracefully if not present
    try:
        cursor.execute("""
            SELECT p.id, p.patient_name, p.doctor_name, IFNULL(p.date, NOW()) as date,
                   d.medicine, d.dosage, d.timing, d.days, d.quantity,
                   IFNULL(d.price, 0.00) as price
            FROM prescriptions p
            JOIN prescription_details d ON p.id = d.prescription_id
            ORDER BY p.id DESC
        """)
        has_price = True
    except Exception:
        cursor.execute("""
            SELECT p.id, p.patient_name, p.doctor_name, IFNULL(p.date, NOW()) as date,
                   d.medicine, d.dosage, d.timing, d.days, d.quantity
            FROM prescriptions p
            JOIN prescription_details d ON p.id = d.prescription_id
            ORDER BY p.id DESC
        """)
        has_price = False

    rows = cursor.fetchall()

    temp = {}
    for r in rows:
        pid = r[0]
        if pid not in temp:
            temp[pid] = {
                "id": pid,
                "patient": r[1], "doctor": r[2],
                "date": r[3], "medicines": [],
                "total": 0.0
            }
        price = float(r[9]) if has_price and len(r) > 9 else 0.0
        qty   = float(r[8]) if r[8] else 0.0
        temp[pid]["medicines"].append({
            "name": r[4], "dosage": r[5], "timing": r[6],
            "days": r[7], "quantity": r[8], "price": price,
            "amount": qty * price
        })
        temp[pid]["total"] += qty * price

    try:
        cursor.close()
    except Exception:
        pass
    return render_template("pharmacy_dashboard.html", data=list(temp.values()))


# ---------------- ADMIN DASHBOARD ----------------
@app.route('/admin_dashboard')
def admin_dashboard():
    if 'admin' not in session:
        return redirect('/')

    cursor = get_cursor()
    cursor.execute("SELECT * FROM users")
    users = cursor.fetchall()

    cursor.execute("SELECT * FROM doctors")
    doctors = cursor.fetchall()

    cursor.execute("SELECT * FROM appointments")
    appointments = cursor.fetchall()

    return render_template(
        'admin_dashboard.html',
        users=users,
        doctors=doctors,
        appointments=appointments
    )


# ---------------- ADMIN CANCEL ----------------
@app.route('/admin_cancel/<int:id>')
def admin_cancel(id):
    cursor = get_cursor()
    cursor.execute("UPDATE appointments SET status='Cancelled' WHERE id=%s", (id,))
    db.commit()
    return redirect('/admin_dashboard')


# ---------------- DELETE DOCTOR ----------------
@app.route('/delete_doctor/<int:id>')
def delete_doctor(id):
    cursor = get_cursor()
    cursor.execute("DELETE FROM doctors WHERE id=%s", (id,))
    db.commit()
    return redirect('/admin_dashboard')


# DOCTOR CANCEL → sets status to Pending Reschedule
# This is the key sync fix. When a doctor "cancels", the slot is NOT
# freed yet — status becomes Pending Reschedule so get_blocked_slots()
# still returns it as occupied.  The slot is freed in two ways only:
#   a) Doctor completes reschedule → status = Rescheduled
#      (original slot freed, new rescheduled_date/time slot blocked)
#   b) Doctor explicitly abandons → /doctor_abandon/<id>
#      → status = Cancelled (slot truly freed)
@app.route('/doctor_cancel/<int:id>')
def doctor_cancel(id):
    if 'doctor' not in session:
        return redirect('/')

    cursor = get_cursor()
    # Hold the slot — do NOT free it yet
    cursor.execute(
        "UPDATE appointments SET status='Pending Reschedule' WHERE id=%s", (id,)
    )
    db.commit()

    cursor.execute(
        "SELECT email, doctor_name, date, time FROM appointments WHERE id=%s", (id,)
    )
    data = cursor.fetchone()
    if data and data[0]:
        send_pending_reschedule_email(data[0], data[1], data[2], data[3])

    if is_ajax():
        return jsonify({"ok": True, "msg": "⚠️ Marked for rescheduling. Choose a new slot below.", "new_status": "Pending Reschedule"})
    flash("⚠️ Appointment marked for rescheduling. Please choose a new slot below.", "warning")
    return redirect('/doctor_dashboard')


# DOCTOR ABANDON — true cancellation, slot freed permanently
@app.route('/doctor_abandon/<int:id>')
def doctor_abandon(id):
    if 'doctor' not in session:
        return redirect('/')

    cursor = get_cursor()
    cursor.execute(
        "UPDATE appointments SET status='Cancelled' WHERE id=%s", (id,)
    )
    db.commit()

    cursor.execute(
        "SELECT email, doctor_name, date, time FROM appointments WHERE id=%s", (id,)
    )
    data = cursor.fetchone()
    if data and data[0]:
        send_cancel_email(data[0], data[1], data[2], data[3], "Doctor")

    if is_ajax():
        return jsonify({"ok": True, "msg": "❌ Appointment cancelled. Slot is now free.", "new_status": "Cancelled"})
    flash("❌ Appointment cancelled. Slot is now free.", "warning")
    return redirect('/doctor_dashboard')


# ---------------- GET DOCTOR APPOINTMENTS (JSON) ----------------
@app.route('/get_doctor_appointments')
def get_doctor_appointments():
    if 'doctor' not in session:
        return jsonify([]), 401
    cursor = get_cursor()
    cursor.execute("SELECT * FROM appointments WHERE doctor_name=%s", (session['doctor'],))
    rows = cursor.fetchall()
    result = []
    for a in rows:
        result.append({
            "id":               a[0],
            "patient_name":     a[1],
            "doctor_name":      a[2],
            "date":             str(a[3]),
            "time":             str(a[4])[:5],
            "status":           a[5],
            "rescheduled_date": str(a[6]) if a[6] else None,
            "rescheduled_time": str(a[7])[:5] if a[7] else None,
        })
    return jsonify(result)


# ---------------- MARK COMPLETED ----------------
@app.route('/mark_completed/<int:id>')
def mark_completed(id):
    if 'doctor' not in session:
        return redirect('/')

    cursor = get_cursor()
    cursor.execute("UPDATE appointments SET status='Completed' WHERE id=%s", (id,))
    db.commit()
    if is_ajax():
        return jsonify({"ok": True, "msg": "✅ Appointment marked as completed.", "new_status": "Completed"})
    return redirect('/doctor_dashboard')


# ---------------- EMAIL HELPERS ----------------
def send_pending_reschedule_email(to_email, doctor, date, time):
    """Notify patient their appointment is cancelled and will be rescheduled."""
    sender_email = "dproject680@gmail.com"
    app_password = "cqhp mcgu ghbs aqjo"
    body = f"""
Hello,

Your appointment has been cancelled by the doctor and is being rescheduled.

Doctor: {doctor}
Original Date: {date}
Original Time: {time}

You will receive a new appointment confirmation shortly.

Thank you!
"""
    msg = MIMEText(body)
    msg["Subject"] = "Appointment Being Rescheduled"
    msg["From"]    = sender_email
    msg["To"]      = to_email
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(sender_email, app_password)
        server.send_message(msg)
        server.quit()
    except Exception as e:
        print("Email Error:", e)


def send_reschedule_email(to_email, doctor, date, time):
    sender_email = "dproject680@gmail.com"
    app_password = "cqhp mcgu ghbs aqjo"

    body = f"""
Hello,

Your appointment has been RESCHEDULED.

Doctor: {doctor}
New Date: {date}
New Time: {time}

Please attend accordingly.

Thank you!
"""
    msg = MIMEText(body)
    msg['Subject'] = "Appointment Rescheduled"
    msg['From']    = sender_email
    msg['To']      = to_email

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(sender_email, app_password)
        server.send_message(msg)
        server.quit()
        print("Reschedule email sent to", to_email)
    except Exception as e:
        print("Email Error:", e)


def send_cancel_email(to_email, doctor, date, time, cancelled_by):
    sender_email    = "dproject680@gmail.com"
    sender_password = "cqhp mcgu ghbs aqjo"

    msg = MIMEText(f"""
Your appointment has been cancelled.

Doctor: {doctor}
Date: {date}
Time: {time}

Cancelled By: {cancelled_by}

Please book a new appointment if needed.
""")
    msg['Subject'] = "Appointment Cancelled"
    msg['From']    = sender_email
    msg['To']      = to_email

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, to_email, msg.as_string())
        server.quit()
        print("✅ Cancel Email Sent")
    except Exception as e:
        print("❌ Email Error:", e)


# ---------------- REMINDER SCHEDULER ----------------
def send_reminders():
    try:
        today         = datetime.now().date()
        reminder_date = today + timedelta(days=2)

        cursor = get_cursor()
        cursor.execute(
            "SELECT patient_name, doctor_name, date, email FROM appointments WHERE date=%s",
            (reminder_date,)
        )
        appointments = cursor.fetchall()

        for a in appointments:
            if not a[3]:
                continue
            body = f"""
Hello {a[0]},

This is a reminder that your appointment is coming soon.

Doctor: {a[1]}
Date: {a[2]}

Please be on time.

Thank you!
"""
            msg = MIMEText(body)
            msg['Subject'] = "Appointment Reminder"
            msg['From']    = "dproject680@gmail.com"
            msg['To']      = a[3]

            try:
                server = smtplib.SMTP('smtp.gmail.com', 587)
                server.starttls()
                server.login("dproject680@gmail.com", "cqhp mcgu ghbs aqjo")
                server.send_message(msg)
                server.quit()
                print("✅ Reminder sent to", a[3])
            except Exception as e:
                print("❌ Email Error:", e)

    except Exception as e:
        print("❌ Reminder Function Error:", e)


def run_scheduler():
    schedule.every().day.at("09:00").do(send_reminders)
    while True:
        schedule.run_pending()
        time.sleep(60)


threading.Thread(target=run_scheduler, daemon=True).start()


# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


# ADMIN CHART DATA — returns JSON consumed by Chart.js
@app.route('/admin/chart-data')
def admin_chart_data():
    if 'admin' not in session:
        return jsonify({}), 403

    cursor = get_cursor()

    # Total appointments
    cursor.execute("SELECT COUNT(*) FROM appointments")
    total = cursor.fetchone()[0]

    # Appointments per doctor
    cursor.execute("""
        SELECT doctor_name, COUNT(*) as cnt
        FROM appointments
        GROUP BY doctor_name
        ORDER BY cnt DESC
    """)
    per_doctor_rows = cursor.fetchall()
    per_doctor = {"labels": [r[0] for r in per_doctor_rows],
                  "data":   [r[1] for r in per_doctor_rows]}

    # Status distribution
    cursor.execute("""
        SELECT status, COUNT(*) as cnt
        FROM appointments
        GROUP BY status
    """)
    status_rows   = cursor.fetchall()
    status_counts = {"labels": [r[0] for r in status_rows],
                     "data":   [r[1] for r in status_rows]}

    # Daily appointments — last 14 days
    cursor.execute("""
        SELECT DATE(date) as day, COUNT(*) as cnt
        FROM appointments
        WHERE date >= DATE_SUB(CURDATE(), INTERVAL 14 DAY)
        GROUP BY DATE(date)
        ORDER BY day
    """)
    daily_rows = cursor.fetchall()
    daily_data = {"labels": [str(r[0]) for r in daily_rows],
                  "data":   [r[1] for r in daily_rows]}

    # Patient and doctor counts for stat cards
    cursor.execute("SELECT COUNT(*) FROM users")
    total_patients = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM doctors")
    total_doctors = cursor.fetchone()[0]

    # Pharmacy stock — sum quantity dispensed per medicine name
    # Uses prescription_details table; falls back to empty if table missing
    pharmacy_stock  = {"labels": [], "data": []}
    pharmacy_sales  = {"labels": [], "data": []}
    try:
        cursor.execute("""
            SELECT medicine, SUM(quantity) as total_qty
            FROM prescription_details
            GROUP BY medicine
            ORDER BY total_qty DESC
            LIMIT 10
        """)
        stock_rows = cursor.fetchall()
        pharmacy_stock = {
            "labels": [r[0] for r in stock_rows],
            "data":   [int(r[1]) for r in stock_rows]
        }

        # Daily prescriptions written — last 14 days (uses prescriptions.date)
        cursor.execute("""
            SELECT DATE(date) as day, COUNT(*) as cnt
            FROM prescriptions
            WHERE date >= DATE_SUB(CURDATE(), INTERVAL 14 DAY)
            GROUP BY DATE(date)
            ORDER BY day
        """)
        sales_rows = cursor.fetchall()
        pharmacy_sales = {
            "labels": [str(r[0]) for r in sales_rows],
            "data":   [r[1] for r in sales_rows]
        }
    except Exception as e:
        print("Pharmacy chart query error (non-fatal):", e)

    return jsonify({
        "total":           total,
        "total_patients":  total_patients,
        "total_doctors":   total_doctors,
        "per_doctor":      per_doctor,
        "status_counts":   status_counts,
        "daily_data":      daily_data,
        "pharmacy_stock":  pharmacy_stock,
        "pharmacy_sales":  pharmacy_sales,
    })


# FORGOT PASSWORD — routes placed BEFORE app.run() so they register
# OTP PASSWORD RESET — complete implementation
# Replaces the old token-link system entirely.
# STATUS MACHINE:
#   /forgot_password   → validate email → generate OTP → send email
#   /verify_otp        → validate OTP → set session['otp_verified_email']
#   /reset_password    → check session → update password → clear session
# DATABASE TABLE (auto-created on startup):
#   password_reset_otps:
#     id, email, otp_hash, expires_at, is_used, last_sent_at
# SECURITY:
#   - OTP stored as SHA-256 hash, never plain-text
#   - 5-minute expiry enforced server-side
#   - Single-use flag (is_used) prevents replay attacks
#   - 60-second resend cooldown prevents spam
#   - Session key 'otp_verified_email' gated by OTP success only

def ensure_db_schema():
    """
    Run all one-time DB schema migrations on startup.
    Safe to run repeatedly — each step is idempotent.
    """
    try:
        c = get_cursor()

        # 1. Expand users.password to VARCHAR(255) for bcrypt hashes (~102 chars)
        c.execute("SHOW COLUMNS FROM users LIKE 'password'")
        col = c.fetchone()
        if col:
            col_type = col[1].decode() if isinstance(col[1], bytes) else str(col[1])
            if 'varchar(255)' not in col_type.lower() and 'text' not in col_type.lower():
                c.execute("ALTER TABLE users MODIFY COLUMN password VARCHAR(255) NOT NULL")
                db.commit()
                print("[DB] Expanded users.password to VARCHAR(255)")

        # 2. Same for doctors table if it exists
        try:
            c.execute("SHOW COLUMNS FROM doctors LIKE 'password'")
            col = c.fetchone()
            if col:
                col_type = col[1].decode() if isinstance(col[1], bytes) else str(col[1])
                if 'varchar(255)' not in col_type.lower() and 'text' not in col_type.lower():
                    c.execute("ALTER TABLE doctors MODIFY COLUMN password VARCHAR(255) NOT NULL")
                    db.commit()
                    print("[DB] Expanded doctors.password to VARCHAR(255)")
        except Exception:
            pass  # doctors table may not have password col

        # 3. Add price column to prescription_details if missing
        c.execute("SHOW COLUMNS FROM prescription_details LIKE 'price'")
        if not c.fetchone():
            c.execute("ALTER TABLE prescription_details ADD COLUMN price DECIMAL(8,2) DEFAULT 0.00")
            db.commit()
            print("[DB] Added 'price' column to prescription_details")

        # 4. Ensure prescriptions.date column exists
        c.execute("SHOW COLUMNS FROM prescriptions LIKE 'date'")
        if not c.fetchone():
            c.execute("ALTER TABLE prescriptions ADD COLUMN date DATETIME DEFAULT CURRENT_TIMESTAMP")
            db.commit()
            print("[DB] Added 'date' column to prescriptions")

        # 5. Create medical_reports table if not exists
        c.execute("""
            CREATE TABLE IF NOT EXISTS medical_reports (
                id           INT AUTO_INCREMENT PRIMARY KEY,
                patient_name VARCHAR(255) NOT NULL,
                filename     VARCHAR(500) NOT NULL,
                original_name VARCHAR(500) NOT NULL,
                report_type  VARCHAR(100) DEFAULT 'General',
                notes        TEXT,
                uploaded_at  DATETIME    DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_patient (patient_name)
            )
        """)
        db.commit()

        # 6. Add doctor_name column to medical_reports if missing
        c.execute("SHOW COLUMNS FROM medical_reports LIKE 'doctor_name'")
        if not c.fetchone():
            c.execute("""
                ALTER TABLE medical_reports
                ADD COLUMN doctor_name VARCHAR(255) DEFAULT NULL,
                ADD INDEX idx_doctor (doctor_name)
            """)
            db.commit()
            print("[DB] Added 'doctor_name' column to medical_reports")

        # 7. Add shared_with_doctor flag
        c.execute("SHOW COLUMNS FROM medical_reports LIKE 'shared_with_doctor'")
        if not c.fetchone():
            c.execute("""
                ALTER TABLE medical_reports
                ADD COLUMN shared_with_doctor TINYINT(1) DEFAULT 1
            """)
            db.commit()
            print("[DB] Added 'shared_with_doctor' column to medical_reports")

        print("[DB] Schema check complete")
    except Exception as e:
        print("[DB] Schema migration error:", e)

ensure_db_schema()


def create_otp_table():
    """Auto-create the OTP table on startup — safe to run repeatedly."""
    try:
        c = get_cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS password_reset_otps (
                id           INT AUTO_INCREMENT PRIMARY KEY,
                email        VARCHAR(255) NOT NULL,
                otp_hash     VARCHAR(64)  NOT NULL,
                expires_at   DATETIME     NOT NULL,
                is_used      TINYINT(1)   NOT NULL DEFAULT 0,
                last_sent_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_email (email)
            )
        """)
        db.commit()
        print("[OTP] password_reset_otps table ready")
    except Exception as e:
        print("[OTP] Table creation error:", e)

create_otp_table()


def _hash_otp(otp: str) -> str:
    """SHA-256 hash of the plain OTP string."""
    return hashlib.sha256(otp.encode()).hexdigest()


def _generate_otp() -> str:
    """Return a cryptographically random 6-digit OTP string."""
    return f"{secrets.randbelow(900000) + 100000:06d}"


def _do_send_otp_email(to_email: str, otp: str):
    """Sends the OTP email. Runs in a daemon thread."""
    sender_email = "dproject680@gmail.com"
    app_password = "cqhp mcgu ghbs aqjo"

    html_body = f"""<html>
<body style="margin:0;padding:0;background:#0d1117;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0"
         style="background:#0d1117;padding:40px 0;">
    <tr><td align="center">

      <table width="520" cellpadding="0" cellspacing="0"
             style="background:#0d1b2a;border-radius:16px;
                    border:1px solid #1e3a50;overflow:hidden;
                    max-width:520px;width:100%;">

        <!-- Header -->
        <tr>
          <td style="background:linear-gradient(135deg,#0d1b2a,#0a2a40);
                     padding:32px 36px 24px;text-align:center;
                     border-bottom:2px solid #00b4d8;">
            <div style="display:inline-block;width:48px;height:48px;
                        background:#00b4d8;border-radius:12px;
                        font-size:22px;font-weight:900;color:#000;
                        line-height:48px;text-align:center;margin-bottom:14px;">CS</div>
            <h1 style="margin:0;font-size:22px;font-weight:800;
                       color:#f1f5f9;letter-spacing:-0.5px;">CareSync HMS</h1>
            <p  style="margin:6px 0 0;font-size:12px;color:#64748b;
                       letter-spacing:1px;text-transform:uppercase;">
              Hospital Management System
            </p>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="padding:32px 36px;">
            <h2 style="margin:0 0 8px;font-size:18px;
                       font-weight:700;color:#f1f5f9;">
              🔐 Password Reset OTP
            </h2>
            <p style="margin:0 0 24px;font-size:14px;color:#94a3b8;line-height:1.6;">
              You requested a password reset for your CareSync HMS account.
              Use the OTP below to verify your identity.
            </p>

            <!-- OTP Box -->
            <div style="background:#111827;border:2px dashed #00b4d8;
                        border-radius:12px;padding:28px 20px;
                        text-align:center;margin-bottom:24px;">
              <p style="margin:0 0 8px;font-size:11px;font-weight:700;
                        color:#64748b;text-transform:uppercase;letter-spacing:2px;">
                Your One-Time Password
              </p>
              <p style="margin:0;font-size:44px;font-weight:900;
                        letter-spacing:14px;color:#00b4d8;
                        font-family:'Courier New',monospace;">{otp}</p>
              <p style="margin:14px 0 0;font-size:12px;color:#f59e0b;font-weight:600;">
                ⏱ Expires in 5 minutes
              </p>
            </div>

            <!-- Warning -->
            <div style="background:#1c1a0f;border-left:3px solid #f59e0b;
                        border-radius:6px;padding:12px 16px;margin-bottom:20px;">
              <p style="margin:0;font-size:12px;color:#fde68a;line-height:1.5;">
                <strong>⚠ Important:</strong> This OTP is valid for
                <strong>5 minutes only</strong> and can be used
                <strong>once</strong>. Do not share it with anyone.
              </p>
            </div>

            <p style="margin:0;font-size:13px;color:#64748b;line-height:1.6;">
              If you did not request a password reset, please ignore this email.
              Your account is safe.
            </p>
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="background:#060d14;padding:18px 36px;
                     border-top:1px solid #1e3a50;text-align:center;">
            <p style="margin:0;font-size:11px;color:#475569;">
              CareSync Hospital Management System<br>
              123 Health Street, Medical City · info@caresynchms.in
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""

    from email.mime.multipart import MIMEMultipart
    from email.mime.text      import MIMEText as _MIMEText

    msg = MIMEMultipart("alternative")
    msg['Subject'] = f"Your CareSync HMS Password Reset OTP: {otp}"
    msg['From']    = sender_email
    msg['To']      = to_email
    msg.attach(_MIMEText(
        f"Your CareSync HMS password reset OTP is: {otp}\n"
        f"It expires in 5 minutes. Do not share it.", "plain"
    ))
    msg.attach(_MIMEText(html_body, "html"))

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=10)
        server.starttls()
        server.login(sender_email, app_password)
        server.send_message(msg)
        server.quit()
        print(f"[OTP] Email sent to {to_email}")
    except Exception as e:
        print(f"[OTP] Email error for {to_email}: {e}")


def send_otp_email(to_email: str, otp: str):
    """Fire-and-forget OTP email in a daemon thread."""
    t = threading.Thread(target=_do_send_otp_email,
                         args=(to_email, otp), daemon=True)
    t.start()


# ── Route 1: Enter email ──────────────────────────────────────────
@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email_input = request.form.get('email', '').strip()
        email_lower = email_input.lower()

        cursor = get_cursor()
        cursor.execute("SELECT email FROM users   WHERE LOWER(email)=%s", (email_lower,))
        user_row   = cursor.fetchone()
        cursor.execute("SELECT email FROM doctors WHERE LOWER(email)=%s", (email_lower,))
        doctor_row = cursor.fetchone()

        if not user_row and not doctor_row:
            flash("❌ No account found with that email address.", "danger")
            return render_template('forgot_password.html')

        stored_email = (user_row or doctor_row)[0]

        # ── Resend cooldown: 60 seconds ──────────────────────────
        cursor.execute("""
            SELECT last_sent_at FROM password_reset_otps
            WHERE LOWER(email) = %s AND is_used = 0
            ORDER BY id DESC LIMIT 1
        """, (email_lower,))
        last_row = cursor.fetchone()
        if last_row and last_row[0]:
            elapsed = (datetime.now() - last_row[0]).total_seconds()
            if elapsed < 60:
                wait = int(60 - elapsed)
                flash(f"⏳ Please wait {wait}s before requesting another OTP.", "warning")
                return render_template('forgot_password.html')

        # ── Generate OTP ─────────────────────────────────────────
        otp      = _generate_otp()
        otp_hash = _hash_otp(otp)
        expires  = datetime.now() + timedelta(minutes=5)

        # Invalidate all previous OTPs for this email
        cursor.execute(
            "UPDATE password_reset_otps SET is_used=1 WHERE LOWER(email)=%s",
            (email_lower,)
        )
        cursor.execute("""
            INSERT INTO password_reset_otps
                (email, otp_hash, expires_at, is_used, last_sent_at)
            VALUES (%s, %s, %s, 0, NOW())
        """, (stored_email, otp_hash, expires))
        db.commit()

        send_otp_email(stored_email, otp)

        # Store email in session to carry across OTP and reset steps
        session['otp_email']         = stored_email
        session['otp_verified']      = False
        session.pop('otp_verified_email', None)

        flash("✅ A 6-digit OTP has been sent to your email.", "success")
        return redirect('/verify_otp')

    return render_template('forgot_password.html')


@app.route('/verify_otp', methods=['GET', 'POST'])
def verify_otp():
    if 'otp_email' not in session:
        flash("❌ Please enter your email first.", "danger")
        return redirect('/forgot_password')

    email = session['otp_email']

    if request.method == 'POST':
        # Collect OTP from 6 individual digit boxes OR single field
        digits = [request.form.get(f'd{i}', '').strip() for i in range(1, 7)]
        otp_entered = ''.join(digits)

        # Fallback: single otp field
        if len(otp_entered) != 6:
            otp_entered = request.form.get('otp', '').strip()

        if not otp_entered.isdigit() or len(otp_entered) != 6:
            flash("❌ Please enter the complete 6-digit OTP.", "danger")
            return render_template('verify_otp.html', email=email)

        entered_hash = _hash_otp(otp_entered)
        cursor = get_cursor()

        cursor.execute("""
            SELECT id, expires_at, is_used
            FROM password_reset_otps
            WHERE LOWER(email) = %s
              AND otp_hash     = %s
            ORDER BY id DESC LIMIT 1
        """, (email.lower(), entered_hash))
        row = cursor.fetchone()

        if not row:
            flash("❌ Incorrect OTP. Please try again.", "danger")
            return render_template('verify_otp.html', email=email)

        otp_id, expires_at, is_used = row

        if is_used:
            flash("❌ This OTP has already been used. Request a new one.", "danger")
            return render_template('verify_otp.html', email=email)

        if datetime.now() > expires_at:
            cursor.execute("UPDATE password_reset_otps SET is_used=1 WHERE id=%s", (otp_id,))
            db.commit()
            flash("❌ OTP has expired. Please request a new one.", "danger")
            return render_template('verify_otp.html', email=email)

        # ✅ OTP valid — mark as used, grant session access to reset
        cursor.execute("UPDATE password_reset_otps SET is_used=1 WHERE id=%s", (otp_id,))
        db.commit()

        session['otp_verified_email'] = email
        session.pop('otp_email', None)
        session.pop('otp_verified', None)

        flash("✅ OTP verified! Please set your new password.", "success")
        return redirect('/reset_password')

    return render_template('verify_otp.html', email=email)


@app.route('/resend_otp', methods=['POST'])
def resend_otp():
    if 'otp_email' not in session:
        return jsonify({"ok": False, "msg": "Session expired. Please start again."})

    email      = session['otp_email']
    cursor     = get_cursor()

    # Cooldown check
    cursor.execute("""
        SELECT last_sent_at FROM password_reset_otps
        WHERE LOWER(email) = %s AND is_used = 0
        ORDER BY id DESC LIMIT 1
    """, (email.lower(),))
    last_row = cursor.fetchone()
    if last_row and last_row[0]:
        elapsed = (datetime.now() - last_row[0]).total_seconds()
        if elapsed < 60:
            wait = int(60 - elapsed)
            return jsonify({"ok": False, "msg": f"Please wait {wait}s before resending."})

    otp      = _generate_otp()
    otp_hash = _hash_otp(otp)
    expires  = datetime.now() + timedelta(minutes=5)

    cursor.execute(
        "UPDATE password_reset_otps SET is_used=1 WHERE LOWER(email)=%s",
        (email.lower(),)
    )
    cursor.execute("""
        INSERT INTO password_reset_otps
            (email, otp_hash, expires_at, is_used, last_sent_at)
        VALUES (%s, %s, %s, 0, NOW())
    """, (email, otp_hash, expires))
    db.commit()

    send_otp_email(email, otp)
    return jsonify({"ok": True, "msg": "✅ New OTP sent to your email."})


# ── Route 4: Reset Password (session-gated, no token in URL) ─────
@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    verified_email = session.get('otp_verified_email')
    if not verified_email:
        flash("❌ Please verify your OTP first.", "danger")
        return redirect('/forgot_password')

    if request.method == 'POST':
        new_password     = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        if len(new_password) < 6:
            flash("❌ Password must be at least 6 characters.", "danger")
            return render_template('reset_password.html')

        if new_password != confirm_password:
            flash("❌ Passwords do not match.", "danger")
            return render_template('reset_password.html')

        hashed_pw = generate_password_hash(new_password)

        cursor = get_cursor()
        cursor.execute(
            "UPDATE users   SET password=%s WHERE LOWER(email)=%s",
            (hashed_pw, verified_email.lower())
        )
        cursor.execute(
            "UPDATE doctors SET password=%s WHERE LOWER(email)=%s",
            (hashed_pw, verified_email.lower())
        )
        db.commit()
        try:
            cursor.close()
        except Exception:
            pass

        # Clear the verified session — one-time use
        session.pop('otp_verified_email', None)
        session.pop('otp_email', None)
        session.pop('otp_verified', None)

        flash("✅ Password updated successfully! Please log in with your new password.", "success")
        return redirect('/')

    return render_template('reset_password.html')


# PDF PRESCRIPTION GENERATOR
# Route: GET /generate_prescription/<prescription_id>
# Fetches prescription + details from DB and streams a PDF download.
# Uses reportlab (pure-Python, no system fonts needed).
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm

@app.route('/generate_prescription/<int:prescription_id>')
def generate_prescription(prescription_id):
    if 'doctor' not in session:
        return redirect('/')

    cursor = get_cursor()

    # Fetch prescription header
    cursor.execute("""
        SELECT id, patient_name, doctor_name, date
        FROM prescriptions
        WHERE id = %s
    """, (prescription_id,))
    presc = cursor.fetchone()

    if not presc:
        flash("❌ Prescription not found.", "danger")
        return redirect('/doctor_dashboard')

    presc_id, patient_name, doctor_name, presc_date = presc

    # Fetch all medicine rows
    cursor.execute("""
        SELECT medicine, dosage, timing, days, quantity
        FROM prescription_details
        WHERE prescription_id = %s
    """, (prescription_id,))
    medicines = cursor.fetchall()

    buf = io.BytesIO()
    c   = rl_canvas.Canvas(buf, pagesize=A4)
    W, H = A4   # 595.28 x 841.89 points

    # ── Header bar ────────────────────────────────────────────
    c.setFillColor(colors.HexColor("#1a2942"))
    c.rect(0, H - 70*mm, W, 70*mm, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawCentredString(W/2, H - 22*mm, "CareSync HMS")
    c.setFont("Helvetica", 12)
    c.drawCentredString(W/2, H - 32*mm, "Digital Prescription")
    c.setFont("Helvetica", 9)
    c.drawCentredString(W/2, H - 40*mm, "123 Health Street, Medical City  |  +91 98765 43210  |  info@caresynchms.in")

    # ── Prescription meta box ─────────────────────────────────
    top = H - 80*mm
    c.setFillColor(colors.HexColor("#f0f4f8"))
    c.roundRect(15*mm, top - 28*mm, W - 30*mm, 28*mm, 4*mm, fill=1, stroke=0)

    c.setFillColor(colors.HexColor("#1a2942"))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(20*mm, top - 9*mm,  f"Prescription #:  {presc_id}")
    c.drawString(20*mm, top - 17*mm, f"Patient:         {patient_name}")
    c.drawRightString(W - 20*mm, top - 9*mm,  f"Date:    {presc_date}")
    c.drawRightString(W - 20*mm, top - 17*mm, f"Doctor:  Dr. {doctor_name}")
    c.drawString(20*mm, top - 25*mm, "Hospital:        CareSync HMS")

    # ── Section title ─────────────────────────────────────────
    y = top - 40*mm
    c.setFillColor(colors.HexColor("#1a2942"))
    c.setFont("Helvetica-Bold", 12)
    c.drawString(15*mm, y, "Prescribed Medicines")
    y -= 4*mm
    c.setStrokeColor(colors.HexColor("#00b4d8"))
    c.setLineWidth(1.5)
    c.line(15*mm, y, W - 15*mm, y)
    y -= 7*mm

    # ── Table header ──────────────────────────────────────────
    col = [15*mm, 65*mm, 105*mm, 135*mm, 155*mm, 175*mm]
    hdrs = ["Medicine", "Dosage", "Timing", "Days", "Qty"]

    c.setFillColor(colors.HexColor("#1a2942"))
    c.rect(15*mm, y - 6*mm, W - 30*mm, 8*mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9)
    for i, hdr in enumerate(hdrs):
        c.drawString(col[i] + 2*mm, y - 3*mm, hdr)
    y -= 8*mm

    # ── Medicine rows ─────────────────────────────────────────
    row_h = 8*mm
    for idx, (med, dos, tim, days, qty) in enumerate(medicines):
        bg = colors.HexColor("#f8fafc") if idx % 2 == 0 else colors.white
        c.setFillColor(bg)
        c.rect(15*mm, y - row_h + 2*mm, W - 30*mm, row_h, fill=1, stroke=0)

        c.setFillColor(colors.HexColor("#1e293b"))
        c.setFont("Helvetica", 9)
        vals = [str(med), str(dos), str(tim), str(days), str(qty)]
        for i, val in enumerate(vals):
            c.drawString(col[i] + 2*mm, y - 4*mm, val[:22])
        y -= row_h

        if y < 30*mm:   # new page if overflowing
            c.showPage()
            y = H - 20*mm

    # ── Footer ────────────────────────────────────────────────
    y -= 10*mm
    c.setStrokeColor(colors.HexColor("#e2e8f0"))
    c.setLineWidth(0.5)
    c.line(15*mm, y, W - 15*mm, y)
    y -= 6*mm

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.HexColor("#1a2942"))
    c.drawRightString(W - 15*mm, y, f"Dr. {doctor_name}")
    c.setFont("Helvetica", 8)
    y -= 5*mm
    c.drawRightString(W - 15*mm, y, "Doctor's Signature")

    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#94a3b8"))
    c.drawCentredString(W/2, 10*mm, "This is a digitally generated prescription. Valid only when verified by the issuing doctor.")

    c.save()
    buf.seek(0)

    response = make_response(buf.read())
    response.headers['Content-Type']        = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename="prescription_{presc_id}_{patient_name.replace(" ","_")}.pdf"'
    return response


# PHARMACY BILL PDF GENERATOR  (Fixed)
# Route: GET /pharmacy_bill/<prescription_id>
@app.route('/pharmacy_bill/<int:prescription_id>')
def pharmacy_bill(prescription_id):
    if 'pharmacy' not in session:
        return redirect('/')

    cursor = get_cursor()

    cursor.execute("""
        SELECT id, patient_name, doctor_name, IFNULL(date, NOW()) as date
        FROM prescriptions WHERE id = %s
    """, (prescription_id,))
    presc = cursor.fetchone()

    if not presc:
        flash("❌ Prescription not found.", "danger")
        return redirect('/pharmacy_dashboard')

    presc_id, patient_name, doctor_name, presc_date = presc

    # ── Medicines (with price fallback) ─────────────────────────
    try:
        cursor.execute("""
            SELECT medicine, dosage, timing, days, quantity,
                   IFNULL(price, 0.00) as price
            FROM prescription_details
            WHERE prescription_id = %s
        """, (prescription_id,))
        medicines = cursor.fetchall()
    except Exception:
        cursor.execute("""
            SELECT medicine, dosage, timing, days, quantity
            FROM prescription_details WHERE prescription_id = %s
        """, (prescription_id,))
        medicines = [(r[0], r[1], r[2], r[3], r[4], 0.0) for r in cursor.fetchall()]

    if not medicines:
        flash("❌ No medicines found for this prescription.", "danger")
        return redirect('/pharmacy_dashboard')

    try:
        cursor.close()
    except Exception:
        pass

    bill_number  = f"BILL-{prescription_id:05d}"
    pharmacist   = session.get('pharmacy_name', 'Pharmacy Staff')
    total_amount = sum(float(m[4] if m[4] is not None else 0) * float(m[5] if m[5] is not None else 0) for m in medicines)
    now_str      = datetime.now().strftime("%d %b %Y  %H:%M")

    buf = io.BytesIO()
    c   = rl_canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    def mm2pt(x): return x * mm

    # Dark header
    c.setFillColor(colors.HexColor("#0d1b2a"))
    c.rect(0, H - mm2pt(58), W, mm2pt(58), fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#00b4d8"))
    c.rect(0, H - mm2pt(61), W, mm2pt(3), fill=1, stroke=0)

    # Logo box
    c.setFillColor(colors.HexColor("#00b4d8"))
    c.roundRect(mm2pt(12), H - mm2pt(50), mm2pt(18), mm2pt(18), mm2pt(2), fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(mm2pt(21), H - mm2pt(40), "CS")

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(mm2pt(35), H - mm2pt(28), "CareSync HMS")
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#94a3b8"))
    c.drawString(mm2pt(35), H - mm2pt(35), "Hospital Management System")
    c.drawString(mm2pt(35), H - mm2pt(42), "123 Health Street, Medical City  |  +91 98765 43210")

    c.setFillColor(colors.HexColor("#00b4d8"))
    c.setFont("Helvetica-Bold", 26)
    c.drawRightString(W - mm2pt(12), H - mm2pt(27), "INVOICE")
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#94a3b8"))
    c.drawRightString(W - mm2pt(12), H - mm2pt(35), f"Bill No : {bill_number}")
    c.drawRightString(W - mm2pt(12), H - mm2pt(42), f"Date    : {now_str}")

    def info_box(bx, by, bw, bh, label, value, accent_hex):
        c.setFillColor(colors.HexColor("#f0f7ff"))
        c.roundRect(bx, by - bh, bw, bh, mm2pt(2), fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#" + accent_hex))
        c.roundRect(bx, by - bh, mm2pt(2), bh, 0, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#64748b"))
        c.setFont("Helvetica", 7.5)
        c.drawString(bx + mm2pt(4), by - mm2pt(8), label.upper())
        c.setFillColor(colors.HexColor("#0d1b2a"))
        c.setFont("Helvetica-Bold", 10)
        c.drawString(bx + mm2pt(4), by - mm2pt(16), str(value)[:28])

    top  = H - mm2pt(68)
    colw = (W - mm2pt(28)) / 4
    info_box(mm2pt(14), top, colw - mm2pt(3), mm2pt(22), "Patient",    patient_name,         "00b4d8")
    info_box(mm2pt(14) + colw, top, colw - mm2pt(3), mm2pt(22), "Doctor", f"Dr. {doctor_name}", "06d6a0")
    info_box(mm2pt(14) + 2*colw, top, colw - mm2pt(3), mm2pt(22), "Bill No.", bill_number,      "f97316")
    info_box(mm2pt(14) + 3*colw, top, colw - mm2pt(3), mm2pt(22), "Pharmacist", pharmacist,     "9b5de5")

    y = top - mm2pt(28)

    c.setFillColor(colors.HexColor("#0d1b2a"))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(mm2pt(14), y + mm2pt(3), "Medicine Details")
    y -= mm2pt(5)

    # Header row
    c.setFillColor(colors.HexColor("#0d1b2a"))
    c.rect(mm2pt(14), y - mm2pt(7), W - mm2pt(28), mm2pt(9), fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)

    COL = [14, 58, 94, 122, 141, 158, 176]  # mm from left
    HDR = ["Medicine", "Dosage", "Timing", "Days", "Qty", "Unit Price (Rs.)", "Amount (Rs.)"]
    for i, h in enumerate(HDR):
        c.drawString(mm2pt(COL[i]) + mm2pt(1), y - mm2pt(4.5), h)
    y -= mm2pt(9)

    row_h = mm2pt(9)
    for ri, row_data in enumerate(medicines):
        med, dos, tim, days, qty, price = row_data
        amount = float(qty or 0) * float(price or 0)

        bg = colors.HexColor("#f8fafc") if ri % 2 == 0 else colors.white
        c.setFillColor(bg)
        c.rect(mm2pt(14), y - row_h + mm2pt(2), W - mm2pt(28), row_h, fill=1, stroke=0)
        accent = "#00b4d8" if ri % 2 == 0 else "#06d6a0"
        c.setFillColor(colors.HexColor(accent))
        c.rect(mm2pt(14), y - row_h + mm2pt(2), mm2pt(1.5), row_h, fill=1, stroke=0)

        c.setFillColor(colors.HexColor("#1e293b"))
        c.setFont("Helvetica", 9)
        unit_str   = f"{float(price):.2f}"  if float(price or 0) > 0 else "-"
        amount_str = f"{amount:.2f}"         if amount > 0            else "-"
        vals = [str(med)[:22], str(dos)[:13], str(tim)[:11],
                str(days), str(qty), unit_str, amount_str]
        for i, val in enumerate(vals):
            c.drawString(mm2pt(COL[i]) + mm2pt(2), y - mm2pt(5), val)
        y -= row_h

        if y < mm2pt(55):
            c.showPage()
            y = H - mm2pt(20)

    y -= mm2pt(4)
    c.setStrokeColor(colors.HexColor("#00b4d8"))
    c.setLineWidth(1.0)
    c.line(mm2pt(14), y, W - mm2pt(14), y)
    y -= mm2pt(4)

    c.setFillColor(colors.HexColor("#0d1b2a"))
    c.roundRect(W - mm2pt(72), y - mm2pt(20), mm2pt(58), mm2pt(20), mm2pt(2), fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#94a3b8"))
    c.setFont("Helvetica", 9)
    c.drawString(W - mm2pt(69), y - mm2pt(9), "TOTAL AMOUNT")
    c.setFillColor(colors.HexColor("#00b4d8"))
    c.setFont("Helvetica-Bold", 15)
    c.drawString(W - mm2pt(69), y - mm2pt(17), f"Rs. {total_amount:.2f}")
    y -= mm2pt(28)

    c.setStrokeColor(colors.HexColor("#cbd5e1"))
    c.setLineWidth(0.5)
    c.line(mm2pt(14), y, mm2pt(72), y)
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#64748b"))
    c.drawString(mm2pt(14), y - mm2pt(6), "Patient / Guardian Signature")
    c.line(W - mm2pt(72), y, W - mm2pt(14), y)
    c.drawRightString(W - mm2pt(14), y - mm2pt(6), "Pharmacist Signature")

    c.setFillColor(colors.HexColor("#f1f5f9"))
    c.rect(0, 0, W, mm2pt(16), fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#64748b"))
    c.setFont("Helvetica", 7.5)
    c.drawCentredString(W/2, mm2pt(10),
        "This is a computer-generated bill. For queries: +91 98765 43210  |  info@caresynchms.in")
    c.drawCentredString(W/2, mm2pt(5), f"Bill #{bill_number}  ·  CareSync Hospital Management System")

    c.save()
    buf.seek(0)

    fname    = f"pharmacy_bill_{prescription_id}_{patient_name.replace(' ','_')}.pdf"
    response = make_response(buf.read())
    response.headers['Content-Type']        = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return response


# ---------------- RUN ----------------

# SAVE MEDICINE PRICES  (Pharmacy Module)
# Route: POST /save_prices/<prescription_id>
# Pharmacist enters unit price for each medicine; we store it and
# redirect back to the dashboard.
@app.route('/save_prices/<int:prescription_id>', methods=['POST'])
def save_prices(prescription_id):
    if 'pharmacy' not in session:
        return redirect('/')

    cursor = get_cursor()

    # Fetch all detail rows for this prescription (in insertion order)
    cursor.execute(
        "SELECT id FROM prescription_details WHERE prescription_id = %s ORDER BY id ASC",
        (prescription_id,)
    )
    detail_ids = [row[0] for row in cursor.fetchall()]

    prices = request.form.getlist('price[]')

    updated = 0
    for i, detail_id in enumerate(detail_ids):
        try:
            price_val = float(prices[i]) if i < len(prices) and prices[i].strip() else 0.0
        except (ValueError, TypeError):
            price_val = 0.0

        cursor.execute(
            "UPDATE prescription_details SET price = %s WHERE id = %s",
            (price_val, detail_id)
        )
        updated += 1

    db.commit()
    try:
        cursor.close()
    except Exception:
        pass

    flash(f"✅ Prices saved for Rx #{prescription_id}. PDF bill is ready to download.", "success")
    return redirect('/pharmacy_dashboard')


# MEDICAL REPORT UPLOAD  (Patient Module)
@app.route('/upload_report', methods=['POST'])
def upload_report():
    if 'user' not in session:
        return redirect('/')

    report_file = request.files.get('report_file')
    report_type = request.form.get('report_type', 'General').strip()
    notes       = request.form.get('notes', '').strip()

    if not report_file or report_file.filename == '':
        flash('❌ Please select a file to upload.', 'danger')
        return redirect('/dashboard#reports')

    if not allowed_file(report_file.filename):
        flash('❌ Invalid file type. Allowed: PDF, Images (JPG/PNG/etc), Word documents.', 'danger')
        return redirect('/dashboard#reports')

    original_name = report_file.filename
    ext           = original_name.rsplit('.', 1)[1].lower()
    safe_name     = secure_filename(original_name)
    # Make unique: patient_timestamp_filename
    import time as _time
    unique_name   = f"{session['user'].replace(' ','_')}_{int(_time.time()*1000)}_{safe_name}"
    save_path     = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)

    report_file.save(save_path)

    cursor = get_cursor()
    # Find the doctor(s) this patient has appointments with
    doctor_name = request.form.get('doctor_name', '').strip() or None
    if not doctor_name:
        cursor.execute(
            """SELECT doctor_name FROM appointments
               WHERE patient_name=%s AND status IN ('Booked','Rescheduled','Pending Reschedule')
               ORDER BY date DESC LIMIT 1""",
            (session['user'],)
        )
        appt_row = cursor.fetchone()
        if appt_row:
            doctor_name = appt_row[0]

    cursor.execute(
        """INSERT INTO medical_reports
           (patient_name, filename, original_name, report_type, notes, doctor_name, shared_with_doctor)
           VALUES (%s, %s, %s, %s, %s, %s, 1)""",
        (session['user'], unique_name, original_name, report_type, notes, doctor_name)
    )
    db.commit()
    try:
        cursor.close()
    except Exception:
        pass

    flash('✅ Medical report uploaded successfully!', 'success')
    return redirect('/dashboard')


@app.route('/my_reports')
def my_reports():
    """Return JSON list of reports for the logged-in patient."""
    if 'user' not in session:
        return jsonify({'reports': []})
    cursor = get_cursor()
    cursor.execute(
        """SELECT id, original_name, report_type, notes, uploaded_at
           FROM medical_reports WHERE patient_name=%s
           ORDER BY uploaded_at DESC""",
        (session['user'],)
    )
    rows = cursor.fetchall()
    try:
        cursor.close()
    except Exception:
        pass
    reports = []
    for r in rows:
        reports.append({
            'id':            r[0],
            'original_name': r[1],
            'report_type':   r[2],
            'notes':         r[3] or '',
            'uploaded_at':   r[4].strftime('%d %b %Y, %I:%M %p') if r[4] else ''
        })
    return jsonify({'reports': reports})


@app.route('/download_report/<int:report_id>')
def download_report(report_id):
    if 'user' not in session:
        return redirect('/')
    cursor = get_cursor()
    cursor.execute(
        "SELECT filename, original_name, patient_name FROM medical_reports WHERE id=%s",
        (report_id,)
    )
    row = cursor.fetchone()
    try:
        cursor.close()
    except Exception:
        pass
    if not row or row[2] != session['user']:
        flash('❌ Report not found or access denied.', 'danger')
        return redirect('/dashboard')
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], row[0])
    if not os.path.exists(file_path):
        flash('❌ File not found on server.', 'danger')
        return redirect('/dashboard')
    from flask import send_file
    return send_file(file_path, as_attachment=True, download_name=row[1])


@app.route('/delete_report/<int:report_id>', methods=['POST'])
def delete_report(report_id):
    if 'user' not in session:
        return redirect('/')
    cursor = get_cursor()
    cursor.execute(
        "SELECT filename, patient_name FROM medical_reports WHERE id=%s",
        (report_id,)
    )
    row = cursor.fetchone()
    if not row or row[1] != session['user']:
        flash('❌ Report not found or access denied.', 'danger')
        return redirect('/dashboard')
    # Delete file
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], row[0])
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception:
        pass
    cursor.execute("DELETE FROM medical_reports WHERE id=%s", (report_id,))
    db.commit()
    try:
        cursor.close()
    except Exception:
        pass
    flash('✅ Report deleted successfully.', 'success')
    return redirect('/dashboard')


# DOCTOR: VIEW PATIENT MEDICAL REPORTS
# Shows all reports uploaded by patients who have (or had)
# appointments with this doctor. Doctor can filter by patient,
# view images inline, and download files.
@app.route('/doctor_patient_reports')
def doctor_patient_reports():
    """Return JSON: all reports for patients of this doctor."""
    if 'doctor' not in session:
        return jsonify({'reports': []})

    doctor = session['doctor']
    cursor = get_cursor()

    # Strategy: reports where doctor_name matches, OR patient has any appointment with doctor
    cursor.execute("""
        SELECT DISTINCT mr.id, mr.patient_name, mr.original_name,
               mr.report_type, mr.notes, mr.uploaded_at, mr.filename,
               mr.doctor_name, mr.shared_with_doctor
        FROM medical_reports mr
        WHERE mr.shared_with_doctor = 1
          AND (
            mr.doctor_name = %s
            OR mr.patient_name IN (
                SELECT DISTINCT patient_name FROM appointments
                WHERE doctor_name = %s
            )
          )
        ORDER BY mr.uploaded_at DESC
    """, (doctor, doctor))

    rows = cursor.fetchall()
    try:
        cursor.close()
    except Exception:
        pass

    reports = []
    for r in rows:
        fname = r[6]
        ext   = fname.rsplit('.', 1)[-1].lower() if '.' in fname else ''
        is_image = ext in ('png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'tiff')
        reports.append({
            'id':             r[0],
            'patient_name':   r[1],
            'original_name':  r[2],
            'report_type':    r[3],
            'notes':          r[4] or '',
            'uploaded_at':    r[5].strftime('%d %b %Y, %I:%M %p') if r[5] else '',
            'filename':       fname,
            'is_image':       is_image,
            'ext':            ext,
        })
    return jsonify({'reports': reports})


@app.route('/doctor_download_report/<int:report_id>')
def doctor_download_report(report_id):
    """Doctor can download any report from their patients."""
    if 'doctor' not in session:
        return redirect('/')

    doctor = session['doctor']
    cursor = get_cursor()
    cursor.execute(
        """SELECT mr.filename, mr.original_name, mr.patient_name
           FROM medical_reports mr
           WHERE mr.id = %s
             AND mr.shared_with_doctor = 1
             AND (
               mr.doctor_name = %s
               OR mr.patient_name IN (
                 SELECT DISTINCT patient_name FROM appointments WHERE doctor_name=%s
               )
             )""",
        (report_id, doctor, doctor)
    )
    row = cursor.fetchone()
    try:
        cursor.close()
    except Exception:
        pass

    if not row:
        flash('❌ Report not found or access denied.', 'danger')
        return redirect('/doctor_dashboard')

    file_path = os.path.join(app.config['UPLOAD_FOLDER'], row[0])
    if not os.path.exists(file_path):
        flash('❌ File no longer exists on server.', 'danger')
        return redirect('/doctor_dashboard')

    from flask import send_file
    return send_file(file_path, as_attachment=True, download_name=row[1])


@app.route('/doctor_view_report/<int:report_id>')
def doctor_view_report(report_id):
    """Doctor can view (inline) an image or PDF report."""
    if 'doctor' not in session:
        return redirect('/')

    doctor = session['doctor']
    cursor = get_cursor()
    cursor.execute(
        """SELECT mr.filename, mr.original_name
           FROM medical_reports mr
           WHERE mr.id = %s
             AND mr.shared_with_doctor = 1
             AND (
               mr.doctor_name = %s
               OR mr.patient_name IN (
                 SELECT DISTINCT patient_name FROM appointments WHERE doctor_name=%s
               )
             )""",
        (report_id, doctor, doctor)
    )
    row = cursor.fetchone()
    try:
        cursor.close()
    except Exception:
        pass

    if not row:
        flash('❌ Report not found or access denied.', 'danger')
        return redirect('/doctor_dashboard')

    file_path = os.path.join(app.config['UPLOAD_FOLDER'], row[0])
    if not os.path.exists(file_path):
        flash('❌ File not found.', 'danger')
        return redirect('/doctor_dashboard')

    from flask import send_file
    return send_file(file_path, as_attachment=False, download_name=row[1])


if __name__ == '__main__':
    app.run(debug=True)
