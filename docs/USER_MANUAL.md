# QuizMaster — User Manual

> Discover quizzes, test your knowledge, and review your results.

---

## Table of Contents
- [1. Introduction](#1-introduction)
- [2. System Requirements & Setup](#2-system-requirements--setup)
- [3. General User & Learner Guide](#3-general-user--learner-guide)
  - [3.1 Creating an Account](#31-creating-an-account)
  - [3.2 Signing In & Out](#32-signing-in--out)
  - [3.3 Exploring the Quiz Catalog](#33-exploring-the-quiz-catalog)
  - [3.4 Taking a Quiz](#34-taking-a-quiz)
  - [3.5 Submitting Answers](#35-submitting-answers)
  - [3.6 Reviewing Results & Score Cards](#36-reviewing-results--score-cards)
  - [3.7 Viewing Attempt History](#37-viewing-attempt-history)
  - [3.8 Appearance Settings (Dark / Light Theme)](#38-appearance-settings-dark--light-theme)
- [4. Administrator Guide](#4-administrator-guide)
  - [4.1 Administrative Dashboard](#41-administrative-dashboard)
  - [4.2 Creating a New Quiz](#42-creating-a-new-quiz)
  - [4.3 Managing Questions](#43-managing-questions)
  - [4.4 Publishing & Unpublishing Quizzes](#44-publishing--unpublishing-quizzes)
  - [4.5 Inspecting Student Attempts](#45-inspecting-student-attempts)
  - [4.6 Exporting Data to CSV](#46-exporting-data-to-csv)
  - [4.7 Reviewing System Audit Logs](#47-reviewing-system-audit-logs)
- [5. Troubleshooting & Frequently Asked Questions](#5-troubleshooting--frequently-asked-questions)

---

## 1. Introduction

QuizMaster is a full-featured web-based assessment platform that enables learners to explore published quizzes, take timed multiple-choice exams, receive instant automated scores, and review detailed question explanations.

This manual provides numbered, step-by-step instructions for both general users (learners) and authorized platform administrators.

---

## 2. System Requirements & Setup

### Prerequisites
- Modern web browser (Google Chrome, Mozilla Firefox, Microsoft Edge, Safari).
- Python 3.10+ installed if hosting locally.

### Local Startup
To launch the application on your computer:
```bash
# 1. Open the project folder
cd "Online_quiz system"

# 2. Start the application
py -3 app.py    # Windows
python3 app.py  # macOS / Linux
```
Open your browser and visit: `http://127.0.0.1:5000/`.

---

## 3. General User & Learner Guide

### 3.1 Creating an Account
1. From the top navigation bar, click **Register**.
2. Enter a unique username (between 3 and 30 characters).
3. Enter your valid email address.
4. Enter a secure password (minimum 6 characters) and re-enter it to confirm.
5. Click the eye icon inside the password field if you wish to verify what you typed.
6. Click **Create Account**. You will receive a confirmation message and be redirected to the sign-in screen.

### 3.2 Signing In & Out
1. Click **Sign In** in the navigation header.
2. Enter your username or email address.
3. Enter your password.
4. Click **Sign In**.
5. Once authenticated, you will be taken to your personal **Dashboard**.
6. To sign out, click the **Logout** button on the right side of the navigation bar.

### 3.3 Exploring the Quiz Catalog
1. Click **Explore Quizzes** in the navigation bar.
2. Use the search input box at the top to filter quizzes by title or topic.
3. Review available quiz cards displaying:
   - Quiz title and descriptive summary.
   - Allotted duration in minutes.
   - Total number of questions.
   - Total attempts completed by users.
4. Click **Start Quiz &rarr;** on any card to begin an assessment.

### 3.4 Taking a Quiz
When the exam view opens:
1. **Countdown Timer:** Located in the right sidebar. It counts down the remaining minutes and seconds. Under 60 seconds, it transitions to a warning color.
2. **Question Jump Palette:** A grid of numbers in the sidebar shows all questions in the quiz:
   - Unanswered questions appear with a light border.
   - Answered questions highlight in solid color.
   - Clicking any number smoothly scrolls your screen directly to that question.
3. **Answering Questions:** Click any option radio button (A, B, C, or D). Your selected option is highlighted immediately. You can change your selection at any time prior to submission.
4. **Resuming Attempts:** If your browser closes or connection drops, your attempt remains saved in an `in_progress` state. Simply return to QuizMaster, log in, and click **Resume Quiz** from your dashboard.

### 3.5 Submitting Answers
1. When you have completed all questions, scroll to the bottom of the page and click **Finish & Submit Quiz**.
2. **Unanswered Question Notice:** If any questions remain blank, a confirmation modal will display the exact number of unanswered questions. You can choose **Review Questions** to go back or **Submit Anyway** to finalize.
3. **Double-Click Protection:** Once clicked, the submit button disables automatically with a spinner to prevent accidental duplicate submissions.
4. **Time Expiration:** If the timer reaches `00:00`, the system automatically gathers your selections and submits the exam.

### 3.6 Reviewing Results & Score Cards
Upon submission, you are immediately redirected to your **Result Card**:
1. Review your **Total Score** (e.g., 4 / 5) and **Percentage Score** (e.g., 80.0%).
2. Review your assigned **Letter Grade** (A+, A, B, C, D, or F).
3. Inspect the **Question-by-Question Review**:
   - Correctly answered questions highlight in green with a checkmark badge.
   - Incorrectly answered questions highlight in red, displaying your selected choice alongside the correct answer.
   - Educational explanations provided by the author are displayed below each question.

### 3.7 Viewing Attempt History
1. Click **Attempt History** in the navigation bar.
2. View a chronological table of all past exams you have taken.
3. Click **View Result** on any row to open the full question review sheet.

### 3.8 Appearance Settings (Dark / Light Theme)
1. Click the **Sun / Moon** icon in the top navigation bar.
2. The interface toggles between high-contrast Dark Mode and clean Light Mode.
3. Your preference is automatically stored in your browser's local storage and retained across visits.

---

## 4. Administrator Guide

Administrative features require an account with the `admin` role.

### 4.1 Administrative Dashboard
Log in as an administrator to access the **Admin Dashboard**:
- **Key Metrics:** Real-time counts of registered learners, total quizzes, question bank inventory, and completed attempts.
- **Recent Submissions:** Table of the latest learner submissions across all quizzes.
- **Quick Links:** Direct shortcuts to create quizzes, manage the question bank, and export attempt logs.

### 4.2 Creating a New Quiz
1. From the navigation menu or dashboard, click **Manage Quizzes**.
2. Click **+ Create New Quiz**.
3. Fill in the required fields:
   - **Quiz Title:** A clear, concise title (e.g., *Web Development Fundamentals*).
   - **Description:** Summary of topics and instructions for participants.
   - **Allotted Duration:** Duration limit in minutes.
   - **Published Status:** Toggle whether the quiz should be immediately discoverable.
4. Click **Create Quiz**. You will be taken to the Question Management view for the newly created quiz.

### 4.3 Managing Questions
1. In the **Manage Quizzes** table, click **Questions** on the target quiz.
2. Click **+ Add Question**.
3. Fill in the question form:
   - **Question Prompt:** The text of the question.
   - **Option A, B, C, D:** The four multiple-choice options.
   - **Correct Answer:** Select `A`, `B`, `C`, or `D` from the dropdown.
   - **Explanation:** (Recommended) Provide an explanation clarifying why the correct answer is right.
4. Click **Save Question**.
5. To edit an existing question, click **Edit** on its card in the question list.

### 4.4 Publishing & Unpublishing Quizzes
1. Navigate to **Manage Quizzes**.
2. On any quiz row, click the **Publish** or **Unpublish** toggle button.
3. Draft (unpublished) quizzes remain editable by administrators but are hidden from learners.

### 4.5 Inspecting Student Attempts
1. Click **Attempts** in the navigation bar.
2. Filter submissions by quiz using the dropdown selector.
3. Click **Review** on any student attempt to inspect their exact answer selections, score, and timestamps.

### 4.6 Exporting Data to CSV
1. On the **Attempts** page or Admin Dashboard, click **Export CSV**.
2. A CSV spreadsheet will download immediately, containing:
   - Attempt ID
   - Learner username and email
   - Quiz title
   - Score and total questions
   - Percentage and completion status
   - Duration taken and submission timestamp

### 4.7 Reviewing System Audit Logs
1. Click **Audit** in the navigation bar.
2. Review the chronological record of administrative actions, user logins, question additions, and quiz status changes, complete with client IP addresses and timestamps.

### 4.8 Certificate Branding, REST API Keys & Webhooks
1. Click **Settings & API** in the navigation bar.
2. Customize your institution's Certificate Heading, Subtitle, Authorized Signatory, and Accent Color.
3. Generate or revoke scoped `X-API-Key` credentials for external LMS synchronization (`/api/v1/quizzes`) and register outbound webhooks.

---

## 5. Teacher Portal Guide

Faculty and Assistant Teachers access `/teacher/dashboard`:
1. **Faculty Cockpit & Classes:** View assigned classes, enrolled student rosters, and individual student exam histories under **Classes**.
2. **Examination Authoring & Configuration:** Create quizzes under **Quizzes -> + Create New Quiz**. Configure start/end windows, attempt caps, randomization, negative marking, passwords, link/embed delivery, and result visibility.
3. **8 Question Formats & Media:** Add **MCQ**, **True/False**, **Short Answer**, **Matching**, **Essay/Descriptive**, **Fill-in-the-Blank**, **Multiple-Answer**, or **File Upload** questions, with image attachments and validated YouTube/Vimeo video links.
4. **Question Banks:** Under **Question Banks**, curate reusable pools, import/export questions via CSV, filter by difficulty or type, share banks with college peers, and push selected items into quizzes.
5. **Live Monitoring & Manual Grading:** Monitor live exam participation under **Monitor**, grade descriptive/file-upload answers under **Evaluations**, export CSVs under **Results**, and inspect difficult questions under **Analytics**.

---

## 6. Admin Quality & Reliability Guide

Administrators open **Quality & Reliability** from the Admin Portal to:
1. Review measured submission and completion indicators without fabricated availability or grading claims.
2. Record and resolve operational issues under **Issue Resolution**.
3. Maintain the **Risk Register**, where Risk Priority Score is calculated as Severity × Occurrence × Detection.
4. Track accountable Plan–Do–Check–Act records under **Continuous Improvement**.

---

## 7. Certificates & Public Verification

1. Students earn verified certificates automatically when they pass a published, fully graded examination.
2. View and print certificates under **Certificates** in the Student Portal.
3. Anyone can verify a certificate ID (`QM-YYYY-XXXXXXXX`) publicly at `/verify-certificate`.

---

## 8. Troubleshooting & Frequently Asked Questions

### Common Scenarios

| Scenario | Probable Cause | Recommended Action |
|---|---|---|
| **Port 5000 Already in Use** | Another application or previous instance is running | Terminate existing Python processes or launch on a different port: `py -3 app.py --port=5001`. |
| **Quiz Shows as "No Questions"** | The quiz was created but no questions have been added yet | Log in as admin, navigate to Manage Quizzes &rarr; Questions &rarr; Add Question. |
| **Lost Connection During Quiz** | Temporary network interruption | Re-open QuizMaster, log in, and click "Resume Quiz" from your dashboard before time runs out. |
| **Attempt Auto-Submitted** | Allotted countdown timer expired | The server automatically submits answers when the timer reaches zero to ensure work is recorded. |
| **Cannot Access Admin Pages** | Logged in as a standard learner account | Log in with an administrator account to view administrative controls. |
