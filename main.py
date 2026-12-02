import csv
import hmac
import io
import os
import secrets
import threading
from datetime import datetime
from functools import wraps
from pathlib import Path

import face_recognition
import numpy as np
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from PIL import Image, UnidentifiedImageError


PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("FACESNAP_DATA_DIR", PROJECT_DIR)).resolve()
IMAGE_DIR = DATA_DIR / "student_images"
STUDENTS_FILE = DATA_DIR / "registered_students.csv"
ATTENDANCE_FILE = DATA_DIR / "attendance.csv"
MAX_IMAGE_PIXELS = 20_000_000
DATA_LOCK = threading.RLock()

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("FACESNAP_SECRET_KEY") or secrets.token_hex(32),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("FACESNAP_COOKIE_SECURE", "").lower()
    in {"1", "true", "yes"},
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
)

IMAGE_DIR.mkdir(parents=True, exist_ok=True)


def ensure_data_files():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not STUDENTS_FILE.exists():
        STUDENTS_FILE.touch()
    if not ATTENDANCE_FILE.exists():
        ATTENDANCE_FILE.touch()


def read_students():
    ensure_data_files()
    students = []
    with STUDENTS_FILE.open("r", newline="", encoding="utf-8-sig") as file:
        for row in csv.reader(file):
            if len(row) < 3 or not row[0].strip() or not row[1].strip():
                continue
            image_name = Path(row[2].replace("\\", "/")).name
            students.append(
                {
                    "name": row[0].strip(),
                    "roll_no": row[1].strip(),
                    "image_name": image_name,
                    "image_path": IMAGE_DIR / image_name,
                }
            )
    return students


def read_attendance():
    ensure_data_files()
    records = []
    with ATTENDANCE_FILE.open("r", newline="", encoding="utf-8-sig") as file:
        for row in csv.reader(file):
            if len(row) < 3:
                continue
            records.append(
                {
                    "name": row[0],
                    "roll_no": row[1],
                    "date": row[2],
                    "time": row[3] if len(row) > 3 else "",
                }
            )
    return records


def write_students(students):
    temporary_file = STUDENTS_FILE.with_suffix(".tmp")
    with temporary_file.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        for student in students:
            writer.writerow(
                [student["name"], student["roll_no"], student["image_name"]]
            )
    os.replace(temporary_file, STUDENTS_FILE)


def append_attendance(records):
    with ATTENDANCE_FILE.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        for record in records:
            writer.writerow(
                [record["name"], record["roll_no"], record["date"], record["time"]]
            )


def decode_image(file_storage):
    try:
        raw = file_storage.read()
        if not raw:
            raise ValueError("Choose an image before continuing.")
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError("The image is too large to process.")
            image.load()
            return image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Upload a valid JPG, PNG, or WebP image.") from error


def save_student_image(image):
    image_name = f"{secrets.token_hex(16)}.jpg"
    image_path = IMAGE_DIR / image_name
    image.save(image_path, format="JPEG", quality=90, optimize=True)
    return image_name, image_path


def csrf_token():
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped_view


@app.context_processor
def inject_template_values():
    return {
        "csrf_token": csrf_token,
        "today": datetime.now().strftime("%Y-%m-%d"),
    }


@app.before_request
def protect_requests():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        submitted_token = request.form.get("_csrf_token") or request.headers.get(
            "X-CSRF-Token", ""
        )
        if not hmac.compare_digest(session.get("_csrf_token", ""), submitted_token):
            abort(400, description="Your session token expired. Refresh and try again.")


@app.errorhandler(400)
def invalid_request(error):
    if request.path.startswith("/api/"):
        return jsonify(error=error.description), 400
    return error


@app.after_request
def set_security_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; "
        "script-src 'self'; connect-src 'self'; media-src 'self' blob:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
    )
    return response


@app.errorhandler(413)
def image_too_large(_error):
    if request.path.startswith("/api/"):
        return jsonify(error="Image must be 5 MB or smaller."), 413
    flash("Image must be 5 MB or smaller.", "error")
    return redirect(url_for("students"))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = os.environ.get("FACESNAP_USERNAME", "")
        password = os.environ.get("FACESNAP_PASSWORD", "")
        if not username or not password:
            flash("Set FACESNAP_USERNAME and FACESNAP_PASSWORD before signing in.", "error")
        elif hmac.compare_digest(request.form.get("username", ""), username) and hmac.compare_digest(
            request.form.get("password", ""), password
        ):
            session.clear()
            session["logged_in"] = True
            session.permanent = True
            return redirect(url_for("dashboard"))
        else:
            flash("Those sign-in details did not match.", "error")
    return render_template("login.html")


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@login_required
def dashboard():
    today = datetime.now().strftime("%Y-%m-%d")
    with DATA_LOCK:
        students = read_students()
        attendance = read_attendance()
    today_records = [record for record in attendance if record["date"] == today]
    return render_template(
        "dashboard.html",
        page="dashboard",
        student_count=len(students),
        attendance_count=len({record["roll_no"] for record in today_records}),
        today_records=list(reversed(today_records[-6:])),
        today=today,
    )


@app.get("/students")
@login_required
def students():
    with DATA_LOCK:
        records = read_students()
    return render_template("students.html", page="students", students=records)


@app.post("/students")
@login_required
def register_student():
    name = request.form.get("name", "").strip()
    roll_no = request.form.get("roll_no", "").strip()
    photo = request.files.get("photo")
    if not name or not roll_no or len(name) > 100 or len(roll_no) > 50:
        flash("Enter a name (up to 100 characters) and roll number (up to 50).", "error")
        return redirect(url_for("students"))
    if any(ord(character) < 32 for character in name + roll_no):
        flash("Name and roll number cannot contain control characters.", "error")
        return redirect(url_for("students"))
    if not photo:
        flash("Choose or capture a face image.", "error")
        return redirect(url_for("students"))

    try:
        image = decode_image(photo)
        image.thumbnail((1600, 1600))
        encodings = face_recognition.face_encodings(np.asarray(image))
        if len(encodings) != 1:
            flash("The registration image must contain exactly one clear face.", "error")
            return redirect(url_for("students"))
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("students"))

    with DATA_LOCK:
        existing_students = read_students()
        if any(student["roll_no"].casefold() == roll_no.casefold() for student in existing_students):
            flash("A student with that roll number is already registered.", "error")
            return redirect(url_for("students"))
        image_name, _image_path = save_student_image(image)
        existing_students.append(
            {"name": name, "roll_no": roll_no, "image_name": image_name}
        )
        write_students(existing_students)

    flash(f"{name} was added to the student list.", "success")
    return redirect(url_for("students"))


@app.post("/students/<path:roll_no>/delete")
@login_required
def delete_student(roll_no):
    with DATA_LOCK:
        current_students = read_students()
        student = next(
            (item for item in current_students if item["roll_no"] == roll_no), None
        )
        if student is None:
            abort(404)
        write_students(
            [item for item in current_students if item["roll_no"] != roll_no]
        )
        image_path = (IMAGE_DIR / student["image_name"]).resolve()
        if image_path.parent == IMAGE_DIR.resolve() and image_path.is_file():
            image_path.unlink()
    flash(f"{student['name']} was removed. Previous attendance records were retained.", "success")
    return redirect(url_for("students"))


@app.get("/students/export.csv")
@login_required
def export_students():
    with DATA_LOCK:
        students = read_students()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Name", "Roll No"])
    writer.writerows([[item["name"], item["roll_no"]] for item in students])
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="registered_students.csv",
    )


@app.get("/attendance")
@login_required
def attendance():
    with DATA_LOCK:
        records = read_attendance()
    return render_template(
        "attendance.html",
        page="attendance",
        records=list(reversed(records)),
        today=datetime.now().strftime("%Y-%m-%d"),
    )


@app.post("/api/attendance/scan")
@login_required
def scan_attendance():
    photo = request.files.get("image")
    if not photo:
        return jsonify(error="Capture a frame before scanning."), 400
    try:
        image = decode_image(photo)
        rgb_image = np.asarray(image)
        locations = face_recognition.face_locations(rgb_image, model="hog")
        encodings = face_recognition.face_encodings(rgb_image, locations)
    except ValueError as error:
        return jsonify(error=str(error)), 400

    if not encodings:
        return jsonify(error="No face was detected. Adjust the camera and try again."), 422

    with DATA_LOCK:
        students = read_students()
        known_encodings = []
        known_students = []
        for student in students:
            if not student["image_path"].is_file():
                continue
            registered_image = face_recognition.load_image_file(student["image_path"])
            registered_encodings = face_recognition.face_encodings(registered_image)
            if registered_encodings:
                known_encodings.append(registered_encodings[0])
                known_students.append(student)

        if not known_encodings:
            return jsonify(error="No usable registered face images were found."), 409

        today = datetime.now().strftime("%Y-%m-%d")
        now = datetime.now().strftime("%H:%M:%S")
        existing_today = {
            record["roll_no"]
            for record in read_attendance()
            if record["date"] == today
        }
        found = {}
        unknown_count = 0
        for face_encoding in encodings:
            distances = face_recognition.face_distance(known_encodings, face_encoding)
            best_index = int(np.argmin(distances))
            if distances[best_index] < 0.6:
                student = known_students[best_index]
                found[student["roll_no"]] = {
                    "name": student["name"],
                    "roll_no": student["roll_no"],
                }
            else:
                unknown_count += 1

        new_records = []
        duplicates = []
        for student in found.values():
            if student["roll_no"] in existing_today:
                duplicates.append(student)
                continue
            new_records.append(
                {
                    **student,
                    "date": today,
                    "time": now,
                }
            )
            existing_today.add(student["roll_no"])
        append_attendance(new_records)

    return jsonify(
        marked=new_records,
        duplicates=duplicates,
        unknown_count=unknown_count,
        detected_count=len(encodings),
    )


@app.get("/attendance/export.csv")
@login_required
def export_attendance():
    with DATA_LOCK:
        records = read_attendance()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Name", "Roll No", "Date", "Time"])
    writer.writerows(
        [[item["name"], item["roll_no"], item["date"], item["time"]] for item in records]
    )
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="attendance.csv",
    )


if __name__ == "__main__":
    app.run(
        host=os.environ.get("FACESNAP_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=False,
    )
