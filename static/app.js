(() => {
  const TOKEN_KEY = "ocr_onprem_token";

  // Auth & Navigation
  const loginOverlay = document.getElementById("loginOverlay");
  const loginForm = document.getElementById("loginForm");
  const loginUsername = document.getElementById("loginUsername");
  const loginPassword = document.getElementById("loginPassword");
  const loginError = document.getElementById("loginError");
  const logoutBtn = document.getElementById("logoutBtn");
  const adminCmsLink = document.getElementById("adminCmsLink");
  const userLabel = document.getElementById("userLabel");
  const engineStatus = document.getElementById("engineStatus");
  const dbStatus = document.getElementById("dbStatus");

  // OCR Controls
  const modeBtns = document.querySelectorAll(".mode-btn");
  const dropZone = document.getElementById("dropZone");
  const fileInput = document.getElementById("fileInput");
  const dropTitle = document.getElementById("dropTitle");
  const dropHint = document.getElementById("dropHint");
  const selectedFileBadge = document.getElementById("selectedFileBadge");
  const batchNameWrap = document.getElementById("batchNameWrap");
  const batchNameInput = document.getElementById("batchNameInput");
  const engineGroup = document.getElementById("engineGroup");
  const tesseractChip = document.getElementById("tesseractChip");
  const tesseractChipDesc = document.getElementById("tesseractChipDesc");
  const hybridChip = document.getElementById("hybridChip");
  const hybridChipDesc = document.getElementById("hybridChipDesc");
  const docTypeGroup = document.getElementById("docTypeGroup");
  const processBtn = document.getElementById("processBtn");
  const processSpinner = document.getElementById("processSpinner");
  const processBtnText = document.getElementById("processBtnText");
  const errorBox = document.getElementById("errorBox");
  const successBox = document.getElementById("successBox");

  const optContrast = document.getElementById("optContrast");
  const optDeskew = document.getElementById("optDeskew");
  const optDenoise = document.getElementById("optDenoise");
  const optGrayscale = document.getElementById("optGrayscale");
  const optSpellcheckId = document.getElementById("optSpellcheckId");
  const templateSelect = document.getElementById("templateSelect");

  // Result UI
  const emptyState = document.getElementById("emptyState");
  const resultsContainer = document.getElementById("resultsContainer");
  const batchResultsContainer = document.getElementById("batchResultsContainer");
  const batchSummaryBanner = document.getElementById("batchSummaryBanner");
  const batchTableBody = document.getElementById("batchTableBody");
  const metricsBar = document.getElementById("metricsBar");
  const metricPages = document.getElementById("metricPages");
  const metricBlocks = document.getElementById("metricBlocks");
  const metricConf = document.getElementById("metricConf");
  const metricTime = document.getElementById("metricTime");
  const exportActions = document.getElementById("exportActions");
  const batchExportActions = document.getElementById("batchExportActions");
  const saveCorrectionBtn = document.getElementById("saveCorrectionBtn");

  const pageNav = document.getElementById("pageNav");
  const prevPageBtn = document.getElementById("prevPageBtn");
  const nextPageBtn = document.getElementById("nextPageBtn");
  const pageIndicator = document.getElementById("pageIndicator");

  const previewCanvas = document.getElementById("previewCanvas");
  const canvasTooltip = document.getElementById("canvasTooltip");
  const toggleBoxes = document.getElementById("toggleBoxes");
  const mainCanvasWrap = document.getElementById("mainCanvasWrap");
  const mainZoomLabel = document.getElementById("mainZoomLabel");
  const structuredCanvas = document.getElementById("structuredCanvas");
  const structuredTooltip = document.getElementById("structuredTooltip");
  const toggleStructuredBoxes = document.getElementById("toggleStructuredBoxes");
  const structuredCanvasWrap = document.getElementById("structuredCanvasWrap");
  const structuredZoomLabel = document.getElementById("structuredZoomLabel");
  const structuredLinesList = document.getElementById("structuredLinesList");
  const copyToast = document.getElementById("copyToast");
  const globalToast = document.getElementById("globalToast");
  const toggleFocusBtn = document.getElementById("toggleFocusBtn");
  const ocrMainView = document.getElementById("view-ocr");
  const ocrTextArea = document.getElementById("ocrTextArea");
  const charCount = document.getElementById("charCount");
  const structuredContent = document.getElementById("structuredContent");
  const jsonPreview = document.getElementById("jsonPreview");

  // History & Edit Modal
  const historySearch = document.getElementById("historySearch");
  const historyDocType = document.getElementById("historyDocType");
  const refreshHistoryBtn = document.getElementById("refreshHistoryBtn");
  const historyTableBody = document.getElementById("historyTableBody");
  const editModal = document.getElementById("editModal");
  const editModalTitle = document.getElementById("editModalTitle");
  const editModalMeta = document.getElementById("editModalMeta");
  const editFullText = document.getElementById("editFullText");
  const editStructuredJson = document.getElementById("editStructuredJson");
  const editModalMsg = document.getElementById("editModalMsg");
  const editModalErr = document.getElementById("editModalErr");
  const closeEditModal = document.getElementById("closeEditModal");
  const saveModalBtn = document.getElementById("saveModalBtn");

  // API Keys, Audit, Learning Center & Templates
  const newKeyName = document.getElementById("newKeyName");
  const createKeyBtn = document.getElementById("createKeyBtn");
  const newKeyAlert = document.getElementById("newKeyAlert");
  const apiKeysTableBody = document.getElementById("apiKeysTableBody");
  const refreshAuditBtn = document.getElementById("refreshAuditBtn");
  const auditTableBody = document.getElementById("auditTableBody");

  const learningStatusFilter = document.getElementById("learningStatusFilter");
  const refreshLearningBtn = document.getElementById("refreshLearningBtn");
  const learningTableBody = document.getElementById("learningTableBody");
  const addLearningBtn = document.getElementById("addLearningBtn");
  const learningMsg = document.getElementById("learningMsg");
  const learningPreviewModal = document.getElementById("learningPreviewModal");
  const closeLearnPrevModal = document.getElementById("closeLearnPrevModal");
  const learnPrevTitle = document.getElementById("learnPrevTitle");
  const learnPrevMeta = document.getElementById("learnPrevMeta");
  const learnPrevImg = document.getElementById("learnPrevImg");
  const learnPrevNoImg = document.getElementById("learnPrevNoImg");
  const learnPrevRaw = document.getElementById("learnPrevRaw");
  const learnPrevCorr = document.getElementById("learnPrevCorr");
  const learnPrevContext = document.getElementById("learnPrevContext");
  const learnPrevStatusBadge = document.getElementById("learnPrevStatusBadge");
  const learnPrevApproveBtn = document.getElementById("learnPrevApproveBtn");
  const learnPrevRejectBtn = document.getElementById("learnPrevRejectBtn");
  let learningRulesCache = [];
  let previewingRuleId = null;

  const tplSampleInput = document.getElementById("tplSampleInput");
  const tplNameInput = document.getElementById("tplNameInput");
  const tplKeywordsInput = document.getElementById("tplKeywordsInput");
  const tplFieldsList = document.getElementById("tplFieldsList");
  const tplFieldCount = document.getElementById("tplFieldCount");
  const tplCanvas = document.getElementById("tplCanvas");
  const clearTplBoxesBtn = document.getElementById("clearTplBoxesBtn");
  const saveTplBtn = document.getElementById("saveTplBtn");
  const tplMsg = document.getElementById("tplMsg");
  const tplErr = document.getElementById("tplErr");
  const templatesTableBody = document.getElementById("templatesTableBody");

  // State
  let maxFileSizeMb = 100;
  let uploadMode = "single"; // single | batch
  let selectedFiles = [];
  let selectedEngine = "hybrid";
  let selectedDocType = "general";
  let lastResult = null;
  let lastBatchId = null;
  let currentPageIndex = 0;
  let currentImageObj = null;
  let editingDocId = null;

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(url, { ...options, headers });
    if (res.status === 401) {
      localStorage.removeItem(TOKEN_KEY);
      loginOverlay.classList.remove("hidden");
      throw new Error("Sesi berakhir, silakan login kembali.");
    }
    return res;
  }

  function applyUserPermissionsUI(perms) {
    if (!perms) return;
    const batchModeBtn = document.querySelector('.mode-btn[data-mode="batch"]');
    if (batchModeBtn) batchModeBtn.classList.toggle("hidden", perms.can_ocr_batch === false);
    if (hybridChip && perms.can_use_hybrid === false) {
      hybridChip.disabled = true;
      hybridChip.classList.remove("active");
      hybridChipDesc.textContent = "Tidak diizinkan untuk akun ini";
      if (selectedEngine === "hybrid") {
        selectedEngine = "paddleocr";
        document.querySelector('.engine-chip[data-engine="paddleocr"]')?.classList.add("active");
      }
    }
    if (saveCorrectionBtn && perms.can_edit_result === false) {
      saveCorrectionBtn.classList.add("hidden");
    }
    ["exportTxtBtn", "exportJsonBtn", "exportXlsxBtn", "exportBatchXlsxBtn", "exportBatchJsonBtn"].forEach((id) => {
      const el = document.getElementById(id);
      if (el && perms.can_export === false) el.classList.add("hidden");
    });
  }

  // Health & Auth bootstrap (isolate /api/health so auth/401 errors NEVER falsely show 'Server tidak terhubung')
  async function initApp() {
    let data = null;
    try {
      const res = await fetch("/api/health");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
      if (data.max_file_size_mb) {
        maxFileSizeMb = data.max_file_size_mb;
        if (uploadMode === "single") {
          dropHint.textContent = `JPG, PNG, WEBP, TIFF, PDF • maks ${maxFileSizeMb} MB`;
        }
      }
      const availCount = (data.engines || []).filter((e) => e.available).length;
      engineStatus.textContent = availCount > 1
        ? `Siap • PaddleOCR + Tesseract`
        : `Siap • ${data.engine}`;
      engineStatus.className = "status-pill status-ready";

      const tess = (data.engines || []).find((e) => e.key === "tesseract");
      if (tess) {
        if (tess.available) {
          tesseractChip.disabled = false;
          tesseractChipDesc.textContent = tess.name.replace("Tesseract OCR ", "v");
        } else {
          tesseractChip.disabled = true;
          tesseractChipDesc.textContent = "Belum terpasang";
        }
      }
      const hyb = (data.engines || []).find((e) => e.key === "hybrid");
      if (hyb && !hyb.available) {
        hybridChip.disabled = true;
        hybridChipDesc.textContent = "Membutuhkan Tesseract OCR terpasang";
      }
      const doctrChip = document.getElementById("doctrChip");
      const doctrDesc = document.getElementById("doctrChipDesc");
      const doctr = (data.engines || []).find((e) => e.key === "doctr");
      if (doctrChip && doctr) {
        doctrChip.disabled = !doctr.available;
        if (doctrDesc) doctrDesc.textContent = doctr.available ? "Mindee ONNX CPU (lokal)" : "Belum terpasang";
      }
      const suryaChip = document.getElementById("suryaChip");
      const suryaDesc = document.getElementById("suryaChipDesc");
      const surya = (data.engines || []).find((e) => e.key === "surya");
      if (suryaChip && surya) {
        suryaChip.disabled = !surya.available;
        if (suryaDesc) suryaDesc.textContent = surya.available ? "VLM Lokal (ideal GPU)" : "Belum terpasang";
      }
      const lvChip = document.getElementById("localVisionChip");
      const lvDesc = document.getElementById("localVisionChipDesc");
      if (lvChip) {
        lvChip.disabled = !data.local_vision_ready;
        if (lvDesc) {
          lvDesc.textContent = data.local_vision_ready
            ? `Model ${data.local_vision_model || "qwen2.5vl:3b"} • Seperti Gemini 100% lokal (auto-unload RAM)`
            : `Model ${data.local_vision_model || "qwen2.5vl:3b"} sedang disiapkan / belum terunduh`;
        }
      }
      const gemChip = document.getElementById("geminiChip");
      const gemDesc = document.getElementById("geminiChipDesc");
      if (gemChip) {
        if (data.gemini_ready) {
          gemChip.classList.remove("hidden");
          gemChip.disabled = false;
          if (gemDesc) gemDesc.textContent = `Model ${data.gemini_model || "gemini-2.5-flash"} • Tulisan tangan & layout rumit`;
        } else {
          gemChip.classList.add("hidden");
        }
      }
      if (data.database && data.database.connected) {
        dbStatus.textContent = `DB: ${data.database.info}`;
        dbStatus.className = "status-pill status-ready";
      } else {
        dbStatus.textContent = "DB Terputus";
        dbStatus.className = "status-pill status-error";
      }
    } catch {
      engineStatus.textContent = "Server tidak terhubung";
      engineStatus.className = "status-pill status-error";
      return;
    }

    // Separate Auth & Dynamic Metadata Bootstrap
    try {
      if (data.auth_required) {
        const token = getToken();
        if (!token) {
          window.location.replace("/login?next=/user");
          return;
        }
        const meRes = await apiFetch("/api/auth/me");
        if (meRes.ok) {
          const me = await meRes.json();
          window._currentAuthUser = me;
          userLabel.textContent = me.actor;
          logoutBtn.classList.remove("hidden");
          if (adminCmsLink) adminCmsLink.classList.toggle("hidden", me.role !== "admin");
          applyUserPermissionsUI(me.permissions);
          loginOverlay.classList.add("hidden");
          loadDynamicClasses();
          loadTemplateDropdown();
        }
      } else {
        loadDynamicClasses();
        loadTemplateDropdown();
      }
    } catch {
      // Session expired handled cleanly by apiFetch() without corrupting health indicator
    }
  }
  initApp();

  // Login / Logout
  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    loginError.classList.add("hidden");
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: loginUsername.value.trim(),
          password: loginPassword.value,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Login gagal");
      localStorage.setItem(TOKEN_KEY, data.access_token);
      userLabel.textContent = data.user.username;
      logoutBtn.classList.remove("hidden");
      if (adminCmsLink) adminCmsLink.classList.toggle("hidden", data.user.role !== "admin");
      applyUserPermissionsUI(data.user.permissions);
      loginOverlay.classList.add("hidden");
      loginPassword.value = "";
      loadDynamicClasses();
      loadTemplateDropdown();
    } catch (err) {
      loginError.textContent = err.message;
      loginError.classList.remove("hidden");
    }
  });

  logoutBtn.addEventListener("click", async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } catch {}
    localStorage.removeItem(TOKEN_KEY);
    window.location.replace("/login?logged_out=1");
  });

  // Top Navigation (User Portal is single-workspace; Admin CMS lives at /admin)
  const mainNavEl = document.getElementById("mainNav");
  if (mainNavEl) {
    mainNavEl.addEventListener("click", (e) => {
      const btn = e.target.closest(".nav-btn");
      if (!btn) return;
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".view-section").forEach((v) => v.classList.add("hidden"));
      btn.classList.add("active");
      document.getElementById(`view-${btn.dataset.view}`).classList.remove("hidden");
    });
  }

  // Single vs Batch Mode
  modeBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      modeBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      uploadMode = btn.dataset.mode;
      selectedFiles = [];
      selectedFileBadge.classList.add("hidden");
      renderBatchQueuePreview();
      if (typeof updateSinglePreOcrControls === "function") updateSinglePreOcrControls();
      if (typeof batchWorkspaceBar !== "undefined" && batchWorkspaceBar) batchWorkspaceBar.classList.add("hidden");
      processBtn.disabled = true;
      fileInput.value = "";
      if (uploadMode === "batch") {
        fileInput.setAttribute("multiple", "multiple");
        dropTitle.textContent = "Tarik & lepas BANYAK file sekaligus";
        dropHint.textContent = "Pilih puluhan JPG, PNG, PDF sekaligus dalam satu antrean";
        batchNameWrap.classList.remove("hidden");
        processBtnText.textContent = "Proses Batch OCR";
      } else {
        fileInput.removeAttribute("multiple");
        dropTitle.textContent = "Tarik & lepas file di sini";
        dropHint.textContent = `JPG, PNG, WEBP, TIFF, PDF • maks ${maxFileSizeMb} MB`;
        batchNameWrap.classList.add("hidden");
        processBtnText.textContent = "Proses OCR";
      }
    });
  });

  // Engine selector
  engineGroup.addEventListener("click", (e) => {
    const chip = e.target.closest(".doc-chip");
    if (!chip || chip.disabled) return;
    engineGroup.querySelectorAll(".doc-chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    selectedEngine = chip.dataset.engine;
  });

  // Preprocessing & Smart Presets
  const optAutoOrient = document.getElementById("optAutoOrient");
  const optAutoCrop = document.getElementById("optAutoCrop");
  const optRemoveShadow = document.getElementById("optRemoveShadow");
  const optSharpen = document.getElementById("optSharpen");
  const optBinarize = document.getElementById("optBinarize");
  const optRemoveLines = document.getElementById("optRemoveLines");
  const preprocActiveCount = document.getElementById("preprocActiveCount");
  const preprocPresetBar = document.getElementById("preprocPresetBar");

  const allPreprocChecks = [
    optAutoOrient, optDeskew, optAutoCrop, optRemoveShadow,
    optContrast, optSharpen, optDenoise, optBinarize,
    optRemoveLines, optGrayscale, optSpellcheckId,
  ].filter(Boolean);

  function updatePreprocCount() {
    if (!preprocActiveCount) return;
    const count = allPreprocChecks.filter((cb) => cb.checked).length;
    preprocActiveCount.textContent = `${count} aktif`;
  }
  allPreprocChecks.forEach((cb) => cb.addEventListener("change", () => {
    if (preprocPresetBar) preprocPresetBar.querySelectorAll(".pp-pill").forEach((b) => b.classList.remove("active"));
    updatePreprocCount();
  }));

  const smartPreprocPresets = {
    standard: { autoOrient: true, deskew: false, autoCrop: false, removeShadow: false, contrast: true, sharpen: false, denoise: false, binarize: false, removeLines: false, grayscale: false, spell: false },
    phone_ktp: { autoOrient: true, deskew: true, autoCrop: true, removeShadow: true, contrast: true, sharpen: true, denoise: true, binarize: false, removeLines: false, grayscale: false, spell: false },
    faded_scan: { autoOrient: true, deskew: true, autoCrop: false, removeShadow: true, contrast: true, sharpen: true, denoise: false, binarize: true, removeLines: false, grayscale: false, spell: false },
    thermal: { autoOrient: true, deskew: true, autoCrop: true, removeShadow: true, contrast: true, sharpen: true, denoise: false, binarize: true, removeLines: false, grayscale: false, spell: false },
  };

  function applyPreprocPreset(presetKey) {
    const p = smartPreprocPresets[presetKey];
    if (!p) return;
    if (optAutoOrient) optAutoOrient.checked = p.autoOrient;
    optDeskew.checked = p.deskew;
    if (optAutoCrop) optAutoCrop.checked = p.autoCrop;
    if (optRemoveShadow) optRemoveShadow.checked = p.removeShadow;
    optContrast.checked = p.contrast;
    if (optSharpen) optSharpen.checked = p.sharpen;
    optDenoise.checked = p.denoise;
    if (optBinarize) optBinarize.checked = p.binarize;
    if (optRemoveLines) optRemoveLines.checked = p.removeLines;
    optGrayscale.checked = p.grayscale;
    optSpellcheckId.checked = p.spell;
    if (preprocPresetBar) {
      preprocPresetBar.querySelectorAll(".pp-pill").forEach((b) => b.classList.toggle("active", b.dataset.pp === presetKey));
    }
    updatePreprocCount();
  }

  if (preprocPresetBar) {
    preprocPresetBar.addEventListener("click", (e) => {
      const btn = e.target.closest(".pp-pill");
      if (!btn) return;
      applyPreprocPreset(btn.dataset.pp);
      showToast(`Preset preprocessing '${btn.textContent.trim()}' diterapkan!`, "info", 2000);
    });
  }
  updatePreprocCount();

  // Doc Type Presets
  const presetMap = {
    general: { contrast: true, deskew: false, denoise: false, grayscale: false },
    ktp: { contrast: true, deskew: true, denoise: true, grayscale: false },
    invoice: { contrast: true, deskew: true, denoise: false, grayscale: false },
    table: { contrast: true, deskew: true, denoise: false, grayscale: false },
    handwriting: { contrast: true, deskew: false, denoise: true, grayscale: false },
  };
  docTypeGroup.addEventListener("click", (e) => {
    const chip = e.target.closest(".doc-chip");
    if (!chip) return;
    docTypeGroup.querySelectorAll(".doc-chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    selectedDocType = chip.dataset.type;
    const p = presetMap[selectedDocType] || presetMap.general;
    optContrast.checked = p.contrast;
    optDeskew.checked = p.deskew;
    optDenoise.checked = p.denoise;
    optGrayscale.checked = p.grayscale;
    updatePreprocCount();
  });

  // File Selection, Pre-OCR Tools (PDF Page Range + Rotate/Crop) & Batch Thumbnail Queue
  const batchQueuePreview = document.getElementById("batchQueuePreview");
  const batchQueueCount = document.getElementById("batchQueueCount");
  const batchQueueList = document.getElementById("batchQueueList");
  const clearBatchQueueBtn = document.getElementById("clearBatchQueueBtn");
  const singlePreOcrBar = document.getElementById("singlePreOcrBar");
  const openPreOcrCropBtn = document.getElementById("openPreOcrCropBtn");
  const pdfPageRangeWrap = document.getElementById("pdfPageRangeWrap");
  const pdfPageRangeInput = document.getElementById("pdfPageRangeInput");
  const pdfTotalPagesBadge = document.getElementById("pdfTotalPagesBadge");
  const openPdfPickerBtn = document.getElementById("openPdfPickerBtn");
  const pdfPagePickerModal = document.getElementById("pdfPagePickerModal");
  const pdfPickerGrid = document.getElementById("pdfPickerGrid");
  const pdfPickerMeta = document.getElementById("pdfPickerMeta");
  const pdfPickerCountBadge = document.getElementById("pdfPickerCountBadge");
  const pdfPickerRangePreview = document.getElementById("pdfPickerRangePreview");
  const maskPiiPillWrap = document.getElementById("maskPiiPillWrap");
  const optMaskPiiExport = document.getElementById("optMaskPiiExport");
  let batchQueueObjectUrls = [];
  let pdfThumbsCache = { key: "", total: 0, thumbs: [] };
  let pdfSelectedPages = new Set();

  function pagesSetToRangeString(pagesSet, totalPages) {
    const arr = Array.from(pagesSet).filter((n) => n >= 1 && n <= totalPages).sort((a, b) => a - b);
    if (!arr.length || arr.length === totalPages) return "";
    const ranges = [];
    let s = arr[0], p = arr[0];
    for (let i = 1; i < arr.length; i++) {
      if (arr[i] === p + 1) { p = arr[i]; }
      else { ranges.push(s === p ? `${s}` : `${s}-${p}`); s = p = arr[i]; }
    }
    ranges.push(s === p ? `${s}` : `${s}-${p}`);
    return ranges.join(", ");
  }

  function rangeStringToPagesSet(str, totalPages) {
    const res = new Set();
    if (!str || !str.trim()) {
      for (let i = 1; i <= totalPages; i++) res.add(i);
      return res;
    }
    str.split(",").forEach((part) => {
      const t = part.trim();
      if (!t) return;
      if (t.includes("-")) {
        const [a, b] = t.split("-").map((x) => parseInt(x.trim(), 10));
        if (!Number.isNaN(a) && !Number.isNaN(b)) {
          const lo = Math.max(1, Math.min(a, b)), hi = Math.min(totalPages, Math.max(a, b));
          for (let i = lo; i <= hi; i++) res.add(i);
        }
      } else {
        const n = parseInt(t, 10);
        if (!Number.isNaN(n) && n >= 1 && n <= totalPages) res.add(n);
      }
    });
    return res;
  }

  function updatePdfPickerSummary() {
    const total = pdfThumbsCache.total || 0;
    const cnt = pdfSelectedPages.size;
    if (pdfPickerCountBadge) pdfPickerCountBadge.textContent = `${cnt} / ${total} halaman dipilih`;
    const rStr = pagesSetToRangeString(pdfSelectedPages, total);
    if (pdfPickerRangePreview) {
      pdfPickerRangePreview.textContent = cnt === 0
        ? "Belum ada halaman dipilih"
        : (rStr ? `Rentang terpilih: ${rStr}` : `Rentang: Semua halaman (1-${total})`);
    }
    pdfPickerGrid?.querySelectorAll(".pdf-thumb-card").forEach((c) => {
      c.classList.toggle("selected", pdfSelectedPages.has(Number(c.dataset.pdfPg)));
    });
  }

  async function loadPdfThumbnailsForFile(file, openModalAfter = false) {
    const key = `${file.name}::${file.size}`;
    if (pdfThumbsCache.key !== key) {
      if (pdfTotalPagesBadge) {
        pdfTotalPagesBadge.textContent = "Memeriksa...";
        pdfTotalPagesBadge.classList.remove("hidden");
      }
      const fd = new FormData();
      fd.append("file", file);
      fd.append("max_thumbs", "40");
      try {
        const res = await apiFetch("/api/ocr/pdf-thumbnails", { method: "POST", body: fd });
        if (!res.ok) throw new Error("Gagal membaca halaman PDF.");
        const d = await res.json();
        pdfThumbsCache = { key, total: d.total_pages || 0, thumbs: d.thumbnails || [] };
        if (pdfTotalPagesBadge) {
          pdfTotalPagesBadge.textContent = `${pdfThumbsCache.total} hal`;
          pdfTotalPagesBadge.classList.remove("hidden");
        }
      } catch (err) {
        if (pdfTotalPagesBadge) pdfTotalPagesBadge.classList.add("hidden");
        if (openModalAfter) showToast(err.message || "Gagal memuat preview halaman PDF.", "error");
        return;
      }
    }
    if (!openModalAfter) return;
    pdfSelectedPages = rangeStringToPagesSet(pdfPageRangeInput?.value || "", pdfThumbsCache.total);
    if (pdfPickerMeta) {
      pdfPickerMeta.textContent = `${file.name} • Total ${pdfThumbsCache.total} halaman. Klik kartu halaman untuk memilih / membatalkan.`;
    }
    if (pdfPickerGrid) {
      pdfPickerGrid.innerHTML = pdfThumbsCache.thumbs.map((t) => `
        <div class="pdf-thumb-card" data-pdf-pg="${t.page}">
          <button type="button" class="pdf-thumb-zoom" data-pdf-zoom="${t.page}" title="Perbesar / Baca Halaman ${t.page}">🔍</button>
          <span class="pdf-thumb-check">✓</span>
          <img src="data:image/jpeg;base64,${t.image_base64}" alt="Halaman ${t.page}" />
          <span class="pdf-thumb-badge">Halaman ${t.page}</span>
        </div>
      `).join("");
    }
    updatePdfPickerSummary();
    pdfPagePickerModal?.classList.remove("hidden");
  }

  // High-Res PDF Page Lightbox Popup
  const pdfPageZoomModal = document.getElementById("pdfPageZoomModal");
  const pdfZoomTitle = document.getElementById("pdfZoomTitle");
  const pdfZoomImg = document.getElementById("pdfZoomImg");
  const pdfZoomLoading = document.getElementById("pdfZoomLoading");
  const pdfZoomTogglePickBtn = document.getElementById("pdfZoomTogglePickBtn");
  const pdfZoomPrevBtn = document.getElementById("pdfZoomPrevBtn");
  const pdfZoomNextBtn = document.getElementById("pdfZoomNextBtn");
  let pdfZoomCurrentPage = 1;
  let pdfHiResCache = {};

  function updatePdfZoomPickBtn() {
    if (!pdfZoomTogglePickBtn) return;
    const isSel = pdfSelectedPages.has(pdfZoomCurrentPage);
    pdfZoomTogglePickBtn.textContent = isSel ? "✓ Halaman Dipilih (Klik untuk batal)" : "+ Pilih Halaman Ini";
    pdfZoomTogglePickBtn.className = `btn btn-sm ${isSel ? "btn-success" : "btn-outline"}`;
  }

  async function openPdfPageZoomPopup(pageNum) {
    if (!selectedFiles.length) return;
    const total = pdfThumbsCache.total || 1;
    pdfZoomCurrentPage = Math.max(1, Math.min(total, Number(pageNum) || 1));
    if (pdfZoomTitle) pdfZoomTitle.textContent = `Preview Halaman ${pdfZoomCurrentPage} / ${total}`;
    if (pdfZoomPrevBtn) pdfZoomPrevBtn.disabled = pdfZoomCurrentPage <= 1;
    if (pdfZoomNextBtn) pdfZoomNextBtn.disabled = pdfZoomCurrentPage >= total;
    updatePdfZoomPickBtn();

    pdfPageZoomModal?.classList.remove("hidden");
    const cKey = `${pdfThumbsCache.key}::${pdfZoomCurrentPage}`;
    if (pdfHiResCache[cKey]) {
      pdfZoomImg.src = `data:image/jpeg;base64,${pdfHiResCache[cKey]}`;
      pdfZoomImg.classList.remove("hidden");
      pdfZoomLoading?.classList.add("hidden");
      return;
    }
    pdfZoomImg?.classList.add("hidden");
    pdfZoomLoading?.classList.remove("hidden");
    const fd = new FormData();
    fd.append("file", selectedFiles[0]);
    fd.append("page_num", String(pdfZoomCurrentPage));
    try {
      const res = await apiFetch("/api/ocr/pdf-page-preview", { method: "POST", body: fd });
      const d = await res.json();
      if (res.ok && d.image_base64) {
        pdfHiResCache[cKey] = d.image_base64;
        pdfZoomImg.src = `data:image/jpeg;base64,${d.image_base64}`;
        pdfZoomImg.classList.remove("hidden");
        pdfZoomLoading?.classList.add("hidden");
      }
    } catch {
      if (pdfZoomLoading) pdfZoomLoading.textContent = "Gagal memuat preview halaman.";
    }
  }

  pdfZoomTogglePickBtn?.addEventListener("click", () => {
    if (pdfSelectedPages.has(pdfZoomCurrentPage)) pdfSelectedPages.delete(pdfZoomCurrentPage);
    else pdfSelectedPages.add(pdfZoomCurrentPage);
    updatePdfZoomPickBtn();
    updatePdfPickerSummary();
  });
  pdfZoomPrevBtn?.addEventListener("click", () => openPdfPageZoomPopup(pdfZoomCurrentPage - 1));
  pdfZoomNextBtn?.addEventListener("click", () => openPdfPageZoomPopup(pdfZoomCurrentPage + 1));
  document.getElementById("closePdfZoomModal")?.addEventListener("click", () => pdfPageZoomModal?.classList.add("hidden"));
  pdfZoomImg?.addEventListener("click", () => {
    const zoomed = pdfZoomImg.classList.toggle("zoomed");
    pdfZoomImg.style.width = zoomed ? "160%" : "100%";
  });

  openPdfPickerBtn?.addEventListener("click", () => {
    if (selectedFiles.length) loadPdfThumbnailsForFile(selectedFiles[0], true);
  });
  pdfPickerGrid?.addEventListener("click", (e) => {
    const zBtn = e.target.closest("[data-pdf-zoom]");
    if (zBtn) {
      e.stopPropagation();
      openPdfPageZoomPopup(Number(zBtn.dataset.pdfZoom));
      return;
    }
    const card = e.target.closest(".pdf-thumb-card");
    if (!card) return;
    const pg = Number(card.dataset.pdfPg);
    if (pdfSelectedPages.has(pg)) pdfSelectedPages.delete(pg);
    else pdfSelectedPages.add(pg);
    updatePdfPickerSummary();
  });
  document.getElementById("pdfPickAllBtn")?.addEventListener("click", () => {
    pdfSelectedPages = new Set(Array.from({ length: pdfThumbsCache.total }, (_, i) => i + 1));
    updatePdfPickerSummary();
  });
  document.getElementById("pdfPickNoneBtn")?.addEventListener("click", () => {
    pdfSelectedPages = new Set();
    updatePdfPickerSummary();
  });
  document.getElementById("pdfPickFirstBtn")?.addEventListener("click", () => {
    pdfSelectedPages = new Set(pdfThumbsCache.total ? [1] : []);
    updatePdfPickerSummary();
  });
  document.getElementById("pdfPickFirstLastBtn")?.addEventListener("click", () => {
    pdfSelectedPages = new Set(pdfThumbsCache.total ? [1, pdfThumbsCache.total] : []);
    updatePdfPickerSummary();
  });
  document.getElementById("closePdfPickerModal")?.addEventListener("click", () => pdfPagePickerModal?.classList.add("hidden"));
  document.getElementById("cancelPdfPickerBtn")?.addEventListener("click", () => pdfPagePickerModal?.classList.add("hidden"));
  document.getElementById("applyPdfPickerBtn")?.addEventListener("click", () => {
    if (!pdfSelectedPages.size) {
      showToast("Pilih minimal 1 halaman PDF.", "error");
      return;
    }
    const rStr = pagesSetToRangeString(pdfSelectedPages, pdfThumbsCache.total);
    if (pdfPageRangeInput) pdfPageRangeInput.value = rStr;
    pdfPagePickerModal?.classList.add("hidden");
    showToast(rStr ? `📄 Rentang halaman diatur ke: ${rStr}` : "📄 Semua halaman PDF dipilih.", "success", 2600);
  });

  function isMaskPiiEnabled() {
    return Boolean(optMaskPiiExport && optMaskPiiExport.checked);
  }
  optMaskPiiExport?.addEventListener("change", () => {
    maskPiiPillWrap?.classList.toggle("active", isMaskPiiEnabled());
    if (isMaskPiiEnabled()) {
      showToast("🛡️ Mode Sensor PII (UU PDP) aktif — NIK, NPWP, No. Rekening & Email akan disamarkan saat Export.", "info", 3200);
    }
  });

  function updateSinglePreOcrControls() {
    if (!singlePreOcrBar) return;
    if (uploadMode !== "single" || !selectedFiles.length) {
      singlePreOcrBar.classList.add("hidden");
      openPreOcrCropBtn?.classList.add("hidden");
      pdfPageRangeWrap?.classList.add("hidden");
      return;
    }
    const f = selectedFiles[0];
    const fnameLow = (f.name || "").toLowerCase();
    const isPdf = fnameLow.endsWith(".pdf") || f.type === "application/pdf";
    const isImg = (f.type || "").startsWith("image/") || /\.(png|jpe?g|webp|bmp)$/i.test(fnameLow);
    singlePreOcrBar.classList.toggle("hidden", !isPdf && !isImg);
    pdfPageRangeWrap?.classList.toggle("hidden", !isPdf);
    openPreOcrCropBtn?.classList.toggle("hidden", !isImg);
    if (isPdf) {
      if (pdfPageRangeInput) pdfPageRangeInput.value = "";
      loadPdfThumbnailsForFile(f, false);
    } else if (pdfTotalPagesBadge) {
      pdfTotalPagesBadge.classList.add("hidden");
    }
  }

  // Interactive Pre-OCR Rotate & Crop Canvas Modal
  const preOcrCropModal = document.getElementById("preOcrCropModal");
  const preOcrCanvas = document.getElementById("preOcrCanvas");
  const preOcrCropInfo = document.getElementById("preOcrCropInfo");
  let preOcrSrcImg = null;
  let preOcrRot = 0; // 0, 90, 180, 270
  let preOcrCropRect = null; // {x, y, w, h} in canvas pixels
  let preOcrDragStart = null;

  function renderPreOcrCanvas() {
    if (!preOcrCanvas || !preOcrSrcImg) return;
    const ctx = preOcrCanvas.getContext("2d");
    const rad = (preOcrRot * Math.PI) / 180;
    const swap = preOcrRot === 90 || preOcrRot === 270;
    const cw = swap ? preOcrSrcImg.height : preOcrSrcImg.width;
    const ch = swap ? preOcrSrcImg.width : preOcrSrcImg.height;
    preOcrCanvas.width = cw;
    preOcrCanvas.height = ch;

    ctx.save();
    ctx.clearRect(0, 0, cw, ch);
    ctx.translate(cw / 2, ch / 2);
    ctx.rotate(rad);
    ctx.drawImage(preOcrSrcImg, -preOcrSrcImg.width / 2, -preOcrSrcImg.height / 2);
    ctx.restore();

    if (preOcrCropRect && preOcrCropRect.w > 10 && preOcrCropRect.h > 10) {
      const { x, y, w, h } = preOcrCropRect;
      ctx.save();
      ctx.fillStyle = "rgba(15, 23, 42, 0.52)";
      ctx.fillRect(0, 0, cw, y);
      ctx.fillRect(0, y + h, cw, ch - (y + h));
      ctx.fillRect(0, y, x, h);
      ctx.fillRect(x + w, y, cw - (x + w), h);
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = Math.max(2, cw / 360);
      ctx.strokeRect(x, y, w, h);
      ctx.restore();
      if (preOcrCropInfo) preOcrCropInfo.textContent = `Area Crop: ${Math.round(w)} × ${Math.round(h)} px`;
    } else if (preOcrCropInfo) {
      preOcrCropInfo.textContent = `Ukuran: ${cw} × ${ch} px • Tarik mouse untuk crop (opsional)`;
    }
  }

  function canvasCoordsFromEvent(ev) {
    const r = preOcrCanvas.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(preOcrCanvas.width, ((ev.clientX - r.left) / r.width) * preOcrCanvas.width)),
      y: Math.max(0, Math.min(preOcrCanvas.height, ((ev.clientY - r.top) / r.height) * preOcrCanvas.height)),
    };
  }

  preOcrCanvas?.addEventListener("mousedown", (e) => {
    preOcrDragStart = canvasCoordsFromEvent(e);
    preOcrCropRect = { x: preOcrDragStart.x, y: preOcrDragStart.y, w: 0, h: 0 };
  });
  preOcrCanvas?.addEventListener("mousemove", (e) => {
    if (!preOcrDragStart) return;
    const pt = canvasCoordsFromEvent(e);
    preOcrCropRect = {
      x: Math.min(preOcrDragStart.x, pt.x),
      y: Math.min(preOcrDragStart.y, pt.y),
      w: Math.abs(pt.x - preOcrDragStart.x),
      h: Math.abs(pt.y - preOcrDragStart.y),
    };
    renderPreOcrCanvas();
  });
  window.addEventListener("mouseup", () => { preOcrDragStart = null; });

  openPreOcrCropBtn?.addEventListener("click", () => {
    if (!selectedFiles.length) return;
    const url = URL.createObjectURL(selectedFiles[0]);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      preOcrSrcImg = img;
      preOcrRot = 0;
      preOcrCropRect = null;
      preOcrCropModal?.classList.remove("hidden");
      renderPreOcrCanvas();
    };
    img.src = url;
  });

  document.getElementById("preOcrRotLeft")?.addEventListener("click", () => {
    preOcrRot = (preOcrRot + 270) % 360;
    preOcrCropRect = null;
    renderPreOcrCanvas();
  });
  document.getElementById("preOcrRotRight")?.addEventListener("click", () => {
    preOcrRot = (preOcrRot + 90) % 360;
    preOcrCropRect = null;
    renderPreOcrCanvas();
  });
  document.getElementById("preOcrResetCrop")?.addEventListener("click", () => {
    preOcrCropRect = null;
    renderPreOcrCanvas();
  });
  document.getElementById("closePreOcrModal")?.addEventListener("click", () => preOcrCropModal?.classList.add("hidden"));
  document.getElementById("cancelPreOcrBtn")?.addEventListener("click", () => preOcrCropModal?.classList.add("hidden"));
  document.getElementById("applyPreOcrBtn")?.addEventListener("click", () => {
    if (!preOcrSrcImg || !selectedFiles.length) return;
    // Render clean rotated image without crop overlay
    const fullCanvas = document.createElement("canvas");
    const swap = preOcrRot === 90 || preOcrRot === 270;
    fullCanvas.width = swap ? preOcrSrcImg.height : preOcrSrcImg.width;
    fullCanvas.height = swap ? preOcrSrcImg.width : preOcrSrcImg.height;
    const fctx = fullCanvas.getContext("2d");
    fctx.translate(fullCanvas.width / 2, fullCanvas.height / 2);
    fctx.rotate((preOcrRot * Math.PI) / 180);
    fctx.drawImage(preOcrSrcImg, -preOcrSrcImg.width / 2, -preOcrSrcImg.height / 2);

    let outCanvas = fullCanvas;
    if (preOcrCropRect && preOcrCropRect.w > 20 && preOcrCropRect.h > 20) {
      outCanvas = document.createElement("canvas");
      outCanvas.width = Math.round(preOcrCropRect.w);
      outCanvas.height = Math.round(preOcrCropRect.h);
      outCanvas.getContext("2d").drawImage(
        fullCanvas,
        Math.round(preOcrCropRect.x),
        Math.round(preOcrCropRect.y),
        outCanvas.width,
        outCanvas.height,
        0,
        0,
        outCanvas.width,
        outCanvas.height
      );
    }
    const origName = selectedFiles[0].name.replace(/\.[^.]+$/, "") + "_edited.png";
    outCanvas.toBlob((blob) => {
      if (!blob) return;
      selectedFiles[0] = new File([blob], origName, { type: "image/png" });
      updateSelectedBadge();
      preOcrCropModal?.classList.add("hidden");
      showToast("✂️ Perubahan putar/crop diterapkan! Klik Proses OCR untuk membaca.", "success", 3200);
    }, "image/png");
  });

  function renderBatchQueuePreview() {
    batchQueueObjectUrls.forEach((u) => URL.revokeObjectURL(u));
    batchQueueObjectUrls = [];
    if (!batchQueuePreview || !batchQueueList) return;
    if (uploadMode !== "batch" || !selectedFiles.length) {
      batchQueuePreview.classList.add("hidden");
      batchQueueList.innerHTML = "";
      return;
    }
    const totalKB = selectedFiles.reduce((a, f) => a + f.size, 0) / 1024;
    const totalStr = totalKB >= 1024 ? `${(totalKB / 1024).toFixed(2)} MB` : `${totalKB.toFixed(1)} KB`;
    if (batchQueueCount) batchQueueCount.textContent = `${selectedFiles.length} file siap diproses (${totalStr})`;
    batchQueueList.innerHTML = "";
    selectedFiles.forEach((f, idx) => {
      const row = document.createElement("div");
      row.className = "batch-queue-item";
      const isImg = (f.type || "").startsWith("image/") || /\.(png|jpe?g|webp|bmp|gif)$/i.test(f.name);
      let thumbHtml = `<div class="batch-q-thumb">PDF</div>`;
      if (isImg) {
        const u = URL.createObjectURL(f);
        batchQueueObjectUrls.push(u);
        thumbHtml = `<img class="batch-q-thumb" src="${u}" alt="" />`;
      }
      const sz = f.size >= 1024 * 1024 ? `${(f.size / (1024 * 1024)).toFixed(2)} MB` : `${(f.size / 1024).toFixed(1)} KB`;
      row.innerHTML = `
        ${thumbHtml}
        <div class="batch-q-info">
          <div class="batch-q-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</div>
          <div class="batch-q-size">${sz}</div>
        </div>
        <button type="button" class="batch-q-rm" data-bq-rm="${idx}" title="Hapus file ini dari antrean">✕</button>
      `;
      batchQueueList.appendChild(row);
    });
    batchQueuePreview.classList.remove("hidden");
  }

  function updateSelectedBadge() {
    if (!selectedFiles.length) {
      selectedFileBadge.classList.add("hidden");
      processBtn.disabled = true;
      renderBatchQueuePreview();
      updateSinglePreOcrControls();
      return;
    }
    if (selectedFiles.length === 1) {
      const f = selectedFiles[0];
      selectedFileBadge.textContent = `${f.name} (${(f.size / 1024).toFixed(1)} KB)`;
    } else {
      const totalKB = selectedFiles.reduce((a, f) => a + f.size, 0) / 1024;
      selectedFileBadge.textContent = `${selectedFiles.length} file dipilih (${totalKB.toFixed(1)} KB)`;
    }
    selectedFileBadge.classList.remove("hidden");
    processBtn.disabled = false;
    renderBatchQueuePreview();
    updateSinglePreOcrControls();
  }

  batchQueueList?.addEventListener("click", (e) => {
    const rm = e.target.closest("[data-bq-rm]");
    if (!rm) return;
    selectedFiles.splice(Number(rm.dataset.bqRm), 1);
    updateSelectedBadge();
  });
  clearBatchQueueBtn?.addEventListener("click", () => {
    selectedFiles = [];
    fileInput.value = "";
    updateSelectedBadge();
  });

  function setFiles(fileList) {
    if (!fileList || !fileList.length) return;
    if (uploadMode === "batch") {
      // Append newly dropped/picked files without duplicates by name+size
      const incoming = Array.from(fileList);
      const seen = new Set(selectedFiles.map((f) => `${f.name}::${f.size}`));
      incoming.forEach((f) => {
        const key = `${f.name}::${f.size}`;
        if (!seen.has(key)) {
          selectedFiles.push(f);
          seen.add(key);
        }
      });
    } else {
      selectedFiles = [fileList[0]];
    }
    updateSelectedBadge();
    hideMessages();
  }

  dropZone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => setFiles(fileInput.files));
  dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("dragover"); });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    setFiles(e.dataTransfer.files);
  });

  // Also allow drag-and-drop directly onto the big Welcome Empty State!
  if (emptyState) {
    emptyState.addEventListener("dragover", (e) => { e.preventDefault(); emptyState.classList.add("dragover"); });
    emptyState.addEventListener("dragleave", () => emptyState.classList.remove("dragover"));
    emptyState.addEventListener("drop", (e) => {
      e.preventDefault();
      emptyState.classList.remove("dragover");
      setFiles(e.dataTransfer.files);
    });
  }

  function showToast(msg, type = "success", duration = 3200) {
    if (!globalToast) return;
    globalToast.textContent = msg;
    globalToast.className = `global-toast toast-${type}`;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => globalToast.classList.add("hidden"), duration);
  }

  function hideMessages() {
    errorBox.classList.add("hidden");
    successBox.classList.add("hidden");
  }
  function showError(msg) {
    errorBox.textContent = msg;
    errorBox.classList.remove("hidden");
    showToast(msg, "error", 4500);
  }
  function showSuccess(msg) {
    successBox.textContent = msg;
    successBox.classList.remove("hidden");
    showToast(msg, "success", 3600);
  }

  // Real-Time OCR Progress Controller
  const ocrLoadingCard = document.getElementById("ocrLoadingCard");
  const loadingPercentText = document.getElementById("loadingPercentText");
  const loadingElapsedText = document.getElementById("loadingElapsedText");
  const loadingBarFill = document.getElementById("loadingBarFill");
  const loadingTitle = document.getElementById("loadingTitle");
  const loadingMessage = document.getElementById("loadingMessage");
  const loadingStepsList = document.getElementById("loadingStepsList");

  let progressPollTimer = null;
  let progressUiTimer = null;
  let progressActive = false;
  let progressDisplayPct = 0;
  let progressTargetPct = 4;
  let progressStartMs = 0;

  function renderLoadingVisual(pct, step, msg) {
    if (!progressActive) return;
    const clamped = Math.max(0, Math.min(100, Math.round(pct)));
    if (loadingPercentText) loadingPercentText.textContent = `${clamped}%`;
    if (loadingBarFill) loadingBarFill.style.width = `${Math.max(3, clamped)}%`;
    if (loadingMessage && msg) loadingMessage.textContent = msg;
    processBtnText.textContent = `⏳ Memproses ${clamped}%...`;
    if (loadingStepsList) {
      loadingStepsList.querySelectorAll(".lstep").forEach((el) => {
        const sNum = Number(el.dataset.lstep);
        const dot = el.querySelector(".lstep-dot");
        el.classList.remove("active", "done");
        if (sNum < step || clamped >= 100) {
          el.classList.add("done");
          if (dot) dot.textContent = "✓";
        } else if (sNum === step) {
          el.classList.add("active");
          if (dot) dot.textContent = String(sNum);
        } else {
          if (dot) dot.textContent = String(sNum);
        }
      });
    }
  }

  function startOcrProgressUI(jobId, titleText) {
    stopOcrProgressUI();
    progressActive = true;
    progressDisplayPct = 3;
    progressTargetPct = 8;
    progressStartMs = performance.now();
    if (loadingTitle) loadingTitle.textContent = titleText;
    emptyState.classList.add("hidden");
    resultsContainer.classList.add("hidden");
    batchResultsContainer.classList.add("hidden");
    if (ocrLoadingCard) ocrLoadingCard.classList.remove("hidden");
    renderLoadingVisual(3, 1, "Mengunggah dokumen ke server lokal...");

    // Smooth elapsed clock + gentle visual progress interpolation between real backend milestones
    progressUiTimer = setInterval(() => {
      if (!progressActive) return;
      const elapsedSec = ((performance.now() - progressStartMs) / 1000).toFixed(1);
      if (loadingElapsedText) loadingElapsedText.textContent = `${elapsedSec} dtk`;
      if (progressDisplayPct < progressTargetPct) {
        progressDisplayPct += Math.max(1, Math.ceil((progressTargetPct - progressDisplayPct) * 0.35));
      } else if (progressDisplayPct < 94) {
        // Gentle sub-step creep (capped well below 100% until backend confirms)
        progressDisplayPct = Math.min(94, progressDisplayPct + 0.35);
      }
      const rounded = Math.round(progressDisplayPct);
      if (loadingPercentText) loadingPercentText.textContent = `${rounded}%`;
      if (loadingBarFill) loadingBarFill.style.width = `${Math.max(3, rounded)}%`;
      processBtnText.textContent = `⏳ Memproses ${rounded}%...`;
    }, 250);

    // Poll real backend progress endpoint every 450ms (non-blocking thread!)
    progressPollTimer = setInterval(async () => {
      if (!progressActive) return;
      try {
        const pr = await apiFetch(`/api/ocr/progress/${encodeURIComponent(jobId)}`);
        if (!pr.ok || !progressActive) return;
        const pdata = await pr.json();
        if (!progressActive) return;
        if (typeof pdata.percent === "number") {
          progressTargetPct = Math.max(progressTargetPct, pdata.percent);
          if (pdata.percent > progressDisplayPct) progressDisplayPct = pdata.percent;
          renderLoadingVisual(progressDisplayPct, pdata.step || 1, pdata.message);
        }
      } catch {}
    }, 450);
  }

  function stopOcrProgressUI(hideCard = true) {
    progressActive = false;
    if (progressPollTimer) { clearInterval(progressPollTimer); progressPollTimer = null; }
    if (progressUiTimer) { clearInterval(progressUiTimer); progressUiTimer = null; }
    if (hideCard && ocrLoadingCard) ocrLoadingCard.classList.add("hidden");
  }

  // Process Single or Batch OCR
  processBtn.addEventListener("click", async () => {
    if (!selectedFiles.length) return;
    hideMessages();
    processBtn.disabled = true;
    processSpinner.classList.remove("hidden");

    const jobId = `job_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const optSplitBundle = document.getElementById("optSplitBundle");
    const isSplitBundle = Boolean(
      optSplitBundle && optSplitBundle.checked && uploadMode === "single" &&
      selectedFiles[0] && /\.pdf$/i.test(selectedFiles[0].name)
    );
    const loadLabel = isSplitBundle
      ? `📑 Memecah & Mengklasifikasi PDF Bundel "${selectedFiles[0].name}"...`
      : uploadMode === "batch"
        ? `Memproses Batch ${selectedFiles.length} Dokumen di CPU Lokal...`
        : `Memproses "${selectedFiles[0].name}" di CPU Lokal...`;
    startOcrProgressUI(jobId, loadLabel);

    try {
      if (isSplitBundle) {
        const splitFd = new FormData();
        splitFd.append("file", selectedFiles[0]);
        splitFd.append("engine", selectedEngine);
        splitFd.append("spellcheck_id", String(optSpellcheckId.checked));
        const sRes = await apiFetch("/api/ocr/split-bundle", { method: "POST", body: splitFd });
        const sData = await sRes.json();
        if (!sRes.ok) throw new Error(sData.detail || "Gagal memproses Auto-Split PDF Bundel.");
        stopOcrProgressUI(true);
        lastBatchId = sData.bundle_id;
        emptyState.classList.add("hidden");
        resultsContainer.classList.add("hidden");
        exportActions.classList.add("hidden");
        metricsBar.classList.add("hidden");
        batchExportActions.classList.remove("hidden");
        batchResultsContainer.classList.remove("hidden");
        batchSummaryBanner.innerHTML =
          `📑 <strong>Auto-Split PDF Bundel Selesai!</strong> File <strong>${escapeHtml(sData.filename)}</strong> ` +
          `(${sData.processed_pages} halaman) otomatis dipecah menjadi <strong>${sData.split_count} dokumen terpisah</strong> ` +
          `dalam ${sData.elapsed_seconds} dtk dan tersimpan di PostgreSQL.`;
        batchTableBody.innerHTML = "";
        (sData.documents || []).forEach((doc, idx) => {
          const tr = document.createElement("tr");
          tr.innerHTML = `
            <td>${idx + 1}</td>
            <td><strong>${escapeHtml(doc.filename)}</strong><br/><span class="muted" style="font-size:11.5px;">${escapeHtml(doc.pages_range)} • Class: ${escapeHtml(String(doc.doc_type || "").toUpperCase())}</span></td>
            <td><span class="badge badge-ok">${escapeHtml(String(doc.doc_type || "").toUpperCase())}</span></td>
            <td>${doc.page_count}</td>
            <td>${((doc.avg_confidence || 0) * 100).toFixed(1)}%</td>
            <td>—</td>
            <td style="white-space:nowrap;">
              <button class="btn btn-outline btn-sm" data-open-doc="${doc.document_id}">Lihat / Edit</button>
              <button class="btn btn-primary btn-sm" data-pdf-doc="${doc.document_id}" data-pdf-name="${escapeHtml(doc.filename)}">📄 PDF</button>
            </td>
          `;
          batchTableBody.appendChild(tr);
        });
        batchTableBody.querySelectorAll("[data-pdf-doc]").forEach((b) => {
          b.addEventListener("click", () => {
            const nm = (b.dataset.pdfName || "doc").replace(/\.[^.]+$/, "");
            downloadAuthBlob(`/api/history/${b.dataset.pdfDoc}/export/pdf`, `${nm}_searchable.pdf`);
          });
        });
        showSuccess(`📑 Berhasil memecah bundel menjadi ${sData.split_count} dokumen terpisah!`);
        return;
      }

      const formData = new FormData();
      formData.append("doc_type", selectedDocType);
      formData.append("engine", selectedEngine);
      formData.append("enhance_contrast", String(optContrast.checked));
      formData.append("deskew", String(optDeskew.checked));
      formData.append("denoise", String(optDenoise.checked));
      formData.append("grayscale", String(optGrayscale.checked));
      formData.append("auto_orient", String(optAutoOrient ? optAutoOrient.checked : true));
      formData.append("auto_crop", String(optAutoCrop ? optAutoCrop.checked : false));
      formData.append("remove_shadow", String(optRemoveShadow ? optRemoveShadow.checked : false));
      formData.append("sharpen", String(optSharpen ? optSharpen.checked : false));
      formData.append("binarize", String(optBinarize ? optBinarize.checked : false));
      formData.append("remove_lines", String(optRemoveLines ? optRemoveLines.checked : false));
      formData.append("spellcheck_id", String(optSpellcheckId.checked));
      formData.append("template_id", templateSelect.value || "auto");
      formData.append("job_id", jobId);

      if (uploadMode === "batch") {
        selectedFiles.forEach((f) => formData.append("files", f));
        formData.append("batch_name", batchNameInput.value.trim());
        const res = await apiFetch("/api/ocr/batch", { method: "POST", body: formData });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Gagal memproses batch OCR.");
        renderLoadingVisual(100, 5, "Batch selesai! Menampilkan hasil...");
        stopOcrProgressUI(true);
        renderBatchResult(data);
        showSuccess(`Batch selesai! ${data.batch.completed_files}/${data.batch.total_files} file tersimpan ke PostgreSQL.`);
      } else {
        formData.append("file", selectedFiles[0]);
        formData.append("include_preview", "true");
        if (pdfPageRangeInput && pdfPageRangeInput.value.trim()) {
          formData.append("page_range", pdfPageRangeInput.value.trim());
        }
        const res = await apiFetch("/api/ocr", { method: "POST", body: formData });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Gagal memproses OCR.");
        renderLoadingVisual(100, 5, "Selesai! Menampilkan hasil OCR...");
        stopOcrProgressUI(true);
        lastResult = data;
        currentPageIndex = 0;
        zonalOverrides = {};
        if (typeof clearZonalMode === "function") clearZonalMode();
        renderSingleResult();
        if (data.document_id) {
          showSuccess("Hasil OCR tersimpan otomatis di PostgreSQL. Anda dapat mengedit teks/field lalu klik Simpan Koreksi.");
        }
      }
    } catch (err) {
      stopOcrProgressUI(true);
      if (!lastResult) emptyState.classList.remove("hidden");
      showError(err.message || "Terjadi kesalahan saat memproses OCR.");
    } finally {
      stopOcrProgressUI(true);
      processBtn.disabled = false;
      processSpinner.classList.add("hidden");
      processBtnText.textContent = uploadMode === "batch" ? "🚀 Proses Batch OCR" : "🚀 Proses OCR";
    }
  });

  // Render Single Result
  function renderSingleResult() {
    if (!lastResult || !lastResult.pages || !lastResult.pages.length) return;
    emptyState.classList.add("hidden");
    batchResultsContainer.classList.add("hidden");
    batchExportActions.classList.add("hidden");
    resultsContainer.classList.remove("hidden");
    metricsBar.classList.remove("hidden");
    exportActions.classList.remove("hidden");
    maskPiiPillWrap?.classList.remove("hidden");
    saveCorrectionBtn.classList.toggle("hidden", !lastResult.document_id);

    const totalBlocks = lastResult.pages.reduce((acc, p) => acc + p.blocks.length, 0);
    const avgConf = lastResult.pages.reduce((acc, p) => acc + (p.avg_confidence || 0), 0) / lastResult.pages.length;

    metricPages.textContent = `${lastResult.processed_pages} halaman`;
    metricBlocks.textContent = `${totalBlocks} blok`;
    metricConf.textContent = `${(avgConf * 100).toFixed(1)}% akurasi`;
    metricTime.textContent = `${lastResult.elapsed_seconds.toFixed(2)} dtk`;

    if (lastResult.pages.length > 1) {
      pageNav.classList.remove("hidden");
      pageIndicator.textContent = `Halaman ${currentPageIndex + 1} / ${lastResult.pages.length}`;
      prevPageBtn.disabled = currentPageIndex === 0;
      nextPageBtn.disabled = currentPageIndex >= lastResult.pages.length - 1;
    } else {
      pageNav.classList.add("hidden");
    }

    const page = lastResult.pages[currentPageIndex];
    ocrTextArea.value = page.full_text || "";
    charCount.textContent = `${(page.full_text || "").length} karakter`;

    const cleanJson = {
      ...lastResult,
      pages: lastResult.pages.map(({ preview_base64, ...rest }) => rest),
    };
    jsonPreview.textContent = JSON.stringify(cleanJson, null, 2);

    renderStructured(page);
    renderCanvas(page);
    renderDuplicateAlertBanner(lastResult);
    if (typeof refreshWorkflowState === "function") refreshWorkflowState();
  }

  function renderDuplicateAlertBanner(res) {
    const banner = document.getElementById("duplicateAlertBanner");
    if (!banner) return;
    const dup = res?.duplicate_info || res?.pages?.[0]?.structured?.duplicate_info;
    if (!dup || !dup.message) {
      banner.classList.add("hidden");
      banner.innerHTML = "";
      return;
    }
    const isRescan = dup.kind === "rescan";
    banner.style.background = isRescan ? "#eff6ff" : "#fffbeb";
    banner.style.border = isRescan ? "1px solid #93c5fd" : "1px solid #fcd34d";
    banner.style.color = isRescan ? "#1e3a8a" : "#92400e";
    const icon = isRescan ? "🔄" : "⚠️";
    const title = isRescan ? "Upload Ulang (Smart Re-Scan)" : "Potensi Dokumen Duplikat";
    const canReplace = Boolean(res?.document_id && dup.previous_document_id && res.document_id !== dup.previous_document_id);
    const btnLabel = isRescan ? "✨ Gantikan Versi Lama" : "🗑️ Hapus Versi Lama";
    banner.innerHTML = `
      <div style="flex:1;min-width:240px;line-height:1.45;">
        <div style="font-weight:700;margin-bottom:2px;">${icon} ${escapeHtml(title)}</div>
        <div>${escapeHtml(dup.message)}</div>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        ${canReplace ? `<button id="replacePrevDocBtn" type="button" class="btn ${isRescan ? "btn-primary" : "btn-outline"} btn-sm" style="white-space:nowrap;">${btnLabel}</button>` : ""}
        <button id="dismissDupBannerBtn" type="button" class="btn btn-ghost btn-sm">Tutup ✕</button>
      </div>
    `;
    banner.classList.remove("hidden");

    document.getElementById("dismissDupBannerBtn")?.addEventListener("click", () => {
      banner.classList.add("hidden");
    });
    document.getElementById("replacePrevDocBtn")?.addEventListener("click", async () => {
      const btn = document.getElementById("replacePrevDocBtn");
      if (btn) { btn.disabled = true; btn.textContent = "⏳ Menggantikan..."; }
      try {
        const r = await apiFetch(`/api/history/${encodeURIComponent(res.document_id)}/replace/${encodeURIComponent(dup.previous_document_id)}`, {
          method: "POST",
        });
        const d = await r.json();
        if (!r.ok) {
          showToast(d.detail || "Gagal menggantikan versi lama.", "error");
          if (btn) { btn.disabled = false; btn.textContent = btnLabel; }
          return;
        }
        banner.style.background = "#f0fdf4";
        banner.style.border = "1px solid #86efac";
        banner.style.color = "#166534";
        banner.innerHTML = `<div><strong>✅ ${escapeHtml(d.detail || "Versi lama berhasil digantikan!")}</strong></div>`;
        if (res.duplicate_info) delete res.duplicate_info;
        showToast(d.detail || "Versi lama berhasil digantikan!", "success");
      } catch (err) {
        showToast(err.message || "Gagal menggantikan versi lama.", "error");
        if (btn) { btn.disabled = false; btn.textContent = btnLabel; }
      }
    });
  }

  function syncCurrentEditsToResult() {
    if (!lastResult || !lastResult.pages || !lastResult.pages[currentPageIndex]) return null;
    const page = lastResult.pages[currentPageIndex];
    page.full_text = ocrTextArea.value;
    const fieldInputs = structuredContent.querySelectorAll("input.field-input");
    if (fieldInputs.length) {
      if (!page.structured) page.structured = { document_type: lastResult.doc_type || "general" };
      const updatedFields = {};
      fieldInputs.forEach((inp) => {
        updatedFields[inp.dataset.field] = inp.value.trim() || null;
      });
      page.structured.fields = updatedFields;
    }
    const cleanJson = {
      ...lastResult,
      pages: lastResult.pages.map(({ preview_base64, ...rest }) => rest),
    };
    jsonPreview.textContent = JSON.stringify(cleanJson, null, 2);
    return page;
  }

  // Save inline correction on current OCR result
  saveCorrectionBtn.addEventListener("click", async () => {
    if (!lastResult || !lastResult.document_id) {
      showError("Dokumen belum memiliki ID di database.");
      return;
    }
    const page = syncCurrentEditsToResult();
    if (!page) return;

    const oldLabel = saveCorrectionBtn.textContent;
    saveCorrectionBtn.disabled = true;
    saveCorrectionBtn.textContent = "Menyimpan...";
    try {
      const reclassSel = document.getElementById("reclassifyDocTypeSelect");
      const chosenDocType = reclassSel ? reclassSel.value : undefined;
      const res = await apiFetch(`/api/history/${lastResult.document_id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_text: page.full_text,
          structured_data: page.structured || {},
          doc_type: chosenDocType,
          zonal_overrides: Object.keys(zonalOverrides).length ? zonalOverrides : undefined,
        }),
      });
      const updData = await res.json();
      if (!res.ok) throw new Error(updData.detail || "Gagal menyimpan koreksi.");
      zonalOverrides = {};
      const nLearn = updData.captured_learning_count || 0;
      const ll = updData.layout_learning;
      const llCount = (ll && ll.learned_fields && ll.learned_fields.length) || 0;
      saveCorrectionBtn.textContent = "Tersimpan ✓";

      if (updData.reclassified) {
        // Immediately update UI with the re-parsed fields of the newly selected document class!
        lastResult.doc_type = updData.doc_type;
        lastResult.document_type = updData.doc_type;
        page.structured = updData.structured_data || page.structured;
        if (updData.verification_status) lastResult.verification_status = updData.verification_status;
        if (Array.isArray(updData.validation_issues)) lastResult.validation_issues = updData.validation_issues;
        renderStructured(page);
        if (typeof refreshWorkflowState === "function") refreshWorkflowState();
        const cl = updData.classification_learning || {};
        const kwTxt = (cl.added_keywords && cl.added_keywords.length)
          ? ` & kata kunci (${cl.added_keywords.join(", ")}) otomatis dipelajari`
          : "";
        showSuccess(`🧠 Klasifikasi diubah ke '${cl.class_name || updData.doc_type}'${kwTxt}! Upload dokumen serupa berikutnya akan langsung dikenali.`);
      } else {
        const llAliases = (ll && ll.learned_aliases && ll.learned_aliases.length)
          ? ` + Sinonim label global (${ll.learned_aliases.join(", ")})`
          : "";
        let saveMsg = "Koreksi & field metadata berhasil disimpan ke PostgreSQL!";
        if (llCount > 0 && nLearn > 0) {
          saveMsg = `Tersimpan! 🧠 Auto-Layout Learning mempelajari posisi ${llCount} field (${ll.learned_fields.join(", ")})${llAliases} + ${nLearn} kandidat aturan teks.`;
        } else if (llCount > 0) {
          saveMsg = `Tersimpan! 🧠 Auto-Layout Learning mempelajari posisi ${llCount} field (${ll.learned_fields.join(", ")})${llAliases} untuk ${ll.template_name}.`;
        } else if (nLearn > 0) {
          saveMsg = `Koreksi tersimpan ke PostgreSQL! ${nLearn} kandidat aturan masuk ke Learning Center (menunggu persetujuan Admin).`;
        }
        showSuccess(saveMsg);
      }
      setTimeout(() => {
        saveCorrectionBtn.textContent = oldLabel;
      }, 1800);
    } catch (err) {
      saveCorrectionBtn.textContent = oldLabel;
      showError(err.message || "Gagal menyimpan koreksi.");
    } finally {
      saveCorrectionBtn.disabled = false;
    }
  });

  function showCopyToast(label) {
    if (copyToast) {
      copyToast.textContent = label ? `Tersalin: ${label.slice(0, 28)}` : "Tersalin!";
      copyToast.classList.remove("hidden");
      clearTimeout(showCopyToast._t);
      showCopyToast._t = setTimeout(() => copyToast.classList.add("hidden"), 1600);
    }
    showToast(label ? `Tersalin: ${label.slice(0, 48)}` : "Tersalin ke clipboard!", "info", 2000);
  }

  async function copyToClipboard(text) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    showCopyToast(text);
  }

  // Dynamic PDF-viewer state for both preview canvases
  const viewerState = {
    main: { zoomMode: "fit", scale: 1, rotation: 0, canvas: previewCanvas, wrap: mainCanvasWrap, label: mainZoomLabel, toggle: toggleBoxes, tooltip: canvasTooltip },
    structured: { zoomMode: "fit", scale: 1, rotation: 0, canvas: structuredCanvas, wrap: structuredCanvasWrap, label: structuredZoomLabel, toggle: toggleStructuredBoxes, tooltip: structuredTooltip },
  };

  function applyViewerSize(key) {
    const st = viewerState[key];
    if (!currentImageObj || !st) return;
    const isRot90 = st.rotation % 180 !== 0;
    const natW = isRot90 ? currentImageObj.height : currentImageObj.width;
    const natH = isRot90 ? currentImageObj.width : currentImageObj.height;

    if (st.zoomMode === "fit") {
      const availW = Math.max(260, st.wrap.clientWidth - 28);
      st.scale = Math.min(1.5, availW / natW);
      st.label.textContent = `${Math.round(st.scale * 100)}%`;
    } else {
      st.label.textContent = `${Math.round(st.scale * 100)}%`;
    }
    st.canvas.style.width = `${Math.round(natW * st.scale)}px`;
    st.canvas.style.height = `${Math.round(natH * st.scale)}px`;
  }

  function renderViewer(key, blocks, visualElements = null) {
    const st = viewerState[key];
    if (!currentImageObj || !st) return;
    const ve = visualElements || (lastResult && lastResult.pages[currentPageIndex] && lastResult.pages[currentPageIndex].visual_elements) || null;
    drawPageOnCanvas(st.canvas, currentImageObj, blocks, st.toggle.checked, st.rotation, ve);
    applyViewerSize(key);
  }

  function renderCanvas(page) {
    const blocks = page.blocks || [];
    const ve = page.visual_elements || null;
    if (!page.preview_base64) {
      ["main", "structured"].forEach((k) => {
        const c = viewerState[k].canvas;
        const ctx = c.getContext("2d");
        c.width = 400;
        c.height = 120;
        c.style.width = "400px";
        c.style.height = "120px";
        ctx.fillStyle = "#f8fafc";
        ctx.fillRect(0, 0, 400, 120);
      });
      return;
    }
    const img = new Image();
    img.onload = () => {
      currentImageObj = img;
      viewerState.main.zoomMode = "fit";
      viewerState.main.rotation = 0;
      viewerState.structured.zoomMode = "fit";
      viewerState.structured.rotation = 0;
      renderViewer("main", blocks, ve);
      renderViewer("structured", blocks, ve);
    };
    img.src = `data:image/jpeg;base64,${page.preview_base64}`;
  }

  function drawPageOnCanvas(canvasEl, img, blocks, showBoxes, rotation = 0, visualElements = null) {
    const ctx = canvasEl.getContext("2d");
    const rad = (rotation * Math.PI) / 180;
    const isRot90 = rotation % 180 !== 0;
    canvasEl.width = isRot90 ? img.height : img.width;
    canvasEl.height = isRot90 ? img.width : img.height;

    ctx.save();
    ctx.clearRect(0, 0, canvasEl.width, canvasEl.height);
    ctx.translate(canvasEl.width / 2, canvasEl.height / 2);
    ctx.rotate(rad);
    ctx.drawImage(img, -img.width / 2, -img.height / 2);

    const drawPoly = (box, stroke, fill, tag = "") => {
      if (!box || box.length < 4) return;
      ctx.strokeStyle = stroke;
      ctx.fillStyle = fill;
      ctx.beginPath();
      ctx.moveTo(box[0][0] - img.width / 2, box[0][1] - img.height / 2);
      for (let i = 1; i < box.length; i++) {
        ctx.lineTo(box[i][0] - img.width / 2, box[i][1] - img.height / 2);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      if (tag) {
        const tx = Math.min(...box.map((p) => p[0])) - img.width / 2;
        const ty = Math.min(...box.map((p) => p[1])) - img.height / 2;
        ctx.font = `bold ${Math.max(12, Math.round(img.width / 65))}px sans-serif`;
        ctx.fillStyle = stroke;
        ctx.fillText(tag, tx + 2, Math.max(-img.height / 2 + 14, ty - 4));
      }
    };

    if (showBoxes) {
      ctx.lineWidth = Math.max(2, Math.round(img.width / 450));
      blocks.forEach((b) => {
        if (!b.box || b.box.length < 4 || b.hide_box) return;
        drawPoly(
          b.box,
          b.confidence >= 0.85 ? "#16a34a" : "#f59e0b",
          b.confidence >= 0.85 ? "rgba(22, 163, 74, 0.12)" : "rgba(245, 158, 11, 0.16)"
        );
      });

      // Overlay QR Codes (Blue), Materai (Purple), Signatures (Orange)
      if (visualElements) {
        ctx.lineWidth = Math.max(3, Math.round(img.width / 320));
        (visualElements.qr_codes || []).forEach((qr) => drawPoly(qr.box, "#2563eb", "rgba(37, 99, 235, 0.16)", "QR"));
        (visualElements.materai || []).forEach((m) => drawPoly(m.box, "#9333ea", "rgba(147, 51, 234, 0.16)", "MATERAI"));
        (visualElements.signatures || []).forEach((s) => drawPoly(s.box, "#ea580c", "rgba(234, 88, 12, 0.16)", "TTD"));
      }
    }
    ctx.restore();
  }

  // Toolbar actions for both PDF-style viewers
  document.querySelectorAll(".btn-viewer").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.viewer;
      const action = btn.dataset.action;
      const st = viewerState[key];
      if (!st || !currentImageObj || !lastResult) return;
      const blocks = lastResult.pages[currentPageIndex].blocks || [];

      if (action === "zoom-in") {
        st.zoomMode = "manual";
        st.scale = Math.min(3.0, Number((st.scale + 0.2).toFixed(2)));
        applyViewerSize(key);
      } else if (action === "zoom-out") {
        st.zoomMode = "manual";
        st.scale = Math.max(0.25, Number((st.scale - 0.2).toFixed(2)));
        applyViewerSize(key);
      } else if (action === "fit") {
        st.zoomMode = "fit";
        applyViewerSize(key);
      } else if (action === "actual") {
        st.zoomMode = "manual";
        st.scale = 1.0;
        applyViewerSize(key);
      } else if (action === "rotate") {
        st.rotation = (st.rotation + 90) % 360;
        renderViewer(key, blocks);
      } else if (action === "loupe") {
        st.loupeActive = !st.loupeActive;
        btn.style.background = st.loupeActive ? "#4f46e5" : "";
        btn.style.color = st.loupeActive ? "#ffffff" : "";
        if (!st.loupeActive && st._loupeEl) st._loupeEl.style.display = "none";
        showToast(st.loupeActive ? "🔍 Kaca Pembesar 2.5x aktif — arahkan kursor ke gambar!" : "Kaca Pembesar dimatikan.", "info", 1800);
      } else if (action === "fullscreen") {
        if (document.fullscreenElement) {
          document.exitFullscreen();
        } else if (st.wrap.requestFullscreen) {
          st.wrap.requestFullscreen();
        }
      }
    });
  });

  // Ctrl + Wheel zoom & drag-to-pan on both PDF-style stages
  ["main", "structured"].forEach((key) => {
    const st = viewerState[key];
    st.toggle.addEventListener("change", () => {
      if (currentImageObj && lastResult) {
        renderViewer(key, lastResult.pages[currentPageIndex].blocks || []);
      }
    });

    st.wrap.addEventListener("wheel", (e) => {
      if (!e.ctrlKey || !currentImageObj) return;
      e.preventDefault();
      st.zoomMode = "manual";
      const delta = e.deltaY < 0 ? 0.15 : -0.15;
      st.scale = Math.max(0.25, Math.min(3.0, Number((st.scale + delta).toFixed(2))));
      applyViewerSize(key);
    }, { passive: false });

    let panActive = false;
    let panMoved = false;
    let startX = 0, startY = 0, scrollL = 0, scrollT = 0;

    st.wrap.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      if (key === "structured" && zonalTarget) return; // Handled by Zonal Drag-Select below!
      panActive = true;
      panMoved = false;
      startX = e.clientX;
      startY = e.clientY;
      scrollL = st.wrap.scrollLeft;
      scrollT = st.wrap.scrollTop;
      st.wrap.classList.add("panning");
    });
    window.addEventListener("mousemove", (e) => {
      if (!panActive) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      if (Math.abs(dx) > 4 || Math.abs(dy) > 4) panMoved = true;
      st.wrap.scrollLeft = scrollL - dx;
      st.wrap.scrollTop = scrollT - dy;
    });
    window.addEventListener("mouseup", () => {
      if (!panActive) return;
      panActive = false;
      st.wrap.classList.remove("panning");
      st._lastPanMoved = panMoved;
    });
  });

  // ---------------------------------------------------------------------------
  // Visual Zonal Drag-Select ROI Tool ("🎯 Zonal" -> Drag Box -> Auto-Fill Field)
  // ---------------------------------------------------------------------------
  let zonalTarget = null; // { fieldName, inputEl, buttonEl }
  let zonalOverrides = {}; // { [fieldName]: { x1, y1, x2, y2, page } }
  let zonalDragging = false;
  let zonalStartPt = null;

  function clearZonalMode() {
    if (zonalTarget && zonalTarget.buttonEl) {
      zonalTarget.buttonEl.style.background = "";
      zonalTarget.buttonEl.style.color = "";
      zonalTarget.buttonEl.style.borderColor = "";
    }
    zonalTarget = null;
    zonalDragging = false;
    zonalStartPt = null;
    const st = viewerState.structured;
    const pg = lastResult && lastResult.pages && lastResult.pages[currentPageIndex];
    if (st && st.canvas) {
      st.canvas.style.cursor = "";
      if (currentImageObj && pg) renderViewer("structured", pg.blocks || [], pg.visual_elements || null);
    }
    const bar = document.getElementById("zonalActiveBanner");
    if (bar) bar.remove();
  }

  function startZonalMode(fieldName, inputEl, buttonEl) {
    if (zonalTarget && zonalTarget.fieldName === fieldName) {
      clearZonalMode();
      return;
    }
    clearZonalMode();
    zonalTarget = { fieldName, inputEl, buttonEl };
    if (buttonEl) {
      buttonEl.style.background = "#4f46e5";
      buttonEl.style.color = "#ffffff";
      buttonEl.style.borderColor = "#4f46e5";
    }
    const st = viewerState.structured;
    if (st && st.canvas) st.canvas.style.cursor = "crosshair";

    const banner = document.createElement("div");
    banner.id = "zonalActiveBanner";
    banner.style.cssText =
      "display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 14px;margin:0 0 12px 0;" +
      "background:#eef2ff;border:1.5px solid #4f46e5;border-radius:10px;color:#312e81;font-size:12.5px;font-weight:600;";
    banner.innerHTML =
      `<span>🎯 Mode Zonal Aktif untuk <strong>${escapeHtml(fieldName.replace(/_/g, " ").toUpperCase())}</strong> — ` +
      `Tarik kotak di gambar sebelah kiri (bisa mencakup banyak baris sekaligus!).</span>` +
      `<button type="button" id="cancelZonalBtn" class="btn-copy-mini" style="background:#fff;color:#4f46e5;border-color:#4f46e5;">Batal</button>`;
    structuredContent.prepend(banner);
    const cancelBtn = document.getElementById("cancelZonalBtn");
    if (cancelBtn) cancelBtn.addEventListener("click", clearZonalMode);
    showToast(`🎯 Tarik kotak di gambar untuk mengisi "${fieldName.replace(/_/g, " ").toUpperCase()}"`, "info", 2800);
  }

  (function bindZonalCanvasEvents() {
    const st = viewerState.structured;
    if (!st || !st.canvas) return;

    function getCanvasPt(e) {
      const rect = st.canvas.getBoundingClientRect();
      return {
        x: Math.max(0, Math.min(st.canvas.width, (e.clientX - rect.left) * (st.canvas.width / rect.width))),
        y: Math.max(0, Math.min(st.canvas.height, (e.clientY - rect.top) * (st.canvas.height / rect.height))),
      };
    }

    st.canvas.addEventListener("mousedown", (e) => {
      if (!zonalTarget || e.button !== 0 || !currentImageObj) return;
      e.preventDefault();
      e.stopPropagation();
      zonalDragging = true;
      zonalStartPt = getCanvasPt(e);
    });

    window.addEventListener("mousemove", (e) => {
      if (!zonalDragging || !zonalStartPt || !zonalTarget) return;
      const cur = getCanvasPt(e);
      const pg = lastResult && lastResult.pages && lastResult.pages[currentPageIndex];
      if (pg) renderViewer("structured", pg.blocks || [], pg.visual_elements || null);
      const ctx = st.canvas.getContext("2d");
      const rx = Math.min(zonalStartPt.x, cur.x);
      const ry = Math.min(zonalStartPt.y, cur.y);
      const rw = Math.abs(cur.x - zonalStartPt.x);
      const rh = Math.abs(cur.y - zonalStartPt.y);
      ctx.save();
      ctx.fillStyle = "rgba(79, 70, 229, 0.18)";
      ctx.strokeStyle = "#4f46e5";
      ctx.lineWidth = Math.max(2, st.canvas.width / 420);
      ctx.setLineDash([8, 5]);
      ctx.fillRect(rx, ry, rw, rh);
      ctx.strokeRect(rx, ry, rw, rh);
      ctx.restore();
    });

    window.addEventListener("mouseup", (e) => {
      if (!zonalDragging || !zonalStartPt || !zonalTarget) return;
      zonalDragging = false;
      const endPt = getCanvasPt(e);
      const rx1 = Math.min(zonalStartPt.x, endPt.x);
      const ry1 = Math.min(zonalStartPt.y, endPt.y);
      const rx2 = Math.max(zonalStartPt.x, endPt.x);
      const ry2 = Math.max(zonalStartPt.y, endPt.y);
      const page = lastResult && lastResult.pages && lastResult.pages[currentPageIndex];

      if (!page || (rx2 - rx1) < 8 || (ry2 - ry1) < 8) {
        if (page) renderViewer("structured", page.blocks || [], page.visual_elements || null);
        return;
      }

      // Collect ALL OCR blocks overlapping the drawn rectangle (handles multi-line addresses cleanly!)
      const blocks = page.blocks || [];
      const hits = [];
      for (const b of blocks) {
        if (!b.box || b.box.length < 4 || !b.text) continue;
        if (b.hide_box && !b.has_real_box) continue;
        const xs = b.box.map((p) => p[0]);
        const ys = b.box.map((p) => p[1]);
        const bx1 = Math.min(...xs), bx2 = Math.max(...xs);
        const by1 = Math.min(...ys), by2 = Math.max(...ys);
        const cx = (bx1 + bx2) / 2;
        const cy = (by1 + by2) / 2;
        const interW = Math.max(0, Math.min(rx2, bx2) - Math.max(rx1, bx1));
        const interH = Math.max(0, Math.min(ry2, by2) - Math.max(ry1, by1));
        const bArea = Math.max(1, (bx2 - bx1) * (by2 - by1));
        const overlapRatio = (interW * interH) / bArea;
        if ((cx >= rx1 && cx <= rx2 && cy >= ry1 && cy <= ry2) || overlapRatio >= 0.35) {
          hits.push({ cy, bx1, by1, text: String(b.text).trim() });
        }
      }

      if (hits.length > 0) {
        hits.sort((a, b) => (Math.abs(a.cy - b.cy) <= 14 ? a.bx1 - b.bx1 : a.cy - b.cy));
        // Group into visual rows then join rows smartly
        const rows = [];
        for (const h of hits) {
          const lastRow = rows[rows.length - 1];
          if (lastRow && Math.abs(lastRow.cy - h.cy) <= 14) {
            lastRow.parts.push(h.text);
          } else {
            rows.push({ cy: h.cy, parts: [h.text] });
          }
        }
        const rowTexts = rows.map((r) => r.parts.join(" ").trim()).filter(Boolean);
        let combined = rowTexts[0] || "";
        for (let i = 1; i < rowTexts.length; i++) {
          const nxt = rowTexts[i];
          if (nxt.split(/\s+/).length === 1 && !combined.endsWith(",")) {
            combined = `${combined} ${nxt}`;
          } else {
            combined = `${combined.replace(/,\s*$/, "")}, ${nxt}`;
          }
        }

        const { fieldName, inputEl } = zonalTarget;
        inputEl.value = combined;
        inputEl.dispatchEvent(new Event("input", { bubbles: true }));
        inputEl.focus();
        // Store exact normalized Zonal ROI so clicking "Simpan Koreksi" teaches Auto-Layout Learning this exact multi-line box!
        zonalOverrides[fieldName] = {
          x1: Number((rx1 / st.canvas.width).toFixed(4)),
          y1: Number((ry1 / st.canvas.height).toFixed(4)),
          x2: Number((rx2 / st.canvas.width).toFixed(4)),
          y2: Number((ry2 / st.canvas.height).toFixed(4)),
          page: currentPageIndex + 1,
        };
        showSuccess(`🎯 Zonal menangkap ${hits.length} blok ke "${fieldName.replace(/_/g, " ").toUpperCase()}". Klik Simpan Koreksi untuk menyimpan & belajar!`);
      } else {
        showError("Tidak ada teks OCR di dalam kotak yang ditarik. Coba tarik kotak sedikit lebih lebar.");
      }

      clearZonalMode();
    });
  })();

  if (toggleFocusBtn && ocrMainView) {
    toggleFocusBtn.addEventListener("click", () => {
      const focused = ocrMainView.classList.toggle("focus-results");
      toggleFocusBtn.textContent = focused ? "⤡ Tampilkan Panel Kiri" : "⤢ Layar Lebar";
      setTimeout(() => {
        ["main", "structured"].forEach((k) => {
          if (viewerState[k].zoomMode === "fit" && currentImageObj) applyViewerSize(k);
        });
      }, 30);
    });
  }

  window.addEventListener("resize", () => {
    ["main", "structured"].forEach((k) => {
      if (viewerState[k].zoomMode === "fit" && currentImageObj) applyViewerSize(k);
    });
  });

  function findBlockAtEvent(key, e) {
    const st = viewerState[key];
    if (!lastResult || !currentImageObj || st.rotation !== 0) return null;
    const rect = st.canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) * (st.canvas.width / rect.width);
    const y = (e.clientY - rect.top) * (st.canvas.height / rect.height);
    return (lastResult.pages[currentPageIndex].blocks || []).find((b) => {
      const xs = b.box.map((p) => p[0]);
      const ys = b.box.map((p) => p[1]);
      return x >= Math.min(...xs) && x <= Math.max(...xs) && y >= Math.min(...ys) && y <= Math.max(...ys);
    });
  }

  ["main", "structured"].forEach((key) => {
    const st = viewerState[key];
    st.canvas.addEventListener("mousemove", (e) => {
      // Feature 6: Interactive 2.5x Magnifier Loupe
      if (st.loupeActive && currentImageObj && !zonalDragging) {
        if (!st._loupeEl) {
          const lCanvas = document.createElement("canvas");
          lCanvas.width = 176;
          lCanvas.height = 176;
          lCanvas.style.cssText =
            "position:fixed;pointer-events:none;z-index:9999;border-radius:50%;border:2.5px solid #4f46e5;" +
            "box-shadow:0 10px 28px rgba(15,23,42,0.35);background:#fff;display:none;";
          document.body.appendChild(lCanvas);
          st._loupeEl = lCanvas;
        }
        const rect = st.canvas.getBoundingClientRect();
        const cx = (e.clientX - rect.left) * (st.canvas.width / rect.width);
        const cy = (e.clientY - rect.top) * (st.canvas.height / rect.height);
        const zoom = 2.5;
        const srcSize = 176 / zoom;
        const lctx = st._loupeEl.getContext("2d");
        lctx.clearRect(0, 0, 176, 176);
        lctx.save();
        lctx.beginPath();
        lctx.arc(88, 88, 86, 0, Math.PI * 2);
        lctx.clip();
        lctx.fillStyle = "#ffffff";
        lctx.fillRect(0, 0, 176, 176);
        lctx.drawImage(st.canvas, cx - srcSize / 2, cy - srcSize / 2, srcSize, srcSize, 0, 0, 176, 176);
        lctx.strokeStyle = "rgba(79,70,229,0.45)";
        lctx.lineWidth = 1;
        lctx.beginPath();
        lctx.moveTo(88, 76); lctx.lineTo(88, 100);
        lctx.moveTo(76, 88); lctx.lineTo(100, 88);
        lctx.stroke();
        lctx.restore();
        st._loupeEl.style.left = `${Math.min(window.innerWidth - 196, e.clientX + 20)}px`;
        st._loupeEl.style.top = `${Math.max(12, e.clientY - 88)}px`;
        st._loupeEl.style.display = "block";
      } else if (st._loupeEl) {
        st._loupeEl.style.display = "none";
      }

      if (!lastResult || !st.toggle.checked) {
        st.tooltip.classList.add("hidden");
        return;
      }
      const hit = findBlockAtEvent(key, e);
      if (hit) {
        st.tooltip.textContent = `${hit.text} (${(hit.confidence * 100).toFixed(1)}%) — Klik untuk salin`;
        st.tooltip.style.left = `${e.offsetX + 14}px`;
        st.tooltip.style.top = `${e.offsetY + 14}px`;
        st.tooltip.classList.remove("hidden");
      } else {
        st.tooltip.classList.add("hidden");
      }
    });
    st.canvas.addEventListener("mouseleave", () => {
      st.tooltip.classList.add("hidden");
      if (st._loupeEl) st._loupeEl.style.display = "none";
    });
    st.canvas.addEventListener("click", (e) => {
      if (st._lastPanMoved) return;
      const hit = findBlockAtEvent(key, e);
      if (hit && hit.text) copyToClipboard(hit.text);
    });
  });

  function renderStructuredLines(page) {
    if (!structuredLinesList) return;
    structuredLinesList.innerHTML = "";
    const lines = (page.full_text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    if (!lines.length) {
      structuredLinesList.innerHTML = `<span class="muted" style="font-size:12px;">Tidak ada kalimat terdeteksi.</span>`;
      return;
    }
    lines.forEach((line) => {
      const row = document.createElement("div");
      row.className = "copy-line-item";
      row.title = "Klik untuk salin kalimat";
      row.innerHTML = `<span class="copy-line-text">${escapeHtml(line)}</span><button type="button" class="btn-copy-mini">Salin</button>`;
      row.addEventListener("click", () => copyToClipboard(line));
      structuredLinesList.appendChild(row);
    });
  }

  function renderVisualElementsCard(page) {
    const ve = page.visual_elements;
    if (!ve || !ve.summary) return null;
    const sum = ve.summary;
    const card = document.createElement("div");
    card.className = "visual-card";

    const badges = document.createElement("div");
    badges.className = "visual-badges";
    badges.innerHTML = `
      <span class="vbadge ${sum.has_signature ? "vbadge-sig" : ""}">✍️ Tanda Tangan: ${sum.has_signature ? `Terdeteksi (${sum.signature_count})` : "Tidak ada"}</span>
      <span class="vbadge ${sum.has_materai ? "vbadge-materai" : ""}">🏷️ Materai: ${sum.has_materai ? `Terdeteksi (${sum.materai_count})` : "Tidak ada"}</span>
      <span class="vbadge ${sum.has_qr ? "vbadge-qr" : ""}">📱 QR Code: ${sum.has_qr ? `${sum.qr_count} Terbaca` : "Tidak ada"}</span>
    `;
    card.appendChild(badges);

    (ve.qr_codes || []).forEach((qr) => {
      const row = document.createElement("div");
      row.className = "qr-item-row";
      const isUrl = /^https?:\/\//i.test(qr.data || "");
      const contentHtml = isUrl
        ? `<a href="${escapeHtml(qr.data)}" target="_blank" rel="noopener noreferrer" class="qr-data-text">${escapeHtml(qr.data)}</a>`
        : `<span class="qr-data-text">${escapeHtml(qr.data)}</span>`;
      row.innerHTML = `<span class="badge badge-ok">${escapeHtml(qr.type || "QR")}</span>${contentHtml}<button type="button" class="btn-copy-mini">Salin</button>`;
      row.querySelector("button").addEventListener("click", () => copyToClipboard(qr.data));
      card.appendChild(row);
    });

    (ve.materai || []).forEach((m) => {
      const row = document.createElement("div");
      row.className = "qr-item-row";
      row.innerHTML = `<span class="vbadge vbadge-materai" style="padding:2px 7px;font-size:11px;">MATERAI</span><span class="qr-data-text">${escapeHtml(m.label)} (${(m.confidence * 100).toFixed(0)}%)</span>`;
      card.appendChild(row);
    });

    (ve.signatures || []).forEach((sig) => {
      const row = document.createElement("div");
      row.className = "qr-item-row";
      row.innerHTML = `<span class="vbadge vbadge-sig" style="padding:2px 7px;font-size:11px;">TTD</span><span class="qr-data-text">${escapeHtml(sig.label)} (${(sig.confidence * 100).toFixed(0)}%)</span>`;
      card.appendChild(row);
    });

    return card;
  }

  function renderStructured(page) {
    renderStructuredLines(page);
    const s = page.structured || {};
    structuredContent.innerHTML = "";
    const visCard = renderVisualElementsCard(page);
    if (visCard) structuredContent.appendChild(visCard);

    // Show Invoice Mathematical Cross-Check banner when checked
    if (s.math_check && s.math_check.checked) {
      const mc = s.math_check;
      const mBanner = document.createElement("div");
      mBanner.className = mc.verified ? "alert-success" : "alert-error";
      mBanner.style.marginTop = "0";
      mBanner.style.marginBottom = "12px";
      mBanner.innerHTML = mc.verified
        ? `✅ <strong>Validasi Matematika Invoice Cocok:</strong> ${escapeHtml(mc.formula || "")}`
        : `⚠️ <strong>Periksa Total Invoice (Selisih ${escapeHtml(String(mc.difference))}):</strong> Rumus ${escapeHtml(mc.formula || "")} ≠ Grand Total (${escapeHtml(String(mc.extracted_total))})`;
      structuredContent.appendChild(mBanner);
    }

    if (s.local_llm_fallback && s.local_llm_fallback.used) {
      const lBanner = document.createElement("div");
      lBanner.className = "batch-banner";
      const ragTag = s.local_llm_fallback.few_shot_used
        ? ` + Few-Shot RAG (${Math.round((s.local_llm_fallback.few_shot_similarity || 0) * 100)}% mirip)`
        : "";
      lBanner.textContent = `🤖 Local Offline LLM (${s.local_llm_fallback.model}${ragTag}) membantu melengkapi ${s.local_llm_fallback.filled_count} field.`;
      structuredContent.appendChild(lBanner);
    }

    // Feature 3b: Image Quality Pre-Flight Badge (Tajam / Cukup / Buram + Auto-Enhanced)
    const pq = page && page.preprocessing && page.preprocessing.quality;
    if (pq && typeof pq.score === "number") {
      const qBar = document.createElement("div");
      const qDot = pq.score >= 78 ? "🟢" : (pq.score >= 52 ? "🟡" : "🔴");
      const qBg = pq.score >= 78 ? "#f0fdf4" : (pq.score >= 52 ? "#fffbeb" : "#fef2f2");
      const qBd = pq.score >= 78 ? "#bbf7d0" : (pq.score >= 52 ? "#fde68a" : "#fecaca");
      const qFg = pq.score >= 78 ? "#166534" : (pq.score >= 52 ? "#92400e" : "#991b1b");
      qBar.style.cssText = `display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 12px;margin:0 0 10px 0;background:${qBg};border:1px solid ${qBd};border-radius:9px;color:${qFg};font-size:12px;font-weight:600;`;
      const enhTxt = pq.auto_enhanced ? ` • ✨ ${pq.auto_enhanced}` : "";
      qBar.textContent = `${qDot} Kualitas Tangkapan: ${pq.status} (${pq.score}/100)${enhTxt}`;
      structuredContent.appendChild(qBar);
    }

    // Re-Classify & Classification Learning bar (allows fixing misclassified documents in 1 click + Simpan Koreksi)
    if (lastResult && lastResult.document_id) {
      const curClass = (lastResult.doc_type || lastResult.document_type || s.document_type || "general").toLowerCase();
      const classList = (window._activeDocClasses && window._activeDocClasses.length)
        ? window._activeDocClasses
        : [
            { code: "general", name: "Umum / PDF", icon: "📄" },
            { code: "invoice", name: "Invoice / Tagihan", icon: "🧾" },
            { code: "ktp", name: "KTP / e-KTP", icon: "🪪" },
            { code: "npwp", name: "NPWP", icon: "🏛️" },
            { code: "kk", name: "Kartu Keluarga (KK)", icon: "👨‍👩‍👧‍👦" },
            { code: "faktur_pajak", name: "Faktur Pajak", icon: "🧾" },
            { code: "kwitansi", name: "Kwitansi", icon: "💵" },
            { code: "stnk", name: "STNK / Pajak Kendaraan", icon: "🚗" },
            { code: "slip_gaji", name: "Slip Gaji Karyawan", icon: "💵" },
            { code: "kontrak", name: "Kontrak / Perjanjian", icon: "📜" },
            { code: "table", name: "Tabel", icon: "📊" },
          ];
      const rcBar = document.createElement("div");
      rcBar.style.cssText = "display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 12px;margin:0 0 12px 0;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;";
      const rcLbl = document.createElement("span");
      rcLbl.style.cssText = "font-size:12px;font-weight:700;color:#334155;";
      rcLbl.textContent = "🏷️ Jenis Dokumen:";
      const rcSel = document.createElement("select");
      rcSel.id = "reclassifyDocTypeSelect";
      rcSel.style.cssText = "padding:6px 10px;border:1px solid #cbd5e1;border-radius:8px;font-size:13px;font-weight:600;background:#fff;color:#0f172a;cursor:pointer;";
      classList.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.code;
        opt.textContent = `${c.icon || "📄"} ${c.name}`;
        if (c.code === curClass) opt.selected = true;
        rcSel.appendChild(opt);
      });
      const rcHint = document.createElement("span");
      rcHint.style.cssText = "font-size:11.5px;color:#64748b;";
      rcHint.textContent = "Salah klasifikasi? Ubah lalu klik Simpan Koreksi untuk belajar otomatis.";
      rcBar.appendChild(rcLbl);
      rcBar.appendChild(rcSel);
      rcBar.appendChild(rcHint);
      structuredContent.appendChild(rcBar);
    }

    if (s.document_type === "table") {
      const headers = s.headers || [];
      const rows = s.rows || [];
      if (!headers.length && !rows.length) {
        structuredContent.innerHTML = `<p class="muted">Tidak ada struktur tabel terdeteksi.</p>`;
        return;
      }
      const table = document.createElement("table");
      table.className = "data-table";
      const thead = document.createElement("thead");
      const htr = document.createElement("tr");
      headers.forEach((h) => { const th = document.createElement("th"); th.textContent = h; htr.appendChild(th); });
      thead.appendChild(htr);
      table.appendChild(thead);
      const tbody = document.createElement("tbody");
      rows.forEach((r) => {
        const tr = document.createElement("tr");
        r.forEach((cell) => { const td = document.createElement("td"); td.textContent = cell; tr.appendChild(td); });
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      structuredContent.appendChild(table);
      return;
    }

    if (!s.fields && s.document_type !== "table") {
      s.fields = {};
      page.structured = s;
    }

    if (s.fields) {
      const winners = (s.ensemble && s.ensemble.field_winners) || null;
      if (s.template_name) {
        const tInfo = document.createElement("div");
        tInfo.className = "batch-banner";
        tInfo.textContent = `Template Layout Cocok: ${s.template_name} • Mode: ${(s.ensemble && s.ensemble.mode) || "template"}`;
        structuredContent.appendChild(tInfo);
      } else if (s.ensemble) {
        const info = document.createElement("div");
        info.className = "batch-banner";
        info.textContent = `Mode Hybrid Aktif • PaddleOCR (${((s.ensemble.paddle_avg_confidence || 0) * 100).toFixed(1)}%) + Tesseract (${((s.ensemble.tesseract_avg_confidence || 0) * 100).toFixed(1)}%) + Per-Field Crop → Hasil terbaik dipilih per field.`;
        structuredContent.appendChild(info);
      }
      if (s.applied_layout_learning && s.applied_layout_learning.length) {
        const llInfo = document.createElement("div");
        llInfo.className = "alert-success";
        llInfo.style.margin = "0 0 12px 0";
        const fNames = s.applied_layout_learning.map((x) => x.field).join(", ");
        llInfo.textContent = `🧠 Auto-Layout Learning Aktif: ${s.applied_layout_learning.length} field (${fNames}) diisi otomatis dari peta koordinat yang telah dipelajari.`;
        structuredContent.appendChild(llInfo);
      }
      if (s.applied_learning && s.applied_learning.length) {
        const lInfo = document.createElement("div");
        lInfo.className = "alert-success";
        lInfo.style.margin = "0 0 12px 0";
        lInfo.textContent = `Learning Aktif: ${s.applied_learning.length} aturan hasil pembelajaran diterapkan otomatis pada dokumen ini.`;
        structuredContent.appendChild(lInfo);
      }
      if (lastResult && lastResult.verification_status === "needs_review" && (lastResult.validation_issues || []).length) {
        const vWarn = document.createElement("div");
        vWarn.className = "alert-error";
        vWarn.style.margin = "0 0 12px 0";
        vWarn.innerHTML = `<strong>Perlu Verifikasi Admin:</strong> ${lastResult.validation_issues.map(escapeHtml).join(" • ")}`;
        structuredContent.appendChild(vWarn);
      }
      const table = document.createElement("table");
      table.className = "data-table";
      table.innerHTML = winners
        ? `<thead><tr><th style="width:155px">Field</th><th>Hasil Ekstraksi (Bisa Dikoreksi)</th><th style="width:155px">Sumber</th></tr></thead>`
        : `<thead><tr><th style="width:185px">Field</th><th>Hasil Ekstraksi (Bisa Dikoreksi)</th></tr></thead>`;
      const tbody = document.createElement("tbody");

      // Helper: find matching OCR blocks for a field value (for Highlight-Sync + Per-Field Confidence)
      const findMatchingBlocksForValue = (valStr, fieldKey = "") => {
        const blks = ((page && page.blocks) || []).filter((b) => b && b.box && b.has_real_box !== false);
        if (fieldKey) {
          const fkNorm = String(fieldKey).trim().toLowerCase();
          const direct = blks.filter((b) => b.field_key && String(b.field_key).toLowerCase() === fkNorm);
          if (direct.length) return direct;
        }
        const clean = String(valStr || "").toLowerCase().replace(/[^a-z0-9]/g, "");
        if (clean.length < 2) return [];
        const matched = [];
        for (const b of blks) {
          if (!b.text) continue;
          const bt = String(b.text).toLowerCase().replace(/[^a-z0-9]/g, "");
          if (!bt) continue;
          if (bt === clean || (clean.length >= 3 && bt.includes(clean)) || (bt.length >= 3 && clean.includes(bt))) {
            matched.push(b);
          }
        }
        if (matched.length) return matched;
        // Token-overlap fallback for corrected/multi-word values
        const tokens = String(valStr || "").toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length >= 3);
        if (!tokens.length) return [];
        for (const b of blks) {
          if (!b.text) continue;
          const btLower = String(b.text).toLowerCase();
          const hitCount = tokens.filter((t) => btLower.includes(t)).length;
          if (hitCount >= Math.min(2, tokens.length)) matched.push(b);
        }
        return matched;
      };

      const highlightBlocksOnCanvas = (matchedBlocks, fieldLabel = "") => {
        const st = viewerState.structured;
        if (!st || !st.canvas || !currentImageObj || !page) return;
        renderViewer("structured", page.blocks || [], page.visual_elements || null);
        if (!matchedBlocks || !matchedBlocks.length) return;
        const ctx = st.canvas.getContext("2d");
        const rad = ((st.rotation || 0) * Math.PI) / 180;
        let firstCenter = null;
        ctx.save();
        ctx.translate(st.canvas.width / 2, st.canvas.height / 2);
        ctx.rotate(rad);
        for (const b of matchedBlocks.slice(0, 8)) {
          const xs = b.box.map((p) => p[0]);
          const ys = b.box.map((p) => p[1]);
          const bx = Math.min(...xs), by = Math.min(...ys);
          const bw = Math.max(...xs) - bx, bh = Math.max(...ys) - by;
          if (!firstCenter) firstCenter = { x: bx + bw / 2, y: by + bh / 2 };
          const rx = bx - currentImageObj.width / 2 - 4;
          const ry = by - currentImageObj.height / 2 - 4;
          ctx.fillStyle = "rgba(250, 204, 21, 0.42)";
          ctx.strokeStyle = "#2563eb";
          ctx.lineWidth = Math.max(4, Math.round(currentImageObj.width / 260));
          ctx.fillRect(rx, ry, bw + 8, bh + 8);
          ctx.strokeRect(rx, ry, bw + 8, bh + 8);
          if (fieldLabel && b === matchedBlocks[0]) {
            const fSize = Math.max(13, Math.round(currentImageObj.width / 58));
            ctx.font = `bold ${fSize}px sans-serif`;
            const lbl = `📍 ${fieldLabel}`;
            const tw = ctx.measureText(lbl).width + 12;
            const th = fSize + 8;
            const ly = Math.max(-currentImageObj.height / 2 + 4, ry - th - 4);
            ctx.fillStyle = "#2563eb";
            ctx.fillRect(rx, ly, tw, th);
            ctx.fillStyle = "#ffffff";
            ctx.fillText(lbl, rx + 6, ly + fSize + 1);
          }
        }
        ctx.restore();
        if (firstCenter && st.wrap && (st.rotation || 0) === 0) {
          const rect = st.canvas.getBoundingClientRect();
          const scaleX = rect.width / Math.max(1, st.canvas.width);
          const scaleY = rect.height / Math.max(1, st.canvas.height);
          st.wrap.scrollTo({
            left: Math.max(0, firstCenter.x * scaleX - st.wrap.clientWidth / 2),
            top: Math.max(0, firstCenter.y * scaleY - st.wrap.clientHeight / 2),
            behavior: "smooth",
          });
        }
      };

      const PURE_TEXT_FIELDS = new Set([
        "nama", "nama_wajib_pajak", "nama_lengkap", "nama_kepala_keluarga",
        "nama_karyawan", "nama_pasien", "nama_pemilik", "nama_dokter",
        "nama_notaris_pejabat", "nama_penandatangan", "tempat_lahir",
        "provinsi", "kabupaten_kota", "kecamatan", "kel_desa", "desa_kelurahan",
        "kota_tempat", "agama", "pekerjaan", "status_perkawinan",
        "kewarganegaraan", "jenis_kelamin", "golongan_darah",
        "bahan_bakar", "warna", "warna_tnkb", "jabatan", "kasir",
      ]);
      const PURE_DIGIT_FIELDS = new Set([
        "nik", "no_kk", "nik_npwp16", "nomor_kartu", "kode_pos",
        "tahun_pembuatan", "tahun_registrasi",
      ]);
      const NUMERIC_CURRENCY_FIELDS = new Set([
        "no_npwp", "rt_rw", "subtotal", "grand_total", "total_bayar",
        "dpp", "ppn", "tax_amount", "nominal", "gaji_pokok", "take_home_pay",
        "total_pendapatan", "total_potongan", "pph_21", "diskon", "kembalian",
        "saldo_awal", "saldo_akhir", "total_kredit", "total_debet", "nilai_jaminan",
      ]);
      const FREE_TEXT_SKIP = new Set(["email", "url", "website", "ringkasan_isi", "uraian_ringkas", "daftar_obat", "ruang_lingkup"]);

      const detectFieldAnomalyClient = (fieldKey, rawVal) => {
        const val = String(rawVal || "").trim();
        if (!val || val === "-") return "";
        const fk = String(fieldKey || "").trim().toLowerCase();
        const reasons = [];
        if (PURE_DIGIT_FIELDS.has(fk)) {
          const bad = [...new Set(val.match(/[^\d\s\-.]/g) || [])];
          if (bad.length) reasons.push(`karakter non-angka "${bad.slice(0, 4).join("")}"`);
        } else if (NUMERIC_CURRENCY_FIELDS.has(fk)) {
          const stripped = val.replace(/\b(?:Rp\.?|IDR|USD|SGD|EUR|MYR)\b/gi, "").trim();
          const bad = [...new Set(stripped.match(/[^\d\s.,/\-]/g) || [])];
          if (bad.length) reasons.push(`karakter tidak wajar "${bad.slice(0, 4).join("")}" pada angka`);
        } else if (PURE_TEXT_FIELDS.has(fk)) {
          const sym = [...new Set(val.match(/[!?@#$%^*_=+~|{}\[\]<>;\\]/g) || [])];
          if (sym.length) {
            const hint = sym.includes("!") ? ' (kemungkinan "I"/"L")' : "";
            reasons.push(`simbol "${sym.slice(0, 4).join("")}" tidak wajar${hint}`);
          }
          const digWords = val.match(/\b[A-Za-z]*\d+[A-Za-z]*\b/g) || [];
          if (digWords.length && fk !== "golongan_darah") {
            reasons.push(`angka di dalam teks ("${digWords[0]}")`);
          }
        } else if (!FREE_TEXT_SKIP.has(fk)) {
          const sym = [...new Set(val.match(/[!?|~^{}\[\]<>©®™§€£¥]/g) || [])];
          if (sym.length) {
            const hint = sym.includes("!") ? ' (kemungkinan "I"/"L")' : "";
            reasons.push(`karakter anomali "${sym.slice(0, 4).join("")}"${hint}`);
          }
          const emb = (val.match(/\b(?:[A-Za-z]{2,}[01458][A-Za-z]+|[A-Za-z]+[01458][A-Za-z]{2,}|[01458][A-Za-z]{3,})\b/g) || []).filter((w) => w.length >= 4);
          if (emb.length) reasons.push(`kemungkinan salah baca angka/huruf pada "${emb[0]}"`);
        }
        return reasons.length ? `⚠️ Anomali karakter: ${reasons.join("; ")} — harap periksa!` : "";
      };

      const appendFieldRow = (k, v, isCustom = false) => {
        const tr = document.createElement("tr");
        const tdKey = document.createElement("td");

        // Feature 5: Per-Field Confidence Color Indicator (🟢 >=90% / 🟡 70-89% / 🔴 empty or <70%)
        const valText = String(v || "").trim();
        const mBlocks = valText ? findMatchingBlocksForValue(valText, k) : [];
        let fieldConf = null;
        if (winners && winners[k] && typeof winners[k].confidence === "number") {
          fieldConf = winners[k].confidence;
        } else if (mBlocks.length) {
          fieldConf = mBlocks.reduce((acc, b) => acc + Number(b.confidence || 0.9), 0) / mBlocks.length;
        } else if (valText) {
          fieldConf = 0.88;
        }
        let dotColor = "#dc2626";
        let dotTitle = "Kosong — klik 🎯 untuk Zonal atau isi manual";
        if (fieldConf !== null) {
          const pct = Math.round(fieldConf * 100);
          if (fieldConf >= 0.9) {
            dotColor = "#16a34a";
            dotTitle = `Keyakinan Tinggi (${pct}%)`;
          } else if (fieldConf >= 0.72) {
            dotColor = "#d97706";
            dotTitle = `Perlu Dicek (${pct}%)`;
          } else {
            dotColor = "#dc2626";
            dotTitle = `Keyakinan Rendah (${pct}%) — periksa nilai`;
          }
        }
        tdKey.innerHTML = `<span title="${escapeHtml(dotTitle)}" style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${dotColor};margin-right:6px;vertical-align:middle;"></span>${escapeHtml(k.replace(/_/g, " ").toUpperCase())}`;

        const tdVal = document.createElement("td");
        const wrap = document.createElement("div");
        wrap.className = "field-input-wrap";
        const inp = document.createElement("input");
        inp.type = "text";
        inp.className = "field-input";
        inp.dataset.field = k;
        inp.value = v || "";
        const anomBox = document.createElement("div");
        anomBox.style.cssText = "display:none;margin-top:4px;padding:4px 8px;border-radius:7px;background:#fffbeb;border:1px solid #fcd34d;color:#b45309;font-size:11.5px;font-weight:600;";

        const updateAnomalyUI = (currVal, initialBackendMsg = "") => {
          const msg = detectFieldAnomalyClient(k, currVal) || initialBackendMsg;
          const dotEl = tdKey.querySelector("span");
          if (msg) {
            anomBox.textContent = msg;
            anomBox.style.display = "block";
            inp.style.borderColor = "#f59e0b";
            inp.style.background = "#fffbeb";
            if (dotEl) {
              dotEl.style.background = "#d97706";
              dotEl.title = msg;
            }
          } else {
            anomBox.style.display = "none";
            inp.style.borderColor = "";
            inp.style.background = "";
            if (dotEl) {
              dotEl.style.background = dotColor;
              dotEl.title = dotTitle;
            }
          }
        };
        const backendAnom = (s.field_anomalies && s.field_anomalies[k]) ? `⚠️ ${s.field_anomalies[k]}` : "";
        updateAnomalyUI(inp.value, backendAnom);

        inp.addEventListener("input", () => {
          s.fields[k] = inp.value;
          updateAnomalyUI(inp.value, "");
        });
        // Feature 4: Interactive Highlight-Sync on focus/click (and clicking field label)!
        const triggerHighlightSync = () => {
          if (zonalTarget) return;
          const hits = findMatchingBlocksForValue(inp.value, k);
          highlightBlocksOnCanvas(hits, k.replace(/_/g, " ").toUpperCase());
        };
        inp.addEventListener("focus", triggerHighlightSync);
        inp.addEventListener("click", triggerHighlightSync);
        tdKey.style.cursor = "pointer";
        tdKey.title = "Klik untuk menyorot lokasi teks di gambar sebelah kiri";
        tdKey.addEventListener("click", () => {
          inp.focus();
          triggerHighlightSync();
        });
        const zonalBtn = document.createElement("button");
        zonalBtn.type = "button";
        zonalBtn.className = "btn-copy-mini";
        zonalBtn.textContent = "🎯";
        zonalBtn.title = "Zonal: Tarik kotak di gambar dokumen untuk mengisi field ini otomatis (bisa banyak baris)";
        zonalBtn.addEventListener("click", () => startZonalMode(k, inp, zonalBtn));
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn-copy-mini";
        copyBtn.textContent = "Salin";
        copyBtn.addEventListener("click", () => copyToClipboard(inp.value));
        wrap.appendChild(inp);
        wrap.appendChild(zonalBtn);
        wrap.appendChild(copyBtn);
        if (isCustom || (s.custom_fields && s.custom_fields.includes(k))) {
          const delBtn = document.createElement("button");
          delBtn.type = "button";
          delBtn.className = "btn-copy-mini";
          delBtn.style.color = "#dc2626";
          delBtn.title = "Hapus field metadata";
          delBtn.textContent = "✕";
          delBtn.addEventListener("click", () => {
            delete s.fields[k];
            if (Array.isArray(s.custom_fields)) {
              s.custom_fields = s.custom_fields.filter((x) => x !== k);
            }
            tr.remove();
          });
          wrap.appendChild(delBtn);
        }
        tdVal.appendChild(wrap);
        tdVal.appendChild(anomBox);
        tr.appendChild(tdKey);
        tr.appendChild(tdVal);
        if (winners) {
          const tdSrc = document.createElement("td");
          const w = winners[k];
          if (w && w.winner_source) {
            const isCons = String(w.winner_source).startsWith("consensus");
            tdSrc.innerHTML = `<span class="badge ${isCons ? "badge-ok" : ""}">${escapeHtml(w.winner_source)}</span>`;
          } else if (isCustom || (s.custom_fields && s.custom_fields.includes(k))) {
            tdSrc.innerHTML = `<span class="badge">metadata manual</span>`;
          } else {
            tdSrc.textContent = "—";
          }
          tr.appendChild(tdSrc);
        }
        tbody.appendChild(tr);
      };

      Object.entries(s.fields).forEach(([k, v]) => appendFieldRow(k, v, false));
      table.appendChild(tbody);
      structuredContent.appendChild(table);

      // Add custom metadata field bar
      const addBar = document.createElement("div");
      addBar.className = "add-metadata-bar";
      addBar.innerHTML = `
        <input type="text" id="newMetaKey" placeholder="Nama field (misal: faktur_pajak)" />
        <input type="text" id="newMetaVal" placeholder="Nilai metadata (opsional)" />
        <button type="button" id="addMetaFieldBtn" class="btn btn-primary btn-sm">+ Tambah Field</button>
      `;
      structuredContent.appendChild(addBar);

      const addKeyInp = addBar.querySelector("#newMetaKey");
      const addValInp = addBar.querySelector("#newMetaVal");
      const addBtn = addBar.querySelector("#addMetaFieldBtn");
      const handleAddMeta = () => {
        const rawKey = addKeyInp.value.trim();
        if (!rawKey) {
          addKeyInp.focus();
          return;
        }
        const normKey = rawKey.toLowerCase().replace(/\s+/g, "_");
        if (Object.prototype.hasOwnProperty.call(s.fields, normKey)) {
          showError(`Field '${normKey}' sudah ada.`);
          return;
        }
        const val = addValInp.value.trim();
        s.fields[normKey] = val || null;
        if (!Array.isArray(s.custom_fields)) s.custom_fields = [];
        s.custom_fields.push(normKey);
        appendFieldRow(normKey, val, true);
        addKeyInp.value = "";
        addValInp.value = "";
        addKeyInp.focus();
      };
      addBtn.addEventListener("click", handleAddMeta);
      addValInp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); handleAddMeta(); } });
      addKeyInp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addValInp.focus(); } });

      // 📊 Editor Tabel & Line-Item Cerdas (Invoice, Kartu Keluarga, Rekening Koran)
      const curDocType = String((lastResult && lastResult.doc_type) || s.document_type || "").toLowerCase();
      const supportsLineItems =
        (Array.isArray(s.line_items) && s.line_items.length > 0) ||
        ["invoice", "kk", "rekening_koran"].includes(curDocType);

      if (supportsLineItems) {
        if (!Array.isArray(s.line_items)) s.line_items = [];

        const colConfig =
          curDocType === "kk"
            ? {
                title: "👨‍👩‍👧‍👦 Tabel Anggota Keluarga (Editable)",
                cols: [
                  { key: "no", label: "No", w: "42px" },
                  { key: "nama", label: "Nama Lengkap", w: "170px" },
                  { key: "nik", label: "NIK", w: "145px" },
                  { key: "jenis_kelamin", label: "JK", w: "95px" },
                  { key: "tempat_lahir", label: "Tempat Lahir", w: "110px" },
                  { key: "tanggal_lahir", label: "Tgl Lahir", w: "95px" },
                  { key: "agama", label: "Agama", w: "80px" },
                  { key: "pekerjaan", label: "Pekerjaan", w: "130px" },
                ],
                emptyRow: () => ({ no: String(s.line_items.length + 1), nama: "", nik: "", jenis_kelamin: "", tempat_lahir: "", tanggal_lahir: "", agama: "", pekerjaan: "" }),
              }
            : curDocType === "rekening_koran"
              ? {
                  title: "🏦 Tabel Mutasi Rekening Koran (Editable)",
                  cols: [
                    { key: "tanggal", label: "Tanggal", w: "90px" },
                    { key: "keterangan", label: "Keterangan", w: "220px" },
                    { key: "debit", label: "Debit", w: "115px" },
                    { key: "kredit", label: "Kredit", w: "115px" },
                    { key: "saldo", label: "Saldo", w: "120px" },
                  ],
                  emptyRow: () => ({ tanggal: "", keterangan: "", debit: "", kredit: "", saldo: "" }),
                }
              : {
                  title: "📊 Tabel Line-Item Invoice (Editable + Validasi Σ Baris)",
                  cols: [
                    { key: "description", label: "Deskripsi Barang / Jasa", w: "240px" },
                    { key: "qty", label: "Qty", w: "68px" },
                    { key: "unit_price", label: "Harga Satuan", w: "115px" },
                    { key: "amount", label: "Jumlah", w: "125px" },
                  ],
                  emptyRow: () => ({ description: "", qty: "1", unit_price: "", amount: "" }),
                };

        const parseNum = (val) => {
          let str = String(val || "").replace(/rp\.?|idr|usd|\$|,-/gi, "").replace(/[^0-9.,]/g, "").trim();
          if (!str) return 0;
          if (str.includes(".") && str.includes(",")) {
            str = str.lastIndexOf(",") > str.lastIndexOf(".") ? str.replace(/\./g, "").replace(",", ".") : str.replace(/,/g, "");
          } else if (str.includes(".")) {
            const p = str.split(".");
            if (p.length > 2 || (p.length === 2 && p[1].length === 3)) str = str.replace(/\./g, "");
          } else if (str.includes(",")) {
            const p = str.split(",");
            str = (p.length > 2 || (p.length === 2 && p[1].length === 3)) ? str.replace(/,/g, "") : str.replace(",", ".");
          }
          const n = Number(str);
          return Number.isFinite(n) ? n : 0;
        };

        const liHeader = document.createElement("div");
        liHeader.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;margin:18px 0 8px;";
        liHeader.innerHTML = `<h4 style="margin:0;font-size:13.5px;color:#0f172a;">${colConfig.title}</h4>`;
        const addRowBtn = document.createElement("button");
        addRowBtn.type = "button";
        addRowBtn.className = "btn btn-outline btn-sm";
        addRowBtn.textContent = "+ Tambah Baris";
        liHeader.appendChild(addRowBtn);
        structuredContent.appendChild(liHeader);

        const sumBanner = document.createElement("div");
        sumBanner.style.cssText = "padding:8px 12px;margin:0 0 8px 0;border-radius:8px;font-size:12px;font-weight:600;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;";
        structuredContent.appendChild(sumBanner);

        const updateLineItemsSummary = () => {
          if (curDocType === "kk") {
            sumBanner.style.background = "#eff6ff";
            sumBanner.style.border = "1px solid #bfdbfe";
            sumBanner.style.color = "#1e40af";
            sumBanner.textContent = `👨‍👩‍👧‍👦 Total Anggota Keluarga di Tabel: ${s.line_items.length} orang (tersimpan otomatis saat klik Simpan Koreksi & ikut terexport ke sheet Excel).`;
            return;
          }
          if (curDocType === "rekening_koran") {
            const sumDb = s.line_items.reduce((a, r) => a + parseNum(r.debit), 0);
            const sumCr = s.line_items.reduce((a, r) => a + parseNum(r.kredit), 0);
            sumBanner.style.background = "#f0fdf4";
            sumBanner.style.border = "1px solid #bbf7d0";
            sumBanner.style.color = "#166534";
            sumBanner.textContent = `🏦 ${s.line_items.length} Transaksi • Total Debit: Rp ${Math.round(sumDb).toLocaleString("id-ID")} • Total Kredit: Rp ${Math.round(sumCr).toLocaleString("id-ID")}`;
            return;
          }
          // Invoice live Σ Baris == Subtotal validation
          const sumAmt = s.line_items.reduce((a, r) => a + parseNum(r.amount), 0);
          const subVal = parseNum((s.fields && (s.fields.subtotal || s.fields.grand_total || s.fields.total)) || 0);
          const diff = Math.abs(sumAmt - subVal);
          const matched = subVal > 0 && diff <= Math.max(2, subVal * 0.002);
          sumBanner.innerHTML = "";
          const txtSpan = document.createElement("span");
          if (matched) {
            sumBanner.style.background = "#f0fdf4";
            sumBanner.style.border = "1px solid #bbf7d0";
            sumBanner.style.color = "#166534";
            txtSpan.textContent = `✅ Validasi Σ Baris Cocok: ${s.line_items.length} item = Rp ${Math.round(sumAmt).toLocaleString("id-ID")} (sesuai Subtotal)`;
          } else {
            sumBanner.style.background = sumAmt > 0 ? "#fffbeb" : "#f8fafc";
            sumBanner.style.border = sumAmt > 0 ? "1px solid #fde68a" : "1px solid #e2e8f0";
            sumBanner.style.color = sumAmt > 0 ? "#92400e" : "#475569";
            txtSpan.textContent = sumAmt > 0
              ? `⚠️ Σ Baris (${s.line_items.length} item): Rp ${Math.round(sumAmt).toLocaleString("id-ID")} vs Subtotal: Rp ${Math.round(subVal).toLocaleString("id-ID")} (selisih Rp ${Math.round(diff).toLocaleString("id-ID")})`
              : `Belum ada baris item. Klik "+ Tambah Baris" untuk menambahkan item secara manual.`;
          }
          sumBanner.appendChild(txtSpan);
          if (sumAmt > 0 && !matched && s.fields && Object.prototype.hasOwnProperty.call(s.fields, "subtotal")) {
            const applySubBtn = document.createElement("button");
            applySubBtn.type = "button";
            applySubBtn.className = "btn-copy-mini";
            applySubBtn.style.cssText = "background:#fff;border-color:#d97706;color:#92400e;";
            applySubBtn.textContent = "Terapkan ke Subtotal";
            applySubBtn.addEventListener("click", () => {
              const fmtVal = Math.round(sumAmt).toLocaleString("id-ID");
              s.fields.subtotal = fmtVal;
              const subInp = structuredContent.querySelector('input[data-field="subtotal"]');
              if (subInp) subInp.value = fmtVal;
              updateLineItemsSummary();
              showToast(`Subtotal diperbarui menjadi ${fmtVal}`, "success", 2000);
            });
            sumBanner.appendChild(applySubBtn);
          }
        };

        const liWrap = document.createElement("div");
        liWrap.style.cssText = "overflow-x:auto;border:1px solid var(--border);border-radius:10px;";
        const itemTable = document.createElement("table");
        itemTable.className = "data-table";
        itemTable.style.margin = "0";
        itemTable.innerHTML = `<thead><tr>${colConfig.cols.map((c) => `<th style="min-width:${c.w};">${escapeHtml(c.label)}</th>`).join("")}<th style="width:42px;"></th></tr></thead>`;
        const itBody = document.createElement("tbody");

        const renderLineItemRows = () => {
          itBody.innerHTML = "";
          s.line_items.forEach((it, rowIdx) => {
            const tr = document.createElement("tr");
            colConfig.cols.forEach((c) => {
              const td = document.createElement("td");
              td.style.padding = "4px 6px";
              const cellInp = document.createElement("input");
              cellInp.type = "text";
              cellInp.className = "field-input";
              cellInp.style.cssText = "width:100%;padding:5px 7px;font-size:12px;";
              cellInp.value = it[c.key] || (c.key === "description" ? (it.raw || "") : "");
              cellInp.addEventListener("input", () => {
                s.line_items[rowIdx][c.key] = cellInp.value;
                updateLineItemsSummary();
              });
              td.appendChild(cellInp);
              tr.appendChild(td);
            });
            const tdDel = document.createElement("td");
            tdDel.style.cssText = "padding:4px;text-align:center;";
            const dBtn = document.createElement("button");
            dBtn.type = "button";
            dBtn.className = "btn-copy-mini";
            dBtn.style.color = "#dc2626";
            dBtn.textContent = "✕";
            dBtn.title = "Hapus baris";
            dBtn.addEventListener("click", () => {
              s.line_items.splice(rowIdx, 1);
              renderLineItemRows();
              updateLineItemsSummary();
            });
            tdDel.appendChild(dBtn);
            tr.appendChild(tdDel);
            itBody.appendChild(tr);
          });
        };

        addRowBtn.addEventListener("click", () => {
          s.line_items.push(colConfig.emptyRow());
          renderLineItemRows();
          updateLineItemsSummary();
        });

        renderLineItemRows();
        updateLineItemsSummary();
        itemTable.appendChild(itBody);
        liWrap.appendChild(itemTable);
        structuredContent.appendChild(liWrap);
      }
      return;
    }

    structuredContent.innerHTML = `<p class="muted">Mode <strong>${escapeHtml(s.document_type || "general")}</strong>: ${s.line_count || 0} baris, ${s.block_count || 0} blok teks.</p>`;
  }

  // Render Batch Result with KPI Cards, Mini Thumbnails, Search & Full Single-File Workspace Integration
  const batchKpiRow = document.getElementById("batchKpiRow");
  const batchResultSearch = document.getElementById("batchResultSearch");
  const batchWorkspaceBar = document.getElementById("batchWorkspaceBar");
  const batchWsPos = document.getElementById("batchWsPos");
  const batchWsTitle = document.getElementById("batchWsTitle");
  const backToBatchListBtn = document.getElementById("backToBatchListBtn");
  const batchWsPrevBtn = document.getElementById("batchWsPrevBtn");
  const batchWsNextBtn = document.getElementById("batchWsNextBtn");
  let lastBatchItems = [];
  let activeBatchItemIndex = -1;
  let batchThumbUrls = [];

  function getOkBatchItems() {
    return lastBatchItems.filter((x) => x.status === "ok" && x.document_id);
  }

  function openBatchItemInWorkspace(docId) {
    const okItems = getOkBatchItems();
    const idx = okItems.findIndex((x) => String(x.document_id) === String(docId));
    if (idx < 0) return;
    const item = okItems[idx];
    if (!item.result) {
      // Fallback to modal if result payload not embedded
      openEditModal(docId);
      return;
    }
    activeBatchItemIndex = idx;
    lastResult = item.result;
    lastResult.document_id = item.document_id;
    currentPageIndex = 0;

    // Switch from Batch Table view -> Full Single-File Workspace (identical features!)
    batchResultsContainer.classList.add("hidden");
    batchExportActions.classList.add("hidden");
    emptyState.classList.add("hidden");
    resultsContainer.classList.remove("hidden");
    metricsBar.classList.remove("hidden");
    exportActions.classList.remove("hidden");

    if (batchWorkspaceBar) {
      batchWorkspaceBar.classList.remove("hidden");
      if (batchWsPos) batchWsPos.textContent = `Dokumen ${idx + 1} / ${okItems.length}`;
      if (batchWsTitle) batchWsTitle.textContent = item.filename || "Dokumen";
      if (batchWsPrevBtn) batchWsPrevBtn.disabled = idx <= 0;
      if (batchWsNextBtn) batchWsNextBtn.disabled = idx >= okItems.length - 1;
    }
    renderSingleResult();
    if (typeof refreshWorkflowState === "function") {
      refreshWorkflowState(item.document_id);
    }
  }

  function returnToBatchListView() {
    activeBatchItemIndex = -1;
    batchWorkspaceBar?.classList.add("hidden");
    resultsContainer.classList.add("hidden");
    exportActions.classList.add("hidden");
    metricsBar.classList.add("hidden");
    batchResultsContainer.classList.remove("hidden");
    batchExportActions.classList.remove("hidden");
    maskPiiPillWrap?.classList.remove("hidden");
  }

  backToBatchListBtn?.addEventListener("click", returnToBatchListView);
  batchWsPrevBtn?.addEventListener("click", () => {
    const okItems = getOkBatchItems();
    if (activeBatchItemIndex > 0) openBatchItemInWorkspace(okItems[activeBatchItemIndex - 1].document_id);
  });
  batchWsNextBtn?.addEventListener("click", () => {
    const okItems = getOkBatchItems();
    if (activeBatchItemIndex >= 0 && activeBatchItemIndex < okItems.length - 1) {
      openBatchItemInWorkspace(okItems[activeBatchItemIndex + 1].document_id);
    }
  });

  async function loadBatchRowThumbnail(docId, holderEl) {
    try {
      const res = await apiFetch(`/api/history/${docId}/preview`);
      if (!res.ok) return;
      const u = URL.createObjectURL(await res.blob());
      batchThumbUrls.push(u);
      holderEl.innerHTML = `<img src="${u}" alt="Preview" style="width:100%;height:100%;object-fit:cover;border-radius:7px;display:block;" />`;
    } catch { /* keep placeholder */ }
  }

  function renderBatchTableRows() {
    batchThumbUrls.forEach((u) => URL.revokeObjectURL(u));
    batchThumbUrls = [];
    const q = (batchResultSearch?.value || "").trim().toLowerCase();
    const filtered = lastBatchItems.filter((it) => !q || String(it.filename || "").toLowerCase().includes(q));
    batchTableBody.innerHTML = "";
    if (!filtered.length) {
      batchTableBody.innerHTML = `<tr><td colspan="8" class="muted" style="text-align:center;padding:20px;">Tidak ada dokumen yang cocok dengan pencarian.</td></tr>`;
      return;
    }
    filtered.forEach((item, idx) => {
      const tr = document.createElement("tr");
      const statusBadge = item.status === "ok"
        ? `<span class="badge badge-ok">Berhasil</span>`
        : `<span class="badge badge-err">Gagal</span>`;
      const confVal = item.avg_confidence != null ? item.avg_confidence * 100 : null;
      const confCls = confVal == null ? "" : confVal >= 95 ? "badge-ok" : confVal >= 85 ? "badge-warn" : "badge-err";
      const confHtml = confVal != null ? `<span class="badge ${confCls}">${confVal.toFixed(1)}%</span>` : "—";
      const thumbCell = item.document_id
        ? `<div class="batch-row-thumb" data-open-doc="${item.document_id}" title="Klik untuk Preview Besar">📄</div>`
        : `<div class="batch-row-thumb" style="opacity:0.45;cursor:default;">✕</div>`;
      tr.innerHTML = `
        <td>${idx + 1}</td>
        <td>${thumbCell}</td>
        <td><strong>${escapeHtml(item.filename)}</strong></td>
        <td>${statusBadge}</td>
        <td>${item.processed_pages ?? "—"}</td>
        <td>${confHtml}</td>
        <td>${item.elapsed_seconds != null ? item.elapsed_seconds.toFixed(2) + " dtk" : "—"}</td>
        <td style="white-space:nowrap;">${item.document_id ? `<button class="btn btn-primary btn-sm" data-open-doc="${item.document_id}">👁️ Preview / Edit</button>` : `<span style="color:#dc2626;font-size:12px;">${escapeHtml(item.error || "Gagal")}</span>`}</td>
      `;
      batchTableBody.appendChild(tr);
      if (item.document_id) {
        const holder = tr.querySelector(".batch-row-thumb");
        if (holder) {
          const b64 = item.result && item.result.pages && item.result.pages[0] && item.result.pages[0].preview_base64;
          if (b64) {
            holder.innerHTML = `<img src="data:image/jpeg;base64,${b64}" alt="Preview" style="width:100%;height:100%;object-fit:cover;border-radius:7px;display:block;" />`;
          } else {
            loadBatchRowThumbnail(item.document_id, holder);
          }
        }
      }
    });
  }

  batchResultSearch?.addEventListener("input", renderBatchTableRows);

  function renderBatchResult(data) {
    const batch = data.batch;
    lastBatchId = batch.id;
    lastBatchItems = data.items || [];
    activeBatchItemIndex = -1;
    batchWorkspaceBar?.classList.add("hidden");
    emptyState.classList.add("hidden");
    resultsContainer.classList.add("hidden");
    exportActions.classList.add("hidden");
    metricsBar.classList.add("hidden");
    batchResultsContainer.classList.remove("hidden");
    batchExportActions.classList.remove("hidden");
    maskPiiPillWrap?.classList.remove("hidden");

    const okItems = lastBatchItems.filter((x) => x.status === "ok" && x.avg_confidence != null);
    const avgConf = okItems.length
      ? (okItems.reduce((a, x) => a + Number(x.avg_confidence || 0), 0) / okItems.length) * 100
      : 0;
    const totalSec = lastBatchItems.reduce((a, x) => a + Number(x.elapsed_seconds || 0), 0);

    batchSummaryBanner.innerHTML = `
      <span>📦 ${escapeHtml(batch.name)} • Jenis: <code>${escapeHtml(batch.doc_type.toUpperCase())}</code></span>
      <span style="font-size:12px;font-weight:600;color:#4338ca;">Total waktu proses: ${totalSec.toFixed(1)} detik</span>
    `;
    if (batchKpiRow) {
      batchKpiRow.innerHTML = `
        <div class="batch-kpi-card"><div class="batch-kpi-lbl">Total File</div><div class="batch-kpi-val">${batch.total_files}</div></div>
        <div class="batch-kpi-card"><div class="batch-kpi-lbl">Berhasil</div><div class="batch-kpi-val" style="color:#059669;">${batch.completed_files}</div></div>
        <div class="batch-kpi-card"><div class="batch-kpi-lbl">Gagal</div><div class="batch-kpi-val" style="color:${batch.failed_files > 0 ? "#dc2626" : "#64748b"};">${batch.failed_files}</div></div>
        <div class="batch-kpi-card"><div class="batch-kpi-lbl">Rata-rata Akurasi</div><div class="batch-kpi-val" style="color:#4f46e5;">${avgConf.toFixed(1)}%</div></div>
      `;
    }
    if (batchResultSearch) batchResultSearch.value = "";
    renderBatchTableRows();
  }

  batchTableBody.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-open-doc]");
    if (btn) openBatchItemInWorkspace(btn.dataset.openDoc);
  });

  // Batch export
  async function downloadAuthBlob(url, filename) {
    try {
      const res = await apiFetch(url);
      if (!res.ok) throw new Error("Gagal mengunduh file.");
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
      showToast(`Berhasil mengunduh ${filename}`, "success", 2600);
    } catch (err) {
      showToast(err.message || "Gagal mengunduh file.", "error", 4000);
    }
  }

  document.getElementById("exportBatchXlsxBtn").addEventListener("click", () => {
    if (!lastBatchId) return;
    const m = isMaskPiiEnabled();
    downloadAuthBlob(`/api/batches/${lastBatchId}/export/xlsx?mask_pii=${m}`, `batch_${lastBatchId.slice(0, 8)}${m ? "_masked" : ""}.xlsx`);
  });
  document.getElementById("exportBatchJsonBtn").addEventListener("click", () => {
    if (!lastBatchId) return;
    const m = isMaskPiiEnabled();
    downloadAuthBlob(`/api/batches/${lastBatchId}/export/json?mask_pii=${m}`, `batch_${lastBatchId.slice(0, 8)}${m ? "_masked" : ""}.json`);
  });

  // Single exports & tabs
  prevPageBtn.addEventListener("click", () => { if (currentPageIndex > 0) { currentPageIndex--; renderSingleResult(); } });
  nextPageBtn.addEventListener("click", () => { if (lastResult && currentPageIndex < lastResult.pages.length - 1) { currentPageIndex++; renderSingleResult(); } });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
      // Recalculate Fit Width once the tab becomes visible!
      if (btn.dataset.tab === "text" && currentImageObj && viewerState.main.zoomMode === "fit") {
        applyViewerSize("main");
      }
      if (btn.dataset.tab === "structured" && currentImageObj && viewerState.structured.zoomMode === "fit") {
        applyViewerSize("structured");
      }
    });
  });

  const copyTextBtn = document.getElementById("copyTextBtn");
  copyTextBtn.addEventListener("click", async () => {
    if (!lastResult) return;
    await copyToClipboard(ocrTextArea.value);
    const old = copyTextBtn.textContent;
    copyTextBtn.textContent = "Tersalin ✓";
    setTimeout(() => { copyTextBtn.textContent = old; }, 1400);
  });

  async function downloadSingleExport(fmt, btnEl) {
    if (!lastResult) return;
    syncCurrentEditsToResult();
    const baseName = (lastResult.filename || "ocr-result").replace(/\.[^.]+$/, "");
    const oldLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "..."; }
    try {
      const m = isMaskPiiEnabled();
      const payload = {
        ...lastResult,
        mask_pii: m,
        pages: fmt === "pdf"
          ? lastResult.pages
          : lastResult.pages.map(({ preview_base64, ...rest }) => rest),
      };
      const res = await apiFetch(`/api/export/${fmt}?mask_pii=${m}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(`Gagal export ke .${fmt.toUpperCase()}`);
      const disp = res.headers.get("Content-Disposition") || "";
      const fnMatch = disp.match(/filename="([^"]+)"/i);
      const downloadName = fnMatch ? fnMatch[1] : (fmt === "pdf" ? `${baseName}_searchable.pdf` : `${baseName}.${fmt}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = downloadName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`Berhasil mengunduh ${a.download}`, "success", 2600);
    } catch (err) {
      showError(err.message || `Gagal export .${fmt}`);
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = oldLabel; }
    }
  }
  const exportTxtBtn = document.getElementById("exportTxtBtn");
  const exportCsvBtn = document.getElementById("exportCsvBtn");
  const exportJsonBtn = document.getElementById("exportJsonBtn");
  const exportXlsxBtn = document.getElementById("exportXlsxBtn");
  const exportPdfBtn = document.getElementById("exportPdfBtn");
  exportTxtBtn.addEventListener("click", () => downloadSingleExport("txt", exportTxtBtn));
  if (exportCsvBtn) exportCsvBtn.addEventListener("click", () => downloadSingleExport("csv", exportCsvBtn));
  exportJsonBtn.addEventListener("click", () => downloadSingleExport("json", exportJsonBtn));
  exportXlsxBtn.addEventListener("click", () => downloadSingleExport("xlsx", exportXlsxBtn));
  if (exportPdfBtn) exportPdfBtn.addEventListener("click", () => downloadSingleExport("pdf", exportPdfBtn));

  // ==================== GUIDED 4-STEP DOCUMENT WORKFLOW & EXPORT GATE ====================
  const workflowBar = document.getElementById("workflowBar");
  const workflowStepsRow = document.getElementById("workflowStepsRow");
  const workflowValidationPanel = document.getElementById("workflowValidationPanel");

  function applyExportGateUI(canExport, reasonText = "", allowedFormats = null) {
    const fmtMap = [
      ["txt", exportTxtBtn],
      ["csv", exportCsvBtn],
      ["json", exportJsonBtn],
      ["xlsx", exportXlsxBtn],
      ["pdf", exportPdfBtn],
    ];
    const allowedSet = Array.isArray(allowedFormats) && allowedFormats.length
      ? new Set(allowedFormats.map((f) => String(f).toLowerCase()))
      : null;
    fmtMap.forEach(([fmtKey, btn]) => {
      if (!btn) return;
      if (allowedSet) {
        btn.classList.toggle("hidden", !allowedSet.has(fmtKey));
      } else {
        btn.classList.remove("hidden");
      }
      btn.disabled = !canExport;
      btn.style.opacity = canExport ? "1" : "0.52";
      btn.title = canExport
        ? `Unduh .${fmtKey.toUpperCase()}`
        : (reasonText || "🔒 Selesaikan validasi & klik 'Finalisasi & Buka Export' terlebih dahulu");
    });
  }

  async function refreshWorkflowState() {
    if (!lastResult || !workflowBar || !workflowStepsRow || !workflowValidationPanel) return;
    workflowBar.classList.remove("hidden");
    const page = (lastResult.pages && lastResult.pages[currentPageIndex]) || {};
    const s = page.structured || {};
    const docType = (lastResult.doc_type || s.document_type || "general").toLowerCase();

    try {
      const res = await apiFetch("/api/workflow/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          doc_type: docType,
          fields: s.fields || {},
          avg_confidence: Number(lastResult.avg_confidence || page.avg_confidence || 1.0),
          math_check: s.math_check || null,
          document_id: lastResult.document_id || null,
        }),
      });
      if (!res.ok) return;
      const wf = await res.json();

      const isFinalized = wf.verification_status === "approved";
      const isPendingAdmin = wf.workflow_stage === "pending_approval";
      const reqAdmin = Boolean(wf.require_admin_approval);
      const canExport = Boolean(wf.can_export);
      const wfMeta = wf.workflow || {};
      const dynSteps = Array.isArray(wfMeta.steps) && wfMeta.steps.length ? wfMeta.steps : null;

      applyExportGateUI(
        canExport,
        isPendingAdmin
          ? "🔒 Menunggu persetujuan Admin di Antrean Verifikasi"
          : "🔒 Lengkapi validasi & klik 'Finalisasi & Buka Export'",
        wfMeta.auto_export_formats || null
      );

      const mkStep = (num, label, state, roleTag = "") => {
        const bg = state === "done" ? "#dcfce7" : state === "active" ? "#e0e7ff" : state === "warn" ? "#fef3c7" : "#f1f5f9";
        const bd = state === "done" ? "#86efac" : state === "active" ? "#818cf8" : state === "warn" ? "#fcd34d" : "#cbd5e1";
        const fg = state === "done" ? "#166534" : state === "active" ? "#3730a3" : state === "warn" ? "#92400e" : "#64748b";
        const ico = state === "done" ? "✅" : state === "warn" ? "⚠️" : state === "active" ? "🔵" : "⚪";
        return `<span style="display:inline-flex;align-items:center;gap:5px;padding:5px 10px;border-radius:999px;font-size:12px;font-weight:700;background:${bg};border:1px solid ${bd};color:${fg};">${ico} ${num}. ${escapeHtml(label)}${roleTag}</span>`;
      };
      const arrow = `<span style="color:#94a3b8;font-weight:700;">→</span>`;
      const wfBadgeHtml = wfMeta.name
        ? `<span style="font-size:11.5px;font-weight:700;color:#4f46e5;background:#eef2ff;border:1px solid #c7d2fe;padding:4px 9px;border-radius:8px;margin-right:4px;">🔀 ${escapeHtml(wfMeta.name)}</span>`
        : "";
      const doneCount = dynSteps ? dynSteps.filter((st) => st.state === "done").length : (canExport ? 4 : (wf.valid ? 2 : 1));
      const totalStepsCount = dynSteps ? dynSteps.length : 4;
      const pctDone = Math.round((doneCount / Math.max(1, totalStepsCount)) * 100);
      const guideMsg = canExport
        ? "✅ Dokumen siap diexport! Klik salah satu tombol Export di kanan atas."
        : (reqAdmin
            ? "🛡️ Workflow ini mewajibkan Approval Admin. Klik 'Ajukan Approval Admin' setelah data diperiksa."
            : (wf.valid
                ? "👉 Semua validasi wajib lolos! Klik '✅ Finalisasi & Buka Export' untuk membuka unduhan."
                : "👉 Klik pil merah di bawah untuk melengkapi field wajib yang kosong, lalu klik '🔄 Cek Validasi'."));

      const stepsHtml = dynSteps
        ? dynSteps.map((st, idx) => mkStep(idx + 1, st.label, st.state || "idle", st.role === "admin" ? " [Admin]" : "")).join(arrow)
        : mkStep(1, "OCR Selesai", "done") + arrow +
          mkStep(2, wf.valid ? `Validasi Lolos (${wf.passed_count}/${wf.total_checks})` : `Validasi (${wf.blocking_count} Perlu Dicek)`, wf.valid ? "done" : "warn") + arrow +
          mkStep(3, isFinalized ? "Terfinalisasi" : (isPendingAdmin ? "Menunggu Approval" : "Finalisasi"), isFinalized ? "done" : (isPendingAdmin ? "warn" : (wf.valid ? "active" : "idle"))) + arrow +
          mkStep(4, canExport ? "🔓 Siap Export" : "🔒 Export Terkunci", canExport ? "done" : "idle");

      workflowStepsRow.innerHTML =
        `<div style="width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px;">` +
        `  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">${wfBadgeHtml}<span style="font-size:12px;color:#334155;font-weight:600;">${escapeHtml(guideMsg)}</span></div>` +
        `  <span style="font-size:11.5px;font-weight:800;color:${pctDone === 100 ? "#166534" : "#4338ca"};">${pctDone}% Selesai</span>` +
        `</div>` +
        `<div style="width:100%;height:5px;border-radius:999px;background:#e2e8f0;overflow:hidden;margin-bottom:8px;">` +
        `  <div style="width:${pctDone}%;height:100%;background:${pctDone === 100 ? "#16a34a" : "linear-gradient(90deg,#4f46e5,#0ea5e9)"};transition:width 0.25s;"></div>` +
        `</div>` +
        `<div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;width:100%;">${stepsHtml}</div>`;

      workflowValidationPanel.innerHTML = "";
      const checksWrap = document.createElement("div");
      checksWrap.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;flex:1;";
      (wf.checks || []).forEach((chk) => {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.style.cssText = chk.passed
          ? "padding:4px 9px;border-radius:8px;font-size:11.5px;font-weight:600;background:#f0fdf4;border:1px solid #bbf7d0;color:#166534;cursor:default;"
          : "padding:4px 9px;border-radius:8px;font-size:11.5px;font-weight:700;background:#fef2f2;border:1px solid #fecaca;color:#991b1b;cursor:pointer;";
        pill.textContent = `${chk.passed ? "✓" : "✕"} ${chk.label}`;
        pill.title = chk.message;
        if (!chk.passed && chk.field) {
          pill.addEventListener("click", () => {
            const tabBtn = document.querySelector('.tab-btn[data-tab="structured"]');
            if (tabBtn) tabBtn.click();
            setTimeout(() => {
              const targetInp = structuredContent.querySelector(`input[data-field="${chk.field}"]`);
              if (targetInp) {
                targetInp.focus();
                targetInp.scrollIntoView({ behavior: "smooth", block: "center" });
              }
            }, 60);
          });
        }
        checksWrap.appendChild(pill);
      });

      const actionsWrap = document.createElement("div");
      actionsWrap.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";

      const recheckBtn = document.createElement("button");
      recheckBtn.type = "button";
      recheckBtn.className = "btn btn-outline btn-sm";
      recheckBtn.textContent = "🔄 Cek Validasi";
      recheckBtn.addEventListener("click", () => refreshWorkflowState());
      actionsWrap.appendChild(recheckBtn);

      const activeStep = wf.active_step || null;
      const isRejected = wf.verification_status === "rejected";
      const totalRev = Number(wf.total_review_steps || 0);
      const curRevPos = Number(wf.current_review_pos || 0);
      const extDests = ((wf.workflow && wf.workflow.export_destinations) || []).filter((d) => d && d.enabled !== false);

      if (lastResult.document_id) {
        if (isRejected) {
          const resetBtn = document.createElement("button");
          resetBtn.type = "button";
          resetBtn.className = "btn btn-outline btn-sm";
          resetBtn.textContent = "🔄 Mulai Ulang Alur";
          resetBtn.addEventListener("click", () => runWorkflowTransition("reset", "", resetBtn));
          actionsWrap.appendChild(resetBtn);
        } else if (!canExport) {
          if (activeStep && totalRev > 0) {
            const appBtn = document.createElement("button");
            appBtn.type = "button";
            appBtn.className = "btn btn-success btn-sm";
            appBtn.textContent = `✅ Setujui: ${activeStep.label} (${curRevPos + 1}/${totalRev})`;
            appBtn.addEventListener("click", () => runWorkflowTransition("approve", "", appBtn));
            actionsWrap.appendChild(appBtn);

            if (activeStep.allow_reject !== false) {
              const rejBtn = document.createElement("button");
              rejBtn.type = "button";
              rejBtn.className = "btn btn-danger btn-sm";
              rejBtn.textContent = "❌ Tolak (Reject)";
              rejBtn.addEventListener("click", () => {
                const reason = prompt(`Alasan menolak tahap "${activeStep.label}":`, "Data belum sesuai dokumen asli");
                if (reason !== null) runWorkflowTransition("reject", reason, rejBtn);
              });
              actionsWrap.appendChild(rejBtn);
            }
          } else if (wf.valid) {
            const finBtn = document.createElement("button");
            finBtn.type = "button";
            finBtn.className = "btn btn-success btn-sm";
            finBtn.textContent = "✅ Finalisasi & Buka Export";
            finBtn.addEventListener("click", () => runWorkflowFinalize("finalize", finBtn));
            actionsWrap.appendChild(finBtn);
          } else {
            const subBtn = document.createElement("button");
            subBtn.type = "button";
            subBtn.className = "btn btn-secondary btn-sm";
            subBtn.textContent = "📨 Ajukan Approval Admin";
            subBtn.addEventListener("click", () => runWorkflowFinalize("submit_approval", subBtn));
            actionsWrap.appendChild(subBtn);
          }
        } else if (extDests.length > 0) {
          const pushBtn = document.createElement("button");
          pushBtn.type = "button";
          pushBtn.className = "btn btn-primary btn-sm";
          pushBtn.textContent = `🚀 Kirim ke Tujuan Export (${extDests.length})`;
          pushBtn.addEventListener("click", async () => {
            pushBtn.disabled = true; pushBtn.textContent = "⏳ Mengirim...";
            try {
              const r = await apiFetch(`/api/history/${lastResult.document_id}/dispatch-export`, { method: "POST" });
              const d = await r.json();
              const summary = (d.results || []).map((x) => `${x.ok ? "✅" : "❌"} ${x.name}: ${x.detail}`).join(" • ");
              showToast(summary || "Export terkirim!", (d.results || []).every((x) => x.ok) ? "success" : "error", 5000);
            } catch {
              showToast("Gagal mengirim export ke tujuan eksternal.", "error");
            } finally {
              pushBtn.disabled = false; pushBtn.textContent = `🚀 Kirim ke Tujuan Export (${extDests.length})`;
            }
          });
          actionsWrap.appendChild(pushBtn);
        }
      }

      workflowValidationPanel.appendChild(checksWrap);
      workflowValidationPanel.appendChild(actionsWrap);

      // Show approval/rejection audit history trail inside Workflow Bar if present
      const hist = (wf.workflow_state && Array.isArray(wf.workflow_state.history)) ? wf.workflow_state.history : [];
      if (hist.length) {
        const histDiv = document.createElement("div");
        histDiv.style.cssText = "width:100%;margin-top:8px;padding-top:8px;border-top:1px dashed #cbd5e1;font-size:11.5px;color:#475569;display:flex;gap:8px;flex-wrap:wrap;";
        histDiv.innerHTML = `<strong style="color:#334155;">Riwayat Alur:</strong>` + hist.slice(-4).map((h) => {
          const ico = h.action === "approve" ? "✅" : h.action === "reject" ? "❌" : "🔄";
          const col = h.action === "reject" ? "#b91c1c" : "#047857";
          return `<span style="background:#fff;border:1px solid #e2e8f0;padding:2px 7px;border-radius:6px;color:${col};">${ico} <strong>${escapeHtml(h.step_label || h.action)}</strong> oleh ${escapeHtml(h.actor)}${h.note ? ` — "${escapeHtml(h.note)}"` : ""}</span>`;
        }).join("");
        workflowValidationPanel.appendChild(histDiv);
      }
    } catch {}
  }

  async function runWorkflowTransition(action, note, btnEl) {
    if (!lastResult || !lastResult.document_id) return;
    syncCurrentEditsToResult();
    const page = (lastResult.pages && lastResult.pages[currentPageIndex]) || {};
    const oldTxt = btnEl ? btnEl.textContent : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "⏳ Memproses..."; }
    try {
      const res = await apiFetch(`/api/workflow/${lastResult.document_id}/transition`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          note: note || "",
          doc_type: lastResult.doc_type,
          full_text: lastResult.pages.map((p) => p.full_text || "").join("\n\n"),
          structured_data: page.structured || {},
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal memproses tahap workflow.");
      lastResult.verification_status = data.verification_status;
      if (data.status === "step_approved") {
        showToast(`✅ Tahap disetujui! Lanjut ke: ${data.next_step?.label || "Verifikator berikutnya"}.`, "success", 3600);
      } else if (data.status === "finalized") {
        const dispMsg = (data.dispatch_results || []).length
          ? " • Auto-Export: " + data.dispatch_results.map((x) => `${x.ok ? "✅" : "❌"} ${x.name}`).join(", ")
          : "";
        showSuccess(`✅ Seluruh tahap disetujui & Export terbuka!${dispMsg}`);
      } else if (data.status === "rejected") {
        showToast(`❌ Dokumen ditolak (${data.reject_action || "reject"}).`, "error", 3800);
      } else {
        showToast("🔄 Alur workflow di-reset ke tahap awal.", "info", 3000);
      }
      await refreshWorkflowState();
    } catch (err) {
      showError(err.message || "Gagal memproses tahap workflow.");
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = oldTxt; }
    }
  }

  async function runWorkflowFinalize(action, btnEl) {
    if (!lastResult || !lastResult.document_id) return;
    syncCurrentEditsToResult();
    const page = (lastResult.pages && lastResult.pages[currentPageIndex]) || {};
    const oldTxt = btnEl ? btnEl.textContent : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "⏳ Memproses..."; }
    try {
      const res = await apiFetch(`/api/workflow/${lastResult.document_id}/finalize`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          doc_type: lastResult.doc_type,
          full_text: lastResult.pages.map((p) => p.full_text || "").join("\n\n"),
          structured_data: page.structured || {},
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal memproses workflow.");
      lastResult.verification_status = data.verification_status;
      if (action === "finalize") {
        showSuccess("✅ Dokumen lolos validasi & difinalisasi! Seluruh tombol Export (.TXT, .JSON, .XLSX, .PDF) kini terbuka.");
      } else {
        showToast("📨 Dokumen dikirim ke Antrean Approval Admin.", "info", 3500);
      }
      await refreshWorkflowState();
    } catch (err) {
      showError(err.message || "Gagal memproses workflow.");
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = oldTxt; }
    }
  }

  // ==================== DYNAMIC DOCUMENT CLASSES & TEMPLATE DROPDOWN ====================
  async function loadDynamicClasses() {
    try {
      const res = await apiFetch("/api/classes?active_only=true");
      if (!res.ok) return;
      const data = await res.json();
      const classes = data.items || [];
      window._activeDocClasses = classes;
      if (!classes.length || !docTypeGroup) return;

      const allowedCodes = new Set(classes.map((c) => c.code));
      if (selectedDocType !== "auto" && !allowedCodes.has(selectedDocType)) {
        selectedDocType = "auto";
      }

      const me = window._currentAuthUser || null;
      const isRestricted = me && me.role !== "admin" && Array.isArray(me.allowed_doc_types) && me.allowed_doc_types.length > 0;
      docTypeGroup.innerHTML = "";
      const autoBtn = document.createElement("button");
      autoBtn.type = "button";
      autoBtn.className = selectedDocType === "auto" ? "doc-chip chip-wide active" : "doc-chip chip-wide";
      autoBtn.dataset.type = "auto";
      autoBtn.innerHTML = isRestricted
        ? `<span class="chip-title">✨ Auto-Deteksi (Akses Terbatas)</span><span class="chip-desc">Khusus Class diizinkan: ${escapeHtml(classes.map((c) => c.name).join(", "))}</span>`
        : `<span class="chip-title">✨ Auto-Deteksi Jenis Dokumen</span><span class="chip-desc">Otomatis mengenali KTP, Invoice, NPWP, Surat Jalan, dll.</span>`;
      docTypeGroup.appendChild(autoBtn);

      classes.forEach((c) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = selectedDocType === c.code ? "doc-chip active" : "doc-chip";
        btn.dataset.type = c.code;
        btn.innerHTML = `<span class="chip-title">${escapeHtml(c.icon || "📄")} ${escapeHtml(c.name)}</span><span class="chip-desc">${escapeHtml((c.description || "").slice(0, 34))}</span>`;
        docTypeGroup.appendChild(btn);
      });
    } catch {}
  }

  async function loadTemplateDropdown() {
    try {
      const res = await apiFetch("/api/templates");
      if (!res.ok) return;
      const data = await res.json();
      const prev = templateSelect.value || "auto";
      templateSelect.innerHTML = `
        <option value="auto">Auto-Detect Template (berdasarkan kata kunci)</option>
        <option value="none">Tanpa Template (Parser Bawaan)</option>
      `;
      (data.items || []).forEach((t) => {
        if (!t.is_active) return;
        const opt = document.createElement("option");
        opt.value = t.id;
        opt.textContent = `Template: ${t.name} (${(t.fields_schema || []).length} field)`;
        templateSelect.appendChild(opt);
      });
      templateSelect.value = prev;
    } catch {}
  }

  // ==================== XL BATCH PREVIEW & EDIT MODAL ====================
  const editModalPreviewImg = document.getElementById("editModalPreviewImg");
  const editModalNoImg = document.getElementById("editModalNoImg");
  const editZoomLabel = document.getElementById("editZoomLabel");
  const editFieldsFormWrap = document.getElementById("editFieldsFormWrap");
  const batchModalPos = document.getElementById("batchModalPos");
  const batchModalPrevBtn = document.getElementById("batchModalPrevBtn");
  const batchModalNextBtn = document.getElementById("batchModalNextBtn");
  let editZoomScale = 0;
  let editRotation = 0;
  let editPreviewObjectUrl = null;

  function applyEditPreviewTransform() {
    if (!editModalPreviewImg || editModalPreviewImg.classList.contains("hidden")) return;
    if (editZoomScale === 0) {
      editModalPreviewImg.classList.remove("zoomed");
      editModalPreviewImg.style.width = "100%";
      if (editZoomLabel) editZoomLabel.textContent = "Fit";
    } else {
      editModalPreviewImg.classList.add("zoomed");
      const natW = editModalPreviewImg.naturalWidth || 900;
      editModalPreviewImg.style.width = `${Math.round(natW * editZoomScale)}px`;
      if (editZoomLabel) editZoomLabel.textContent = `${Math.round(editZoomScale * 100)}%`;
    }
    editModalPreviewImg.style.transform = editRotation ? `rotate(${editRotation}deg)` : "";
  }

  document.getElementById("editZoomIn")?.addEventListener("click", () => {
    editZoomScale = editZoomScale === 0 ? 1.25 : Math.min(3.0, +(editZoomScale + 0.25).toFixed(2));
    applyEditPreviewTransform();
  });
  document.getElementById("editZoomOut")?.addEventListener("click", () => {
    editZoomScale = editZoomScale === 0 ? 0.75 : Math.max(0.4, +(editZoomScale - 0.25).toFixed(2));
    applyEditPreviewTransform();
  });
  document.getElementById("editZoomFit")?.addEventListener("click", () => { editZoomScale = 0; applyEditPreviewTransform(); });
  document.getElementById("editZoom100")?.addEventListener("click", () => { editZoomScale = 1.0; applyEditPreviewTransform(); });
  document.getElementById("editRotateBtn")?.addEventListener("click", () => { editRotation = (editRotation + 90) % 360; applyEditPreviewTransform(); });
  editModalPreviewImg?.addEventListener("click", () => { editZoomScale = editZoomScale === 0 ? 1.5 : 0; applyEditPreviewTransform(); });

  function switchEditModalTab(tabKey) {
    document.querySelectorAll("#editModalTabs .editor-tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.etab === tabKey);
    });
    document.getElementById("editTabFields")?.classList.toggle("hidden", tabKey !== "fields");
    document.getElementById("editTabJson")?.classList.toggle("hidden", tabKey !== "json");
    document.getElementById("editTabText")?.classList.toggle("hidden", tabKey !== "text");
    if (tabKey === "fields") renderEditFieldsFormFromJson();
  }
  document.getElementById("editModalTabs")?.addEventListener("click", (e) => {
    const b = e.target.closest(".editor-tab-btn");
    if (b) switchEditModalTab(b.dataset.etab);
  });

  function renderEditFieldsFormFromJson() {
    if (!editFieldsFormWrap) return;
    let parsed = {};
    try { parsed = JSON.parse(editStructuredJson.value || "{}"); } catch { parsed = {}; }
    const fields = parsed.fields && typeof parsed.fields === "object" ? parsed.fields : {};
    const keys = Object.keys(fields);
    if (!keys.length) {
      editFieldsFormWrap.innerHTML = `<p class="muted" style="padding:12px;">Dokumen ini tidak memiliki field terstruktur. Gunakan tab <strong>Teks Lengkap (OCR)</strong> atau <strong>JSON</strong>.</p>`;
      return;
    }
    editFieldsFormWrap.innerHTML = keys.map((k) => {
      const rawVal = fields[k];
      const strVal = rawVal === null || rawVal === undefined ? "" : String(rawVal);
      const emptyCls = !strVal.trim() ? "field-empty-warn" : "";
      const label = k.replace(/_/g, " ");
      return `
        <div class="edit-field-row">
          <label for="u_ef_${escapeHtml(k)}">${escapeHtml(label)}</label>
          <input id="u_ef_${escapeHtml(k)}" data-ef-key="${escapeHtml(k)}" type="text" class="${emptyCls}" value="${escapeHtml(strVal)}" placeholder="(kosong)" />
        </div>
      `;
    }).join("");
  }

  editFieldsFormWrap?.addEventListener("input", (e) => {
    const inp = e.target.closest("[data-ef-key]");
    if (!inp) return;
    const key = inp.dataset.efKey;
    const val = inp.value;
    inp.classList.toggle("field-empty-warn", !val.trim());
    try {
      const parsed = JSON.parse(editStructuredJson.value || "{}");
      if (!parsed.fields || typeof parsed.fields !== "object") parsed.fields = {};
      parsed.fields[key] = val.trim() ? val : null;
      editStructuredJson.value = JSON.stringify(parsed, null, 2);
    } catch {}
  });

  function getBatchDocIds() {
    return lastBatchItems.filter((x) => x.document_id).map((x) => x.document_id);
  }

  function updateBatchModalNav(docId) {
    const ids = getBatchDocIds();
    const idx = ids.indexOf(docId);
    const hasNav = ids.length > 1 && idx >= 0;
    if (batchModalPos) {
      batchModalPos.textContent = hasNav ? `Dokumen ${idx + 1} / ${ids.length}` : "";
      batchModalPos.classList.toggle("hidden", !hasNav);
    }
    if (batchModalPrevBtn) {
      batchModalPrevBtn.classList.toggle("hidden", !hasNav);
      batchModalPrevBtn.disabled = idx <= 0;
    }
    if (batchModalNextBtn) {
      batchModalNextBtn.classList.toggle("hidden", !hasNav);
      batchModalNextBtn.disabled = idx < 0 || idx >= ids.length - 1;
    }
  }

  batchModalPrevBtn?.addEventListener("click", () => {
    const ids = getBatchDocIds();
    const idx = ids.indexOf(editingDocId);
    if (idx > 0) openEditModal(ids[idx - 1]);
  });
  batchModalNextBtn?.addEventListener("click", () => {
    const ids = getBatchDocIds();
    const idx = ids.indexOf(editingDocId);
    if (idx >= 0 && idx < ids.length - 1) openEditModal(ids[idx + 1]);
  });

  async function openEditModal(docId) {
    editingDocId = docId;
    editZoomScale = 0;
    editRotation = 0;
    editModalMsg.classList.add("hidden");
    editModalErr.classList.add("hidden");
    if (editPreviewObjectUrl) {
      URL.revokeObjectURL(editPreviewObjectUrl);
      editPreviewObjectUrl = null;
    }
    if (editModalPreviewImg) editModalPreviewImg.classList.add("hidden");
    if (editModalNoImg) {
      editModalNoImg.innerHTML = `<div style="font-size:28px;opacity:0.7;margin-bottom:6px;">🖼️</div><div style="font-weight:600;color:#e2e8f0;">Memuat preview gambar...</div>`;
      editModalNoImg.classList.remove("hidden");
    }

    const res = await apiFetch(`/api/history/${docId}`);
    const doc = await res.json();
    editModalTitle.textContent = doc.filename;
    editModalMeta.textContent = `Jenis: ${doc.doc_type.toUpperCase()} • Akurasi: ${(doc.avg_confidence * 100).toFixed(1)}% • Dibuat: ${formatDate(doc.created_at)}`;
    editFullText.value = doc.full_text || "";
    editStructuredJson.value = JSON.stringify(doc.structured_data || {}, null, 2);
    renderEditFieldsFormFromJson();
    switchEditModalTab("fields");
    updateBatchModalNav(docId);
    editModal.classList.remove("hidden");

    if (doc.has_preview && editModalPreviewImg) {
      try {
        const imgRes = await apiFetch(`/api/history/${docId}/preview`);
        if (imgRes.ok) {
          editPreviewObjectUrl = URL.createObjectURL(await imgRes.blob());
          editModalPreviewImg.onload = () => applyEditPreviewTransform();
          editModalPreviewImg.src = editPreviewObjectUrl;
          editModalPreviewImg.classList.remove("hidden");
          editModalNoImg?.classList.add("hidden");
          return;
        }
      } catch {}
    }
    if (editModalNoImg) {
      editModalNoImg.innerHTML = `<div style="font-size:28px;opacity:0.7;margin-bottom:6px;">🖼️</div><div style="font-weight:600;color:#e2e8f0;">Preview gambar tidak tersedia untuk dokumen ini.</div>`;
    }
  }

  if (closeEditModal) closeEditModal.addEventListener("click", () => editModal.classList.add("hidden"));
  if (saveModalBtn) {
    saveModalBtn.addEventListener("click", async () => {
      if (!editingDocId) return;
      editModalMsg.classList.add("hidden");
      editModalErr.classList.add("hidden");
      let parsedStruct;
      try {
        parsedStruct = JSON.parse(editStructuredJson.value || "{}");
      } catch {
        editModalErr.textContent = "Format JSON Data Terstruktur tidak valid.";
        editModalErr.classList.remove("hidden");
        return;
      }
      const res = await apiFetch(`/api/history/${editingDocId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ full_text: editFullText.value, structured_data: parsedStruct }),
      });
      if (res.ok) {
        const d = await res.json();
        const ll = d.layout_learning;
        const llCount = (ll && ll.learned_fields && ll.learned_fields.length) || 0;
        let msg = "Perubahan berhasil disimpan ke PostgreSQL!";
        if (llCount > 0) {
          msg = `Tersimpan! 🧠 Auto-Layout Learning mempelajari posisi ${llCount} field (${ll.learned_fields.join(", ")})!`;
        } else if (d.captured_learning_count) {
          msg = `Tersimpan! ${d.captured_learning_count} kandidat aturan masuk ke Learning Center Admin.`;
        }
        editModalMsg.textContent = msg;
        editModalMsg.classList.remove("hidden");
        showToast(msg, "success");
      } else {
        editModalErr.textContent = "Gagal menyimpan perubahan.";
        editModalErr.classList.remove("hidden");
      }
    });
  }

  const mTxt = document.getElementById("modalExpTxt");
  const mJson = document.getElementById("modalExpJson");
  const mXlsx = document.getElementById("modalExpXlsx");
  const mPdf = document.getElementById("modalExpPdf");
  if (mTxt) mTxt.addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/txt`, `${editModalTitle.textContent}.txt`));
  if (mJson) mJson.addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/json`, `${editModalTitle.textContent}.json`));
  if (mXlsx) mXlsx.addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/xlsx`, `${editModalTitle.textContent}.xlsx`));
  if (mPdf) mPdf.addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/pdf`, `${editModalTitle.textContent}_searchable.pdf`));

  function formatDate(iso) {
    if (!iso) return "—";
    return new Date(iso).toLocaleString("id-ID");
  }
  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }
})();
