document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("smartImportForm");
    if (!form) return;

    const input = document.getElementById("sourceFiles");
    const dropZone = document.getElementById("smartDropZone");
    const previews = document.getElementById("filePreviews");
    const choose = document.getElementById("chooseSourceFiles");
    const status = document.getElementById("uploadStatus");
    const progress = document.getElementById("uploadProgress");
    const statusText = document.getElementById("uploadStatusText");
    const cancel = document.getElementById("cancelUpload");
    let selectedFiles = [];
    let activeRequest = null;

    function syncInput() {
        const transfer = new DataTransfer();
        selectedFiles.forEach(function (file) { transfer.items.add(file); });
        input.files = transfer.files;
    }

    function displayFiles() {
        previews.innerHTML = "";
        selectedFiles.forEach(function (file, index) {
            const card = document.createElement("div");
            card.style.cssText = "padding: 10px; border: 1px solid var(--border-color); border-radius: var(--radius-sm); background: var(--bg-surface); font-size: 12px;";
            const isImage = file.type.startsWith("image/");
            card.innerHTML = (isImage ? "<div style='height:56px; display:flex; align-items:center; justify-content:center; overflow:hidden; margin-bottom:7px;'><img alt='' style='max-width:100%; max-height:56px; border-radius:4px;'></div>" : "<div style='font-size:24px; margin-bottom:7px;' aria-hidden='true'>&#128196;</div>") + "<strong style='word-break:break-word; display:block;'>" + file.name.replace(/[<>&]/g, "") + "</strong><span style='color:var(--text-muted);'>" + Math.ceil(file.size / 1024) + " KB</span><button type='button' class='btn btn-sm btn-danger' style='float:right;'>Remove</button>";
            if (isImage) card.querySelector("img").src = URL.createObjectURL(file);
            card.querySelector("button").addEventListener("click", function () { selectedFiles.splice(index, 1); syncInput(); displayFiles(); });
            previews.appendChild(card);
        });
    }

    function addFiles(files) {
        Array.from(files).forEach(function (file) {
            if (selectedFiles.length < 5 && !selectedFiles.some(function (item) { return item.name === file.name && item.size === file.size; })) selectedFiles.push(file);
        });
        syncInput();
        displayFiles();
    }

    choose.addEventListener("click", function () { input.click(); });
    dropZone.addEventListener("click", function (event) { if (event.target !== choose) input.click(); });
    dropZone.addEventListener("keydown", function (event) { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); input.click(); } });
    input.addEventListener("change", function () { addFiles(input.files); });
    ["dragenter", "dragover"].forEach(function (eventName) { dropZone.addEventListener(eventName, function (event) { event.preventDefault(); dropZone.style.background = "var(--info-bg)"; }); });
    ["dragleave", "drop"].forEach(function (eventName) { dropZone.addEventListener(eventName, function (event) { event.preventDefault(); dropZone.style.background = "var(--bg-surface)"; }); });
    dropZone.addEventListener("drop", function (event) { addFiles(event.dataTransfer.files); });

    form.addEventListener("submit", function (event) {
        if (!window.XMLHttpRequest || !selectedFiles.length) return;
        event.preventDefault();
        const data = new FormData(form);
        activeRequest = new XMLHttpRequest();
        status.style.display = "block";
        progress.value = 0;
        statusText.textContent = "Uploading private source files...";
        activeRequest.open("POST", form.action, true);
        activeRequest.upload.addEventListener("progress", function (eventProgress) {
            if (eventProgress.lengthComputable) progress.value = Math.round((eventProgress.loaded / eventProgress.total) * 100);
        });
        activeRequest.onreadystatechange = function () {
            if (activeRequest.readyState !== XMLHttpRequest.DONE) return;
            if (activeRequest.status >= 200 && activeRequest.status < 400) {
                statusText.textContent = "Extraction completed. Opening review...";
                window.location.assign(activeRequest.responseURL || form.action);
            } else {
                statusText.textContent = "Upload or extraction failed. Your questions were not imported.";
            }
            activeRequest = null;
        };
        activeRequest.send(data);
    });
    cancel.addEventListener("click", function () { if (activeRequest) { activeRequest.abort(); activeRequest = null; status.style.display = "none"; } });
});
