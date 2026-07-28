document.addEventListener("DOMContentLoaded", () => {
  const uploadCard = document.getElementById("uploadCard");
  const fileInput = document.getElementById("fileInput");
  const progressCard = document.getElementById("progressCard");
  const progressBarFill = document.getElementById("progressBarFill");
  const progressPercentage = document.getElementById("progressPercentage");
  const progressStage = document.getElementById("progressStage");

  let activePollInterval = null;

  if (uploadCard && fileInput) {
    // Click to choose file
    uploadCard.addEventListener("click", () => fileInput.click());

    // Drag & Drop events
    ["dragenter", "dragover"].forEach((eventName) => {
      uploadCard.addEventListener(
        eventName,
        (e) => {
          e.preventDefault();
          e.stopPropagation();
          uploadCard.classList.add("drag-over");
        },
        false,
      );
    });

    ["dragleave", "drop"].forEach((eventName) => {
      uploadCard.addEventListener(
        eventName,
        (e) => {
          e.preventDefault();
          e.stopPropagation();
          uploadCard.classList.remove("drag-over");
        },
        false,
      );
    });

    uploadCard.addEventListener("drop", (e) => {
      const dt = e.dataTransfer;
      const files = dt.files;
      if (files && files.length > 0) {
        handleFileUpload(files[0]);
      }
    });

    fileInput.addEventListener("change", (e) => {
      if (fileInput.files && fileInput.files.length > 0) {
        handleFileUpload(fileInput.files[0]);
      }
    });
  }

  function handleFileUpload(file) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      alert("لطفاً فقط فایل با فرمت PDF انتخاب کنید.");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    // Show Progress Box
    progressCard.style.display = "block";
    updateProgressUI(5, "در حال آپلود فایل PDF...");

    fetch("/api/upload", {
      method: "POST",
      body: formData,
    })
      .then((res) => {
        if (!res.ok) throw new Error("خطا در آپلود فایل");
        return res.json();
      })
      .then((data) => {
        const taskId = data.task_id;
        startPollingTask(taskId);
      })
      .catch((err) => {
        alert("خطا در پردازش فایل: " + err.message);
        progressCard.style.display = "none";
      });
  }

  function startPollingTask(taskId) {
    if (activePollInterval) clearInterval(activePollInterval);

    activePollInterval = setInterval(() => {
      fetch(`/api/status/${taskId}`)
        .then((res) => res.json())
        .then((statusData) => {
          const progress = statusData.progress || 0;
          const stage = statusData.stage || "در حال پردازش...";
          updateProgressUI(progress, stage);

          if (statusData.status === "completed") {
            clearInterval(activePollInterval);
            updateProgressUI(100, "تکمیل ترجمه و آماده‌سازی کتاب!");
            setTimeout(() => {
              window.location.href = `/reader/${statusData.book_id}`;
            }, 1000);
          } else if (statusData.status === "failed") {
            clearInterval(activePollInterval);
            alert("خطا در پردازش: " + (statusData.error || "خطای نامشخص"));
            progressCard.style.display = "none";
          }
        })
        .catch((err) => {
          console.error("Error polling status:", err);
        });
    }, 1200);
  }

  function updateProgressUI(percentage, stageText) {
    if (progressBarFill) progressBarFill.style.width = `${percentage}%`;
    if (progressPercentage)
      progressPercentage.textContent = `${Math.round(percentage)}%`;
    if (progressStage) {
      progressStage.innerHTML = `<div class="spinner"></div> <span>${stageText}</span>`;
    }
  }

  // Handle Book Deletion
  document.querySelectorAll(".btn-delete-book").forEach((button) => {
    button.addEventListener("click", (e) => {
      e.stopPropagation();
      const bookId = button.getAttribute("data-book-id");
      const bookTitle = button.getAttribute("data-book-title");

      if (confirm(`آیا از حذف کتاب "${bookTitle}" اطمینان دارید؟`)) {
        fetch(`/api/books/${bookId}`, { method: "DELETE" })
          .then((res) => res.json())
          .then((res) => {
            if (res.success) {
              const card = button.closest(".book-card");
              if (card) card.remove();
            } else {
              alert("خطا در حذف کتاب");
            }
          })
          .catch((err) => alert("خطا: " + err.message));
      }
    });
  });

  // Poll the pdf_queue/ auto-processing status so users can see when the app
  // is translating a book it picked up from the queue folder, and refresh
  // the library once new books finish processing in the background.
  const queueStatusBanner = document.getElementById("queueStatusBanner");
  const queueStatusText = document.getElementById("queueStatusText");
  let sawQueueProcessing = false;

  function pollQueueStatus() {
    fetch("/api/queue/status")
      .then((res) => res.json())
      .then((status) => {
        if (!queueStatusBanner || !status.enabled) return;

        if (status.current) {
          sawQueueProcessing = true;
          queueStatusBanner.style.display = "flex";
          const pendingMore = Math.max((status.pending_count || 1) - 1, 0);
          queueStatusText.textContent =
            `در حال پردازش خودکار «${status.current.filename}» از صف pdf_queue` +
            (pendingMore > 0 ? ` (${pendingMore} فایل دیگر در صف)...` : "...");
        } else if (status.pending_count > 0) {
          queueStatusBanner.style.display = "flex";
          queueStatusText.textContent = `${status.pending_count} فایل PDF در صف پردازش خودکار در انتظار هستند...`;
        } else {
          if (sawQueueProcessing) {
            // A queue book just finished - refresh the library listing.
            sawQueueProcessing = false;
            window.location.reload();
            return;
          }
          queueStatusBanner.style.display = "none";
        }
      })
      .catch(() => {});
  }

  if (queueStatusBanner) {
    pollQueueStatus();
    setInterval(pollQueueStatus, 5000);
  }
});
