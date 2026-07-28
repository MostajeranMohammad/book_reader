document.addEventListener("DOMContentLoaded", () => {
  const bookArticle = document.getElementById("readerContent");
  const scrollProgressBar = document.getElementById("scrollProgressBar");
  const bookId = window.BOOK_ID || document.body.getAttribute("data-book-id");
  const lazySentinel = document.getElementById("lazySentinel");

  // Controls elements
  const btnFontIncrease = document.getElementById("btnFontIncrease");
  const btnFontDecrease = document.getElementById("btnFontDecrease");
  const fontSelect = document.getElementById("fontSelect");
  const themeSelect = document.getElementById("themeSelect");
  const btnAddBookmark = document.getElementById("btnAddBookmark");
  const btnToggleDrawer = document.getElementById("btnToggleDrawer");
  const drawerOverlay = document.getElementById("drawerOverlay");
  const btnCloseDrawer = document.getElementById("btnCloseDrawer");
  const drawerTabToc = document.getElementById("tabToc");
  const drawerTabBookmarks = document.getElementById("tabBookmarks");
  const drawerContentArea = document.getElementById("drawerContentArea");

  let currentFontSize =
    parseInt(localStorage.getItem("reader_font_size")) || 18;

  // 1. Theme Setup
  const savedTheme = localStorage.getItem("reader_theme") || "light";
  applyTheme(savedTheme);
  if (themeSelect) {
    themeSelect.value = savedTheme;
    themeSelect.addEventListener("change", (e) => {
      applyTheme(e.target.value);
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("reader_theme", theme);
  }

  // 2. Font Controls Setup
  const savedFontFamily =
    localStorage.getItem("reader_font_family") || "font-vazir";
  applyFontFamily(savedFontFamily);
  if (fontSelect) {
    fontSelect.value = savedFontFamily;
    fontSelect.addEventListener("change", (e) => {
      applyFontFamily(e.target.value);
    });
  }

  function applyFontFamily(fontClass) {
    const targetElem =
      bookArticle || document.querySelector(".reader-wrapper") || document.body;
    if (!targetElem) return;
    targetElem.classList.remove("font-vazir", "font-iransans", "font-system");
    targetElem.classList.add(fontClass);
    localStorage.setItem("reader_font_family", fontClass);
  }

  applyFontSize(currentFontSize);

  if (btnFontIncrease) {
    btnFontIncrease.addEventListener("click", () => {
      if (currentFontSize < 32) {
        currentFontSize += 2;
        applyFontSize(currentFontSize);
      }
    });
  }

  if (btnFontDecrease) {
    btnFontDecrease.addEventListener("click", () => {
      if (currentFontSize > 12) {
        currentFontSize -= 2;
        applyFontSize(currentFontSize);
      }
    });
  }

  function applyFontSize(size) {
    const targetElem =
      bookArticle || document.querySelector(".reader-wrapper") || document.body;
    if (!targetElem) return;
    targetElem.style.fontSize = `${size}px`;
    targetElem.style.setProperty("--reader-font-size", `${size}px`);
    localStorage.setItem("reader_font_size", size);
  }

  // 3. Lazy Section Loading
  // Sections are fetched on demand as the reader approaches the bottom of the
  // currently loaded content, instead of shipping the entire book's HTML up
  // front. This keeps both the network payload and the in-browser DOM/memory
  // footprint small, even for very large technical books.
  const sectionOrder = window.BOOK_SECTION_ORDER || [];
  const sectionCache = new Map(); // id -> section data (fetched sections, kept for instant TOC jumps)
  const loadedSectionIds = new Set();

  document.querySelectorAll(".book-section[data-section-id]").forEach((el) => {
    loadedSectionIds.add(el.getAttribute("data-section-id"));
  });

  let nextIndex = loadedSectionIds.size; // assumes pre-rendered sections are the leading ones
  let isLoadingSection = false;

  async function fetchSection(sectionId) {
    if (sectionCache.has(sectionId)) return sectionCache.get(sectionId);
    const res = await fetch(`/api/books/${bookId}/sections/${sectionId}`);
    if (!res.ok) throw new Error(`Failed to load section ${sectionId}`);
    const data = await res.json();
    sectionCache.set(sectionId, data);
    return data;
  }

  function appendSection(section) {
    if (loadedSectionIds.has(section.id)) return;
    const el = document.createElement("section");
    el.className = "book-section";
    el.setAttribute("data-section-id", section.id);
    el.innerHTML = section.html;
    if (lazySentinel) {
      bookArticle.insertBefore(el, lazySentinel);
    } else {
      bookArticle.appendChild(el);
    }
    loadedSectionIds.add(section.id);
  }

  async function loadNextSection() {
    if (isLoadingSection) return false;
    if (nextIndex >= sectionOrder.length) {
      if (lazySentinel) lazySentinel.style.display = "none";
      return false;
    }
    isLoadingSection = true;
    try {
      const sectionId = sectionOrder[nextIndex];
      const section = await fetchSection(sectionId);
      appendSection(section);
      nextIndex += 1;
      if (nextIndex >= sectionOrder.length && lazySentinel) {
        lazySentinel.style.display = "none";
      }
      return true;
    } catch (err) {
      console.error("Error lazy-loading section:", err);
      return false;
    } finally {
      isLoadingSection = false;
    }
  }

  if (nextIndex >= sectionOrder.length && lazySentinel) {
    lazySentinel.style.display = "none";
  }

  // Keeps loading sections while the sentinel remains near the viewport.
  // A plain IntersectionObserver only fires once on state *change*, so if the
  // sentinel stays within the margin across multiple loads (common right
  // after page load, or on fast scrolling) it would otherwise never re-fire.
  async function loadWhileSentinelNearby() {
    while (isSentinelNearViewport() && nextIndex < sectionOrder.length) {
      const loaded = await loadNextSection();
      if (!loaded) break;
    }
  }

  function isSentinelNearViewport() {
    if (!lazySentinel) return false;
    const rect = lazySentinel.getBoundingClientRect();
    return rect.top <= window.innerHeight + 600;
  }

  if (lazySentinel && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            loadWhileSentinelNearby();
          }
        });
      },
      { rootMargin: "600px 0px" },
    );
    observer.observe(lazySentinel);
  }

  // Fallback for browsers/situations where the observer doesn't re-trigger:
  // a lightweight, throttled scroll listener that checks proximity directly.
  let scrollLazyCheckPending = false;
  window.addEventListener("scroll", () => {
    if (scrollLazyCheckPending) return;
    scrollLazyCheckPending = true;
    requestAnimationFrame(() => {
      scrollLazyCheckPending = false;
      loadWhileSentinelNearby();
    });
  });

  // Ensures every section up to (and including) targetSectionId is loaded,
  // in order - used for TOC/bookmark jumps and deep links to later chapters.
  async function ensureSectionLoaded(targetSectionId) {
    const targetIndex = sectionOrder.indexOf(targetSectionId);
    if (targetIndex === -1) return false;
    while (nextIndex <= targetIndex) {
      const loaded = await loadNextSection();
      if (!loaded) break;
    }
    return loadedSectionIds.has(targetSectionId);
  }

  // Ensures enough sections are loaded that the page is at least as tall as
  // targetScrollY (used to resume a saved scroll position / bookmark).
  async function ensureLoadedUpToScrollY(targetScrollY) {
    let guard = 0;
    while (
      document.documentElement.scrollHeight < targetScrollY + 200 &&
      nextIndex < sectionOrder.length &&
      guard < sectionOrder.length
    ) {
      const loaded = await loadNextSection();
      if (!loaded) break;
      guard += 1;
    }
  }

  // 4. Scroll Progress Bar & Auto-save Reading Position
  let scrollSaveTimeout;
  window.addEventListener("scroll", () => {
    const totalHeight =
      document.documentElement.scrollHeight - window.innerHeight;
    if (totalHeight > 0) {
      const progress = (window.scrollY / totalHeight) * 100;
      if (scrollProgressBar) {
        scrollProgressBar.style.width = `${Math.min(100, Math.max(0, progress))}%`;
      }
    }

    clearTimeout(scrollSaveTimeout);
    scrollSaveTimeout = setTimeout(() => {
      if (bookId && window.scrollY > 0) {
        localStorage.setItem(`reader_last_scroll_${bookId}`, window.scrollY);
      }
    }, 300);
  });

  // Auto-resume reading position on load if saved (loading whatever sections
  // are needed to reach that scroll position first).
  async function resumeSavedScrollPosition() {
    if (!bookId) return;
    const savedScrollPos = localStorage.getItem(`reader_last_scroll_${bookId}`);
    if (!savedScrollPos) return;
    const scrollY = parseInt(savedScrollPos, 10);
    if (scrollY > 50) {
      await ensureLoadedUpToScrollY(scrollY);
      setTimeout(() => {
        window.scrollTo({ top: scrollY, behavior: "smooth" });
      }, 200);
    }
  }

  // 5. Table of Contents - rendered from server-provided real anchor ids, so
  // links are genuine internal links (`#sec-N`), deep-linkable and usable
  // with browser back/forward, not just JS-only scroll handlers.
  const tocItems = window.BOOK_TOC || [];

  function renderTOC() {
    if (!drawerContentArea) return;
    if (tocItems.length === 0) {
      drawerContentArea.innerHTML =
        '<p class="text-muted" style="text-align:center;">سرفصلی برای این کتاب وجود ندارد.</p>';
      return;
    }

    let html = '<ul class="toc-list">';
    tocItems.forEach((item) => {
      const parentId = item.section_id || item.id;
      html += `
        <li class="toc-item ${item.level}">
          <a href="#${item.id}" class="toc-link" data-target-id="${item.id}" data-parent-id="${parentId}">${item.text}</a>
        </li>
      `;
    });
    html += "</ul>";

    drawerContentArea.innerHTML = html;

    drawerContentArea.querySelectorAll(".toc-link").forEach((el) => {
      el.addEventListener("click", async (e) => {
        e.preventDefault();
        const targetId = el.getAttribute("data-target-id");
        const parentId = el.getAttribute("data-parent-id");
        closeDrawer();
        await ensureSectionLoaded(parentId);
        history.replaceState(null, "", `#${targetId}`);
        scrollToAnchor(targetId);
      });
    });
  }

  function scrollToAnchor(anchorId) {
    const targetElem = document.getElementById(anchorId);
    if (targetElem) {
      targetElem.scrollIntoView({ behavior: "smooth" });
    }
  }

  // Handle direct deep-links (e.g. shared URL with #sec-3-1) by loading
  // whatever sections are required, then scrolling to the anchor.
  async function handleInitialHash() {
    if (!window.location.hash) return;
    const anchorId = window.location.hash.slice(1);
    if (!anchorId) return;
    const tocEntry = tocItems.find((t) => t.id === anchorId);
    const parentId = tocEntry ? tocEntry.section_id || tocEntry.id : anchorId;
    await ensureSectionLoaded(parentId);
    setTimeout(() => scrollToAnchor(anchorId), 150);
  }

  if (window.location.hash) {
    handleInitialHash();
  } else {
    resumeSavedScrollPosition();
  }

  // 6. Bookmarks Management
  let bookBookmarks = window.BOOK_BOOKMARKS || [];

  if (btnAddBookmark) {
    btnAddBookmark.addEventListener("click", () => {
      const scrollPos = window.scrollY;
      const totalHeight =
        document.documentElement.scrollHeight - window.innerHeight;
      const percentage = Math.round((scrollPos / totalHeight) * 100) || 0;

      const title = `نشانک در ${percentage}% کتاب`;
      const bookmarkId = "bm_" + Date.now();

      const newBookmark = {
        id: bookmarkId,
        title: title,
        scroll_percentage: percentage,
        scroll_y: scrollPos,
        created_at: new Date().toLocaleDateString("fa-IR"),
      };

      fetch(`/api/books/${bookId}/bookmarks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(newBookmark),
      })
        .then((res) => res.json())
        .then((data) => {
          if (data.success) {
            bookBookmarks.push(newBookmark);
            alert(`نشانک (${percentage}%) با موفقیت ذخیره شد.`);
          }
        })
        .catch((err) => console.error("Error saving bookmark:", err));
    });
  }

  function renderBookmarks() {
    if (!drawerContentArea) return;
    if (bookBookmarks.length === 0) {
      drawerContentArea.innerHTML =
        '<p class="text-muted" style="text-align:center;">هیچ نشانکی برای این کتاب ثبت نشده است.</p>';
      return;
    }

    let html = '<ul class="bookmark-list">';
    bookBookmarks.forEach((bm) => {
      html += `
        <li class="bookmark-item" data-scroll-y="${bm.scroll_y || 0}">
          <div class="bookmark-info">
            <div class="bookmark-title">📌 ${bm.title}</div>
            <div class="bookmark-date">${bm.created_at || ""}</div>
          </div>
          <button class="icon-btn btn-delete-bm" data-bm-id="${bm.id}" title="حذف نشانک">❌</button>
        </li>
      `;
    });
    html += "</ul>";

    drawerContentArea.innerHTML = html;

    drawerContentArea.querySelectorAll(".bookmark-item").forEach((el) => {
      el.addEventListener("click", async (e) => {
        if (e.target.classList.contains("btn-delete-bm")) return;
        const scrollY = parseInt(el.getAttribute("data-scroll-y")) || 0;
        closeDrawer();
        await ensureLoadedUpToScrollY(scrollY);
        window.scrollTo({ top: scrollY, behavior: "smooth" });
      });
    });

    drawerContentArea.querySelectorAll(".btn-delete-bm").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const bmId = btn.getAttribute("data-bm-id");
        fetch(`/api/books/${bookId}/bookmarks/${bmId}`, { method: "DELETE" })
          .then((res) => res.json())
          .then((res) => {
            if (res.success) {
              bookBookmarks = bookBookmarks.filter((b) => b.id !== bmId);
              renderBookmarks();
            }
          });
      });
    });
  }

  // 7. Drawer Toggle & Tabs
  let activeTab = "toc";

  if (btnToggleDrawer) {
    btnToggleDrawer.addEventListener("click", openDrawer);
  }

  if (btnCloseDrawer) {
    btnCloseDrawer.addEventListener("click", closeDrawer);
  }

  if (drawerOverlay) {
    drawerOverlay.addEventListener("click", (e) => {
      if (e.target === drawerOverlay) closeDrawer();
    });
  }

  function openDrawer() {
    if (drawerOverlay) drawerOverlay.classList.add("active");
    switchTab(activeTab);
  }

  function closeDrawer() {
    if (drawerOverlay) drawerOverlay.classList.remove("active");
  }

  if (drawerTabToc && drawerTabBookmarks) {
    drawerTabToc.addEventListener("click", () => switchTab("toc"));
    drawerTabBookmarks.addEventListener("click", () => switchTab("bookmarks"));
  }

  function switchTab(tab) {
    activeTab = tab;
    if (tab === "toc") {
      drawerTabToc.classList.add("active");
      drawerTabBookmarks.classList.remove("active");
      renderTOC();
    } else {
      drawerTabBookmarks.classList.add("active");
      drawerTabToc.classList.remove("active");
      renderBookmarks();
    }
  }
});
