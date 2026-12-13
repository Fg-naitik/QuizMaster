"""Focused safety checks for the reusable local demonstration-data seeder."""

import sqlite3

from database import init_database
from scripts.seed_demo_data import SUBJECTS, _question_payload, seed


def test_demo_question_factory_covers_each_supported_question_type():
    code, name, department_code, topics, facts = SUBJECTS[0]
    subject = {"code": code, "name": name, "department_code": department_code, "topics": topics, "facts": facts}
    question_types = {_question_payload(subject, index, __import__("random").Random(20261211))["question_type"] for index in range(34)}
    assert question_types == {
        "mcq", "true_false", "short_answer", "matching", "descriptive",
        "fill_blank", "multiple_answer", "file_upload",
    }


def test_demo_seed_dry_run_does_not_modify_a_quiz_db(tmp_path):
    database_path = tmp_path / "quiz.db"
    backup_path = tmp_path / "quiz.before_demo_seed.bak"
    credentials_path = tmp_path / "demo_credentials.local.txt"
    init_database(str(database_path))
    with sqlite3.connect(database_path) as source, sqlite3.connect(backup_path) as backup:
        source.backup(backup)
        backup.commit()
    before_size = database_path.stat().st_size

    result = seed(database_path, backup_path, credentials_path, dry_run=True)

    assert result["mode"] == "dry-run"
    assert result["planned"]["attempts"] == 1200
    assert database_path.stat().st_size == before_size
    assert not credentials_path.exists()
