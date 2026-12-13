/** Shared QuizMaster shell behavior: CSRF, theme, sidebar, search, and forms. */
document.addEventListener("DOMContentLoaded", function () {
    const csrfMeta = document.querySelector("meta[name='csrf-token']");
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";
    window.QUIZMASTER_CSRF = csrfToken;
    if (csrfToken) {
        document.querySelectorAll("form").forEach(function (form) {
            if ((form.getAttribute("method") || "GET").toUpperCase() === "POST" && !form.querySelector("input[name='csrf_token']")) {
                const tokenInput = document.createElement("input");
                tokenInput.type = "hidden";
                tokenInput.name = "csrf_token";
                tokenInput.value = csrfToken;
                form.appendChild(tokenInput);
            }
        });
    }

    const themeToggle = document.getElementById("themeToggleBtn");
    function updateThemeIcon(isDark) {
        if (!themeToggle) return;
        themeToggle.innerHTML = isDark
            ? '<svg fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M12 3v2.25m6.364.386-1.591 1.591M21 12h-2.25m-.386 6.364-1.591-1.591M12 18.75V21m-4.773-4.227-1.591 1.591M5.25 12H3m4.227-4.773L5.636 5.636M15.75 12a3.75 3.75 0 1 1-7.5 0 3.75 3.75 0 0 1 7.5 0Z" /></svg>'
            : '<svg fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M21.752 15.002A9.72 9.72 0 0 1 18 15.75c-5.385 0-9.75-4.365-9.75-9.75 0-1.33.266-2.597.748-3.752A9.753 9.753 0 0 0 3 11.25C3 16.635 7.365 21 12.75 21a9.753 9.753 0 0 0 9.002-5.998Z" /></svg>';
    }
    const savedTheme = localStorage.getItem("quizmaster-theme") || "light";
    if (savedTheme === "dark") document.documentElement.setAttribute("data-theme", "dark");
    updateThemeIcon(savedTheme === "dark");
    if (themeToggle) themeToggle.addEventListener("click", function () {
        const isDark = document.documentElement.getAttribute("data-theme") === "dark";
        const nextTheme = isDark ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", nextTheme);
        localStorage.setItem("quizmaster-theme", nextTheme);
        updateThemeIcon(!isDark);
    });

    const sidebar = document.getElementById("appSidebar");
    const sidebarToggle = document.getElementById("sidebarToggle");
    const sidebarBackdrop = document.getElementById("sidebarBackdrop");
    function sidebarIsMobile() { return window.matchMedia("(max-width: 1024px)").matches; }
    function setSidebar(open, persist) {
        if (!sidebar) return;
        document.body.classList.toggle("sidebar-open", open);
        sidebar.setAttribute("aria-hidden", String(!open));
        if (sidebarToggle) {
            sidebarToggle.setAttribute("aria-expanded", String(open));
            sidebarToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
        }
        if (persist) localStorage.setItem("quizmaster-sidebar-open", open ? "true" : "false");
    }
    if (sidebar && !sidebarIsMobile() && localStorage.getItem("quizmaster-sidebar-open") === "true") setSidebar(true, false);
    if (sidebarToggle) sidebarToggle.addEventListener("click", function () { setSidebar(!document.body.classList.contains("sidebar-open"), true); });
    if (sidebarBackdrop) sidebarBackdrop.addEventListener("click", function () { setSidebar(false, true); });
    document.querySelectorAll(".sidebar-link").forEach(function (link) {
        link.addEventListener("click", function () { if (sidebarIsMobile()) setSidebar(false, false); });
    });
    window.addEventListener("resize", function () { if (sidebarIsMobile()) setSidebar(false, false); });

    document.querySelectorAll(".alert-close").forEach(function (button) {
        button.addEventListener("click", function () {
            const alert = button.closest(".alert");
            if (alert) { alert.style.opacity = "0"; alert.style.transform = "translateY(-6px)"; window.setTimeout(function () { alert.remove(); }, 200); }
        });
    });
    document.querySelectorAll(".password-toggle-btn").forEach(function (button) {
        button.addEventListener("click", function () {
            const input = document.getElementById(button.getAttribute("data-target"));
            if (input) input.type = input.type === "password" ? "text" : "password";
        });
    });
    document.querySelectorAll("form.prevent-double-submit").forEach(function (form) {
        form.addEventListener("submit", function () {
            const submitButton = form.querySelector("button[type='submit']");
            if (submitButton && !submitButton.disabled) {
                submitButton.disabled = true;
                const original = submitButton.innerHTML;
                submitButton.innerHTML = "Processing...";
                window.setTimeout(function () { submitButton.disabled = false; submitButton.innerHTML = original; }, 10000);
            }
        });
    });

    const palette = document.getElementById("commandPalette");
    const paletteInput = document.getElementById("commandPaletteInput");
    const paletteResults = document.getElementById("commandPaletteResults");
    const paletteClose = document.getElementById("commandPaletteClose");
    const headerInput = document.getElementById("headerSearchInput");
    const headerResults = document.getElementById("headerSearchResults");
    const headerClear = document.getElementById("headerSearchClear");
    const mobileSearchToggle = document.getElementById("mobileSearchToggle");
    let paletteTimer = null;
    let headerTimer = null;

    function createResultLink(result, className) {
        const link = document.createElement("a");
        link.className = className;
        link.href = typeof result.url === "string" && result.url.startsWith("/") ? result.url : "/";
        const label = document.createElement("strong");
        label.textContent = result.label || "Result";
        const detail = document.createElement("small");
        detail.textContent = result.detail || result.category || "";
        link.append(label, detail);
        return link;
    }
    function fetchSearch(query) {
        return fetch(`/portal/search?q=${encodeURIComponent(query)}`, { headers: { "Accept": "application/json" } })
            .then(function (response) { return response.ok ? response.json() : { results: [] }; })
            .then(function (payload) { return payload.results || []; })
            .catch(function () { return []; });
    }
    function closePalette() {
        if (!palette) return;
        palette.hidden = true;
        if (headerInput && !sidebarIsMobile()) headerInput.focus();
    }
    function openPalette() {
        if (!palette || !paletteInput) return;
        palette.hidden = false;
        paletteInput.value = "";
        paletteResults.querySelectorAll(".portal-search-result, .command-empty").forEach(function (node) { node.remove(); });
        paletteResults.querySelectorAll("[data-command]").forEach(function (node) { node.hidden = false; });
        window.setTimeout(function () { paletteInput.focus(); }, 0);
    }
    function focusSearch() {
        if (headerInput && !sidebarIsMobile()) { headerInput.focus(); return; }
        openPalette();
    }
    function renderHeaderSearch(query, results) {
        if (!headerResults) return;
        headerResults.replaceChildren();
        if (query.length < 2) { headerResults.hidden = true; return; }
        const heading = document.createElement("p");
        heading.className = "header-search-status";
        heading.textContent = results.length ? "Results" : "No matching records";
        headerResults.appendChild(heading);
        if (results.length) results.forEach(function (result) { headerResults.appendChild(createResultLink(result, "header-search-result")); });
        else {
            const empty = document.createElement("p");
            empty.className = "header-search-empty";
            empty.textContent = "Try an examination title, subject, or permitted user name.";
            headerResults.appendChild(empty);
        }
        headerResults.hidden = false;
        headerInput.setAttribute("aria-expanded", "true");
    }
    if (headerInput) {
        headerInput.addEventListener("input", function () {
            const query = headerInput.value.trim();
            if (headerClear) headerClear.hidden = !query;
            if (headerTimer) window.clearTimeout(headerTimer);
            if (query.length < 2) { renderHeaderSearch(query, []); return; }
            if (headerResults) {
                headerResults.hidden = false;
                const status = document.createElement("p");
                status.className = "header-search-status";
                status.textContent = "Searching...";
                headerResults.replaceChildren(status);
            }
            headerTimer = window.setTimeout(function () { fetchSearch(query).then(function (results) { if (headerInput.value.trim() === query) renderHeaderSearch(query, results); }); }, 180);
        });
        headerInput.addEventListener("keydown", function (event) {
            if (event.key === "ArrowDown" && headerResults && !headerResults.hidden) { const first = headerResults.querySelector("a"); if (first) { event.preventDefault(); first.focus(); } }
            if (event.key === "Escape") { headerResults.hidden = true; headerInput.setAttribute("aria-expanded", "false"); }
        });
    }
    if (headerClear) headerClear.addEventListener("click", function () { headerInput.value = ""; headerClear.hidden = true; renderHeaderSearch("", []); headerInput.focus(); });
    if (mobileSearchToggle) mobileSearchToggle.addEventListener("click", openPalette);

    if (paletteInput && paletteResults) {
        paletteInput.addEventListener("input", function () {
            const query = paletteInput.value.trim();
            const normalized = query.toLowerCase();
            paletteResults.querySelectorAll("[data-command]").forEach(function (node) { node.hidden = Boolean(normalized) && !node.textContent.toLowerCase().includes(normalized); });
            paletteResults.querySelectorAll(".portal-search-result, .command-empty").forEach(function (node) { node.remove(); });
            if (paletteTimer) window.clearTimeout(paletteTimer);
            if (query.length < 2) return;
            paletteTimer = window.setTimeout(function () {
                fetchSearch(query).then(function (results) {
                    if (paletteInput.value.trim() !== query) return;
                    if (results.length) results.forEach(function (result) { paletteResults.appendChild(createResultLink(result, "portal-search-result")); });
                    else { const empty = document.createElement("p"); empty.className = "command-empty"; empty.textContent = "No permitted results found."; paletteResults.appendChild(empty); }
                });
            }, 180);
        });
    }
    if (paletteClose) paletteClose.addEventListener("click", closePalette);
    if (palette) palette.addEventListener("click", function (event) { if (event.target === palette) closePalette(); });

    document.addEventListener("click", function (event) {
        if (headerResults && headerInput && !event.target.closest("#headerSearch")) { headerResults.hidden = true; headerInput.setAttribute("aria-expanded", "false"); }
        if (!event.target.closest(".header-popover")) document.querySelectorAll(".header-popover[open]").forEach(function (menu) { menu.removeAttribute("open"); });
    });
    document.addEventListener("keydown", function (event) {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); if (palette && !palette.hidden) closePalette(); else focusSearch(); }
        if (event.key === "Escape") { if (palette && !palette.hidden) closePalette(); if (document.body.classList.contains("sidebar-open")) setSidebar(false, true); document.querySelectorAll(".header-popover[open]").forEach(function (menu) { menu.removeAttribute("open"); }); }
    });
});

const styleSheet = document.createElement("style");
styleSheet.innerText = "@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }";
document.head.appendChild(styleSheet);
