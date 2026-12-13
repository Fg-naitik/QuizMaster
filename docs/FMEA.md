# Failure Mode and Effects Analysis (FMEA)
## Online Quiz System (QuizMaster)

**Core Objective:** Minimize latency during quiz submissions and ensure accurate automatic grading  

---

### 1. FMEA Quantitative Scoring Criteria (1–10 Scale)

In Total Quality Management, Failure Mode and Effects Analysis is used to anticipate defects, quantify operational risks, and rank interventions using the **Risk Priority Number (RPN)**:

$$\text{RPN} = \text{Severity (S)} \times \text{Occurrence (O)} \times \text{Detection (D)}$$

#### Severity (S) Scale
- **9–10:** Critical/Hazardous — Exam corruption, total submission loss, unauthorized access to answer keys or student data.
- **7–8:** Major — Grading defect, duplicate attempt insertion, dropped user submission with retry required.
- **4–6:** Moderate — Slow response time (>500ms), UI display flaw, confusing error messages.
- **1–3:** Minor/Negligible — Minor styling imperfection, inconsequential cosmetic discrepancy.

#### Occurrence (O) Scale
- **9–10:** Almost Inevitable — Occurs in >10% of attempts without architectural safeguards.
- **7–8:** High Frequency — Repeatedly triggered by standard student actions (e.g. double-clicks).
- **4–6:** Occasional — Triggered under concurrent load or specific edge-case inputs.
- **1–3:** Low/Remote — Extremely rare, isolated to external network drops.

#### Detection (D) Scale
- **9–10:** Undetectable — Silent failure unnoticed by the system or student until grade dispute.
- **7–8:** Poor Detection — Requires manual examination of raw database tables.
- **4–6:** Moderate Detection — Appears in server error logs or student warning dialogs.
- **1–3:** Almost Certain Detection — Caught immediately by automated test assertions or server-side validators.

---

### 2. Comprehensive FMEA Risk Priority Matrix

| Risk ID | Process Step | Potential Failure Mode | Potential Effect | Potential Cause | S | O | D | **Initial RPN** | Engineered Mitigation Action | Owner | Res S | Res O | Res D | **Residual RPN** | **Risk Reduction** |
| :---: | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **FM-01** | **Answer Grading** | Whitespace or lowercase mismatch marks correct answer wrong | False zero score; grading defect; student dispute | Raw equality comparison without canonicalization | **9** | **6** | **3** | **162** | Server-side normalization using `.strip().upper()` on both keys before equality check | Grading Engine | 9 | 1 | 1 | **9** | **-153** |
| **FM-02** | **Submission Dispatch** | Rapid double-clicking "Submit" creates duplicate attempt records | Data corruption; skewed grading statistics; multiple attempts | Submit button clickable after first HTTP POST dispatch | **8** | **7** | **4** | **224** | Client button disabling (`quiz.js`) + atomic attempt status lock (`in_progress` check) | Full-Stack Lead | 8 | 1 | 2 | **16** | **-208** |
| **FM-03** | **Database Persistence** | SQLite database lock timeout under concurrent attempts | HTTP 500 error; uncommitted student submission | Legacy DELETE journal mode with exclusive write locks | **9** | **5** | **4** | **180** | Configured `PRAGMA journal_mode = WAL` and composite indexes on `quiz_attempts` | DB Architect | 9 | 1 | 2 | **18** | **-162** |
| **FM-04** | **Exam Security** | Student inspects browser HTML source to read answer keys | Integrity compromise; academic misconduct | Passing `correct_answer` column to student exam template | **10** | **5** | **4** | **200** | Strict field omission in `services/quiz_service.get_questions_for_student` | Security Lead | 10 | 1 | 1 | **10** | **-190** |
| **FM-05** | **Timer Enforcement** | Student manipulates client timer or client disconnects | Overtime submission past exam limit | Trusting browser-side timer alone without server verification | **7** | **5** | **5** | **175** | Authoritative server `started_at` verification during evaluation + auto-grade flag | Backend Lead | 7 | 2 | 2 | **28** | **-147** |
| **FM-06** | **Access Control** | Student navigates directly to `/admin/*` URLs | Unauthorized question editing or quiz deletion | Unprotected routes lacking role verification | **9** | **4** | **3** | **108** | Server-side `@admin_required` decorator enforcing `session['role'] == 'admin'` | Security Lead | 9 | 1 | 1 | **9** | **-99** |
| **FM-07** | **Curriculum Authoring** | Question created with invalid or missing answer options | Server crash during grading; unanswerable question | Unvalidated admin form input | **7** | **4** | **3** | **84** | Mandatory field validation requiring 4 non-empty options and key $\in \{A, B, C, D\}$ | Admin Lead | 7 | 1 | 1 | **7** | **-77** |

---

### 3. FMEA Prioritization Analysis
Prior to quality engineering interventions:
1. **FM-02 (Duplicate Submissions — RPN 224)** was the highest operational risk.
2. **FM-04 (Exam Answer Leakage — RPN 200)** represented the highest security risk ($S = 10$).
3. **FM-03 (SQLite Lock Timeouts — RPN 180)** was the primary technical contributor to latency spikes.

Following the implementation of client/server Poka-Yoke error proofing, SQLite WAL mode, and server-side canonicalization, **all residual RPN values fell below 30**, achieving an overall risk reduction exceeding **88%**.

