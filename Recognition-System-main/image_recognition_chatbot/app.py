import base64
import io
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from PIL import Image
import requests

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

UPLOAD_FOLDER = BASE_DIR / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

API_KEY = os.getenv("GOOGLE_GEMINI_API_KEY") or os.getenv("OPENROUTER_API_KEY")
API_URL = "https://openrouter.ai/api/v1/chat/completions"
API_MODEL = "openai/gpt-4o-mini"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.getenv("FLASK_SECRET", "image-recognition-secret")

VALID_USERNAME = "admin"
VALID_PASSWORD = "admin123"


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def get_image_payload(image: Image.Image) -> dict:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")
    return {
        "type": "image_url",
        "image_url": {
            "url": f"data:image/png;base64,{encoded}"
        },
    }


def analyze_image(image: Image.Image, prompt_text: str) -> str:
    if not API_KEY:
        raise RuntimeError("Missing API key. Add GOOGLE_GEMINI_API_KEY to your .env file.")

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": API_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt_text},
                    get_image_payload(image),
                ],
            }
        ],
        "temperature": 0.2,
    }

    response = requests.post(API_URL, headers=headers, json=payload, timeout=120)
    response.raise_for_status()
    data = response.json()
    content = data.get("choices", [])[0].get("message", {}).get("content", "")

    if isinstance(content, list):
        return "".join(item.get("text", "") for item in content if item.get("type") == "text")
    return content


def save_upload_file(file_storage):
    extension = file_storage.filename.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{extension}"
    location = UPLOAD_FOLDER / filename
    file_storage.save(location)
    return filename, location


@app.route("/")
def root():
    return redirect(url_for("home"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if username == VALID_USERNAME and password == VALID_PASSWORD:
            session["logged_in"] = True
            return redirect(url_for("dashboard"))
        return render_template("login.html", error="Invalid username or password")

    return render_template("login.html")


@app.route("/home")
def home():
    return render_template("home.html")


@app.route("/dashboard")
def dashboard():
    if not session.get("logged_in"):
        return redirect(url_for("login"))
    return render_template("dashboard.html")


@app.route("/upload", methods=["POST"])
def upload():
    if not session.get("logged_in"):
        return redirect(url_for("login"))

    uploaded_file = request.files.get("imageFile")
    if not uploaded_file or uploaded_file.filename == "":
        flash("Please choose an image file before uploading.", "error")
        return redirect(url_for("dashboard"))

    if not allowed_file(uploaded_file.filename):
        flash("Invalid file type. Please upload PNG, JPG, JPEG, or WEBP.", "error")
        return redirect(url_for("dashboard"))

    filename, location = save_upload_file(uploaded_file)
    try:
        with Image.open(location) as image:
            prompt_text = (
                "Analyze the uploaded image and provide a concise description of the objects, "
                "scene composition, colors, and identifiable details. Include a chatbot-style "
                "summary with a confidence indication."
            )
            analysis = analyze_image(image, prompt_text)
    except Exception as exc:
        flash(f"Unable to analyze the image: {exc}", "error")
        return redirect(url_for("dashboard"))

    return render_template(
        "result.html",
        image_url=url_for("uploaded_file", filename=filename),
        analysis=analysis,
    )


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


@app.route("/logout")
def logout():
    session.pop("logged_in", None)
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
