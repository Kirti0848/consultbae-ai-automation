"""
ConsultBae Task 3 - mini audio collection app.

Run:  python3 app.py   (serves on http://localhost:5000)

- GET  /                 form: name, phone, record-in-browser OR upload file
- POST /submit            saves audio, extracts duration/sample rate/bitrate/loudness,
                           writes a row to audio_submissions (and links to `people`
                           by phone if we recognize them from Task 1's merged DB)
- GET  /submissions        lists every submission with a play button + properties
- POST /api/check-duplicate  used by the Task 2 n8n workflow: given
                           {name, email, phone}, checks the merged `people`
                           table and reports back whether it's a likely duplicate
"""
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from flask import Flask, request, render_template, redirect, url_for, send_from_directory, jsonify
from pydub import AudioSegment
from pydub.utils import mediainfo
import numpy as np
import soundfile as sf

BASE = Path(__file__).resolve().parent
DB_PATH = BASE.parent / "consultbae.db"
AUDIO_DIR = BASE / "static" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def norm_phone(raw):
    digits = re.sub(r"\D", "", raw or "")
    return digits[-10:] if len(digits) >= 10 else None


# ---------------------------------------------------------------- audio analysis
def analyze_audio(filepath):
    """Returns duration_sec, sample_rate_hz, bitrate_kbps, loudness_dbfs, noise_estimate."""
    seg = AudioSegment.from_file(filepath)
    duration_sec = round(len(seg) / 1000, 2)
    sample_rate_hz = seg.frame_rate
    loudness_dbfs = round(seg.dBFS, 2) if seg.dBFS != float("-inf") else None

    # bitrate: prefer what ffprobe reports (real encoded bitrate); fall back
    # to file_size*8 / duration if ffprobe doesn't know (e.g. raw wav)
    info = mediainfo(filepath)
    bitrate_kbps = None
    if info.get("bit_rate"):
        try:
            bitrate_kbps = round(int(info["bit_rate"]) / 1000, 1)
        except ValueError:
            pass
    if bitrate_kbps is None:
        size_bits = os.path.getsize(filepath) * 8
        bitrate_kbps = round(size_bits / duration_sec / 1000, 1) if duration_sec else None

    # bonus: rough noise/quality estimate via crest factor (peak vs RMS).
    # A voice recording with a healthy dynamic range has a high crest
    # factor; a noisy/clipped or very flat recording has a low one.
    noise_estimate = "unknown"
    try:
        y, sr = sf.read(filepath, always_2d=False)
        if y.ndim > 1:
            y = y.mean(axis=1)
        y = y.astype(np.float64)
        rms = np.sqrt(np.mean(y ** 2)) + 1e-9
        peak = np.max(np.abs(y)) + 1e-9
        crest_db = 20 * np.log10(peak / rms)
        # real clipping = samples slammed against the format's max value
        # (near 1.0), not just "near this recording's own peak" - a clean
        # sine wave's peak region would otherwise false-positive here.
        near_ceiling = peak > 0.98
        clipped = np.mean(np.abs(y) > 0.999) if near_ceiling else 0
        if clipped > 0.005:
            noise_estimate = "poor (clipping detected)"
        elif crest_db < 6:
            noise_estimate = "poor (flat/noisy signal)"
        elif crest_db < 12:
            noise_estimate = "fair"
        else:
            noise_estimate = "good"
    except Exception as e:
        noise_estimate = f"unknown ({e})"

    return duration_sec, sample_rate_hz, bitrate_kbps, loudness_dbfs, noise_estimate


# ---------------------------------------------------------------- routes
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/submit", methods=["POST"])
def submit():
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    audio_file = request.files.get("audio")

    if not name or not phone or not audio_file:
        return "Missing name, phone, or audio", 400

    phone_norm = norm_phone(phone)
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    safe_name = re.sub(r"[^a-zA-Z0-9]", "_", name)
    ext = Path(audio_file.filename).suffix or ".webm"
    filename = f"{ts}_{safe_name}{ext}"
    filepath = AUDIO_DIR / filename
    audio_file.save(filepath)

    try:
        duration, sr, bitrate, loudness, noise = analyze_audio(filepath)
    except Exception as e:
        return f"Could not process audio file ({e}). Try a different format (wav/mp3/webm).", 400

    conn = get_db()
    person = conn.execute("SELECT person_id FROM people WHERE phone = ?", (phone_norm,)).fetchone()
    person_id = person["person_id"] if person else None

    conn.execute(
        """INSERT INTO audio_submissions
           (person_id, name, phone, filename, filepath, duration_sec, sample_rate_hz,
            bitrate_kbps, loudness_dbfs, noise_estimate)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (person_id, name, phone_norm, filename, str(filepath), duration, sr, bitrate, loudness, noise),
    )
    conn.commit()
    conn.close()
    return redirect(url_for("submissions"))


@app.route("/submissions")
def submissions():
    conn = get_db()
    rows = conn.execute("SELECT * FROM audio_submissions ORDER BY submission_id DESC").fetchall()
    conn.close()
    return render_template("submissions.html", rows=rows)


@app.route("/static/audio/<path:filename>")
def serve_audio(filename):
    return send_from_directory(AUDIO_DIR, filename)


# ---------------------------------------------------------------- Task 2 support endpoint
@app.route("/api/check-duplicate", methods=["POST"])
def check_duplicate():
    """Used by the n8n workflow (Task 2). Body: {"name":..,"email":..,"phone":..}
    Returns whether this person already exists in the merged DB."""
    body = request.get_json(force=True, silent=True) or {}
    email = (body.get("email") or "").strip().lower() or None
    phone = norm_phone(body.get("phone", ""))

    conn = get_db()
    match = None
    if email:
        match = conn.execute("SELECT * FROM people WHERE email = ?", (email,)).fetchone()
    if not match and phone:
        match = conn.execute("SELECT * FROM people WHERE phone = ?", (phone,)).fetchone()
    conn.close()

    if match:
        return jsonify({
            "duplicate": True,
            "person_id": match["person_id"],
            "full_name": match["full_name"],
            "sources": match["sources"],
            "matched_on": "email" if email and match["email"] == email else "phone",
        })
    return jsonify({"duplicate": False})


if __name__ == "__main__":
    if not DB_PATH.exists():
        print("consultbae.db not found - run db/merge.py first.", file=sys.stderr)
    app.run(debug=True, port=5000)
