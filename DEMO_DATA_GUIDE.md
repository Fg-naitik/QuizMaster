# Demonstration data guide

`scripts/seed_demo_data.py` creates a realistic, fictional academic dataset for the local three-portal QuizMaster demonstration. It never creates a Super Admin role or commercial SaaS records.

## Active local demonstration dataset

The active `quiz.db` was seeded on 12 December 2026 after a verified backup. It contains:

- 3 Admin accounts: the two preserved accounts plus a dedicated demonstration Admin
- 12 Teachers and 150 Students
- 4 departments, 4 courses, 12 classes, and 18 subjects
- 18 question banks with 612 original instructional questions
- 40 examinations: 20 completed, 8 upcoming, 4 ongoing, and 8 unpublished drafts
- 600 examination questions, 1,200 graded attempts, 18,000 responses, 1,053 certificates, 250 feedback records, and 30 question issues
- 36 course outcomes and 600 question-to-outcome mappings

The database schema represents publication and timing, not a separate cancelled-examination status. Two withdrawn examination plans are therefore retained as clearly labelled unpublished drafts.

## Credentials

The generated demonstration passwords are stored only in the Git-ignored local file `demo_credentials.local.txt`. It contains credentials for:

- `demo_review_admin`
- `demo_teacher_01`
- `demo_student_high`
- `demo_student_average`
- `demo_student_upcoming`

The two original Admin accounts and their credentials were preserved and are intentionally not written to that file.

## Re-run safely

The reset is destructive for academic demonstration records. Create and verify a timestamped SQLite backup first, stop the local server, and then run:

```powershell
.\venv\Scripts\python.exe scripts\seed_demo_data.py `
  --database quiz.db `
  --backup quiz.pre_demo_seed_final_YYYYMMDD_HHMMSS.bak `
  --credentials-file demo_credentials.local.txt `
  --confirm RESET_ACADEMIC_DEMO_DATA
```

Use `--dry-run` to check the planned counts without modifying the database. The script requires a verified backup and restores it automatically if seeding or validation fails.

## Safe removal

The seeder marks every generated identity and academic record with reserved demonstration identifiers and records the run in `demo_seed_runs`. To remove only a completed demonstration dataset while preserving existing Admin accounts, settings, sessions, and Quality & Reliability records:

```powershell
.\venv\Scripts\python.exe scripts\seed_demo_data.py `
  --database quiz.db `
  --backup quiz.pre_demo_seed_final_YYYYMMDD_HHMMSS.bak `
  --remove-demo `
  --confirm REMOVE_DEMO_DATA
```

This command does not remove `demo_credentials.local.txt`; remove that local file manually only when the credentials are no longer needed.

## Quality management source data

No `demo_data` Excel workbook or supplied `.xlsx`/`.xls` source was present during seeding. Stakeholder Management, Requirements & Quality Mapping, Risk Register, Continuous Improvement, and Quality & Reliability records were therefore neither invented nor altered. Their pre-seed fingerprints were verified after the academic reset.
