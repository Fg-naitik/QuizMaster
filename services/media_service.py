"""
Media Upload & Safe Embed Service
QuizMaster — Online Examination Management System

Provides:
- Secure file upload validation and UUID-prefixed storage
- Strict YouTube & Vimeo embed URL sanitization (blocks arbitrary HTML/scripts)
"""

import os
import re
import uuid
from urllib.parse import urlparse, parse_qs
from werkzeug.utils import secure_filename
from config import (
    BASE_DIR, UPLOAD_FOLDER, PRIVATE_SUBMISSIONS_FOLDER, MAX_CONTENT_LENGTH,
    ALLOWED_MEDIA_EXTENSIONS, ALLOWED_SUBMISSION_EXTENSIONS
)


def _get_extension(filename):
    if not filename or "." not in filename:
        return ""
    return filename.rsplit(".", 1)[1].lower().strip()


def save_uploaded_file(file_storage, category="questions"):
    """
    Validates and saves an uploaded file under static/uploads/<category>/.
    Returns: (relative_web_path, media_type, original_filename) or (None, None, None) if empty.
    Raises ValueError on disallowed extension or oversized upload.
    """
    if not file_storage or not getattr(file_storage, "filename", ""):
        return None, None, None

    original_name = secure_filename(file_storage.filename)
    ext = _get_extension(original_name)
    if not ext:
        raise ValueError("Uploaded file must have a valid extension.")

    allowed = ALLOWED_MEDIA_EXTENSIONS if category == "questions" else ALLOWED_SUBMISSION_EXTENSIONS
    if ext not in allowed:
        raise ValueError(
            f"Unsupported file type '.{ext}'. Allowed types: {', '.join(sorted(allowed))}."
        )

    # Check size safely via stream seek
    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)

    if size == 0:
        raise ValueError("Uploaded file is empty.")
    if size > MAX_CONTENT_LENGTH:
        raise ValueError("Uploaded file exceeds the 10 MB size limit.")

    # Question media is public by design; student responses are confidential
    # assessment records and must not live under Flask's static directory.
    is_question_media = category == "questions"
    target_dir = os.path.join(UPLOAD_FOLDER, category) if is_question_media else PRIVATE_SUBMISSIONS_FOLDER
    os.makedirs(target_dir, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex[:12]}_{original_name}"
    abs_path = os.path.join(target_dir, unique_name)
    file_storage.save(abs_path)

    media_type = "image" if ext in {"png", "jpg", "jpeg", "gif", "webp", "svg"} else "document"
    rel_path = f"uploads/{category}/{unique_name}" if is_question_media else f"submissions/{unique_name}"
    return rel_path, media_type, original_name


def sanitize_embed_url(raw_url):
    """
    Validates and converts YouTube or Vimeo URLs to canonical embed URLs.
    Returns normalized embed URL or None if raw_url is blank.
    Raises ValueError for unsupported hosts, unsafe schemes, or malformed IDs.
    """
    if not raw_url or not raw_url.strip():
        return None

    url = raw_url.strip()
    if "<" in url or ">" in url or "javascript:" in url.lower():
        raise ValueError("Unsafe characters detected in embed URL.")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Embed URL must use https:// or http://.")

    host = (parsed.hostname or "").lower()
    video_id_pattern = re.compile(r"^[A-Za-z0-9_-]{5,20}$")

    # YouTube hosts
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"):
        path = parsed.path or ""
        vid = None
        if path == "/watch":
            vid = parse_qs(parsed.query).get("v", [None])[0]
        elif path.startswith("/embed/"):
            vid = path.split("/embed/", 1)[1].split("/")[0]
        elif path.startswith("/shorts/"):
            vid = path.split("/shorts/", 1)[1].split("/")[0]

        if not vid or not video_id_pattern.match(vid):
            raise ValueError("Invalid YouTube video ID in URL.")
        return f"https://www.youtube.com/embed/{vid}"

    if host == "youtu.be":
        vid = (parsed.path or "").lstrip("/").split("/")[0]
        if not vid or not video_id_pattern.match(vid):
            raise ValueError("Invalid youtu.be video ID.")
        return f"https://www.youtube.com/embed/{vid}"

    # Vimeo hosts
    if host in ("vimeo.com", "www.vimeo.com", "player.vimeo.com"):
        parts = [p for p in (parsed.path or "").split("/") if p]
        vid = parts[-1] if parts else ""
        if not re.match(r"^[0-9]{4,15}$", vid):
            raise ValueError("Invalid Vimeo video ID.")
        return f"https://player.vimeo.com/video/{vid}"

    raise ValueError("Only YouTube and Vimeo embed URLs are permitted.")
