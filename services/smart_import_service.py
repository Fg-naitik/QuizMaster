"""
Private, local Smart Question Import support for QuizMaster.

The service deliberately uses deterministic parsing and locally installed PDF/OCR
tools only. Uploaded examination material is never sent to an external API.
"""

import io
import json
import os
import re
import shutil
import time
import uuid
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

from config import (
    SMART_IMPORT_FOLDER, SMART_IMPORT_MAX_FILE_SIZE, SMART_IMPORT_MAX_IMAGES,
    SMART_IMPORT_MAX_IMAGE_PIXELS, SMART_IMPORT_MAX_PAGES,
    SMART_IMPORT_TIMEOUT_SECONDS,
)
from database import get_db_connection
from services.question_types import SUPPORTED_QUESTION_TYPES, normalize_question_payload
from services.quiz_service import log_audit

try:  # Optional at runtime so non-import portal functions remain available.
    import pymupdf as fitz
except ImportError:  # pragma: no cover - covered by environment-specific handling
    try:
        import fitz
    except ImportError:
        fitz = None

try:
    import cv2
    import numpy as np
    import pytesseract
except ImportError:  # pragma: no cover - covered by environment-specific handling
    cv2 = None
    np = None
    pytesseract = None


ALLOWED_IMPORT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp"}
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
OCR_TEXT_MINIMUM = 24


class SmartImportError(ValueError):
    """A user-actionable Smart Import failure."""


class OcrUnavailableError(SmartImportError):
    """Raised when a scanned source needs a local OCR installation."""


def _safe_json_load(raw, fallback):
    try:
        return json.loads(raw) if raw else fallback
    except (TypeError, ValueError):
        return fallback


def _normalize_text(text):
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _base_dir():
    path = Path(SMART_IMPORT_FOLDER).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _resolve_private_path(relative_path):
    base = _base_dir()
    candidate = (base / relative_path).resolve()
    if candidate != base and base not in candidate.parents:
        raise SmartImportError("Invalid private import file path.")
    return candidate


def _remove_source_files(sources):
    for source in sources or []:
        rel_path = source.get("path") if isinstance(source, dict) else None
        if not rel_path:
            continue
        try:
            path = _resolve_private_path(rel_path)
            if path.exists():
                path.unlink()
            parent = path.parent
            if parent != _base_dir() and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
        except (OSError, SmartImportError):
            # Cleanup should not hide the original import result or error.
            continue


def _extension(filename):
    return filename.rsplit(".", 1)[1].lower() if filename and "." in filename else ""


def _check_deadline(deadline):
    if time.monotonic() > deadline:
        raise SmartImportError(
            "Extraction exceeded the configured processing limit. Select fewer pages or smaller files."
        )


def _parse_page_spec(page_spec, total_pages):
    """Parses 1-based ranges such as '1-3, 5' without silently selecting pages."""
    if not page_spec or not page_spec.strip():
        return list(range(total_pages))

    selected = set()
    for fragment in page_spec.split(","):
        item = fragment.strip()
        if not item:
            continue
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", item)
        if not match:
            raise SmartImportError("Page selection must use values such as 1-3, 5.")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start or end > total_pages:
            raise SmartImportError(f"Selected pages must be between 1 and {total_pages}.")
        selected.update(range(start - 1, end))

    if not selected:
        raise SmartImportError("Select at least one PDF page.")
    if len(selected) > SMART_IMPORT_MAX_PAGES:
        raise SmartImportError(f"Select no more than {SMART_IMPORT_MAX_PAGES} PDF pages.")
    return sorted(selected)


def _validate_image_bytes(data):
    try:
        with Image.open(io.BytesIO(data)) as check_image:
            detected_format = (check_image.format or "").lower()
            width, height = check_image.size
            check_image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise SmartImportError("The uploaded image is corrupted or is not a supported image file.") from exc

    if detected_format not in {"jpeg", "png", "webp"}:
        raise SmartImportError("Only JPG, PNG, and WEBP image content is allowed.")
    if width * height > SMART_IMPORT_MAX_IMAGE_PIXELS:
        raise SmartImportError(
            f"Image dimensions exceed the {SMART_IMPORT_MAX_IMAGE_PIXELS:,}-pixel safety limit."
        )


def _ensure_ocr(language):
    if not pytesseract:
        raise OcrUnavailableError(
            "The pytesseract Python package is unavailable. Install the Smart Import dependencies first."
        )
    try:
        pytesseract.get_tesseract_version()
        languages = set(pytesseract.get_languages(config=""))
    except (OSError, pytesseract.TesseractNotFoundError) as exc:
        raise OcrUnavailableError(
            "Tesseract OCR is not installed or is not on PATH. Install Tesseract locally, then retry."
        ) from exc

    requested = {part.strip() for part in (language or "eng").split("+") if part.strip()}
    missing = requested - languages
    if missing:
        raise OcrUnavailableError(
            "OCR language data is unavailable for: " + ", ".join(sorted(missing)) + "."
        )


def _ocr_image(image, language, deadline):
    """Locally preprocesses a printed/scanned image and returns real OCR data."""
    _ensure_ocr(language)
    _check_deadline(deadline)

    rgb = image.convert("RGB")
    prepared = rgb
    can_preprocess = cv2 is not None and np is not None
    if can_preprocess:
        array = np.array(rgb)
        gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY)
        gray = cv2.fastNlMeansDenoising(gray, None, 9, 7, 21)
        gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        height, width = gray.shape[:2]
        if max(height, width) < 1800:
            scale = min(2.0, 1800.0 / max(height, width))
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        prepared = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
        )

    # Orientation detection may fail for short documents; that is normal and
    # must not fabricate a rotation decision.
    try:
        osd = pytesseract.image_to_osd(prepared, output_type=pytesseract.Output.DICT)
        rotation = int(osd.get("rotate", 0) or 0)
        if rotation and can_preprocess:
            rotation_map = {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}
            if rotation in rotation_map:
                prepared = cv2.rotate(prepared, rotation_map[rotation])
    except Exception:
        pass

    _check_deadline(deadline)
    data = pytesseract.image_to_data(
        prepared, lang=language, config="--oem 3 --psm 6", output_type=pytesseract.Output.DICT
    )
    text = pytesseract.image_to_string(prepared, lang=language, config="--oem 3 --psm 6").strip()
    confidences = []
    for value in data.get("conf", []):
        try:
            conf = float(value)
            if conf >= 0:
                confidences.append(conf)
        except (TypeError, ValueError):
            continue
    confidence = round(sum(confidences) / len(confidences), 1) if confidences else None
    return text, confidence


def _read_source(file_storage, token):
    original_name = secure_filename(file_storage.filename or "")
    ext = _extension(original_name)
    if not original_name or ext not in ALLOWED_IMPORT_EXTENSIONS:
        raise SmartImportError("Supported import files are PDF, JPG, JPEG, PNG, and WEBP.")

    data = file_storage.read(SMART_IMPORT_MAX_FILE_SIZE + 1)
    if not data:
        raise SmartImportError(f"'{original_name}' is empty.")
    if len(data) > SMART_IMPORT_MAX_FILE_SIZE:
        raise SmartImportError(
            f"'{original_name}' exceeds the {SMART_IMPORT_MAX_FILE_SIZE // (1024 * 1024)} MB import limit."
        )

    if ext == "pdf":
        if not data.startswith(b"%PDF-"):
            raise SmartImportError(f"'{original_name}' does not contain valid PDF content.")
        if fitz is None:
            raise SmartImportError("PyMuPDF is unavailable. Install the Smart Import PDF dependency.")
        try:
            document = fitz.open(stream=data, filetype="pdf")
            encrypted = bool(document.needs_pass)
            document.close()
        except Exception as exc:
            raise SmartImportError(f"'{original_name}' is corrupt or cannot be opened as a PDF.") from exc
        if encrypted:
            raise SmartImportError(f"'{original_name}' is password-protected and cannot be processed.")
    else:
        _validate_image_bytes(data)

    safe_name = f"{uuid.uuid4().hex}_{original_name}"
    rel_path = f"{token}/{safe_name}"
    target = _resolve_private_path(rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "original_name": original_name,
        "path": rel_path,
        "extension": ext,
        "byte_size": len(data),
        "data": data,
    }


def _extract_pdf(source, page_spec, ocr_language, deadline):
    document = fitz.open(stream=source["data"], filetype="pdf")
    try:
        total_pages = document.page_count
        if total_pages < 1:
            raise SmartImportError(f"'{source['original_name']}' has no pages.")
        if total_pages > SMART_IMPORT_MAX_PAGES and not page_spec:
            raise SmartImportError(
                f"'{source['original_name']}' has {total_pages} pages. Select up to {SMART_IMPORT_MAX_PAGES} pages."
            )
        selected_pages = _parse_page_spec(page_spec, total_pages)
        page_items = []
        repeated_margin_lines = Counter()
        for page_index in selected_pages:
            _check_deadline(deadline)
            page = document.load_page(page_index)
            text = page.get_text("text").strip()
            page_items.append((page_index, page, text))
            if text:
                lines = [line.strip() for line in text.splitlines() if line.strip()]
                # Short repeated margin strings are usually headers/footers;
                # consider only the page edges so legitimate repeated choices
                # inside a question remain untouched.
                repeated_margin_lines.update(_normalize_text(line) for line in (lines[:2] + lines[-2:]) if len(line) <= 180)

        repeated_lines = {
            line for line, count in repeated_margin_lines.items()
            if line and count >= 2 and count * 2 >= len(selected_pages)
        }
        pieces = []
        warnings = []
        for page_index, page, text in page_items:
            if text and repeated_lines:
                text = "\n".join(
                    line for line in text.splitlines()
                    if _normalize_text(line) not in repeated_lines
                ).strip()
            confidence = None
            if len(_normalize_text(text)) < OCR_TEXT_MINIMUM:
                try:
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
                    text, confidence = _ocr_image(image, ocr_language, deadline)
                    if text:
                        warnings.append(f"Page {page_index + 1} used local OCR because embedded text was unavailable.")
                except OcrUnavailableError as exc:
                    warnings.append(f"Page {page_index + 1} appears scanned: {exc}")
            if text:
                pieces.append({
                    "text": text,
                    "source_ref": f"{source['original_name']} - PDF page {page_index + 1}",
                    "page_number": page_index + 1,
                    "ocr_confidence": confidence,
                })
        return pieces, warnings
    finally:
        document.close()


def _extract_image(source, ocr_language, deadline):
    _check_deadline(deadline)
    try:
        image = Image.open(io.BytesIO(source["data"]))
        text, confidence = _ocr_image(image, ocr_language, deadline)
    except OcrUnavailableError:
        raise
    except Exception as exc:
        raise SmartImportError(f"Unable to process image '{source['original_name']}'.") from exc
    if not text:
        raise SmartImportError(f"No readable text was detected in '{source['original_name']}'.")
    return [{
        "text": text,
        "source_ref": source["original_name"],
        "ocr_confidence": confidence,
    }], []


ANSWER_HEADING_RE = re.compile(r"^\s*(?:answer\s*(?:key|keys)|solutions?)\s*:?\s*$", re.I)
QUESTION_START_RE = re.compile(
    r"^\s*(?:q(?:uestion)?\s*)?(\d+)(?:\s*[.)\:]\s*|\s+)(.+)$", re.I
)
OPTION_RE = re.compile(r"^\s*(?:\(([A-Da-d])\)|([A-Da-d])\s*[.)\:])\s+(.+)$")
MARKS_RE = re.compile(r"(?:\[|\()\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)\s*(?:\]|\))", re.I)
ANSWER_LINE_RE = re.compile(r"^\s*(?:ans(?:wer)?|correct\s*answer)\s*[:\-]\s*(.*?)\s*$", re.I)
PAGE_MARKER_RE = re.compile(r"^\s*<<PAGE:(\d+)>>\s*$")
PART_HEADING_RE = re.compile(r"^\s*PART\s*[- ]?\s*([AB])\b", re.I)
SECTION_HEADING_RE = re.compile(r"^\s*SECTION\s*[- ]?\s*([IVXLC0-9]+)\b", re.I)
PARENT_NUMBER_RE = re.compile(r"^\s*(\d+)\s*$")
PARENT_LETTER_RE = re.compile(r"^\s*(\d+)\s+([A-Ja-j])(?:[.)])?\s+(.+)$")
BARE_LETTER_RE = re.compile(r"^\s*([A-Ja-j])\s*$")
LETTER_PROMPT_RE = re.compile(r"^\s*([A-Ja-j])(?:[.)])\s+(.+)$")
SUBPART_RE = re.compile(r"^\s*\[(\d+)\]\.?\s*(.*)$")
OR_LINE_RE = re.compile(r"^\s*OR\s*$", re.I)
METADATA_LINE_RE = re.compile(r"^(?:L\d+|CO\s*[-(]?[A-ZIVX0-9)]+|BCLL|CO\(S\)|MARKS)$", re.I)


def extract_answer_keys(text):
    """Extracts deterministic numbered answer-key rows without inventing values."""
    answers = {}
    for line in (text or "").splitlines():
        match = re.match(
            r"^\s*(?:q(?:uestion)?\s*)?(\d+)\s*[.)\-:]\s*"
            r"(?:(?:ans(?:wer)?|correct\s*answer)\s*[:\-]?\s*)?"
            r"(A(?:\s*[,/&+]\s*[A-D]){0,3}|[B-D]|True|False)\s*$",
            line,
            re.I,
        )
        if not match:
            continue
        value = re.sub(r"\s+", "", match.group(2)).upper()
        if value == "TRUE":
            value = "A"
        elif value == "FALSE":
            value = "B"
        else:
            value = value.replace("&", ",").replace("+", ",").replace("/", ",")
        answers[int(match.group(1))] = value
    return answers


def _normalize_answer_value(value):
    """Returns only explicit, valid answer keys; never turns prose into a key."""
    compact = re.sub(r"\s+", "", (value or "")).upper()
    if compact in {"TRUE", "T", "1"}:
        return "A"
    if compact in {"FALSE", "F", "0"}:
        return "B"
    if re.fullmatch(r"A(?:[,/&+]?[A-D]){0,3}|[B-D]", compact):
        return compact.replace("&", ",").replace("+", ",").replace("/", ",")
    return ""


def _split_answer_section(text):
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for index, line in enumerate(lines):
        if ANSWER_HEADING_RE.match(line):
            answer_text = "\n".join(lines[index + 1:])
            return "\n".join(lines[:index]), extract_answer_keys(answer_text)
    return "\n".join(lines), {}


def _source_ref_for_pages(source_ref, pages):
    page_numbers = sorted(page for page in pages if page is not None)
    if not page_numbers:
        return source_ref
    if len(page_numbers) == 1:
        page_suffix = f"source page {page_numbers[0]}"
    else:
        page_suffix = f"source pages {page_numbers[0]}-{page_numbers[-1]}"
    return f"{source_ref} ({page_suffix})"


def _is_structured_exam(lines):
    """Detects exam grids with parent numbers and lettered written-question leaves."""
    has_part = any(PART_HEADING_RE.match(line) for line in lines)
    has_parent = any(PARENT_NUMBER_RE.match(line) for line in lines)
    has_letter = any(BARE_LETTER_RE.match(line) for line in lines)
    return has_part and has_parent and has_letter


def _is_exam_metadata(line):
    normalized = _normalize_text(line)
    return bool(
        METADATA_LINE_RE.match(line)
        or re.fullmatch(r"page\s+\d+\s+of\s+\d+", normalized)
        or re.fullmatch(r"r\d+", normalized, re.I)
        or re.fullmatch(r"\*+", line)
    )


def _structured_category(part, section):
    return " / ".join(value for value in (part, section) if value) or "Imported Exam"


def _infer_question_type(question_text, options):
    text = _normalize_text(question_text)
    option_values = [_normalize_text(value) for value in options.values() if value]
    if "match" in text and "column" in text:
        return "matching"
    if "upload" in text or "attach a file" in text or "submit a file" in text:
        return "file_upload"
    if "[___]" in question_text or "____" in question_text or "fill in the blank" in text:
        return "fill_blank"
    if any(word in text for word in ("select all", "choose all", "more than one")):
        return "multiple_answer"
    if len(options) >= 2:
        if set(option_values) >= {"true", "false"}:
            return "true_false"
        return "mcq"
    if any(word in text for word in ("explain", "discuss", "describe", "essay", "evaluate", "justify")):
        return "descriptive"
    return "short_answer"


def _candidate_warnings(candidate):
    warnings = list(candidate.get("warnings") or [])
    q_type = candidate.get("question_type") or "short_answer"
    options = candidate.get("options") or {}
    correct = (candidate.get("correct_answer") or "").strip()
    if q_type == "mcq" and len(options) < 4:
        warnings.append("MCQ has fewer than four detected options; review before import.")
    if q_type == "multiple_answer" and len(options) < 2:
        warnings.append("Multiple-answer question needs at least two options.")
    if q_type in {"mcq", "true_false", "multiple_answer", "fill_blank"} and not correct:
        warnings.append("No answer key was detected; enter a verified answer before import.")
    if q_type == "matching":
        warnings.append("Matching pairs require manual review and completion before import.")
    if re.search(r"[∑∫√≈≠≤≥]|(?:\$.*?\$)", candidate.get("question_text", "")):
        warnings.append("Mathematical notation detected; verify the extracted expression against the source.")
    return list(dict.fromkeys(warnings))


def _parse_structured_exam_text(text, source_ref, ocr_confidence=None):
    """Parses parent-number/letter papers without treating leaf labels as MCQ options."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    current_page = None
    current_part = ""
    current_section = ""
    current_parent = None
    current_leaf = None
    parents = []

    def finish_leaf():
        nonlocal current_leaf
        if current_leaf and current_leaf["lines"]:
            current_parent["leaves"].append(current_leaf)
        current_leaf = None

    def start_parent(number):
        nonlocal current_parent
        finish_leaf()
        current_parent = {
            "number": number,
            "part": current_part,
            "section": current_section,
            "context_lines": [],
            "context_pages": set(),
            "leaves": [],
        }
        parents.append(current_parent)

    def start_leaf(label, first_line="", subpart=False):
        nonlocal current_leaf
        finish_leaf()
        current_leaf = {
            "label": label,
            "lines": [first_line.strip()] if first_line and first_line.strip() else [],
            "pages": {current_page} if current_page is not None else set(),
            "marks": None,
            "subpart": subpart,
        }

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        page_marker = PAGE_MARKER_RE.match(line)
        if page_marker:
            current_page = int(page_marker.group(1))
            continue
        part_match = PART_HEADING_RE.match(line)
        if part_match:
            finish_leaf()
            current_parent = None
            current_part = f"PART-{part_match.group(1).upper()}"
            current_section = ""
            continue
        section_match = SECTION_HEADING_RE.match(line)
        if section_match:
            finish_leaf()
            current_parent = None
            current_section = f"SECTION-{section_match.group(1).upper()}"
            continue
        if OR_LINE_RE.match(line):
            finish_leaf()
            current_parent = None
            continue
        if _is_exam_metadata(line):
            continue

        parent_letter = PARENT_LETTER_RE.match(line)
        if parent_letter:
            start_parent(int(parent_letter.group(1)))
            start_leaf(parent_letter.group(2).upper(), parent_letter.group(3))
            continue
        if current_parent is None:
            parent_match = PARENT_NUMBER_RE.match(line)
            if parent_match:
                start_parent(int(parent_match.group(1)))
            # Institution headers and instructions have no question parent and
            # are intentionally not promoted to question text.
            continue

        subpart_match = SUBPART_RE.match(line)
        if subpart_match:
            start_leaf(f"[{subpart_match.group(1)}]", subpart_match.group(2), subpart=True)
            continue
        bare_letter = BARE_LETTER_RE.match(line)
        if bare_letter:
            start_leaf(bare_letter.group(1).upper())
            continue
        letter_prompt = LETTER_PROMPT_RE.match(line)
        if letter_prompt:
            start_leaf(letter_prompt.group(1).upper(), letter_prompt.group(2))
            continue

        mark_match = MARKS_RE.search(line)
        if mark_match:
            if current_leaf:
                current_leaf["marks"] = float(mark_match.group(1))
                if current_page is not None:
                    current_leaf["pages"].add(current_page)
            continue

        if current_leaf is None:
            current_parent["context_lines"].append(line)
            if current_page is not None:
                current_parent["context_pages"].add(current_page)
        else:
            current_leaf["lines"].append(line)
            if current_page is not None:
                current_leaf["pages"].add(current_page)
    finish_leaf()

    parsed = []
    for parent in parents:
        subparts = [leaf for leaf in parent["leaves"] if leaf["subpart"]]
        shared_marks = [leaf["marks"] for leaf in subparts if leaf["marks"] is not None]
        shared_mark = shared_marks[0] if shared_marks and len(set(shared_marks)) == 1 else None
        for leaf in parent["leaves"]:
            statement = " ".join(leaf["lines"]).strip()
            if not statement:
                continue
            is_shared_subpart = bool(shared_mark is not None and leaf["subpart"] and len(subparts) > 1)
            marks = 1.0 if is_shared_subpart or leaf["marks"] is None else leaf["marks"]
            label = f"{parent['number']}{leaf['label']}"
            pages = set(parent["context_pages"]) | set(leaf["pages"])
            raw_lines = [f"Question {label}"]
            if parent["context_lines"]:
                raw_lines.extend(["Shared stem / source data:", *parent["context_lines"]])
            raw_lines.extend(["Prompt:", *leaf["lines"]])
            warnings = []
            if is_shared_subpart:
                warnings.append(
                    f"Question {parent['number']} has a shared {shared_mark:g}-mark total across "
                    f"{len(subparts)} subparts; set each leaf's marks during review."
                )
            parsed.append({
                "position": len(parsed) + 1,
                "question_number": parent["number"],
                "source_ref": f"{_source_ref_for_pages(source_ref, pages)} - Q{label}",
                "raw_text": "\n".join(raw_lines),
                "question_text": f"{leaf['label']} {statement}" if leaf["subpart"] else statement,
                "question_type": "descriptive",
                "options": {},
                "correct_answer": "",
                "accepted_answers": "",
                "marks": marks,
                "topic": parent["section"],
                "category": _structured_category(parent["part"], parent["section"]),
                "difficulty": "medium",
                "ocr_confidence": ocr_confidence,
                "warnings": warnings,
            })
    return parsed


def parse_exam_text(text, source_ref="Document", ocr_confidence=None, external_answers=None):
    """Turns examination text into ordered, editable question records using regex only."""
    question_text, embedded_answers = _split_answer_section(text)
    normalized_lines = [line.strip() for line in question_text.splitlines() if line.strip()]
    if _is_structured_exam(normalized_lines):
        return _parse_structured_exam_text(question_text, source_ref, ocr_confidence)
    answer_keys = dict(embedded_answers)
    answer_keys.update(external_answers or {})

    sections = []
    current = None
    current_section = ""
    current_page = None
    for raw_line in question_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        page_marker = PAGE_MARKER_RE.match(line)
        if page_marker:
            current_page = int(page_marker.group(1))
            continue
        match = QUESTION_START_RE.match(line)
        if match:
            if current:
                sections.append(current)
            current = {
                "number": int(match.group(1)), "lines": [match.group(2)], "section": current_section,
                "pages": {current_page} if current_page is not None else set(), "warnings": [],
            }
            continue
        if current is None:
            if re.match(r"^(?:section|part)\s+[A-Z0-9]+", line, re.I):
                current_section = line
            continue
        current["lines"].append(line)
        if current_page is not None:
            current["pages"].add(current_page)
    if current:
        sections.append(current)

    parsed = []
    for position, item in enumerate(sections, start=1):
        statement_lines = []
        options = {}
        active_option = None
        inline_answers = []
        answer_metadata_problem = False
        for line in item["lines"]:
            answer_match = ANSWER_LINE_RE.match(line)
            if answer_match:
                answer_value = _normalize_answer_value(answer_match.group(1))
                if answer_value:
                    inline_answers.append(answer_value)
                else:
                    answer_metadata_problem = True
                active_option = None
                continue
            opt = OPTION_RE.match(line)
            if opt:
                active_option = (opt.group(1) or opt.group(2)).upper()
                options[active_option] = opt.group(3).strip()
                continue
            if active_option:
                options[active_option] = f"{options[active_option]} {line}".strip()
            else:
                statement_lines.append(line)

        statement = " ".join(statement_lines).strip()
        marks_match = MARKS_RE.search(statement)
        marks = float(marks_match.group(1)) if marks_match else 1.0
        if marks_match:
            statement = MARKS_RE.sub("", statement).strip()
        q_type = _infer_question_type(statement, options)
        discovered_answers = [answer_keys.get(item["number"], ""), *inline_answers]
        discovered_answers = [answer for answer in discovered_answers if answer]
        correct = ""
        warnings = list(item.get("warnings") or [])
        if len(set(discovered_answers)) == 1:
            correct = discovered_answers[0]
        elif len(set(discovered_answers)) > 1:
            warnings.append("Conflicting answer metadata was detected; verify the correct answer manually.")
        if answer_metadata_problem:
            warnings.append("An answer line was detected but did not contain a valid option key; verify it manually.")
        if q_type in {"mcq", "true_false"} and "," in correct:
            correct = ""
            warnings.append("Multiple answer keys were detected for a single-answer question; verify it manually.")
        accepted_answers = ""
        if q_type == "multiple_answer" and correct:
            accepted_answers = json.dumps([part for part in correct.split(",") if part])
        elif q_type == "fill_blank" and correct:
            accepted_answers = json.dumps([part.strip() for part in correct.split("|") if part.strip()])

        candidate = {
            "position": position,
            "question_number": item["number"],
            "source_ref": _source_ref_for_pages(source_ref, item.get("pages") or set()),
            "raw_text": "\n".join(item["lines"]),
            "question_text": statement,
            "question_type": q_type,
            "options": options,
            "correct_answer": correct,
            "accepted_answers": accepted_answers,
            "marks": marks,
            "topic": item["section"],
            "category": item["section"],
            "difficulty": "medium",
            "ocr_confidence": ocr_confidence,
            "warnings": warnings,
        }
        candidate["warnings"] = _candidate_warnings(candidate)
        parsed.append(candidate)
    return parsed


def _apply_internal_duplicates(candidates):
    seen = []
    for candidate in candidates:
        normalized = _normalize_text(candidate.get("question_text"))
        status = ""
        if normalized:
            for prior in seen:
                if normalized == prior:
                    status = "exact"
                    candidate["warnings"].append("Exact duplicate detected in this import.")
                    break
                if SequenceMatcher(None, normalized, prior).ratio() >= 0.88:
                    status = "potential"
                    candidate["warnings"].append("Potential near-duplicate detected in this import.")
                    break
        candidate["duplicate_status"] = status
        if normalized:
            seen.append(normalized)


def _insert_import_question(cursor, import_id, candidate):
    options = candidate.get("options") or {}
    cursor.execute("""
        INSERT INTO smart_import_questions (
            import_id, position, source_ref, raw_text, question_text, question_type,
            option_a, option_b, option_c, option_d, correct_answer, accepted_answers,
            matching_pairs_json, explanation, rubric, marks, negative_marks,
            partial_credit, case_sensitive, topic, category, difficulty, selected,
            warnings_json, duplicate_status, ocr_confidence
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
    """, (
        import_id, candidate["position"], candidate.get("source_ref"), candidate.get("raw_text"),
        candidate["question_text"], candidate["question_type"],
        options.get("A", ""), options.get("B", ""), options.get("C", ""), options.get("D", ""),
        candidate.get("correct_answer", ""), candidate.get("accepted_answers", ""),
        candidate.get("matching_pairs_json"), candidate.get("explanation", ""), candidate.get("rubric", ""),
        candidate.get("marks", 1.0), candidate.get("negative_marks", 0.0),
        1 if candidate.get("partial_credit", True) else 0,
        1 if candidate.get("case_sensitive") else 0,
        candidate.get("topic", ""), candidate.get("category", ""), candidate.get("difficulty", "medium"),
        json.dumps(candidate.get("warnings") or []), candidate.get("duplicate_status", ""),
        candidate.get("ocr_confidence"),
    ))


def create_smart_import(teacher_id, college_id, files, answer_key_files=None, page_spec="", ocr_language="eng", db_path=None):
    """Securely persists, extracts, parses, and queues a local-document import for review."""
    files = [file for file in (files or []) if getattr(file, "filename", "")]
    answer_key_files = [file for file in (answer_key_files or []) if getattr(file, "filename", "")]
    if not files:
        raise SmartImportError("Select at least one PDF or image file to import.")
    if len(files) > SMART_IMPORT_MAX_IMAGES:
        raise SmartImportError(f"Upload no more than {SMART_IMPORT_MAX_IMAGES} source files at once.")
    if len(answer_key_files) > SMART_IMPORT_MAX_IMAGES:
        raise SmartImportError(f"Upload no more than {SMART_IMPORT_MAX_IMAGES} answer-key files at once.")

    token = uuid.uuid4().hex
    deadline = time.monotonic() + SMART_IMPORT_TIMEOUT_SECONDS
    original_filename = ", ".join(secure_filename(file.filename) for file in files)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO smart_imports (college_id, teacher_id, original_filename, source_type, extraction_config_json, status)
        VALUES (?, ?, ?, 'processing', ?, 'processing')
    """, (college_id, teacher_id, original_filename, json.dumps({"pages": page_spec, "ocr_language": ocr_language})))
    import_id = cursor.lastrowid
    conn.commit()
    conn.close()

    stored_sources = []
    try:
        extracted = []
        answer_texts = []
        for file in files:
            _check_deadline(deadline)
            source = _read_source(file, token)
            stored_sources.append({key: value for key, value in source.items() if key != "data"})
            if source["extension"] == "pdf":
                pieces, warnings = _extract_pdf(source, page_spec, ocr_language, deadline)
                if len(pieces) > 1:
                    page_numbers = [piece.get("page_number", index + 1) for index, piece in enumerate(pieces)]
                    extracted.append({
                        "text": "\n".join(
                            f"<<PAGE:{piece.get('page_number', index + 1)}>>\n{piece['text']}"
                            for index, piece in enumerate(pieces)
                        ),
                        "source_ref": f"{source['original_name']} - PDF pages {min(page_numbers)}-{max(page_numbers)}",
                        "ocr_confidence": None,
                        "warnings": list(warnings),
                    })
                else:
                    extracted.extend({**piece, "warnings": list(warnings)} for piece in pieces)
            else:
                pieces, warnings = _extract_image(source, ocr_language, deadline)
                extracted.extend({**piece, "warnings": list(warnings)} for piece in pieces)

        for file in answer_key_files:
            _check_deadline(deadline)
            source = _read_source(file, token)
            stored_sources.append({key: value for key, value in source.items() if key != "data"})
            if source["extension"] == "pdf":
                pieces, _ = _extract_pdf(source, page_spec, ocr_language, deadline)
            else:
                pieces, _ = _extract_image(source, ocr_language, deadline)
            answer_texts.extend(piece["text"] for piece in pieces)

        external_answers = extract_answer_keys("\n".join(answer_texts))
        candidates = []
        for piece in extracted:
            parsed = parse_exam_text(
                piece["text"], piece["source_ref"], piece.get("ocr_confidence"), external_answers
            )
            for candidate in parsed:
                candidate["warnings"] = list(dict.fromkeys(piece.get("warnings", []) + candidate["warnings"]))
                candidates.append(candidate)
        if not candidates:
            raise SmartImportError(
                "No numbered questions were detected. Review the source quality, page selection, or OCR setup."
            )
        _apply_internal_duplicates(candidates)

        conn = get_db_connection(db_path)
        cursor = conn.cursor()
        for position, candidate in enumerate(candidates, start=1):
            candidate["position"] = position
            _insert_import_question(cursor, import_id, candidate)
        source_type = "pdf" if all(s["extension"] == "pdf" for s in stored_sources) else (
            "image" if all(s["extension"] in IMAGE_EXTENSIONS for s in stored_sources) else "mixed"
        )
        cursor.execute("""
            UPDATE smart_imports
            SET source_type = ?, source_files_json = ?, detected_count = ?, status = 'review'
            WHERE id = ? AND teacher_id = ? AND college_id = ?
        """, (source_type, json.dumps(stored_sources), len(candidates), import_id, teacher_id, college_id))
        conn.commit()
        conn.close()
        log_audit(teacher_id, f"Teacher #{teacher_id}", "CREATE_SMART_IMPORT", "smart_imports", import_id,
                  f"Queued {len(candidates)} extracted question(s) for review", db_path=db_path)
        return import_id
    except Exception as exc:
        _remove_source_files(stored_sources)
        conn = get_db_connection(db_path)
        conn.execute("""
            UPDATE smart_imports
            SET status = 'failed', error_summary = ?, source_files_json = ?, completed_at = CURRENT_TIMESTAMP
            WHERE id = ? AND teacher_id = ? AND college_id = ?
        """, (str(exc)[:800], json.dumps([]), import_id, teacher_id, college_id))
        conn.commit()
        conn.close()
        if isinstance(exc, SmartImportError):
            raise
        raise SmartImportError(f"Extraction failed safely: {str(exc)}") from exc


def get_smart_import(import_id, teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    row = conn.execute("""
        SELECT * FROM smart_imports WHERE id = ? AND teacher_id = ? AND college_id = ?
    """, (import_id, teacher_id, college_id)).fetchone()
    conn.close()
    if not row:
        return None
    result = dict(row)
    result["source_files"] = _safe_json_load(result.pop("source_files_json", None), [])
    result["extraction_config"] = _safe_json_load(result.pop("extraction_config_json", None), {})
    return result


def list_smart_imports(teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT si.id, si.original_filename, si.source_type, si.status, si.detected_count, si.imported_count,
               si.destination_type, si.destination_id, si.error_summary, si.created_at, si.completed_at,
               COALESCE(
                   (SELECT q.title FROM quizzes q WHERE si.destination_type = 'quiz' AND q.id = si.destination_id),
                   (SELECT b.title FROM question_banks b WHERE si.destination_type = 'bank' AND b.id = si.destination_id)
               ) AS destination_title
        FROM smart_imports si
        WHERE si.teacher_id = ? AND si.college_id = ?
        ORDER BY si.id DESC LIMIT 25
    """, (teacher_id, college_id)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_review_questions(import_id, teacher_id, college_id, db_path=None):
    if not get_smart_import(import_id, teacher_id, college_id, db_path=db_path):
        raise PermissionError("Import not found or access denied.")
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT * FROM smart_import_questions WHERE import_id = ? ORDER BY position, id
    """, (import_id,)).fetchall()
    conn.close()
    questions = []
    for row in rows:
        question = dict(row)
        question["warnings"] = _safe_json_load(question.pop("warnings_json", None), [])
        questions.append(question)
    return questions


def _payload_from_review_row(row):
    return {
        "question_text": row["question_text"],
        "question_type": row["question_type"],
        "option_a": row["option_a"],
        "option_b": row["option_b"],
        "option_c": row["option_c"],
        "option_d": row["option_d"],
        "correct_answer": row["correct_answer"],
        "accepted_answers": row["accepted_answers"] or "",
        "matching_pairs_raw": row["matching_pairs_json"] or "",
        "explanation": row["explanation"] or "",
        "rubric": row["rubric"] or "",
        "marks": row["marks"],
        "negative_marks": row["negative_marks"],
        "partial_credit": row["partial_credit"],
        "case_sensitive": row["case_sensitive"],
        "topic": row["topic"] or "",
        "difficulty": row["difficulty"] or "medium",
        "media_path": None,
        "media_type": None,
        "embed_url": None,
    }


def _validate_review_payload(payload):
    try:
        normalize_question_payload(**payload)
        return []
    except (TypeError, ValueError) as exc:
        return [str(exc)]


def save_review_questions(import_id, teacher_id, college_id, updates, db_path=None):
    """Persists explicit teacher edits without committing any final questions yet."""
    smart_import = get_smart_import(import_id, teacher_id, college_id, db_path=db_path)
    if not smart_import:
        raise PermissionError("Import not found or access denied.")
    if smart_import["status"] not in ("review", "ready"):
        raise SmartImportError("Only an import awaiting review can be edited.")
    current = get_review_questions(import_id, teacher_id, college_id, db_path=db_path)
    allowed_ids = {row["id"] for row in current}
    current_by_id = {row["id"]: row for row in current}
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    for update in updates:
        question_id = int(update.get("id", 0) or 0)
        if question_id not in allowed_ids:
            conn.close()
            raise PermissionError("Invalid import question selection.")
        q_type = update.get("question_type", "short_answer")
        if q_type not in SUPPORTED_QUESTION_TYPES:
            q_type = "short_answer"
        selected = 1 if update.get("selected") else 0
        row_payload = {
            "question_text": (update.get("question_text") or "").strip(),
            "question_type": q_type,
            "option_a": (update.get("option_a") or "").strip(),
            "option_b": (update.get("option_b") or "").strip(),
            "option_c": (update.get("option_c") or "").strip(),
            "option_d": (update.get("option_d") or "").strip(),
            "correct_answer": (update.get("correct_answer") or "").strip(),
            "accepted_answers": (update.get("accepted_answers") or "").strip(),
            "matching_pairs_raw": (update.get("matching_pairs_json") or "").strip(),
            "explanation": (update.get("explanation") or "").strip(),
            "rubric": (update.get("rubric") or "").strip(),
            "marks": update.get("marks") or 1.0,
            "negative_marks": update.get("negative_marks") or 0.0,
            "partial_credit": 1 if update.get("partial_credit") else 0,
            "case_sensitive": 1 if update.get("case_sensitive") else 0,
            "topic": (update.get("topic") or "").strip(),
            "difficulty": update.get("difficulty") or "medium",
            "media_path": None,
            "media_type": None,
            "embed_url": None,
        }
        existing_warnings = current_by_id[question_id].get("warnings") or []
        persistent_warnings = [
            warning for warning in existing_warnings
            if warning.startswith("Page ") or "duplicate detected" in warning.lower()
        ]
        candidate_warnings = _candidate_warnings({
            "question_type": q_type,
            "question_text": row_payload["question_text"],
            "options": {
                key: row_payload[f"option_{key.lower()}"]
                for key in ("A", "B", "C", "D") if row_payload[f"option_{key.lower()}"]
            },
            "correct_answer": row_payload["correct_answer"],
            "warnings": persistent_warnings,
        })
        warnings = list(dict.fromkeys(candidate_warnings + _validate_review_payload(row_payload)))
        cursor.execute("""
            UPDATE smart_import_questions
            SET position = ?, question_text = ?, question_type = ?, option_a = ?, option_b = ?,
                option_c = ?, option_d = ?, correct_answer = ?, accepted_answers = ?,
                matching_pairs_json = ?, explanation = ?, rubric = ?, marks = ?, negative_marks = ?,
                partial_credit = ?, case_sensitive = ?, topic = ?, category = ?, difficulty = ?,
                selected = ?, warnings_json = ?
            WHERE id = ? AND import_id = ?
        """, (
            max(1, int(update.get("position") or 1)), row_payload["question_text"], q_type,
            row_payload["option_a"], row_payload["option_b"], row_payload["option_c"], row_payload["option_d"],
            row_payload["correct_answer"], row_payload["accepted_answers"], row_payload["matching_pairs_raw"],
            row_payload["explanation"], row_payload["rubric"], float(row_payload["marks"]),
            float(row_payload["negative_marks"]), row_payload["partial_credit"], row_payload["case_sensitive"],
            row_payload["topic"], (update.get("category") or "").strip(), row_payload["difficulty"], selected,
            json.dumps(warnings), question_id, import_id,
        ))
    conn.commit()
    conn.close()


def add_blank_review_question(import_id, teacher_id, college_id, db_path=None):
    """Adds a teacher-authored blank card to a pending review; it is never auto-imported."""
    smart_import = get_smart_import(import_id, teacher_id, college_id, db_path=db_path)
    if not smart_import:
        raise PermissionError("Import not found or access denied.")
    if smart_import["status"] not in ("review", "ready"):
        raise SmartImportError("Only an import awaiting review can be edited.")
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        next_position = cursor.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 FROM smart_import_questions WHERE import_id = ?",
            (import_id,),
        ).fetchone()[0]
        cursor.execute("""
            INSERT INTO smart_import_questions (
                import_id, position, source_ref, raw_text, question_text, question_type,
                warnings_json, selected
            ) VALUES (?, ?, 'Teacher-added review card', '', '', 'short_answer', ?, 1)
        """, (
            import_id, next_position,
            json.dumps(["Complete and verify this teacher-added question before importing."]),
        ))
        conn.commit()
        return cursor.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _find_destination_duplicates(conn, destination_type, destination_id, college_id, candidate_text):
    normalized = _normalize_text(candidate_text)
    if not normalized:
        return ""
    if destination_type == "bank":
        rows = conn.execute(
            "SELECT question FROM question_bank_items WHERE bank_id = ? AND college_id = ?", (destination_id, college_id)
        ).fetchall()
    else:
        rows = conn.execute("SELECT question FROM questions WHERE quiz_id = ?", (destination_id,)).fetchall()
    for row in rows:
        existing = _normalize_text(row["question"])
        if normalized == existing:
            return "exact"
        if SequenceMatcher(None, normalized, existing).ratio() >= 0.88:
            return "potential"
    return ""


def _assert_destination_access(conn, destination_type, destination_id, teacher_id, college_id):
    if destination_type == "bank":
        row = conn.execute("""
            SELECT id FROM question_banks WHERE id = ? AND college_id = ? AND created_by = ?
        """, (destination_id, college_id, teacher_id)).fetchone()
        if not row:
            raise PermissionError("Target question bank not found or edit permission denied.")
    elif destination_type == "quiz":
        row = conn.execute("""
            SELECT q.id FROM quizzes q
            LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ? AND qc.college_id = q.college_id
            WHERE q.id = ? AND q.college_id = ? AND (q.created_by = ? OR qc.permission = 'edit')
        """, (teacher_id, destination_id, college_id, teacher_id)).fetchone()
        if not row:
            raise PermissionError("Target examination not found or edit permission denied.")
    else:
        raise SmartImportError("Choose a valid import destination.")


def _create_destination(conn, destination_type, title, teacher_id, college_id, subject=""):
    clean_title = (title or "").strip()
    if not clean_title:
        raise SmartImportError("A title is required for a new import destination.")
    cursor = conn.cursor()
    if destination_type == "new_bank":
        cursor.execute("""
            INSERT INTO question_banks (college_id, created_by, title, subject, category, description, is_shared)
            VALUES (?, ?, ?, ?, 'Imported', 'Created from Smart Question Import', 0)
        """, (college_id, teacher_id, clean_title, (subject or "").strip()))
        return "bank", cursor.lastrowid
    if destination_type == "new_quiz":
        cursor.execute("""
            INSERT INTO quizzes (title, description, duration, is_published, college_id, created_by, subject)
            VALUES (?, 'Created from Smart Question Import', 30, 0, ?, ?, ?)
        """, (clean_title, college_id, teacher_id, (subject or "").strip() or None))
        return "quiz", cursor.lastrowid
    raise SmartImportError("Choose a valid new import destination.")


def commit_smart_import(import_id, teacher_id, college_id, destination_type, destination_id=None,
                        destination_title="", subject="", skip_duplicates=True, db_path=None):
    """Atomically copies reviewed, valid items to a quiz or question bank after confirmation."""
    smart_import = get_smart_import(import_id, teacher_id, college_id, db_path=db_path)
    if not smart_import:
        raise PermissionError("Import not found or access denied.")
    if smart_import["status"] not in ("review", "ready"):
        raise SmartImportError("Only an import awaiting review can be committed.")

    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        if destination_type in ("new_bank", "new_quiz"):
            actual_type, actual_id = _create_destination(
                conn, destination_type, destination_title, teacher_id, college_id, subject
            )
        else:
            actual_type = destination_type
            actual_id = int(destination_id or 0)
            _assert_destination_access(conn, actual_type, actual_id, teacher_id, college_id)

        rows = cursor.execute("""
            SELECT * FROM smart_import_questions WHERE import_id = ? AND selected = 1 ORDER BY position, id
        """, (import_id,)).fetchall()
        if not rows:
            raise SmartImportError("Select at least one reviewed question before importing.")

        prepared = []
        errors = []
        skipped = 0
        for row in rows:
            duplicate = _find_destination_duplicates(conn, actual_type, actual_id, college_id, row["question_text"])
            if duplicate and skip_duplicates:
                skipped += 1
                continue
            payload = _payload_from_review_row(row)
            try:
                normalized = normalize_question_payload(**payload)
            except (TypeError, ValueError) as exc:
                errors.append(f"Question {row['position']}: {str(exc)}")
                continue
            prepared.append((row, normalized))
        if errors:
            raise SmartImportError("Correct selected review items before importing: " + " | ".join(errors[:5]))
        if not prepared:
            raise SmartImportError("No new valid questions remain after duplicate handling.")

        for row, norm in prepared:
            if actual_type == "bank":
                cursor.execute("""
                    INSERT INTO question_bank_items (
                        bank_id, college_id, created_by, question, question_type, option_a, option_b,
                        option_c, option_d, correct_answer, accepted_answers, matching_pairs_json,
                        explanation, rubric, marks, negative_marks, partial_credit, case_sensitive,
                        topic, category, difficulty
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    actual_id, college_id, teacher_id, norm["question"], norm["question_type"],
                    norm["option_a"], norm["option_b"], norm["option_c"], norm["option_d"],
                    norm["correct_answer"], norm["accepted_answers"], norm["matching_pairs_json"],
                    norm["explanation"], norm["rubric"], norm["marks"], norm["negative_marks"],
                    norm["partial_credit"], norm["case_sensitive"], norm["topic"], row["category"] or "Imported",
                    norm["difficulty"],
                ))
            else:
                cursor.execute("""
                    INSERT INTO questions (
                        quiz_id, question, option_a, option_b, option_c, option_d, correct_answer,
                        explanation, question_type, marks, negative_marks, topic, difficulty, rubric,
                        accepted_answers, matching_pairs_json, partial_credit, case_sensitive
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    actual_id, norm["question"], norm["option_a"], norm["option_b"], norm["option_c"],
                    norm["option_d"], norm["correct_answer"], norm["explanation"], norm["question_type"],
                    norm["marks"], norm["negative_marks"], norm["topic"], norm["difficulty"], norm["rubric"],
                    norm["accepted_answers"], norm["matching_pairs_json"], norm["partial_credit"],
                    norm["case_sensitive"],
                ))

        cursor.execute("""
            UPDATE smart_imports
            SET status = 'completed', imported_count = ?, destination_type = ?, destination_id = ?,
                error_summary = ?, completed_at = CURRENT_TIMESTAMP, source_files_json = ?
            WHERE id = ? AND teacher_id = ? AND college_id = ?
        """, (
            len(prepared), actual_type, actual_id,
            f"{skipped} duplicate question(s) skipped." if skipped else None,
            json.dumps([]), import_id, teacher_id, college_id,
        ))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _remove_source_files(smart_import.get("source_files"))
    log_audit(teacher_id, f"Teacher #{teacher_id}", "COMMIT_SMART_IMPORT", actual_type, actual_id,
              f"Imported {len(prepared)} reviewed question(s) from Smart Import #{import_id}", db_path=db_path)
    return {"imported": len(prepared), "skipped": skipped, "destination_type": actual_type, "destination_id": actual_id}


def cancel_smart_import(import_id, teacher_id, college_id, db_path=None):
    smart_import = get_smart_import(import_id, teacher_id, college_id, db_path=db_path)
    if not smart_import:
        raise PermissionError("Import not found or access denied.")
    if smart_import["status"] == "completed":
        raise SmartImportError("Completed imports are retained as history and cannot be cancelled.")
    _remove_source_files(smart_import.get("source_files"))
    conn = get_db_connection(db_path)
    conn.execute("""
        UPDATE smart_imports
        SET status = 'cancelled', source_files_json = ?, completed_at = CURRENT_TIMESTAMP
        WHERE id = ? AND teacher_id = ? AND college_id = ?
    """, (json.dumps([]), import_id, teacher_id, college_id))
    conn.commit()
    conn.close()
    log_audit(teacher_id, f"Teacher #{teacher_id}", "CANCEL_SMART_IMPORT", "smart_imports", import_id,
              "Cancelled Smart Import and removed private source files", db_path=db_path)


def get_import_source_path(import_id, source_index, teacher_id, college_id, db_path=None):
    smart_import = get_smart_import(import_id, teacher_id, college_id, db_path=db_path)
    if not smart_import:
        raise PermissionError("Import not found or access denied.")
    try:
        source = smart_import["source_files"][int(source_index)]
        path = _resolve_private_path(source["path"])
    except (IndexError, KeyError, TypeError, ValueError, SmartImportError) as exc:
        raise SmartImportError("Original source file is no longer available.") from exc
    if not path.is_file():
        raise SmartImportError("Original source file is no longer available.")
    return path, source["original_name"]
