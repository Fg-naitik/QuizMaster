/**
 * QuizMaster — Help Center & FAQ Filtering
 */

document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.getElementById("faqSearch");
    const faqItems = document.querySelectorAll(".faq-item");
    const categoryPills = document.querySelectorAll(".faq-pill");
    const sections = document.querySelectorAll(".faq-section");
    const noResultsEl = document.getElementById("faqNoResults");

    let activeCategory = "all";

    function filterFaqs() {
        const query = (searchInput ? searchInput.value.toLowerCase().trim() : "");
        let anyVisible = false;

        faqItems.forEach(item => {
            const summaryText = item.querySelector("summary") ? item.querySelector("summary").textContent.toLowerCase() : "";
            const answerText = item.querySelector(".faq-answer") ? item.querySelector(".faq-answer").textContent.toLowerCase() : "";
            const itemCat = item.getAttribute("data-category") || "all";

            const matchesQuery = query === "" || summaryText.includes(query) || answerText.includes(query);
            const matchesCat = activeCategory === "all" || itemCat === activeCategory;

            if (matchesQuery && matchesCat) {
                item.style.display = "block";
                anyVisible = true;
                if (query !== "") {
                    item.setAttribute("open", "true");
                }
            } else {
                item.style.display = "none";
                if (query === "") {
                    item.removeAttribute("open");
                }
            }
        });

        // Hide empty sections
        sections.forEach(sec => {
            const hasVisible = Array.from(sec.querySelectorAll(".faq-item")).some(el => el.style.display !== "none");
            sec.style.display = hasVisible ? "block" : "none";
        });

        // Toggle No Results empty state
        if (noResultsEl) {
            noResultsEl.style.display = anyVisible ? "none" : "block";
        }
    }

    if (searchInput) {
        searchInput.addEventListener("input", filterFaqs);
    }

    categoryPills.forEach(pill => {
        pill.addEventListener("click", function () {
            categoryPills.forEach(p => p.classList.remove("active"));
            this.classList.add("active");
            activeCategory = this.getAttribute("data-category");
            filterFaqs();
        });
    });
});
