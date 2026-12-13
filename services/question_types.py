"""
Shared Question Type Normalization & Validation Helpers
Supports all 8 assessment question formats uniformly:
1. mcq (Single-select Multiple Choice)
2. true_false (True / False)
3. short_answer (Short Answer with optional accepted answers or manual rubric)
4. matching (Key-Value Pair Matching with partial credit)
5. descriptive (Essay / Long-Form Descriptive)
6. fill_blank (Fill in the Blank with single/multiple blanks)
7. multiple_answer (Multi-select checkboxes with partial credit)
8. file_upload (Student File Upload response, manual review)
"""

import json
import math


SUPPORTED_QUESTION_TYPES = {
    "mcq": "Multiple Choice (MCQ)",
    "true_false": "True / False",
    "short_answer": "Short Answer",
    "matching": "Matching Pairs",
    "descriptive": "Essay / Descriptive",
    "fill_blank": "Fill in the Blank",
    "multiple_answer": "Multiple-Answer (Checkboxes)",
    "file_upload": "File Upload",
}


def normalize_question_payload(
    question_text,
    question_type="mcq",
    marks=1.0,
    negative_marks=0.0,
    option_a="",
    option_b="",
    option_c="",
    option_d="",
    correct_answer="",
    accepted_answers="",
    matching_pairs_raw="",
    explanation="",
    rubric="",
    topic="",
    difficulty="medium",
    partial_credit=1,
    case_sensitive=0,
    media_path=None,
    media_type=None,
    embed_url=None,
):
    """
    Validates and normalizes fields across all 8 supported question types.
    Returns a clean dictionary ready for INSERT/UPDATE into questions or question_bank_items.
    """
    prompt = (question_text or "").strip()
    if not prompt:
        raise ValueError("Question prompt cannot be empty.")

    q_type = (question_type or "mcq").lower().strip()
    if q_type not in SUPPORTED_QUESTION_TYPES:
        raise ValueError(f"Unsupported question type '{q_type}'.")

    marks_val = float(marks) if marks not in (None, "") else 1.0
    if marks_val < 0.5 or not math.isclose(marks_val * 2, round(marks_val * 2), abs_tol=1e-9):
        raise ValueError("Question marks must be positive increments of 0.5.")
    neg_val = float(negative_marks) if negative_marks not in (None, "") else 0.0
    if neg_val < 0:
        raise ValueError("Negative marks cannot be negative.")

    diff_val = (difficulty or "medium").lower().strip()
    if diff_val not in ("easy", "medium", "hard"):
        diff_val = "medium"

    opt_a = (option_a or "").strip()
    opt_b = (option_b or "").strip()
    opt_c = (option_c or "").strip()
    opt_d = (option_d or "").strip()
    # Multiple-answer controls submit a list of option keys.  Preserve that
    # structured value until the multiple-answer branch normalizes it below;
    # calling ``strip`` on the list used to reject otherwise valid questions.
    if isinstance(correct_answer, (list, tuple)):
        corr = ",".join(str(item).strip() for item in correct_answer)
    else:
        corr = (correct_answer or "").strip()
    acc = (accepted_answers or "").strip()
    rub = (rubric or "").strip()
    pairs_json = None

    if q_type == "mcq":
        if not all([opt_a, opt_b, opt_c, opt_d]):
            raise ValueError("All four options (A, B, C, D) are required for MCQ questions.")
        corr = corr.upper()
        if corr not in ("A", "B", "C", "D"):
            raise ValueError("MCQ correct answer must be one of: A, B, C, or D.")

    elif q_type == "true_false":
        opt_a = "True"
        opt_b = "False"
        opt_c = ""
        opt_d = ""
        corr_upper = corr.upper()
        if corr_upper in ("A", "TRUE", "T", "1"):
            corr = "A"
        elif corr_upper in ("B", "FALSE", "F", "0"):
            corr = "B"
        else:
            raise ValueError("True/False correct answer must be True (A) or False (B).")

    elif q_type == "multiple_answer":
        if not all([opt_a, opt_b]):
            raise ValueError("At least two options (A and B) are required for Multiple-Answer questions.")
        # Accept JSON list or comma-separated letters e.g. "A,C"
        selected_keys = []
        if isinstance(correct_answer, (list, tuple)):
            selected_keys = [str(k).strip().upper() for k in correct_answer if str(k).strip()]
        else:
            raw_list = acc or corr
            if raw_list.startswith("["):
                try:
                    selected_keys = [str(k).strip().upper() for k in json.loads(raw_list)]
                except Exception:
                    selected_keys = []
            else:
                selected_keys = [k.strip().upper() for k in raw_list.replace(";", ",").split(",") if k.strip()]

        valid_opts = {"A": opt_a, "B": opt_b, "C": opt_c, "D": opt_d}
        selected_keys = sorted(set(k for k in selected_keys if k in ("A", "B", "C", "D") and valid_opts.get(k)))
        if not selected_keys:
            raise ValueError("Multiple-Answer questions require at least one correct option (e.g., A, C).")
        corr = ",".join(selected_keys)
        acc = json.dumps(selected_keys)

    elif q_type == "short_answer":
        opt_a = opt_b = opt_c = opt_d = ""
        raw_acc = acc or corr
        if raw_acc:
            if raw_acc.startswith("["):
                try:
                    ans_list = [str(x).strip() for x in json.loads(raw_acc) if str(x).strip()]
                except Exception:
                    ans_list = [raw_acc]
            else:
                ans_list = [x.strip() for x in raw_acc.replace("|", ",").split(",") if x.strip()]
            acc = json.dumps(ans_list)
            corr = ans_list[0] if ans_list else ""
        else:
            acc = ""
            corr = ""

    elif q_type == "fill_blank":
        opt_a = opt_b = opt_c = opt_d = ""
        raw_acc = acc or corr
        if not raw_acc:
            raise ValueError("Fill in the Blank questions require at least one accepted answer.")
        if raw_acc.startswith("["):
            try:
                blanks = [str(x).strip() for x in json.loads(raw_acc) if str(x).strip()]
            except Exception:
                blanks = [raw_acc]
        else:
            # Pipe '|' separates sequential blanks; comma ',' provides alternatives for single blank unless ';'
            blanks = [x.strip() for x in raw_acc.split("|") if x.strip()]
        if not blanks:
            raise ValueError("Fill in the Blank requires valid accepted answers.")
        acc = json.dumps(blanks)
        corr = " | ".join(blanks)

    elif q_type == "matching":
        opt_a = opt_b = opt_c = opt_d = ""
        pairs = []
        if isinstance(matching_pairs_raw, list):
            pairs = matching_pairs_raw
        elif isinstance(matching_pairs_raw, str) and matching_pairs_raw.strip():
            raw_s = matching_pairs_raw.strip()
            if raw_s.startswith("["):
                try:
                    pairs = json.loads(raw_s)
                except Exception:
                    pairs = []
            else:
                for line in raw_s.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    sep = "->" if "->" in line else ("=" if "=" in line else (":" if ":" in line else None))
                    if sep:
                        left, right = line.split(sep, 1)
                        if left.strip() and right.strip():
                            pairs.append({"left": left.strip(), "right": right.strip()})
        if len(pairs) < 2:
            raise ValueError("Matching questions require at least 2 prompt-match pairs (e.g. 'Term -> Match').")
        # Normalize cleanly
        clean_pairs = [{"left": str(p["left"]).strip(), "right": str(p["right"]).strip()} for p in pairs if p.get("left") and p.get("right")]
        if len(clean_pairs) < 2:
            raise ValueError("Matching questions require at least 2 valid pairs.")
        pairs_json = json.dumps(clean_pairs)
        corr = f"{len(clean_pairs)} pairs"

    elif q_type in ("descriptive", "file_upload"):
        opt_a = opt_b = opt_c = opt_d = ""
        if not rub and corr:
            rub = corr
        corr = rub or "Manual evaluation required"

    return {
        "question": prompt,
        "question_type": q_type,
        "option_a": opt_a,
        "option_b": opt_b,
        "option_c": opt_c,
        "option_d": opt_d,
        "correct_answer": corr,
        "accepted_answers": acc,
        "matching_pairs_json": pairs_json,
        "explanation": (explanation or "").strip(),
        "rubric": rub,
        "marks": marks_val,
        "negative_marks": neg_val,
        "partial_credit": 1 if partial_credit else 0,
        "case_sensitive": 1 if case_sensitive else 0,
        "topic": (topic or "").strip(),
        "difficulty": diff_val,
        "media_path": media_path,
        "media_type": media_type,
        "embed_url": embed_url,
    }
