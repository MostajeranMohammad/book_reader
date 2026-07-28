document.addEventListener('DOMContentLoaded', () => {
  const bookArticle = document.getElementById('readerContent');
  const scrollProgressBar = document.getElementById('scrollProgressBar');
  const bookId = document.body.getAttribute('data-book-id');

  // Controls elements
  const btnFontIncrease = document.getElementById('btnFontIncrease');
  const btnFontDecrease = document.getElementById('btnFontDecrease');
  const fontSelect = document.getElementById('fontSelect');
  const themeSelect = document.getElementById('themeSelect');
  const btnAddBookmark = document.getElementById('btnAddBookmark');
  const btnToggleDrawer = document.getElementById('btnToggleDrawer');
  const drawerOverlay = document.getElementById('drawerOverlay');
  const btnCloseDrawer = document.getElementById('btnCloseDrawer');
  const drawerTabToc = document.getElementById('tabToc');
  const drawerTabBookmarks = document.getElementById('tabBookmarks');
  const drawerContentArea = document.getElementById('drawerContentArea');

  let currentFontSize = parseInt(localStorage.getItem('reader_font_size')) || 18;

  // 1. Theme Setup
  const savedTheme = localStorage.getItem('reader_theme') || 'light';
  applyTheme(savedTheme);
  if (themeSelect) {
    themeSelect.value = savedTheme;
    themeSelect.addEventListener('change', (e) => {
      applyTheme(e.target.value);
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('reader_theme', theme);
  }

  // 2. Font Controls Setup
  const savedFontFamily = localStorage.getItem('reader_font_family') || 'font-vazir';
  applyFontFamily(savedFontFamily);
  if (fontSelect) {
    fontSelect.value = savedFontFamily;
    fontSelect.addEventListener('change', (e) => {
      applyFontFamily(e.target.value);
    });
  }

  function applyFontFamily(fontClass) {
    const targetElem = bookArticle || document.querySelector('.reader-wrapper') || document.body;
    if (!targetElem) return;
    targetElem.classList.remove('font-vazir', 'font-iransans', 'font-system');
    targetElem.classList.add(fontClass);
    localStorage.setItem('reader_font_family', fontClass);
  }

  applyFontSize(currentFontSize);

  if (btnFontIncrease) {
    btnFontIncrease.addEventListener('click', () => {
      if (currentFontSize < 32) {
        currentFontSize += 2;
        applyFontSize(currentFontSize);
      }
    });
  }

  if (btnFontDecrease) {
    btnFontDecrease.addEventListener('click', () => {
      if (currentFontSize > 12) {
        currentFontSize -= 2;
        applyFontSize(currentFontSize);
      }
    });
  }

  function applyFontSize(size) {
    const targetElem = bookArticle || document.querySelector('.reader-wrapper') || document.body;
    if (!targetElem) return;
    targetElem.style.fontSize = `${size}px`;
    targetElem.style.setProperty('--reader-font-size', `${size}px`);
    localStorage.setItem('reader_font_size', size);
  }

  // 3. Scroll Progress Bar & Auto-save Reading Position
  let scrollSaveTimeout;
  window.addEventListener('scroll', () => {
    const totalHeight = document.documentElement.scrollHeight - window.innerHeight;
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

  // Auto-resume reading position on load if saved
  if (bookId) {
    const savedScrollPos = localStorage.getItem(`reader_last_scroll_${bookId}`);
    if (savedScrollPos) {
      const scrollY = parseInt(savedScrollPos, 10);
      if (scrollY > 50) {
        setTimeout(() => {
          window.scrollTo({ top: scrollY, behavior: 'smooth' });
        }, 300);
      }
    }
  }


  // 4. Generate Table of Contents (TOC) dynamically
  let tocItems = [];
  if (bookArticle) {
    const headings = bookArticle.querySelectorAll('h1, h2, h3');
    headings.forEach((h, index) => {
      const headingId = `heading-${index}`;
      h.setAttribute('id', headingId);
      tocItems.push({
        id: headingId,
        text: h.textContent.trim(),
        level: h.tagName.toLowerCase()
      });
    });
  }

  function renderTOC() {
    if (!drawerContentArea) return;
    if (tocItems.length === 0) {
      drawerContentArea.innerHTML = '<p class="text-muted" style="text-align:center;">سرفصلی برای این کتاب وجود ندارد.</p>';
      return;
    }

    let html = '<ul class="toc-list">';
    tocItems.forEach(item => {
      html += `
        <li class="toc-item ${item.level}" data-target-id="${item.id}">
          ${item.text}
        </li>
      `;
    });
    html += '</ul>';

    drawerContentArea.innerHTML = html;

    drawerContentArea.querySelectorAll('.toc-item').forEach(el => {
      el.addEventListener('click', () => {
        const targetId = el.getAttribute('data-target-id');
        const targetElem = document.getElementById(targetId);
        if (targetElem) {
          closeDrawer();
          targetElem.scrollIntoView({ behavior: 'smooth' });
        }
      });
    });
  }

  // 5. Bookmarks Management
  let bookBookmarks = window.BOOK_BOOKMARKS || [];

  if (btnAddBookmark) {
    btnAddBookmark.addEventListener('click', () => {
      const scrollPos = window.scrollY;
      const totalHeight = document.documentElement.scrollHeight - window.innerHeight;
      const percentage = Math.round((scrollPos / totalHeight) * 100) || 0;

      // Find closest heading or preview text
      let title = `نشانک در ${percentage}% کتاب`;
      const bookmarkId = 'bm_' + Date.now();

      const newBookmark = {
        id: bookmarkId,
        title: title,
        scroll_percentage: percentage,
        scroll_y: scrollPos,
        created_at: new Date().toLocaleDateString('fa-IR')
      };

      fetch(`/api/books/${bookId}/bookmarks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newBookmark)
      })
      .then(res => res.json())
      .then(data => {
        if (data.success) {
          bookBookmarks.push(newBookmark);
          alert(`نشانک (${percentage}%) با موفقیت ذخیره شد.`);
        }
      })
      .catch(err => console.error('Error saving bookmark:', err));
    });
  }

  function renderBookmarks() {
    if (!drawerContentArea) return;
    if (bookBookmarks.length === 0) {
      drawerContentArea.innerHTML = '<p class="text-muted" style="text-align:center;">هیچ نشانکی برای این کتاب ثبت نشده است.</p>';
      return;
    }

    let html = '<ul class="bookmark-list">';
    bookBookmarks.forEach(bm => {
      html += `
        <li class="bookmark-item" data-scroll-y="${bm.scroll_y || 0}">
          <div class="bookmark-info">
            <div class="bookmark-title">📌 ${bm.title}</div>
            <div class="bookmark-date">${bm.created_at || ''}</div>
          </div>
          <button class="icon-btn btn-delete-bm" data-bm-id="${bm.id}" title="حذف نشانک">❌</button>
        </li>
      `;
    });
    html += '</ul>';

    drawerContentArea.innerHTML = html;

    drawerContentArea.querySelectorAll('.bookmark-item').forEach(el => {
      el.addEventListener('click', (e) => {
        if (e.target.classList.contains('btn-delete-bm')) return;
        const scrollY = parseInt(el.getAttribute('data-scroll-y')) || 0;
        closeDrawer();
        window.scrollTo({ top: scrollY, behavior: 'smooth' });
      });
    });

    drawerContentArea.querySelectorAll('.btn-delete-bm').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const bmId = btn.getAttribute('data-bm-id');
        fetch(`/api/books/${bookId}/bookmarks/${bmId}`, { method: 'DELETE' })
          .then(res => res.json())
          .then(res => {
            if (res.success) {
              bookBookmarks = bookBookmarks.filter(b => b.id !== bmId);
              renderBookmarks();
            }
          });
      });
    });
  }

  // 6. Drawer Toggle & Tabs
  let activeTab = 'toc';

  if (btnToggleDrawer) {
    btnToggleDrawer.addEventListener('click', openDrawer);
  }

  if (btnCloseDrawer) {
    btnCloseDrawer.addEventListener('click', closeDrawer);
  }

  if (drawerOverlay) {
    drawerOverlay.addEventListener('click', (e) => {
      if (e.target === drawerOverlay) closeDrawer();
    });
  }

  function openDrawer() {
    if (drawerOverlay) drawerOverlay.classList.add('active');
    switchTab('toc');
  }

  function closeDrawer() {
    if (drawerOverlay) drawerOverlay.classList.remove('active');
  }

  if (drawerTabToc && drawerTabBookmarks) {
    drawerTabToc.addEventListener('click', () => switchTab('toc'));
    drawerTabBookmarks.addEventListener('click', () => switchTab('bookmarks'));
  }

  function switchTab(tab) {
    activeTab = tab;
    if (tab === 'toc') {
      drawerTabToc.classList.add('active');
      drawerTabBookmarks.classList.remove('active');
      renderTOC();
    } else {
      drawerTabBookmarks.classList.add('active');
      drawerTabToc.classList.remove('active');
      renderBookmarks();
    }
  }
});
