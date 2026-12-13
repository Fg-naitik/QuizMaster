# SIPOC Process Map
## Online Quiz System (QuizMaster)

**Core Objective:** Minimize latency during quiz submissions and ensure accurate automatic grading  

---

### 1. SIPOC Methodology in Total Quality Management
The SIPOC (Suppliers, Inputs, Process, Outputs, Customers) process map is a foundational high-level quality tool used to identify all critical elements of a process before proceeding with optimization or Six Sigma DMAIC cycles.

In **QuizMaster**, SIPOC outlines the end-to-end lifecycle of an examination from curriculum creation to automated grading and score delivery.

---

### 2. High-Level SIPOC Matrix

| Element | Component | Detailed Description |
| :--- | :--- | :--- |
| **S**uppliers | • Faculty & Course Instructors<br/>• System Administrators<br/>• Registered Students<br/>• Academic Examination Board | Provide curriculum questions, exam parameters (duration, passing standards), account registrations, and student responses. |
| **I**nputs | • MCQ Question Texts & Options (A/B/C/D)<br/>• Verified Master Answer Keys & Explanations<br/>• Student Login Credentials (Username/Email, Password)<br/>• Exam Configuration (Duration, Publication Status)<br/>• Student Option Selections (HTTP POST Payload) | Formatted test data and user actions entered into web forms and API endpoints. |
| **P**rocess | **The 5-Stage Quiz Examination Process:**<br/>1. *Authoring & Publication:* Admin creates quiz and adds verified MCQs.<br/>2. *Authentication & Start:* Student logs in, views eligible quizzes, and initializes attempt record.<br/>3. *Exam Delivery:* Client renders questions (keys concealed) and synchronizes countdown timer.<br/>4. *Atomic Submission & Grading:* Server receives payload, normalizes strings, grades against keys, commits records in single transaction.<br/>5. *Feedback & Audit:* System calculates latency, renders score card with explanations, and records audit trail. | End-to-end business logic executed across Flask and SQLite. |
| **O**utputs | • Instant Student Score Card (Score, Percentage, Grade)<br/>• Pedagogical Review with Explanations<br/>• Real-Time Submission Latency Telemetry (in ms)<br/>• Permanent Database Records (Attempts, Answers, Audit Logs)<br/>• CSV Academic Performance Reports<br/>• TQM Quality Checksheets & Pareto Analysis Charts | Immediate deliverables provided to learners, instructors, and assessors. |
| **C**ustomers | • Enrolled Students (Learners)<br/>• Course Instructors & Department Faculty<br/>• TQM Course Evaluators & Academic Auditors | Primary beneficiaries receiving accurate scores, timely reviews, and robust quality data. |

---

### 3. Detailed Process Step Breakdown (Stage 4: Grading Focus)

```mermaid
graph LR
    subgraph Process ["Core Processing Sub-Steps"]
        P1["1. Parse HTTP POST Payload"] --> P2["2. Acquire Lock & Check Status == 'in_progress'"]
        P2 --> P3["3. Retrieve Master Answer Keys"]
        P3 --> P4["4. Normalize Answers (.strip.upper)"]
        P4 --> P5["5. Atomic Batch Write (answers & attempts)"]
        P5 --> P6["6. Record Latency Telemetry (<300ms)"]
        P6 --> P7["7. Render Result Card & Explanations"]
    end
```

### 4. Critical Control Points (CCPs) for Quality Assurance
1. **CCP-1 (Input Validation):** Rejecting questions lacking 4 complete options or valid keys (A/B/C/D) at stage 1 prevents scoring failures down the line.
2. **CCP-2 (Idempotency Guard):** Checking attempt status at stage 4 prevents double-click duplicate score evaluation.
3. **CCP-3 (WAL Transaction):** Wrapping answer evaluation in an atomic transaction ensures zero orphaned rows or incomplete score records.

