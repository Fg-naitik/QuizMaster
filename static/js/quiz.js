/**
 * QuizMaster — Live Exam Interface, Countdown Timer, Auto-Save & Integrity Monitor
 */

const bookmarkedSet = new Set();

function toggleQuestionBookmark(qId, btn) {
    const dot = document.getElementById(`nav-dot-${qId}`);
    if (bookmarkedSet.has(qId)) {
        bookmarkedSet.delete(qId);
        if (btn) btn.textContent = "Bookmark";
        if (btn) btn.classList.remove("bookmarked");
        if (dot) dot.classList.remove("bookmarked");
    } else {
        bookmarkedSet.add(qId);
        if (btn) btn.textContent = "Bookmarked";
        if (btn) btn.classList.add("bookmarked");
        if (dot) dot.classList.add("bookmarked");
    }
    if (window._triggerAutosave) window._triggerAutosave();
}

function jumpToQuestionIndex(idx) {
    const cards = document.querySelectorAll(".question-card");
    if (idx >= 0 && idx < cards.length) {
        cards[idx].scrollIntoView({ behavior: "smooth", block: "start" });
    }
}

document.addEventListener("DOMContentLoaded", function () {
    const timerDisplay = document.getElementById("timerDisplay");
    const quizForm = document.getElementById("quizForm");
    const isTimeoutInput = document.getElementById("isTimeoutInput");
    const answeredCountEl = document.getElementById("answeredCount");
    const totalQuestionsEl = document.getElementById("totalQuestions");
    const progressFill = document.getElementById("progressFill");
    const autosaveStatus = document.getElementById("autosaveStatus");

    if (!timerDisplay || !quizForm) return;

    // Seed pre-existing bookmarks from DOM
    document.querySelectorAll(".bookmark-btn.bookmarked").forEach(b => {
        bookmarkedSet.add(parseInt(b.getAttribute("data-question-id"), 10));
    });

    let remainingSeconds = parseInt(timerDisplay.getAttribute("data-remaining-seconds") || "0", 10);
    const totalQuestions = parseInt(totalQuestionsEl ? totalQuestionsEl.textContent : "0", 10);
    const attemptId = quizForm.getAttribute("data-attempt-id");
    const autosaveUrl = quizForm.getAttribute("data-autosave-url");
    const logUrl = quizForm.getAttribute("data-log-url");
    const tabWarningEnabled = quizForm.getAttribute("data-tab-warning") === "1";

    function formatTime(secs) {
        if (secs < 0) secs = 0;
        const m = Math.floor(secs / 60);
        const s = secs % 60;
        return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }

    function collectAnswerState() {
        const answeredQIds = new Set();
        const payload = {};

        quizForm.querySelectorAll("input[type='radio']:checked").forEach(r => {
            const qId = r.getAttribute("data-question-id");
            if (qId) {
                answeredQIds.add(qId);
                payload[qId] = r.value;
            }
        });

        quizForm.querySelectorAll("input[type='checkbox']:checked").forEach(cb => {
            const qId = cb.getAttribute("data-question-id");
            if (qId) {
                answeredQIds.add(qId);
                if (!Array.isArray(payload[qId])) payload[qId] = [];
                payload[qId].push(cb.value);
            }
        });

        quizForm.querySelectorAll("textarea.trackable-input, input[type='text'].trackable-input").forEach(el => {
            const qId = el.getAttribute("data-question-id");
            if (qId && el.value.trim().length > 0) {
                answeredQIds.add(qId);
                payload[qId] = el.value.trim();
            }
        });

        quizForm.querySelectorAll("select.trackable-input").forEach(sel => {
            const qId = sel.getAttribute("data-question-id");
            if (qId && sel.value) {
                answeredQIds.add(qId);
            }
        });

        quizForm.querySelectorAll("input[type='file'].trackable-input").forEach(f => {
            const qId = f.getAttribute("data-question-id");
            if (qId && f.files && f.files.length > 0) {
                answeredQIds.add(qId);
            }
        });

        return { answeredQIds, payload };
    }

    function updateAnswerCounters() {
        const { answeredQIds } = collectAnswerState();
        const count = answeredQIds.size;
        if (answeredCountEl) answeredCountEl.textContent = count;

        if (progressFill && totalQuestions > 0) {
            const pct = Math.round((count / totalQuestions) * 100);
            progressFill.style.width = `${pct}%`;
        }

        document.querySelectorAll(".nav-dot").forEach(dot => dot.classList.remove("answered"));
        answeredQIds.forEach(qId => {
            const dot = document.getElementById(`nav-dot-${qId}`);
            if (dot) dot.classList.add("answered");
        });
    }

    let autosaveTimer = null;
    function triggerAutosave() {
        if (!autosaveUrl) return;
        const { payload } = collectAnswerState();
        try {
            localStorage.setItem(`qm_draft_${attemptId}`, JSON.stringify(payload));
        } catch (e) {}

        clearTimeout(autosaveTimer);
        autosaveTimer = setTimeout(function () {
            fetch(autosaveUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.QUIZMASTER_CSRF || ""
                },
                body: JSON.stringify({
                    answers: payload,
                    bookmarks: Array.from(bookmarkedSet)
                })
            }).then(r => {
                if (r.ok && autosaveStatus) autosaveStatus.textContent = "Synced & Saved";
            }).catch(() => {
                if (autosaveStatus) autosaveStatus.textContent = "Offline Backup Active";
            });
        }, 600);
    }
    window._triggerAutosave = triggerAutosave;

    // Bind input listeners across all 8 formats
    const radioInputs = quizForm.querySelectorAll("input[type='radio']");
    radioInputs.forEach(radio => {
        radio.addEventListener("change", function () {
            const name = this.getAttribute("name");
            quizForm.querySelectorAll(`input[name='${name}']`).forEach(r => {
                const parent = r.closest(".option-item");
                if (parent) parent.classList.remove("selected");
            });
            const parent = this.closest(".option-item");
            if (parent) parent.classList.add("selected");
            updateAnswerCounters();
            triggerAutosave();
        });
    });

    quizForm.querySelectorAll(".trackable-input").forEach(el => {
        const evt = el.tagName === "TEXTAREA" || el.type === "text" ? "input" : "change";
        el.addEventListener(evt, function () {
            updateAnswerCounters();
            triggerAutosave();
        });
    });

    updateAnswerCounters();

    // Tab-switch / Integrity event monitor
    if (tabWarningEnabled && logUrl) {
        document.addEventListener("visibilitychange", function () {
            if (document.hidden && (!isTimeoutInput || isTimeoutInput.value !== "1")) {
                const banner = document.getElementById("tabWarningBanner");
                if (banner) banner.style.display = "block";
                fetch(logUrl, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": window.QUIZMASTER_CSRF || ""
                    },
                    body: JSON.stringify({
                        event_type: "tab_switch",
                        details: "Candidate navigated away from active examination tab"
                    })
                }).catch(() => {});
            }
        });
    }

    // Countdown Timer
    timerDisplay.textContent = formatTime(remainingSeconds);
    const timerInterval = setInterval(function () {
        remainingSeconds--;
        if (remainingSeconds <= 180 && remainingSeconds > 60) {
            timerDisplay.style.color = "var(--warning)";
        } else if (remainingSeconds <= 60 && remainingSeconds > 0) {
            timerDisplay.classList.add("danger");
        }
        if (remainingSeconds <= 0) {
            clearInterval(timerInterval);
            timerDisplay.textContent = "00:00";
            if (isTimeoutInput) isTimeoutInput.value = "1";
            const submitBtn = document.getElementById("submitQuizBtn");
            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.textContent = "Time Expired! Auto-Submitting...";
            }
            alert("Time has expired! Your quiz is now being submitted automatically.");
            quizForm.submit();
            return;
        }
        timerDisplay.textContent = formatTime(remainingSeconds);
    }, 1000);

    // Form submission confirmation
    quizForm.addEventListener("submit", function (e) {
        if (isTimeoutInput && isTimeoutInput.value === "1") return;
        const { answeredQIds } = collectAnswerState();
        const unanswered = totalQuestions - answeredQIds.size;
        if (unanswered > 0) {
            if (!confirm(`You have ${unanswered} unanswered question(s). Are you sure you want to finish and submit now?`)) {
                e.preventDefault();
                return false;
            }
        }
        const submitBtn = document.getElementById("submitQuizBtn");
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.textContent = "Grading & Saving Result...";
        }
    });
});
