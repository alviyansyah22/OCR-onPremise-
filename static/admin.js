(() => {
  const TOKEN_KEY = "ocr_onprem_token";

  const loginOverlay = document.getElementById("loginOverlay");
  const forbiddenOverlay = document.getElementById("forbiddenOverlay");
  const loginForm = document.getElementById("loginForm");
  const loginUsername = document.getElementById("loginUsername");
  const loginPassword = document.getElementById("loginPassword");
  const loginError = document.getElementById("loginError");
  const adminUserLabel = document.getElementById("adminUserLabel");
  const adminEnginePill = document.getElementById("adminEnginePill");
  const adminDbPill = document.getElementById("adminDbPill");
  const pageHeading = document.getElementById("pageHeading");
  const pageSubheading = document.getElementById("pageSubheading");
  const sidebarPendingBadge = document.getElementById("sidebarPendingBadge");
  const sidebarVerifyBadge = document.getElementById("sidebarVerifyBadge");
  const globalToast = document.getElementById("globalToast");

  let activeSection = "dashboard";
  let learningRulesCache = [];
  let previewingRuleId = null;
  let editingDocId = null;

  const SECTION_META = {
    dashboard: ["Dashboard", "Ringkasan performa OCR on-premise, akurasi, learning, dan aktivitas sistem."],
    verification: ["Antrean Verifikasi", "Tinjau dokumen dengan akurasi rendah atau field wajib kosong sebelum finalisasi."],
    classes: ["Class & Metadata Dokumen", "Kelola jenis dokumen dinamis, skema field metadata, auto-klasifikasi, dan retensi khusus per class."],
    workflows: ["Workflow Builder Dinamis", "Rancang alur OCR, validasi, approval, dan kunci export secara fleksibel untuk setiap Class dokumen."],
    templates: ["Template Layout", "Buat & kelola template posisi kotak field otomatis untuk dokumen/vendor tetap."],
    learning: ["Learning Center", "Persetujuan Admin atas koreksi manual & pelacakan statistik pemakaian aturan."],
    vocabulary: ["Kamus & Dataset Lokal", "Kelola kosakata vendor, nama, wilayah, dan produk untuk pemisah spasi otomatis."],
    history: ["Riwayat & Edit Dokumen", "Pencarian, preview gambar, koreksi manual, dan export ulang dari PostgreSQL."],
    batches: ["Monitor Batch Upload", "Pantau seluruh pekerjaan batch upload dan unduh Excel / JSON gabungan."],
    deliveries: ["Delivery Log & Async Queue", "Pantau pengiriman Workflow ke SQL/REST API/Folder, retry gagal, dan monitor Async OCR Jobs."],
    webhooks: ["Webhooks & Integrasi", "Kirim JSON hasil OCR secara otomatis ke ERP, Laravel, Odoo, atau n8n."],
    users: ["User & Permission", "Kelola akun Administrator/Operator, isolasi departemen/class, dan izin akses granular."],
    settings: ["Pengaturan & Backup", "Atur ukuran file, halaman PDF, retensi storage, serta backup/restore konfigurasi CMS."],
    enterprise: ["Enterprise & Lisensi Offline", "Kelola Lisensi Hardware-Bound, Email/IMAP Watcher lokal, dan koneksi Active Directory / LDAP."],
    apikeys: ["API Keys", "Kelola kunci integrasi eksternal (ERP, Laravel, Node.js, Python, n8n)."],
    audit: ["Audit Log", "Jejak keamanan dan seluruh aktivitas pengguna on-premise."],
  };

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  function showToast(msg, type = "success", duration = 3200) {
    if (!globalToast) return;
    globalToast.textContent = msg;
    globalToast.className = `global-toast toast-${type}`;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => globalToast.classList.add("hidden"), duration);
  }

  async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(url, { ...options, headers });
    if (res.status === 401) {
      localStorage.removeItem(TOKEN_KEY);
      loginOverlay.classList.remove("hidden");
      throw new Error("Sesi berakhir, silakan login ulang.");
    }
    if (res.status === 403) {
      forbiddenOverlay.classList.remove("hidden");
      throw new Error("Akses khusus Administrator.");
    }
    return res;
  }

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
      showToast(`Berhasil mengunduh ${filename}`, "success");
    } catch (err) {
      showToast(err.message || "Gagal mengunduh file.", "error");
    }
  }

  // ==================== AUTH & BOOTSTRAP ====================
  async function bootstrapAdmin() {
    try {
      const hRes = await fetch("/api/health");
      const h = await hRes.json();
      const availCount = (h.engines || []).filter((e) => e.available).length;
      adminEnginePill.textContent = availCount > 1 ? "PaddleOCR + Tesseract + Hybrid" : h.engine;
      adminEnginePill.className = "status-pill status-ready";
      if (h.database && h.database.connected) {
        adminDbPill.textContent = `DB: ${h.database.info}`;
        adminDbPill.className = "status-pill status-ready";
      } else {
        adminDbPill.textContent = "DB Terputus";
        adminDbPill.className = "status-pill status-error";
      }

      if (h.auth_required) {
        if (!getToken()) {
          window.location.replace("/login?next=/admin");
          return;
        }
        const meRes = await apiFetch("/api/auth/me");
        const me = await meRes.json();
        adminUserLabel.textContent = me.actor;
        if (typeof applyAdminSidebarPermissions === "function") applyAdminSidebarPermissions(me.permissions || {});
        const avEl = document.querySelector(".cms-user-avatar");
        if (avEl && me.actor) avEl.textContent = String(me.actor).trim().charAt(0).toUpperCase() || "A";
        if (me.role !== "admin") {
          forbiddenOverlay.classList.remove("hidden");
          return;
        }
        loginOverlay.classList.add("hidden");
      }
      loadSection(activeSection);
    } catch {
      adminEnginePill.textContent = "Server offline";
      adminEnginePill.className = "status-pill status-error";
    }
  }

  function maybeShowDefaultPasswordBanner(mustChange) {
    const existing = document.getElementById("mustChangePwBanner");
    if (!mustChange) {
      if (existing) existing.remove();
      return;
    }
    if (existing) return;
    const bar = document.createElement("div");
    bar.id = "mustChangePwBanner";
    bar.style.cssText =
      "display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;" +
      "padding:10px 16px;margin:0 0 14px 0;border-radius:10px;background:#fef2f2;border:1.5px solid #fca5a5;color:#991b1b;font-size:12.5px;";
    bar.innerHTML =
      `<div><strong>🔑 Peringatan Keamanan:</strong> Anda masih memakai password default (<code>Admin@1234</code>). Segera ganti dengan password kuat (≥8 karakter, huruf besar, kecil, angka &amp; simbol).</div>` +
      `<div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">` +
      `  <input id="chgPwOld" type="password" placeholder="Password saat ini" style="padding:5px 8px;border:1px solid #fca5a5;border-radius:6px;font-size:12px;width:135px;" />` +
      `  <input id="chgPwNew" type="password" placeholder="Password baru kuat" style="padding:5px 8px;border:1px solid #fca5a5;border-radius:6px;font-size:12px;width:155px;" />` +
      `  <button id="chgPwSubmitBtn" type="button" class="btn btn-danger btn-sm">Simpan Password Baru</button>` +
      `</div>`;
    const main = document.querySelector(".cms-content") || document.body;
    main.prepend(bar);
    bar.querySelector("#chgPwSubmitBtn").addEventListener("click", async () => {
      const cur = bar.querySelector("#chgPwOld").value;
      const nw = bar.querySelector("#chgPwNew").value;
      if (!cur || !nw) { showToast("Isi password saat ini dan password baru.", "error"); return; }
      const r = await apiFetch("/api/auth/change-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: cur, new_password: nw }),
      });
      const d = await r.json();
      if (!r.ok) { showToast(d.detail || "Gagal mengganti password.", "error", 4500); return; }
      bar.remove();
      showToast("🔐 Password berhasil diperbarui dengan aman!", "success", 3500);
    });
  }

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
      adminUserLabel.textContent = data.user.username;
      loginOverlay.classList.add("hidden");
      loginPassword.value = "";
      if (data.user.role !== "admin") {
        forbiddenOverlay.classList.remove("hidden");
        return;
      }
      forbiddenOverlay.classList.add("hidden");
      maybeShowDefaultPasswordBanner(Boolean(data.user.must_change_password));
      loadSection(activeSection);
    } catch (err) {
      loginError.textContent = err.message;
      loginError.classList.remove("hidden");
    }
  });

  async function doLogout() {
    try { await apiFetch("/api/auth/logout", { method: "POST" }); } catch {}
    localStorage.removeItem(TOKEN_KEY);
    window.location.replace("/login?logged_out=1");
  }
  document.getElementById("adminLogoutBtn").addEventListener("click", doLogout);
  document.getElementById("forbiddenLogoutBtn").addEventListener("click", doLogout);

  // ==================== SIDEBAR NAVIGATION ====================
  function switchSection(sec) {
    activeSection = sec;
    document.querySelectorAll(".cms-nav-item").forEach((b) => {
      b.classList.toggle("active", b.dataset.section === sec);
    });
    document.querySelectorAll(".cms-section").forEach((el) => {
      el.classList.toggle("hidden", el.id !== `sec-${sec}`);
    });
    const [title, sub] = SECTION_META[sec] || ["Admin CMS", ""];
    pageHeading.textContent = title;
    pageSubheading.textContent = sub;
    loadSection(sec);
  }

  function loadSection(sec) {
    if (sec === "dashboard") loadDashboard();
    if (sec === "verification") loadVerificationQueue();
    if (sec === "classes") loadDocumentClasses();
    if (sec === "workflows") loadWorkflows();
    if (sec === "templates") { loadTemplates(); loadTemplateClassOptions(); }
    if (sec === "learning") { loadLearningRules(); loadLearningHealth(); }
    if (sec === "vocabulary") loadVocabulary();
    if (sec === "history") loadHistory();
    if (sec === "batches") loadBatches();
    if (sec === "deliveries") loadDeliveriesAndAsync();
    if (sec === "webhooks") loadWebhooks();
    if (sec === "users") loadUsers();
    if (sec === "settings") { loadSystemSettings(); loadGeminiSettings(); }
    if (sec === "enterprise") loadEnterpriseHub();
    if (sec === "apikeys") loadApiKeys();
    if (sec === "audit") loadAuditLogs();
  }

  document.getElementById("cmsNav").addEventListener("click", (e) => {
    const btn = e.target.closest(".cms-nav-item");
    if (btn && btn.dataset.section) switchSection(btn.dataset.section);
  });
  document.getElementById("refreshCurrentBtn").addEventListener("click", () => loadSection(activeSection));
  document.getElementById("jumpLearningBtn").addEventListener("click", () => switchSection("learning"));
  document.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchSection(btn.dataset.jump));
  });

  // ==================== 1. DASHBOARD ANALITIK EKSEKUTIF (100% OFFLINE SVG) ====================
  function formatIdrShort(val) {
    const n = Number(val || 0);
    if (n >= 1e12) return `Rp ${(n / 1e12).toFixed(2)} T`;
    if (n >= 1e9) return `Rp ${(n / 1e9).toFixed(2)} M`;
    if (n >= 1e6) return `Rp ${(n / 1e6).toFixed(1)} Jt`;
    if (n >= 1e3) return `Rp ${Math.round(n).toLocaleString("id-ID")}`;
    return `Rp ${Math.round(n)}`;
  }

  function formatIdrFull(val) {
    return `Rp ${Math.round(Number(val || 0)).toLocaleString("id-ID")}`;
  }

  function renderTrendSvgChart(container, trend) {
    if (!container) return;
    if (!trend || !trend.length) {
      container.innerHTML = `<p class="muted">Belum ada data tren dokumen.</p>`;
      return;
    }
    const W = 640, H = 215, padL = 38, padR = 16, padT = 18, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxV = Math.max(4, ...trend.map((t) => Number(t.count || 0)));
    const stepX = trend.length > 1 ? plotW / (trend.length - 1) : plotW;

    const pts = trend.map((t, i) => {
      const x = padL + (trend.length > 1 ? i * stepX : plotW / 2);
      const y = padT + plotH - (Number(t.count || 0) / maxV) * plotH;
      return { x, y, ...t };
    });

    const linePath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const areaPath = `${linePath} L${pts[pts.length - 1].x.toFixed(1)},${(padT + plotH).toFixed(1)} L${pts[0].x.toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

    // Horizontal gridlines (4 levels)
    let grids = "";
    for (let g = 0; g <= 3; g++) {
      const val = Math.round((maxV / 3) * g);
      const gy = padT + plotH - (g / 3) * plotH;
      grids += `<line x1="${padL}" y1="${gy.toFixed(1)}" x2="${W - padR}" y2="${gy.toFixed(1)}" stroke="#e2e8f0" stroke-dasharray="4 4" stroke-width="1"/>`;
      grids += `<text x="${padL - 8}" y="${(gy + 4).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#64748b">${val}</text>`;
    }

    // X-axis labels (thin out automatically for 30/90 days)
    const labelEvery = trend.length > 40 ? 10 : trend.length > 16 ? 4 : trend.length > 10 ? 2 : 1;
    let xLabels = "";
    pts.forEach((p, i) => {
      if (i % labelEvery === 0 || i === pts.length - 1) {
        xLabels += `<text x="${p.x.toFixed(1)}" y="${H - 10}" text-anchor="middle" font-size="10" fill="#64748b">${escapeHtml(p.label)}</text>`;
      }
    });

    // Data point circles with native hover tooltip
    let dots = "";
    pts.forEach((p) => {
      const tip = `${p.date}: ${p.count} dokumen (Lolos: ${p.approved || 0}, Review: ${p.needs_review || 0})`;
      const r = trend.length > 35 ? 2.8 : 4.2;
      dots += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${r}" fill="#4f46e5" stroke="#ffffff" stroke-width="1.8" style="cursor:pointer;"><title>${escapeHtml(tip)}</title></circle>`;
      if (p.count > 0 && trend.length <= 16) {
        dots += `<text x="${p.x.toFixed(1)}" y="${(p.y - 8).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="#312e81">${p.count}</text>`;
      }
    });

    container.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;overflow:visible;">
        <defs>
          <linearGradient id="ocrTrendGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#4f46e5" stop-opacity="0.28"/>
            <stop offset="100%" stop-color="#4f46e5" stop-opacity="0.02"/>
          </linearGradient>
        </defs>
        ${grids}
        <path d="${areaPath}" fill="url(#ocrTrendGrad)"/>
        <path d="${linePath}" fill="none" stroke="#4f46e5" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>
        ${dots}
        ${xLabels}
      </svg>
    `;
  }

  function renderVerificationDonut(container, ratio) {
    if (!container) return;
    const total = Number(ratio?.total || 0);
    const app = Number(ratio?.approved || 0);
    const rev = Number(ratio?.needs_review || 0);
    const rej = Number(ratio?.rejected || 0);
    const autoPct = Number(ratio?.auto_pass_pct || 0);

    const R = 62, C = 2 * Math.PI * R;
    const segs = [
      { val: app, color: "#16a34a", label: "Lolos Otomatis / Disetujui", pct: ratio?.auto_pass_pct ?? 0 },
      { val: rev, color: "#f59e0b", label: "Perlu Verifikasi Admin", pct: ratio?.needs_review_pct ?? 0 },
      { val: rej, color: "#dc2626", label: "Ditolak", pct: ratio?.rejected_pct ?? 0 },
    ];

    let offset = 0;
    let circles = `<circle cx="80" cy="80" r="${R}" fill="none" stroke="#e2e8f0" stroke-width="18"/>`;
    if (total > 0) {
      segs.forEach((s) => {
        if (s.val <= 0) return;
        const len = (s.val / total) * C;
        circles += `<circle cx="80" cy="80" r="${R}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${len.toFixed(2)} ${(C - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 80 80)"><title>${escapeHtml(s.label)}: ${s.val} dok (${s.pct}%)</title></circle>`;
        offset += len;
      });
    }

    const legendHtml = segs
      .map(
        (s) => `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:12.5px;padding:4px 0;">
            <span style="display:flex;align-items:center;gap:7px;color:#334155;">
              <span style="width:10px;height:10px;border-radius:50%;background:${s.color};display:inline-block;"></span>
              ${escapeHtml(s.label)}
            </span>
            <strong style="color:#0f172a;white-space:nowrap;">${s.val} <span class="muted" style="font-weight:500;">(${s.pct}%)</span></strong>
          </div>`
      )
      .join("");

    container.innerHTML = `
      <svg width="160" height="160" viewBox="0 0 160 160" style="flex-shrink:0;">
        ${circles}
        <text x="80" y="76" text-anchor="middle" font-size="22" font-weight="800" fill="#0f172a">${autoPct}%</text>
        <text x="80" y="95" text-anchor="middle" font-size="11" font-weight="600" fill="#64748b">Lolos Otomatis</text>
      </svg>
      <div style="flex:1;min-width:170px;">${legendHtml}</div>
    `;
  }

  const dashDaysSelect = document.getElementById("dashDaysSelect");
  if (dashDaysSelect) {
    dashDaysSelect.addEventListener("change", () => loadDashboard());
  }

  async function loadDashboard() {
    const days = dashDaysSelect ? Number(dashDaysSelect.value || 14) : 14;
    const res = await apiFetch(`/api/admin/dashboard?days=${days}`);
    const data = await res.json();
    const k = data.kpis;

    document.getElementById("kpiDocs").textContent = k.total_documents;
    document.getElementById("kpiDocsSub").textContent = `${k.total_pages} halaman • ${k.docs_last_24h} dalam 24 jam`;
    document.getElementById("kpiConf").textContent = `${k.avg_confidence_pct}%`;
    document.getElementById("kpiConfSub").textContent = `Rata-rata ${k.avg_elapsed_seconds} dtk/dok • ${k.edited_documents} diedit`;
    document.getElementById("kpiLearn").textContent = k.learning_approved;
    document.getElementById("kpiLearnSub").textContent = `${k.learning_pending} pending • ${k.learning_total_hits} kali diterapkan`;
    document.getElementById("kpiTpl").textContent = k.active_templates;
    document.getElementById("kpiTplSub").textContent = `Template aktif • ${k.total_batches} total batch`;
    const kpiIdrEl = document.getElementById("kpiTotalIdr");
    if (kpiIdrEl) {
      kpiIdrEl.textContent = formatIdrShort(k.total_invoice_amount_idr);
      kpiIdrEl.title = `Total nominal tagihan terdeteksi: ${formatIdrFull(k.total_invoice_amount_idr)}`;
    }
    document.getElementById("kpiUsersSub").textContent = `${k.active_users} User aktif • ${k.active_api_keys} API Key aktif`;

    // Pending badge
    const pendingBanner = document.getElementById("pendingAlertBanner");
    if (k.learning_pending > 0) {
      document.getElementById("dashPendingNum").textContent = k.learning_pending;
      pendingBanner.classList.remove("hidden");
      sidebarPendingBadge.textContent = k.learning_pending;
      sidebarPendingBadge.classList.remove("hidden");
    } else {
      pendingBanner.classList.add("hidden");
      sidebarPendingBadge.classList.add("hidden");
    }

    if (sidebarVerifyBadge) {
      if ((k.needs_review_documents || 0) > 0) {
        sidebarVerifyBadge.textContent = k.needs_review_documents;
        sidebarVerifyBadge.classList.remove("hidden");
      } else {
        sidebarVerifyBadge.classList.add("hidden");
      }
    }

    // Active Learning (Auto-Retrain ML) & Accuracy Drift Monitor
    const mlPill = document.getElementById("mlAutoRetrainPill");
    const driftEl = document.getElementById("accuracyDriftContainer");
    const mlSt = data.ml_status || {};
    if (mlPill) {
      const autoCnt = mlSt.auto_retrain_count || 0;
      const docCnt = mlSt.total_golden_docs ?? mlSt.trained_docs ?? 0;
      const clsCnt = mlSt.class_counts ? Object.keys(mlSt.class_counts).length : (mlSt.trained_classes ?? 0);
      mlPill.textContent = `Auto-Retrain ML Aktif • ${docCnt} dok / ${clsCnt} class${autoCnt > 0 ? ` (${autoCnt}× auto-retrain)` : ""}`;
    }
    if (driftEl) {
      const dr = data.accuracy_drift || {};
      const alerts = dr.alerts || [];
      if (!alerts.length) {
        driftEl.innerHTML = `<div style="padding:8px 12px;border-radius:8px;background:#f0fdf4;border:1px solid #bbf7d0;color:#166534;font-weight:600;">✅ Stabil! Tidak ada penurunan akurasi (Accuracy Drift) pada seluruh Class &amp; Vendor. Model ML otomatis melatih ulang setiap ada koreksi atau persetujuan baru.</div>`;
      } else {
        driftEl.innerHTML = alerts
          .map((a) => {
            const isHi = a.severity === "high";
            const bg = isHi ? "#fef2f2" : "#fffbeb";
            const bd = isHi ? "#fecaca" : "#fde68a";
            const fg = isHi ? "#991b1b" : "#92400e";
            const scopeTag = a.scope === "vendor" ? "🏢 VENDOR" : "🏷️ CLASS";
            return `
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:8px 12px;margin-top:6px;border-radius:8px;background:${bg};border:1px solid ${bd};color:${fg};">
                <div>
                  <strong>${isHi ? "🔴" : "🟡"} [${scopeTag}] ${escapeHtml(a.name)}</strong> —
                  Akurasi terbaru <strong>${a.recent_conf_pct}%</strong> (batas/baseline ${a.baseline_conf_pct}%, ${a.sample_count} dok).
                  <span style="opacity:0.9;">${escapeHtml(a.recommendation)}</span>
                </div>
              </div>`;
          })
          .join("");
      }
    }

    // Chart 1: Offline SVG Area/Line Daily Trend
    const tTitle = document.getElementById("trendChartTitle");
    if (tTitle) tTitle.textContent = `📈 Tren Volume Dokumen (${days} Hari Terakhir)`;
    renderTrendSvgChart(document.getElementById("trendChart"), data.daily_trend || []);

    // Chart 2: Offline SVG Verification Donut
    renderVerificationDonut(document.getElementById("verificationDonutWrap"), data.verification_ratio || {});

    // Chart 3: Accuracy & Volume per Class (color-coded bars)
    const dtEl = document.getElementById("docTypeChart");
    dtEl.innerHTML = "";
    const byDt = data.by_doc_type || [];
    if (!byDt.length) {
      dtEl.innerHTML = `<p class="muted">Belum ada data dokumen.</p>`;
    } else {
      byDt.slice(0, 10).forEach((item) => {
        const conf = Number(item.avg_conf_pct || 0);
        const barColor = conf >= 90 ? "#16a34a" : conf >= 80 ? "#d97706" : "#dc2626";
        const row = document.createElement("div");
        row.className = "dist-row";
        row.innerHTML = `
          <div class="dist-head">
            <span><strong>${escapeHtml(item.doc_type.toUpperCase())}</strong> <span class="muted">(${item.count} dok • ${item.avg_seconds ?? 0} dtk)</span></span>
            <span style="font-weight:700;color:${barColor};">${conf}%</span>
          </div>
          <div class="dist-track"><div class="dist-bar" style="width:${Math.min(100, Math.max(4, conf))}%;background:${barColor};"></div></div>
        `;
        dtEl.appendChild(row);
      });
    }

    // Chart 4: Top Vendors & Total Invoice Value (IDR)
    const tvEl = document.getElementById("topVendorsChart");
    if (tvEl) {
      tvEl.innerHTML = "";
      const vendors = data.top_vendors || [];
      if (!vendors.length) {
        tvEl.innerHTML = `<p class="muted">Belum ada data Invoice / Kwitansi / Faktur Pajak terdeteksi.</p>`;
      } else {
        const maxAmt = Math.max(1, ...vendors.map((v) => Number(v.total_amount_idr || 0)));
        vendors.forEach((v, idx) => {
          const wPct = Math.max(6, Math.round((Number(v.total_amount_idr || 0) / maxAmt) * 100));
          const row = document.createElement("div");
          row.className = "dist-row";
          row.innerHTML = `
            <div class="dist-head">
              <span style="max-width:62%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${escapeHtml(v.vendor)}">
                <strong>#${idx + 1}</strong> ${escapeHtml(v.vendor)} <span class="muted">(${v.count} dok • ${v.avg_conf_pct}%)</span>
              </span>
              <span style="font-weight:700;color:#0f766e;" title="${formatIdrFull(v.total_amount_idr)}">${formatIdrShort(v.total_amount_idr)}</span>
            </div>
            <div class="dist-track"><div class="dist-bar" style="width:${wPct}%;background:linear-gradient(90deg,#0ea5e9,#0f766e);"></div></div>
          `;
          tvEl.appendChild(row);
        });
      }
    }

    // Engine Performance
    const engEl = document.getElementById("engineStatsList");
    engEl.innerHTML = "";
    (data.by_engine || []).forEach((e) => {
      const row = document.createElement("div");
      row.className = "engine-stat-item";
      row.innerHTML = `
        <strong>${escapeHtml(e.engine)}</strong>
        <span>${e.count} dok • <strong>${e.avg_conf_pct}%</strong> • ${e.avg_seconds} dtk</span>
      `;
      engEl.appendChild(row);
    });

    // Recent Documents
    const rdBody = document.getElementById("dashRecentDocs");
    rdBody.innerHTML = "";
    (data.recent_documents || []).forEach((d) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(d.filename)}</strong></td>
        <td><span class="badge">${escapeHtml(d.doc_type.toUpperCase())}</span></td>
        <td>${(d.avg_confidence * 100).toFixed(1)}%</td>
        <td>${d.is_edited ? `<span class="badge badge-warn">Diedit</span>` : `<span class="badge badge-ok">Asli</span>`}</td>
        <td>${formatDate(d.created_at)}</td>
      `;
      rdBody.appendChild(tr);
    });

    // Recent Audits
    const raBody = document.getElementById("dashRecentAudits");
    raBody.innerHTML = "";
    (data.recent_audits || []).forEach((a) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${formatDate(a.created_at)}</td>
        <td><strong>${escapeHtml(a.actor)}</strong></td>
        <td><code>${escapeHtml(a.action)}</code></td>
        <td>${escapeHtml(a.ip_address)}</td>
      `;
      raBody.appendChild(tr);
    });
  }

  // ==================== 2. RIWAYAT & EDIT ====================
  const historySearch = document.getElementById("historySearch");
  const historyDocType = document.getElementById("historyDocType");
  const historyTableBody = document.getElementById("historyTableBody");
  const historySelectAll = document.getElementById("historySelectAll");
  const bulkDeleteHistoryBtn = document.getElementById("bulkDeleteHistoryBtn");
  const bulkExportHistoryBtn = document.getElementById("bulkExportHistoryBtn");

  async function downloadBulkRekapXlsx(ids, btnEl) {
    if (!ids.length) return;
    const oldText = btnEl ? btnEl.textContent : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "⏳ Menyiapkan Excel..."; }
    try {
      const res = await apiFetch("/api/history/bulk-export-xlsx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids }),
      });
      if (!res.ok) throw new Error("Gagal membuat Rekap Excel.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Rekap_OCR_${ids.length}_Dokumen.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`📊 Rekap Excel (${ids.length} dokumen) berhasil diunduh!`, "success");
    } catch (err) {
      showToast(err.message || "Gagal export rekap Excel.", "error");
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = oldText; }
    }
  }

  function updateHistoryBulkBtn() {
    const checked = historyTableBody.querySelectorAll(".history-row-check:checked");
    const all = historyTableBody.querySelectorAll(".history-row-check");
    const historyBulkBar = document.getElementById("historyBulkBar");
    if (historySelectAll) {
      historySelectAll.checked = all.length > 0 && checked.length === all.length;
      historySelectAll.indeterminate = checked.length > 0 && checked.length < all.length;
    }
    if (historyBulkBar) historyBulkBar.classList.toggle("hidden", checked.length === 0);
    if (bulkDeleteHistoryBtn) {
      bulkDeleteHistoryBtn.textContent = `🗑️ Hapus Terpilih (${checked.length})`;
    }
    if (bulkExportHistoryBtn) {
      bulkExportHistoryBtn.textContent = `📊 Export Rekap Excel (${checked.length})`;
    }
  }
  const editModal = document.getElementById("editModal");
  const editModalTitle = document.getElementById("editModalTitle");
  const editModalMeta = document.getElementById("editModalMeta");
  const editFullText = document.getElementById("editFullText");
  const editStructuredJson = document.getElementById("editStructuredJson");
  const editModalPreviewImg = document.getElementById("editModalPreviewImg");
  const editModalNoImg = document.getElementById("editModalNoImg");
  const historyKpiGrid = document.getElementById("historyKpiGrid");
  const historyEditedFilter = document.getElementById("historyEditedFilter");
  const historyLimitSelect = document.getElementById("historyLimitSelect");
  const historyMaskPiiToggle = document.getElementById("historyMaskPiiToggle");
  let historyItemsCache = [];

  historyMaskPiiToggle?.addEventListener("change", () => {
    historyMaskPiiToggle.closest(".mask-pii-pill")?.classList.toggle("active", historyMaskPiiToggle.checked);
  });

  async function populateHistoryDocTypes() {
    if (!historyDocType) return;
    try {
      const res = await apiFetch("/api/classes?active_only=false");
      if (!res.ok) return;
      const d = await res.json();
      const prev = historyDocType.value || "all";
      const opts = [`<option value="all">Semua Class</option>`];
      (d.items || []).forEach((c) => {
        opts.push(`<option value="${escapeHtml(c.code)}">${escapeHtml(c.name)} (${escapeHtml(c.code)})</option>`);
      });
      historyDocType.innerHTML = opts.join("");
      historyDocType.value = Array.from(historyDocType.options).some((o) => o.value === prev) ? prev : "all";
    } catch {}
  }

  function renderHistoryTable() {
    const edMode = historyEditedFilter?.value || "all";
    const items = historyItemsCache.filter((doc) => {
      if (edMode === "edited") return Boolean(doc.is_edited);
      if (edMode === "original") return !doc.is_edited;
      return true;
    });

    if (historyKpiGrid) {
      const total = items.length;
      const avgAcc = total ? (items.reduce((a, d) => a + Number(d.avg_confidence || 0), 0) / total) * 100 : 0;
      const editedCnt = items.filter((d) => d.is_edited).length;
      const totalBytes = items.reduce((a, d) => a + Number(d.file_size_bytes || 0), 0);
      historyKpiGrid.innerHTML = `
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Dokumen Ditampilkan</span><div class="ops-kpi-val">${total}</div><span class="ops-kpi-sub">Tersimpan di PostgreSQL</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Rata-rata Akurasi</span><div class="ops-kpi-val" style="color:#059669;">${avgAcc.toFixed(1)}%</div><span class="ops-kpi-sub">Skor pembacaan OCR</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Sudah Dikoreksi</span><div class="ops-kpi-val" style="color:#d97706;">${editedCnt}</div><span class="ops-kpi-sub">${total - editedCnt} asli tanpa edit</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Total Ukuran File</span><div class="ops-kpi-val" style="color:#4f46e5;">${formatBytes(totalBytes)}</div><span class="ops-kpi-sub">Akumulasi dokumen tampil</span></div>
      `;
    }

    historyTableBody.innerHTML = "";
    if (!items.length) {
      historyTableBody.innerHTML = `<tr><td colspan="9" class="muted" style="text-align:center;padding:24px;">Belum ada riwayat dokumen yang cocok.</td></tr>`;
      updateHistoryBulkBtn();
      return;
    }
    items.forEach((doc) => {
      const tr = document.createElement("tr");
      const confPct = Number(doc.avg_confidence || 0) * 100;
      const accCls = confPct >= 95 ? "acc-high" : confPct >= 85 ? "acc-mid" : "acc-low";
      tr.innerHTML = `
        <td style="text-align:center;"><input type="checkbox" class="history-row-check" value="${escapeHtml(doc.id)}" /></td>
        <td style="white-space:nowrap;">${formatDate(doc.created_at)}</td>
        <td><strong>${escapeHtml(doc.filename)}</strong></td>
        <td style="white-space:nowrap;">${formatBytes(doc.file_size_bytes)}</td>
        <td><span class="badge">${escapeHtml((doc.doc_type || "general").toUpperCase())}</span></td>
        <td><span class="acc-pill ${accCls}">${confPct.toFixed(1)}%</span></td>
        <td>${doc.is_edited ? `<span class="badge badge-warn">Diedit</span>` : `<span class="badge badge-ok">Asli</span>`}</td>
        <td style="max-width:260px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#475569;">${escapeHtml(doc.snippet || "—")}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-primary btn-sm" data-edit="${doc.id}">Preview / Edit</button>
          <button class="btn btn-outline btn-sm" data-hist-xlsx="${doc.id}" data-hist-fn="${escapeHtml(doc.filename)}" title="Export Excel">.XLSX</button>
          <button class="btn btn-outline btn-sm" data-hist-pdf="${doc.id}" data-hist-fn="${escapeHtml(doc.filename)}" title="Export Searchable PDF">.PDF</button>
          <button class="btn btn-danger btn-sm" data-del="${doc.id}">Hapus</button>
        </td>
      `;
      historyTableBody.appendChild(tr);
    });
    updateHistoryBulkBtn();
  }

  async function loadHistory() {
    populateHistoryDocTypes();
    const q = encodeURIComponent(historySearch.value.trim());
    const dt = encodeURIComponent(historyDocType.value);
    const lim = encodeURIComponent(historyLimitSelect?.value || "50");
    const res = await apiFetch(`/api/history?q=${q}&doc_type=${dt}&limit=${lim}`);
    const data = await res.json();
    historyItemsCache = data.items || [];
    renderHistoryTable();
  }

  document.getElementById("refreshHistoryBtn").addEventListener("click", loadHistory);
  historySearch.addEventListener("keydown", (e) => { if (e.key === "Enter") loadHistory(); });
  historyDocType.addEventListener("change", loadHistory);
  historyEditedFilter?.addEventListener("change", renderHistoryTable);
  historyLimitSelect?.addEventListener("change", loadHistory);

  if (historySelectAll) {
    historySelectAll.addEventListener("change", () => {
      historyTableBody.querySelectorAll(".history-row-check").forEach((cb) => {
        cb.checked = historySelectAll.checked;
      });
      updateHistoryBulkBtn();
    });
  }
  historyTableBody.addEventListener("change", (e) => {
    if (e.target.classList.contains("history-row-check")) updateHistoryBulkBtn();
  });
  if (bulkExportHistoryBtn) {
    bulkExportHistoryBtn.addEventListener("click", () => {
      const ids = Array.from(historyTableBody.querySelectorAll(".history-row-check:checked")).map((cb) => cb.value);
      downloadBulkRekapXlsx(ids, bulkExportHistoryBtn);
    });
  }
  if (bulkDeleteHistoryBtn) {
    bulkDeleteHistoryBtn.addEventListener("click", async () => {
      const ids = Array.from(historyTableBody.querySelectorAll(".history-row-check:checked")).map((cb) => cb.value);
      if (!ids.length) return;
      if (!confirm(`Hapus ${ids.length} dokumen terpilih secara permanen dari PostgreSQL?`)) return;
      const res = await apiFetch("/api/history/bulk-delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids }),
      });
      if (res.ok) {
        const d = await res.json();
        showToast(`🗑️ ${d.deleted_count} dokumen berhasil dihapus.`, "success");
        loadHistory();
        if (typeof loadDashboard === "function") loadDashboard();
      } else {
        showToast("Gagal menghapus dokumen terpilih.", "error");
      }
    });
  }

  historyTableBody.addEventListener("click", async (e) => {
    const editBtn = e.target.closest("[data-edit]");
    if (editBtn) { openEditModal(editBtn.dataset.edit); return; }
    const xBtn = e.target.closest("[data-hist-xlsx]");
    if (xBtn) {
      const m = Boolean(historyMaskPiiToggle?.checked);
      downloadAuthBlob(`/api/history/${xBtn.dataset.histXlsx}/export/xlsx?mask_pii=${m}`, `${xBtn.dataset.histFn}${m ? "_masked" : ""}.xlsx`);
      return;
    }
    const pBtn = e.target.closest("[data-hist-pdf]");
    if (pBtn) {
      const m = Boolean(historyMaskPiiToggle?.checked);
      downloadAuthBlob(`/api/history/${pBtn.dataset.histPdf}/export/pdf?mask_pii=${m}`, `${pBtn.dataset.histFn}${m ? "_masked" : ""}_searchable.pdf`);
      return;
    }
    const delBtn = e.target.closest("[data-del]");
    if (delBtn && confirm("Hapus dokumen ini dari PostgreSQL?")) {
      await apiFetch(`/api/history/${delBtn.dataset.del}`, { method: "DELETE" });
      showToast("Dokumen dihapus.", "info");
      loadHistory();
    }
  });

  // ==================== XL PREVIEW / EDIT MODAL ====================
  let editZoomScale = 0; // 0 = Fit
  let editRotation = 0;
  let editOpenedFromVerify = false;
  let editPreviewObjectUrl = null;
  const editZoomLabel = document.getElementById("editZoomLabel");
  const editFieldsFormWrap = document.getElementById("editFieldsFormWrap");
  const editModalQueuePos = document.getElementById("editModalQueuePos");
  const saveApproveNextBtn = document.getElementById("saveApproveNextBtn");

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
  document.getElementById("editZoomFit")?.addEventListener("click", () => {
    editZoomScale = 0;
    applyEditPreviewTransform();
  });
  document.getElementById("editZoom100")?.addEventListener("click", () => {
    editZoomScale = 1.0;
    applyEditPreviewTransform();
  });
  document.getElementById("editRotateBtn")?.addEventListener("click", () => {
    editRotation = (editRotation + 90) % 360;
    applyEditPreviewTransform();
  });
  editModalPreviewImg?.addEventListener("click", () => {
    editZoomScale = editZoomScale === 0 ? 1.5 : 0;
    applyEditPreviewTransform();
  });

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
          <label for="ef_${escapeHtml(k)}">${escapeHtml(label)}</label>
          <input id="ef_${escapeHtml(k)}" data-ef-key="${escapeHtml(k)}" type="text" class="${emptyCls}" value="${escapeHtml(strVal)}" placeholder="(kosong)" />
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
    } catch { /* ignore invalid JSON while typing */ }
  });

  async function openEditModal(docId, opts = {}) {
    editingDocId = docId;
    editOpenedFromVerify = Boolean(opts.fromVerification);
    editZoomScale = 0;
    editRotation = 0;
    if (editPreviewObjectUrl) {
      URL.revokeObjectURL(editPreviewObjectUrl);
      editPreviewObjectUrl = null;
    }
    editModalPreviewImg.classList.add("hidden");
    editModalNoImg.classList.remove("hidden");

    const res = await apiFetch(`/api/history/${docId}`);
    const doc = await res.json();
    editModalTitle.textContent = doc.filename;
    editModalMeta.textContent = `Jenis: ${doc.doc_type.toUpperCase()} • Akurasi: ${(doc.avg_confidence * 100).toFixed(1)}% • User: ${doc.created_by} • ${formatDate(doc.created_at)}`;
    editFullText.value = doc.full_text || "";
    editStructuredJson.value = JSON.stringify(doc.structured_data || {}, null, 2);

    renderEditFieldsFormFromJson();
    switchEditModalTab("fields");

    // Show "Simpan, Setujui & Lanjut" button when opened from Verification Queue
    if (saveApproveNextBtn) {
      const showNext = editOpenedFromVerify || doc.verification_status === "needs_review";
      saveApproveNextBtn.classList.toggle("hidden", !showNext);
    }
    if (editModalQueuePos) {
      const idx = verifyFilteredItems.findIndex((x) => x.id === docId);
      if (editOpenedFromVerify && idx >= 0) {
        editModalQueuePos.textContent = `Antrean ${idx + 1} / ${verifyFilteredItems.length}`;
        editModalQueuePos.classList.remove("hidden");
      } else {
        editModalQueuePos.classList.add("hidden");
      }
    }

    editModal.classList.remove("hidden");

    if (doc.has_preview) {
      try {
        const imgRes = await apiFetch(`/api/history/${docId}/preview`);
        if (imgRes.ok) {
          editPreviewObjectUrl = URL.createObjectURL(await imgRes.blob());
          editModalPreviewImg.onload = () => applyEditPreviewTransform();
          editModalPreviewImg.src = editPreviewObjectUrl;
          editModalPreviewImg.classList.remove("hidden");
          editModalNoImg.classList.add("hidden");
        }
      } catch { /* keep empty state */ }
    }
  }

  async function saveCurrentEditModal() {
    if (!editingDocId) return false;
    let parsedStruct;
    try { parsedStruct = JSON.parse(editStructuredJson.value || "{}"); } catch {
      showToast("Format JSON Data Terstruktur tidak valid.", "error");
      return false;
    }
    const res = await apiFetch(`/api/history/${editingDocId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_text: editFullText.value, structured_data: parsedStruct }),
    });
    if (!res.ok) {
      showToast("Gagal menyimpan perubahan.", "error");
      return false;
    }
    const d = await res.json();
    showToast(
      d.captured_learning_count
        ? `Tersimpan! ${d.captured_learning_count} aturan baru masuk ke Learning Center.`
        : "Perubahan disimpan ke PostgreSQL!",
      "success"
    );
    return true;
  }

  document.getElementById("closeEditModal").addEventListener("click", () => editModal.classList.add("hidden"));
  document.getElementById("saveModalBtn").addEventListener("click", async () => {
    const ok = await saveCurrentEditModal();
    if (ok) {
      loadHistory();
      if (activeSection === "verification") loadVerificationQueue();
    }
  });
  saveApproveNextBtn?.addEventListener("click", async () => {
    if (!editingDocId) return;
    const saved = await saveCurrentEditModal();
    if (!saved) return;
    const currentId = editingDocId;
    const curIdx = verifyFilteredItems.findIndex((x) => x.id === currentId);
    const nextDoc = verifyFilteredItems.find((x, i) => i > curIdx && x.id !== currentId)
      || verifyFilteredItems.find((x) => x.id !== currentId);

    const appRes = await apiFetch(`/api/admin/verification/${currentId}/approve`, { method: "POST" });
    if (!appRes.ok) {
      showToast("Perubahan disimpan, tapi gagal menyetujui dokumen.", "error");
      return;
    }
    await loadVerificationQueue();
    if (typeof loadDashboard === "function") loadDashboard();

    if (nextDoc && verifyFilteredItems.some((x) => x.id === nextDoc.id)) {
      showToast("✅ Disetujui! Membuka dokumen antrean berikutnya...", "success", 2200);
      openEditModal(nextDoc.id, { fromVerification: true });
    } else if (verifyFilteredItems.length > 0) {
      showToast("✅ Disetujui! Membuka dokumen antrean berikutnya...", "success", 2200);
      openEditModal(verifyFilteredItems[0].id, { fromVerification: true });
    } else {
      editModal.classList.add("hidden");
      showToast("🎉 Semua dokumen di antrean verifikasi sudah selesai!", "success", 3600);
    }
  });
  document.getElementById("modalExpTxt").addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/txt`, `${editModalTitle.textContent}.txt`));
  document.getElementById("modalExpJson").addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/json`, `${editModalTitle.textContent}.json`));
  document.getElementById("modalExpXlsx").addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/xlsx`, `${editModalTitle.textContent}.xlsx`));
  document.getElementById("modalExpPdf")?.addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/pdf`, `${editModalTitle.textContent}_searchable.pdf`));

  // ==================== 3. LEARNING CENTER ====================
  const learningStatusFilter = document.getElementById("learningStatusFilter");
  const learningSearchInput = document.getElementById("learningSearchInput");
  const learningStatusChips = document.getElementById("learningStatusChips");
  const learningBulkBar = document.getElementById("learningBulkBar");
  const learningSelectAll = document.getElementById("learningSelectAll");
  const bulkApproveLearnBtn = document.getElementById("bulkApproveLearnBtn");
  const bulkRejectLearnBtn = document.getElementById("bulkRejectLearnBtn");
  const bulkDeleteLearnBtn = document.getElementById("bulkDeleteLearnBtn");
  const learningTableBody = document.getElementById("learningTableBody");
  const learningPreviewModal = document.getElementById("learningPreviewModal");
  const learnDocTypeSelect = document.getElementById("learnDocType");

  const LEARN_STATUS_MAP = {
    pending: ["Menunggu Review", "badge-warn"],
    approved: ["Aktif", "badge-ok"],
    rejected: ["Ditolak", "badge-err"],
  };

  async function populateLearningDocTypes() {
    if (!learnDocTypeSelect) return;
    try {
      const res = await apiFetch("/api/classes?active_only=false");
      if (!res.ok) return;
      const d = await res.json();
      const prev = learnDocTypeSelect.value || "all";
      const opts = [`<option value="all">Semua Dokumen</option>`];
      (d.items || []).forEach((c) => {
        opts.push(`<option value="${escapeHtml(c.code)}">${escapeHtml(c.name)} (${escapeHtml(c.code)})</option>`);
      });
      learnDocTypeSelect.innerHTML = opts.join("");
      learnDocTypeSelect.value = Array.from(learnDocTypeSelect.options).some((o) => o.value === prev) ? prev : "all";
    } catch { /* ignore */ }
  }

  function updateLearningBulkBar() {
    const checked = learningTableBody.querySelectorAll(".learn-row-check:checked");
    const all = learningTableBody.querySelectorAll(".learn-row-check");
    const cnt = checked.length;
    if (learningSelectAll) {
      learningSelectAll.checked = all.length > 0 && cnt === all.length;
      learningSelectAll.indeterminate = cnt > 0 && cnt < all.length;
    }
    if (learningBulkBar) learningBulkBar.classList.toggle("hidden", cnt === 0);
    if (bulkApproveLearnBtn) bulkApproveLearnBtn.textContent = `✅ Setujui Terpilih (${cnt})`;
    if (bulkRejectLearnBtn) bulkRejectLearnBtn.textContent = `✕ Tolak Terpilih (${cnt})`;
    if (bulkDeleteLearnBtn) bulkDeleteLearnBtn.textContent = `🗑️ Hapus Terpilih (${cnt})`;
  }

  function renderLearningStatusChips() {
    if (!learningStatusChips) return;
    const cnts = { all: learningRulesCache.length, pending: 0, approved: 0, rejected: 0 };
    learningRulesCache.forEach((r) => { if (cnts[r.status] !== undefined) cnts[r.status] += 1; });
    const cur = learningStatusFilter.value || "all";
    learningStatusChips.innerHTML = [
      ["all", "Semua", cnts.all],
      ["pending", "Menunggu Review", cnts.pending],
      ["approved", "Aktif", cnts.approved],
      ["rejected", "Ditolak", cnts.rejected],
    ].map(([val, lbl, c]) =>
      `<button type="button" class="vchip ${cur === val ? "active" : ""}" data-lst="${val}">${lbl} <span class="vchip-cnt">${c}</span></button>`
    ).join("");
  }

  function renderLearningTable() {
    const q = (learningSearchInput?.value || "").trim().toLowerCase();
    const filtered = learningRulesCache.filter((r) => {
      if (!q) return true;
      const hay = `${r.doc_type || ""} ${r.field_name || ""} ${r.raw_value || ""} ${r.corrected_value || ""} ${r.created_by || ""}`.toLowerCase();
      return hay.includes(q);
    });
    learningTableBody.innerHTML = "";
    if (!filtered.length) {
      learningTableBody.innerHTML = `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px;">Belum ada aturan learning yang cocok.</td></tr>`;
      updateLearningBulkBar();
      return;
    }
    filtered.forEach((r) => {
      const tr = document.createElement("tr");
      const [stLbl, badgeCls] = LEARN_STATUS_MAP[r.status] || [r.status, "badge-warn"];
      const actions = [`<button class="btn btn-outline btn-sm" data-learn-preview="${r.id}">Preview</button>`];
      if (r.status !== "approved") actions.push(`<button class="btn btn-success btn-sm" data-learn-approve="${r.id}">Setujui</button>`);
      if (r.status !== "rejected") actions.push(`<button class="btn btn-outline btn-sm" data-learn-reject="${r.id}">Tolak</button>`);
      actions.push(`<button class="btn btn-danger btn-sm" data-learn-del="${r.id}">Hapus</button>`);
      tr.innerHTML = `
        <td style="text-align:center;"><input type="checkbox" class="learn-row-check" value="${escapeHtml(r.id)}" /></td>
        <td><span class="badge ${badgeCls}">${escapeHtml(stLbl)}</span></td>
        <td><code>${escapeHtml(r.doc_type)}</code> / <code>${escapeHtml(r.field_name)}</code></td>
        <td>${escapeHtml(r.raw_value)}</td>
        <td><strong>${escapeHtml(r.corrected_value)}</strong></td>
        <td><strong>${r.hit_count}</strong>${r.last_applied_at ? `<br/><span class="muted" style="font-size:11px;">${formatDate(r.last_applied_at)}</span>` : ""}</td>
        <td>${escapeHtml(r.created_by)}</td>
        <td style="white-space:nowrap;">${actions.join(" ")}</td>
      `;
      learningTableBody.appendChild(tr);
    });
    updateLearningBulkBar();
  }

  async function loadLearningRules() {
    populateLearningDocTypes();
    const st = encodeURIComponent(learningStatusFilter.value || "all");
    const res = await apiFetch(`/api/learning?status=${st}`);
    const data = await res.json();
    learningRulesCache = data.items || [];
    renderLearningStatusChips();
    renderLearningTable();
  }

  learningSearchInput?.addEventListener("input", renderLearningTable);
  learningStatusChips?.addEventListener("click", (e) => {
    const b = e.target.closest("[data-lst]");
    if (!b) return;
    learningStatusFilter.value = b.dataset.lst;
    loadLearningRules();
  });
  learningSelectAll?.addEventListener("change", () => {
    learningTableBody.querySelectorAll(".learn-row-check").forEach((cb) => { cb.checked = learningSelectAll.checked; });
    updateLearningBulkBar();
  });
  learningTableBody.addEventListener("change", (e) => {
    if (e.target.classList.contains("learn-row-check")) updateLearningBulkBar();
  });

  async function runBulkLearningAction(action) {
    const ids = Array.from(learningTableBody.querySelectorAll(".learn-row-check:checked")).map((cb) => cb.value);
    if (!ids.length) return;
    const labelMap = { approve: "menyetujui", reject: "menolak", delete: "menghapus permanen" };
    if (!confirm(`Yakin ingin ${labelMap[action]} ${ids.length} aturan learning terpilih?`)) return;
    let okCount = 0;
    for (const id of ids) {
      const url = action === "delete" ? `/api/learning/${id}` : `/api/learning/${id}/${action}`;
      const method = action === "delete" ? "DELETE" : "POST";
      const r = await apiFetch(url, { method });
      if (r.ok) okCount += 1;
    }
    showToast(`${okCount} aturan learning berhasil diproses!`, action === "approve" ? "success" : "info");
    loadLearningRules();
    if (typeof loadDashboard === "function") loadDashboard();
  }
  bulkApproveLearnBtn?.addEventListener("click", () => runBulkLearningAction("approve"));
  bulkRejectLearnBtn?.addEventListener("click", () => runBulkLearningAction("reject"));
  bulkDeleteLearnBtn?.addEventListener("click", () => runBulkLearningAction("delete"));

  async function openLearningPreview(ruleId) {
    const rule = learningRulesCache.find((x) => String(x.id) === String(ruleId));
    if (!rule) return;
    previewingRuleId = rule.id;
    document.getElementById("learnPrevTitle").textContent = `Preview Aturan #${rule.id} — ${rule.doc_type.toUpperCase()} / ${rule.field_name}`;
    document.getElementById("learnPrevMeta").textContent = `Dokumen asal: ${rule.source_filename || "Manual"} • Dibuat oleh: ${rule.created_by} • ${formatDate(rule.created_at)}`;
    document.getElementById("learnPrevRaw").textContent = rule.raw_value;
    document.getElementById("learnPrevCorr").textContent = rule.corrected_value;
    const badge = document.getElementById("learnPrevStatusBadge");
    badge.className = `badge ${rule.status === "approved" ? "badge-ok" : rule.status === "pending" ? "badge-warn" : "badge-err"}`;
    badge.textContent = `Status: ${rule.status.toUpperCase()} • Hit: ${rule.hit_count}`;
    document.getElementById("learnPrevApproveBtn").classList.toggle("hidden", rule.status === "approved");
    document.getElementById("learnPrevRejectBtn").classList.toggle("hidden", rule.status === "rejected");

    const imgEl = document.getElementById("learnPrevImg");
    const noImgEl = document.getElementById("learnPrevNoImg");
    const ctxEl = document.getElementById("learnPrevContext");
    imgEl.classList.add("hidden");
    noImgEl.classList.remove("hidden");
    ctxEl.textContent = "Memuat konteks...";
    learningPreviewModal.classList.remove("hidden");

    if (!rule.source_document_id) {
      ctxEl.textContent = "(Aturan ditambahkan manual.)";
      return;
    }
    try {
      const docRes = await apiFetch(`/api/history/${rule.source_document_id}`);
      if (docRes.ok) {
        const doc = await docRes.json();
        ctxEl.textContent = doc.full_text || "(Kosong)";
        if (doc.has_preview) {
          const imgRes = await apiFetch(`/api/history/${rule.source_document_id}/preview`);
          if (imgRes.ok) {
            imgEl.src = URL.createObjectURL(await imgRes.blob());
            imgEl.classList.remove("hidden");
            noImgEl.classList.add("hidden");
          }
        }
      }
    } catch { ctxEl.textContent = "(Gagal memuat dokumen asal.)"; }
  }

  document.getElementById("closeLearnPrevModal").addEventListener("click", () => learningPreviewModal.classList.add("hidden"));
  document.getElementById("learnPrevApproveBtn").addEventListener("click", async () => {
    if (!previewingRuleId) return;
    await apiFetch(`/api/learning/${previewingRuleId}/approve`, { method: "POST" });
    learningPreviewModal.classList.add("hidden");
    showToast("Aturan learning disetujui!", "success");
    loadLearningRules();
  });
  document.getElementById("learnPrevRejectBtn").addEventListener("click", async () => {
    if (!previewingRuleId) return;
    await apiFetch(`/api/learning/${previewingRuleId}/reject`, { method: "POST" });
    learningPreviewModal.classList.add("hidden");
    showToast("Aturan learning ditolak.", "info");
    loadLearningRules();
  });

  document.getElementById("refreshLearningBtn").addEventListener("click", loadLearningRules);
  learningStatusFilter.addEventListener("change", loadLearningRules);
  document.getElementById("addLearningBtn").addEventListener("click", async () => {
    const raw = document.getElementById("learnRawVal").value.trim();
    const corr = document.getElementById("learnCorrVal").value.trim();
    if (!raw || !corr) return;
    const res = await apiFetch("/api/learning", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        doc_type: document.getElementById("learnDocType").value,
        field_name: document.getElementById("learnFieldName").value.trim() || "*",
        raw_value: raw,
        corrected_value: corr,
        auto_approve: true,
      }),
    });
    if (res.ok) {
      document.getElementById("learnRawVal").value = "";
      document.getElementById("learnCorrVal").value = "";
      showToast("Aturan learning ditambahkan & langsung aktif!", "success");
      loadLearningRules();
    }
  });

  learningTableBody.addEventListener("click", async (e) => {
    const p = e.target.closest("[data-learn-preview]");
    if (p) { openLearningPreview(p.dataset.learnPreview); return; }
    const a = e.target.closest("[data-learn-approve]");
    if (a) { await apiFetch(`/api/learning/${a.dataset.learnApprove}/approve`, { method: "POST" }); showToast("Aturan disetujui!", "success"); loadLearningRules(); return; }
    const r = e.target.closest("[data-learn-reject]");
    if (r) { await apiFetch(`/api/learning/${r.dataset.learnReject}/reject`, { method: "POST" }); showToast("Aturan ditolak.", "info"); loadLearningRules(); return; }
    const d = e.target.closest("[data-learn-del]");
    if (d && confirm("Hapus aturan learning ini?")) { await apiFetch(`/api/learning/${d.dataset.learnDel}`, { method: "DELETE" }); showToast("Aturan dihapus.", "info"); loadLearningRules(); }
  });

  // ==================== 4. TEMPLATE LAYOUT ====================
  const tplSampleInput = document.getElementById("tplSampleInput");
  const tplNameInput = document.getElementById("tplNameInput");
  const tplKeywordsInput = document.getElementById("tplKeywordsInput");
  const tplQuickPills = document.getElementById("tplQuickPills");
  const customPillBar = document.getElementById("customPillBar");
  const customPillName = document.getElementById("customPillName");
  const customPillType = document.getElementById("customPillType");
  const tplActiveHint = document.getElementById("tplActiveHint");
  const tplFieldsList = document.getElementById("tplFieldsList");
  const tplFieldCount = document.getElementById("tplFieldCount");
  const tplCanvas = document.getElementById("tplCanvas");
  const tplCanvasWrap = document.getElementById("tplCanvasWrap");
  const tplZoomLabel = document.getElementById("tplZoomLabel");
  const templatesTableBody = document.getElementById("templatesTableBody");

  let tplSampleFile = null;
  let tplImageObj = null;
  let tplBoxes = [];
  let tplZoomMode = "fit";
  let tplScale = 1.0;
  let activeQuickField = { name: "nama_vendor", label: "Nama Vendor", type: "text" };
  let isDrawingBox = false;
  let dragStart = null;
  let dragCurrent = null;

  function selectQuickPill(pillBtn) {
    if (!pillBtn) return;
    tplQuickPills.querySelectorAll(".qpill").forEach((b) => b.classList.remove("active"));
    pillBtn.classList.add("active");
    if (pillBtn.dataset.name === "field_custom") {
      customPillBar.classList.remove("hidden");
      customPillName.focus();
      const typed = customPillName.value.trim();
      activeQuickField = {
        name: typed ? typed.toLowerCase().replace(/\s+/g, "_") : "field_custom",
        label: typed || "Field Baru",
        type: customPillType.value || "text",
      };
      tplActiveHint.innerHTML = typed
        ? `Aktif: <strong>${escapeHtml(typed)}</strong> — silakan tarik kotak di gambar kanan.`
        : `Ketik nama field baru lalu klik <strong>Pakai</strong>.`;
      return;
    }
    customPillBar.classList.add("hidden");
    activeQuickField = { name: pillBtn.dataset.name, label: pillBtn.textContent.trim(), type: pillBtn.dataset.type || "text" };
    tplActiveHint.innerHTML = `Aktif: <strong>${escapeHtml(activeQuickField.label)}</strong> — tarik kotak di atas teksnya.`;
  }

  function applyCustomPill() {
    const label = customPillName.value.trim();
    if (!label) { customPillName.focus(); return; }
    const slug = label.toLowerCase().replace(/\s+/g, "_");
    const ftype = customPillType.value || "text";
    const otherBtn = tplQuickPills.querySelector('[data-name="field_custom"]');
    let existing = tplQuickPills.querySelector(`[data-name="${CSS.escape(slug)}"]`);
    if (!existing) {
      existing = document.createElement("button");
      existing.type = "button";
      existing.className = "qpill";
      existing.dataset.name = slug;
      existing.dataset.type = ftype;
      existing.textContent = label;
      tplQuickPills.insertBefore(existing, otherBtn);
    }
    customPillName.value = "";
    selectQuickPill(existing);
    showToast(`Label "${label}" siap ditandai di gambar!`, "info", 2200);
  }

  document.getElementById("addCustomPillBtn").addEventListener("click", applyCustomPill);
  customPillName.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); applyCustomPill(); } });
  customPillName.addEventListener("input", () => {
    const typed = customPillName.value.trim();
    if (typed) {
      activeQuickField = { name: typed.toLowerCase().replace(/\s+/g, "_"), label: typed, type: customPillType.value || "text" };
      tplActiveHint.innerHTML = `Aktif: <strong>${escapeHtml(typed)}</strong> — langsung tarik kotak atau klik <strong>Pakai</strong>.`;
    }
  });
  tplQuickPills.addEventListener("click", (e) => { const p = e.target.closest(".qpill"); if (p) selectQuickPill(p); });

  function applyTplZoom() {
    if (!tplImageObj) return;
    if (tplZoomMode === "fit") {
      const availW = Math.max(300, tplCanvasWrap.clientWidth - 32);
      tplScale = Math.min(1.5, availW / tplImageObj.width);
    }
    tplZoomLabel.textContent = `${Math.round(tplScale * 100)}%`;
    tplCanvas.style.width = `${Math.round(tplImageObj.width * tplScale)}px`;
    tplCanvas.style.height = `${Math.round(tplImageObj.height * tplScale)}px`;
  }
  document.getElementById("tplZoomIn").addEventListener("click", () => { tplZoomMode = "manual"; tplScale = Math.min(2.5, tplScale + 0.2); applyTplZoom(); });
  document.getElementById("tplZoomOut").addEventListener("click", () => { tplZoomMode = "manual"; tplScale = Math.max(0.25, tplScale - 0.2); applyTplZoom(); });
  document.getElementById("tplZoomFit").addEventListener("click", () => { tplZoomMode = "fit"; applyTplZoom(); });

  let templatesCache = [];
  let editingTemplateId = null;
  const tplListSearch = document.getElementById("tplListSearch");
  const tplFormTitle = document.getElementById("tplFormTitle");
  const tplEditModeBanner = document.getElementById("tplEditModeBanner");
  const cancelTplEditBtn = document.getElementById("cancelTplEditBtn");
  const saveTplBtn = document.getElementById("saveTplBtn");

  function exitTemplateEditMode() {
    editingTemplateId = null;
    if (tplFormTitle) tplFormTitle.textContent = "Buat Template Layout";
    tplEditModeBanner?.classList.add("hidden");
    cancelTplEditBtn?.classList.add("hidden");
    if (saveTplBtn) saveTplBtn.textContent = "Simpan Template";
    tplNameInput.value = "";
    tplKeywordsInput.value = "";
    tplBoxes = [];
    renderTplFieldsList();
    redrawTplCanvas();
  }
  cancelTplEditBtn?.addEventListener("click", exitTemplateEditMode);

  function renderTemplatesTable() {
    templatesTableBody.innerHTML = "";
    const q = (tplListSearch?.value || "").trim().toLowerCase();
    const filtered = templatesCache.filter((t) => {
      if (!q) return true;
      const hay = `${t.name || ""} ${(t.match_keywords || []).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
    if (!filtered.length) {
      templatesTableBody.innerHTML = `<tr><td colspan="5" class="muted" style="text-align:center;padding:20px;">Belum ada template yang cocok.</td></tr>`;
      return;
    }
    filtered.forEach((t) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(t.name)}</strong></td>
        <td><code>${escapeHtml((t.match_keywords || []).join(", ") || "—")}</code></td>
        <td><span class="badge">${(t.fields_schema || []).length} field</span></td>
        <td>${formatDate(t.created_at)}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" data-tpl-edit="${t.id}">Edit</button>
          <button class="btn btn-danger btn-sm" data-tpl-del="${t.id}">Hapus</button>
        </td>
      `;
      templatesTableBody.appendChild(tr);
    });
  }
  tplListSearch?.addEventListener("input", renderTemplatesTable);

  async function loadTemplates() {
    const res = await apiFetch("/api/templates");
    const data = await res.json();
    templatesCache = data.items || [];
    renderTemplatesTable();
  }
  templatesTableBody.addEventListener("click", async (e) => {
    const ed = e.target.closest("[data-tpl-edit]");
    if (ed) {
      const t = templatesCache.find((x) => String(x.id) === String(ed.dataset.tplEdit));
      if (!t) return;
      editingTemplateId = t.id;
      tplNameInput.value = t.name || "";
      tplKeywordsInput.value = (t.match_keywords || []).join(", ");
      tplBoxes = JSON.parse(JSON.stringify(t.fields_schema || []));
      if (tplFormTitle) tplFormTitle.textContent = `Edit Template: ${t.name}`;
      tplEditModeBanner?.classList.remove("hidden");
      cancelTplEditBtn?.classList.remove("hidden");
      if (saveTplBtn) saveTplBtn.textContent = "💾 Perbarui Template";
      renderTplFieldsList();
      redrawTplCanvas();
      tplNameInput.focus();
      showToast(`Memuat ${tplBoxes.length} field dari template '${t.name}'.`, "info", 2600);
      return;
    }
    const btn = e.target.closest("[data-tpl-del]");
    if (btn && confirm("Hapus template layout ini?")) {
      await apiFetch(`/api/templates/${btn.dataset.tplDel}`, { method: "DELETE" });
      if (String(editingTemplateId) === String(btn.dataset.tplDel)) exitTemplateEditMode();
      showToast("Template dihapus.", "info");
      loadTemplates();
    }
  });

  tplSampleInput.addEventListener("change", async () => {
    const file = tplSampleInput.files && tplSampleInput.files[0];
    if (!file) return;
    tplSampleFile = file;
    const loadUrl = (src) => {
      const img = new Image();
      img.onload = () => {
        tplImageObj = img;
        tplBoxes = [];
        tplZoomMode = "fit";
        tplQuickPills.querySelectorAll(".qpill").forEach((b) => b.classList.remove("done"));
        selectQuickPill(tplQuickPills.querySelector(".qpill"));
        renderTplFieldsList();
        redrawTplCanvas();
        applyTplZoom();
      };
      img.src = src;
    };
    if (file.name.toLowerCase().endsWith(".pdf") || file.type === "application/pdf") {
      showToast("Merender halaman 1 PDF...", "info", 2200);
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/templates/render-sample", { method: "POST", body: fd });
      const data = await res.json();
      if (res.ok) loadUrl(`data:image/jpeg;base64,${data.preview_base64}`);
      else showToast(data.detail || "Gagal merender PDF.", "error");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => loadUrl(reader.result);
    reader.readAsDataURL(file);
  });

  function redrawTplCanvas() {
    const ctx = tplCanvas.getContext("2d");
    if (!tplImageObj) {
      tplCanvas.width = 600; tplCanvas.height = 240;
      ctx.fillStyle = "#f8fafc"; ctx.fillRect(0, 0, 600, 240);
      ctx.fillStyle = "#64748b"; ctx.font = "14px sans-serif";
      ctx.fillText("Unggah contoh dokumen di kiri untuk mulai menandai field...", 95, 125);
      return;
    }
    tplCanvas.width = tplImageObj.width; tplCanvas.height = tplImageObj.height;
    ctx.clearRect(0, 0, tplCanvas.width, tplCanvas.height);
    ctx.drawImage(tplImageObj, 0, 0);
    ctx.lineWidth = Math.max(2, Math.round(tplCanvas.width / 350));
    ctx.font = `bold ${Math.max(13, Math.round(tplCanvas.width / 55))}px sans-serif`;
    tplBoxes.forEach((b, idx) => {
      const x = b.x1 * tplCanvas.width, y = b.y1 * tplCanvas.height;
      const w = (b.x2 - b.x1) * tplCanvas.width, h = (b.y2 - b.y1) * tplCanvas.height;
      ctx.strokeStyle = "#2563eb"; ctx.fillStyle = "rgba(37, 99, 235, 0.16)";
      ctx.fillRect(x, y, w, h); ctx.strokeRect(x, y, w, h);
      ctx.fillStyle = "#1e3a8a"; ctx.fillText(`${idx + 1}. ${b.name}`, x + 4, Math.max(16, y - 4));
    });
    if (isDrawingBox && dragStart && dragCurrent) {
      const x = Math.min(dragStart.x, dragCurrent.x), y = Math.min(dragStart.y, dragCurrent.y);
      const w = Math.abs(dragCurrent.x - dragStart.x), h = Math.abs(dragCurrent.y - dragStart.y);
      ctx.strokeStyle = "#16a34a"; ctx.fillStyle = "rgba(22, 163, 74, 0.18)";
      ctx.fillRect(x, y, w, h); ctx.strokeRect(x, y, w, h);
    }
  }
  redrawTplCanvas();

  function getCanvasCoords(e) {
    const rect = tplCanvas.getBoundingClientRect();
    return { x: (e.clientX - rect.left) * (tplCanvas.width / rect.width), y: (e.clientY - rect.top) * (tplCanvas.height / rect.height) };
  }
  tplCanvas.addEventListener("mousedown", (e) => { if (!tplImageObj) return; isDrawingBox = true; dragStart = getCanvasCoords(e); dragCurrent = dragStart; });
  tplCanvas.addEventListener("mousemove", (e) => { if (!isDrawingBox) return; dragCurrent = getCanvasCoords(e); redrawTplCanvas(); });
  window.addEventListener("mouseup", async () => {
    if (!isDrawingBox || !tplImageObj) return;
    isDrawingBox = false;
    const x1 = Math.min(dragStart.x, dragCurrent.x) / tplCanvas.width;
    const y1 = Math.min(dragStart.y, dragCurrent.y) / tplCanvas.height;
    const x2 = Math.max(dragStart.x, dragCurrent.x) / tplCanvas.width;
    const y2 = Math.max(dragStart.y, dragCurrent.y) / tplCanvas.height;
    if ((x2 - x1) > 0.015 && (y2 - y1) > 0.012) {
      let chosenName = activeQuickField.name;
      if (chosenName === "field_custom" || tplBoxes.some((b) => b.name === chosenName)) chosenName = `field_${tplBoxes.length + 1}`;
      const newBox = { name: chosenName, field_type: activeQuickField.type || "text", x1: Number(x1.toFixed(4)), y1: Number(y1.toFixed(4)), x2: Number(x2.toFixed(4)), y2: Number(y2.toFixed(4)), preview_text: "Membaca..." };
      tplBoxes.push(newBox);
      const curPill = tplQuickPills.querySelector(".qpill.active");
      if (curPill && curPill.dataset.name !== "field_custom") {
        curPill.classList.add("done");
        const nextPill = Array.from(tplQuickPills.querySelectorAll(".qpill")).find((p) => !p.classList.contains("done") && p.dataset.name !== "field_custom");
        if (nextPill) selectQuickPill(nextPill);
      }
      renderTplFieldsList(); redrawTplCanvas();
      if (tplSampleFile) {
        try {
          const fd = new FormData();
          fd.append("file", tplSampleFile);
          fd.append("x1", String(newBox.x1)); fd.append("y1", String(newBox.y1));
          fd.append("x2", String(newBox.x2)); fd.append("y2", String(newBox.y2));
          fd.append("field_type", newBox.field_type);
          const res = await apiFetch("/api/templates/preview-crop", { method: "POST", body: fd });
          if (res.ok) {
            const d = await res.json();
            newBox.preview_text = d.text ? `Terbaca: "${d.text}"` : "(Kotak kosong)";
            renderTplFieldsList();
          }
        } catch {}
      }
    }
    dragStart = null; dragCurrent = null; redrawTplCanvas();
  });

  function renderTplFieldsList() {
    tplFieldCount.textContent = String(tplBoxes.length);
    if (!tplBoxes.length) { tplFieldsList.innerHTML = `<p class="muted" style="font-size:12px;">Belum ada kotak ditandai.</p>`; return; }
    tplFieldsList.innerHTML = "";
    tplBoxes.forEach((b, idx) => {
      const card = document.createElement("div");
      card.className = "tpl-field-card";
      card.innerHTML = `
        <div class="tpl-field-row">
          <input type="text" value="${escapeHtml(b.name)}" data-box-name="${idx}" />
          <select data-box-type="${idx}">
            <option value="text" ${b.field_type === "text" ? "selected" : ""}>Teks</option>
            <option value="number" ${b.field_type === "number" ? "selected" : ""}>Angka</option>
            <option value="date" ${b.field_type === "date" ? "selected" : ""}>Tanggal</option>
          </select>
          <button type="button" class="btn btn-danger btn-sm" data-box-del="${idx}">✕</button>
        </div>
        <div style="display:flex;gap:5px;margin-top:5px;">
          <input type="text" value="${escapeHtml(b.anchor_text || "")}" data-box-anchor="${idx}" placeholder="⚓ Anchor Teks (tahan geser, opsional)" style="flex:1;padding:4px 7px;border:1px solid #cbd5e1;border-radius:6px;font-size:11px;" />
          <select data-box-dir="${idx}" style="padding:4px 6px;border:1px solid #cbd5e1;border-radius:6px;font-size:11px;">
            <option value="right" ${(b.anchor_direction || "right") === "right" ? "selected" : ""}>→ Kanan</option>
            <option value="below" ${b.anchor_direction === "below" ? "selected" : ""}>↓ Bawah</option>
          </select>
        </div>
        ${b.preview_text ? `<div class="tpl-preview-read">${escapeHtml(b.preview_text)}</div>` : ""}
      `;
      tplFieldsList.appendChild(card);
    });
  }
  tplFieldsList.addEventListener("input", (e) => {
    if (e.target.dataset.boxName !== undefined) { tplBoxes[Number(e.target.dataset.boxName)].name = e.target.value; redrawTplCanvas(); }
    if (e.target.dataset.boxAnchor !== undefined) { tplBoxes[Number(e.target.dataset.boxAnchor)].anchor_text = e.target.value; }
  });
  tplFieldsList.addEventListener("change", (e) => {
    if (e.target.dataset.boxType !== undefined) tplBoxes[Number(e.target.dataset.boxType)].field_type = e.target.value;
    if (e.target.dataset.boxDir !== undefined) tplBoxes[Number(e.target.dataset.boxDir)].anchor_direction = e.target.value;
  });
  tplFieldsList.addEventListener("click", (e) => { const btn = e.target.closest("[data-box-del]"); if (btn) { tplBoxes.splice(Number(btn.dataset.boxDel), 1); renderTplFieldsList(); redrawTplCanvas(); } });
  document.getElementById("undoTplBoxBtn").addEventListener("click", () => { tplBoxes.pop(); renderTplFieldsList(); redrawTplCanvas(); });
  document.getElementById("clearTplBoxesBtn").addEventListener("click", () => { tplBoxes = []; renderTplFieldsList(); redrawTplCanvas(); });
  document.getElementById("saveTplBtn").addEventListener("click", async () => {
    const name = tplNameInput.value.trim();
    const keywords = tplKeywordsInput.value.split(",").map((s) => s.trim()).filter(Boolean);
    if (!name || !tplBoxes.length) { showToast("Isi nama template dan tandai minimal 1 kotak field.", "error"); return; }
    const isEdit = Boolean(editingTemplateId);
    const url = isEdit ? `/api/templates/${editingTemplateId}` : "/api/templates";
    const method = isEdit ? "PUT" : "POST";
    const res = await apiFetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, doc_type: "custom", match_keywords: keywords, fields_schema: tplBoxes }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.detail || "Gagal menyimpan template.", "error"); return; }
    showToast(isEdit ? `Template '${data.name}' berhasil diperbarui!` : `Template '${data.name}' tersimpan!`, "success");
    exitTemplateEditMode();
    loadTemplates();
  });

  // ==================== 5. MANAJEMEN USER & PERMISSIONS ====================
  const usersTableBody = document.getElementById("usersTableBody");
  const permModal = document.getElementById("permModal");
  const permModalTitle = document.getElementById("permModalTitle");
  const permModalMeta = document.getElementById("permModalMeta");
  const permRoleSelect = document.getElementById("permRoleSelect");
  let usersCache = [];
  let editingPermUserId = null;

  function applyAdminSidebarPermissions(perms) {
    if (!perms || typeof perms !== "object") return;
    const secPermMap = {
      verification: "can_verify_documents",
      history: "can_view_history",
      batches: "can_view_history",
      deliveries: "can_view_history",
      classes: "can_manage_classes",
      workflows: "can_manage_workflows",
      templates: "can_manage_templates",
      learning: "can_approve_learning",
      vocabulary: "can_approve_learning",
      enterprise: "can_manage_integrations",
      webhooks: "can_manage_integrations",
      apikeys: "can_manage_api_keys",
      users: "can_manage_users",
      audit: "can_view_audit",
      settings: "can_manage_settings",
    };
    document.querySelectorAll(".cms-nav-item[data-section]").forEach((btn) => {
      const sec = btn.getAttribute("data-section");
      const reqPerm = secPermMap[sec];
      if (reqPerm && perms[reqPerm] === false) {
        btn.classList.add("hidden");
      } else {
        btn.classList.remove("hidden");
      }
    });
  }

  const PRESET_OPERATOR = {
    can_ocr_single: true, can_ocr_batch: true, can_edit_result: true, can_export: true, can_use_hybrid: true, can_view_unmasked_pii: true,
    can_view_history: false, can_verify_documents: false, can_delete_documents: false,
    can_manage_classes: false, can_manage_workflows: false, can_manage_templates: false, can_approve_learning: false,
    can_manage_integrations: false, can_manage_users: false, can_manage_settings: false, can_manage_api_keys: false, can_view_audit: false,
  };
  const PRESET_VERIFIER = {
    ...PRESET_OPERATOR,
    can_view_history: true, can_verify_documents: true, can_delete_documents: false,
    can_approve_learning: true, can_view_audit: true,
  };
  const PRESET_AUDITOR = {
    can_ocr_single: false, can_ocr_batch: false, can_edit_result: false, can_export: true, can_use_hybrid: false, can_view_unmasked_pii: false,
    can_view_history: true, can_verify_documents: false, can_delete_documents: false,
    can_manage_classes: false, can_manage_workflows: false, can_manage_templates: false, can_approve_learning: false,
    can_manage_integrations: false, can_manage_users: false, can_manage_settings: false, can_manage_api_keys: false, can_view_audit: true,
  };
  const PRESET_ADMIN = {
    can_ocr_single: true, can_ocr_batch: true, can_edit_result: true, can_export: true, can_use_hybrid: true, can_view_unmasked_pii: true,
    can_view_history: true, can_verify_documents: true, can_delete_documents: true,
    can_manage_classes: true, can_manage_workflows: true, can_manage_templates: true, can_approve_learning: true,
    can_manage_integrations: true, can_manage_users: true, can_manage_settings: true, can_manage_api_keys: true, can_view_audit: true,
  };

  function setPermCheckboxes(perms) {
    permModal.querySelectorAll("[data-perm]").forEach((cb) => {
      cb.checked = Boolean(perms[cb.dataset.perm]);
    });
  }

  function summarizePermissions(perms) {
    if (!perms) return "—";
    const active = Object.entries(perms).filter(([, v]) => v).length;
    const total = Object.keys(perms).length;
    const tags = [];
    if (perms.can_ocr_single) tags.push("OCR");
    if (perms.can_ocr_batch) tags.push("Batch");
    if (perms.can_edit_result) tags.push("Edit");
    if (perms.can_export) tags.push("Export");
    if (perms.can_use_hybrid) tags.push("Hybrid");
    return `${active}/${total} izin (${tags.join(", ") || "Terbatas"})`;
  }

  function generateStrongPassword() {
    const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!@#$";
    let pw = "Ocr";
    for (let i = 0; i < 8; i++) pw += chars[Math.floor(Math.random() * chars.length)];
    return pw + "9!";
  }

  async function ensureUserClassCatalog() {
    if (Array.isArray(window.__ocrClassCatalog) && window.__ocrClassCatalog.length) return window.__ocrClassCatalog;
    try {
      const r = await apiFetch("/api/classes?active_only=false");
      if (r.ok) {
        const d = await r.json();
        window.__ocrClassCatalog = d.items || [];
      }
    } catch {}
    return window.__ocrClassCatalog || [];
  }

  function renderClassChipsInto(containerId, selectedCodes = []) {
    const el = document.getElementById(containerId);
    if (!el) return;
    const sel = new Set((selectedCodes || []).map((c) => String(c).toLowerCase()));
    const items = window.__ocrClassCatalog || [];
    el.innerHTML = items.length
      ? items.map((c) => `
          <label class="check-item" style="font-size:11.5px;padding:4px 9px;border:1px solid #cbd5e1;border-radius:8px;background:#f8fafc;cursor:pointer;">
            <input type="checkbox" class="user-cls-chip-cb" value="${escapeHtml(c.code)}" ${sel.has(String(c.code).toLowerCase()) ? "checked" : ""} />
            <span>${escapeHtml(c.icon || "📄")} ${escapeHtml(c.name)}</span>
          </label>`).join("")
      : `<span class="muted" style="font-size:11.5px;">Belum ada daftar Class.</span>`;
  }

  function renderUsersTable() {
    const q = (document.getElementById("usersSearchInput")?.value || "").trim().toLowerCase();
    const rFilt = (document.getElementById("usersRoleFilter")?.value || "").trim().toLowerCase();
    const sFilt = (document.getElementById("usersStatusFilter")?.value || "").trim().toLowerCase();

    const filtered = usersCache.filter((u) => {
      if (rFilt && (u.role || "").toLowerCase() !== rFilt) return false;
      if (sFilt === "active" && !u.is_active) return false;
      if (sFilt === "inactive" && u.is_active) return false;
      if (q) {
        const hay = `${u.username || ""} ${u.full_name || ""} ${u.department || ""} ${(u.allowed_doc_types || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    usersTableBody.innerHTML = "";
    if (!filtered.length) {
      usersTableBody.innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:22px;">Tidak ada akun user yang cocok dengan filter.</td></tr>`;
      return;
    }

    filtered.forEach((u) => {
      const tr = document.createElement("tr");
      const initials = (u.full_name || u.username || "U").trim().slice(0, 2).toUpperCase();
      const avatarBg = u.role === "admin" ? "linear-gradient(135deg,#f59e0b,#d97706)" : "linear-gradient(135deg,#4f46e5,#2563eb)";
      const perms = u.permissions || {};
      const activePerms = Object.values(perms).filter(Boolean).length;
      const totalPerms = Math.max(12, Object.keys(perms).length);
      const pct = Math.min(100, Math.round((activePerms / totalPerms) * 100));
      const allowedCls = Array.isArray(u.allowed_doc_types) && u.allowed_doc_types.length
        ? u.allowed_doc_types.slice(0, 4).map((c) => `<span class="badge" style="background:#eef2ff;color:#3730a3;font-size:10.5px;margin:1px;">${escapeHtml(String(c).toUpperCase())}</span>`).join("")
          + (u.allowed_doc_types.length > 4 ? ` <span class="muted" style="font-size:10.5px;">+${u.allowed_doc_types.length - 4}</span>` : "")
        : `<span class="badge badge-ok" style="font-size:10.5px;">🌐 Semua Class</span>`;

      tr.innerHTML = `
        <td>
          <div style="display:flex;align-items:center;gap:10px;">
            <div style="width:34px;height:34px;border-radius:10px;background:${avatarBg};color:#fff;font-weight:700;font-size:12px;display:flex;align-items:center;justify-content:center;flex-shrink:0;">${escapeHtml(initials)}</div>
            <div>
              <div style="font-weight:700;color:#0f172a;font-size:13px;">${escapeHtml(u.username)} <span class="muted" style="font-weight:400;font-size:11px;">#${u.id}</span></div>
              <div class="muted" style="font-size:11.5px;">${escapeHtml(u.full_name || "—")}</div>
            </div>
          </div>
        </td>
        <td>
          <span class="badge ${u.role === "admin" ? "badge-warn" : ""}" style="font-size:10.5px;">${escapeHtml(u.role.toUpperCase())}</span>
          <div style="font-size:11.5px;color:#475569;margin-top:4px;">🏢 ${escapeHtml(u.department || "ALL")}</div>
        </td>
        <td>${allowedCls}</td>
        <td style="min-width:170px;">
          <div style="font-size:11.5px;font-weight:600;color:#334155;">${escapeHtml(summarizePermissions(u.permissions))}</div>
          <div style="height:5px;border-radius:99px;background:#e2e8f0;margin-top:5px;overflow:hidden;">
            <div style="height:100%;width:${pct}%;background:${u.role === "admin" ? "#f59e0b" : "#4f46e5"};border-radius:99px;"></div>
          </div>
        </td>
        <td>${u.is_active ? `<span class="badge badge-ok">● Aktif</span>` : `<span class="badge badge-err">● Nonaktif</span>`}</td>
        <td style="font-size:12px;color:#475569;">${u.last_login_at ? formatDate(u.last_login_at) : "Belum pernah"}</td>
        <td style="white-space:nowrap;text-align:right;">
          <button class="btn btn-primary btn-xs" data-user-perm="${u.id}">🛡️ Edit &amp; Izin</button>
          <button class="btn btn-outline btn-xs" data-user-toggle="${u.id}" data-active="${u.is_active}">${u.is_active ? "Nonaktifkan" : "Aktifkan"}</button>
          <button class="btn btn-danger btn-xs" data-user-del="${u.id}">Hapus</button>
        </td>
      `;
      usersTableBody.appendChild(tr);
    });
  }

  async function loadUsers() {
    const [res] = await Promise.all([apiFetch("/api/admin/users"), ensureUserClassCatalog()]);
    const data = await res.json();
    usersCache = data.items || [];

    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = String(v); };
    setTxt("userKpiTotal", usersCache.length);
    setTxt("userKpiActive", usersCache.filter((u) => u.is_active).length);
    setTxt("userKpiAdmins", usersCache.filter((u) => u.role === "admin").length);
    setTxt("userKpiOperators", usersCache.filter((u) => u.role !== "admin").length);

    renderClassChipsInto("newUserClassChips", []);
    renderUsersTable();
  }

  document.getElementById("usersSearchInput")?.addEventListener("input", renderUsersTable);
  document.getElementById("usersRoleFilter")?.addEventListener("change", renderUsersTable);
  document.getElementById("usersStatusFilter")?.addEventListener("change", renderUsersTable);

  const newUserPanel = document.getElementById("newUserFormPanel");
  document.getElementById("toggleNewUserPanelBtn")?.addEventListener("click", async () => {
    if (!newUserPanel) return;
    await ensureUserClassCatalog();
    renderClassChipsInto("newUserClassChips", []);
    newUserPanel.classList.toggle("hidden");
  });
  document.getElementById("closeNewUserPanelBtn")?.addEventListener("click", () => newUserPanel?.classList.add("hidden"));
  document.getElementById("cancelNewUserBtn")?.addEventListener("click", () => newUserPanel?.classList.add("hidden"));
  document.getElementById("newUserAllClassesCb")?.addEventListener("change", (e) => {
    document.getElementById("newUserClassPickerWrap")?.classList.toggle("hidden", e.target.checked);
  });
  document.getElementById("toggleNewUserPassBtn")?.addEventListener("click", () => {
    const inp = document.getElementById("newUserPassword");
    if (inp) inp.type = inp.type === "password" ? "text" : "password";
  });
  document.getElementById("genNewUserPassBtn")?.addEventListener("click", () => {
    const inp = document.getElementById("newUserPassword");
    if (inp) { inp.value = generateStrongPassword(); inp.type = "text"; }
  });

  function openPermModal(userId) {
    const u = usersCache.find((x) => String(x.id) === String(userId));
    if (!u) return;
    editingPermUserId = u.id;
    permModalTitle.textContent = `Edit User & Permission — ${u.username}`;
    permModalMeta.textContent = `ID #${u.id} • Role saat ini: ${u.role.toUpperCase()} • Departemen: ${u.department || "ALL"}`;
    permRoleSelect.value = u.role;
    const fnEl = document.getElementById("permFullNameInput");
    if (fnEl) fnEl.value = u.full_name || "";
    const dpEl = document.getElementById("permDeptInput");
    if (dpEl) dpEl.value = u.department || "ALL";
    const pwEl = document.getElementById("permNewPasswordInput");
    if (pwEl) { pwEl.value = ""; pwEl.type = "password"; }

    const allowed = Array.isArray(u.allowed_doc_types) ? u.allowed_doc_types : [];
    const allCb = document.getElementById("permAllClassesCb");
    const chipsWrap = document.getElementById("permClassChips");
    if (allCb) allCb.checked = allowed.length === 0;
    if (chipsWrap) chipsWrap.classList.toggle("hidden", allowed.length === 0);
    renderClassChipsInto("permClassChips", allowed);

    setPermCheckboxes(u.permissions || (u.role === "admin" ? PRESET_ADMIN : PRESET_OPERATOR));
    permModal.classList.remove("hidden");
  }

  document.getElementById("permAllClassesCb")?.addEventListener("change", (e) => {
    document.getElementById("permClassChips")?.classList.toggle("hidden", e.target.checked);
  });
  document.getElementById("togglePermPassBtn")?.addEventListener("click", () => {
    const inp = document.getElementById("permNewPasswordInput");
    if (inp) inp.type = inp.type === "password" ? "text" : "password";
  });
  document.getElementById("genPermPassBtn")?.addEventListener("click", () => {
    const inp = document.getElementById("permNewPasswordInput");
    if (inp) { inp.value = generateStrongPassword(); inp.type = "text"; }
  });

  document.getElementById("closePermModal").addEventListener("click", () => permModal.classList.add("hidden"));
  document.getElementById("presetOperatorBtn").addEventListener("click", () => {
    permRoleSelect.value = "operator";
    setPermCheckboxes(PRESET_OPERATOR);
  });
  document.getElementById("presetVerifierBtn")?.addEventListener("click", () => {
    permRoleSelect.value = "admin";
    setPermCheckboxes(PRESET_VERIFIER);
  });
  document.getElementById("presetAuditorBtn")?.addEventListener("click", () => {
    permRoleSelect.value = "admin";
    setPermCheckboxes(PRESET_AUDITOR);
  });
  document.getElementById("presetAdminBtn").addEventListener("click", () => {
    permRoleSelect.value = "admin";
    setPermCheckboxes(PRESET_ADMIN);
  });
  document.getElementById("savePermBtn").addEventListener("click", async () => {
    if (!editingPermUserId) return;
    const perms = {};
    permModal.querySelectorAll("[data-perm]").forEach((cb) => {
      perms[cb.dataset.perm] = cb.checked;
    });
    const allCls = Boolean(document.getElementById("permAllClassesCb")?.checked);
    const allowed_doc_types = allCls
      ? []
      : Array.from(document.querySelectorAll("#permClassChips .user-cls-chip-cb:checked")).map((cb) => cb.value);
    const body = {
      full_name: (document.getElementById("permFullNameInput")?.value || "").trim(),
      department: (document.getElementById("permDeptInput")?.value || "ALL").trim() || "ALL",
      role: permRoleSelect.value,
      permissions: perms,
      allowed_doc_types,
    };
    const newPw = (document.getElementById("permNewPasswordInput")?.value || "").trim();
    if (newPw) body.new_password = newPw;

    const res = await apiFetch(`/api/admin/users/${editingPermUserId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.ok) {
      permModal.classList.add("hidden");
      showToast("Profil, akses Class & permission user berhasil disimpan!", "success");
      loadUsers();
    } else {
      const err = await res.json();
      showToast(err.detail || "Gagal menyimpan perubahan user.", "error");
    }
  });

  document.getElementById("createUserBtn").addEventListener("click", async () => {
    const username = document.getElementById("newUserUsername").value.trim();
    const full_name = document.getElementById("newUserFullName").value.trim();
    const password = document.getElementById("newUserPassword").value;
    const role = document.getElementById("newUserRole").value;
    const department = (document.getElementById("newUserDept")?.value || "ALL").trim() || "ALL";
    const allCls = Boolean(document.getElementById("newUserAllClassesCb")?.checked);
    const allowed_doc_types = allCls
      ? []
      : Array.from(document.querySelectorAll("#newUserClassChips .user-cls-chip-cb:checked")).map((cb) => cb.value);
    if (!username || password.length < 8) { showToast("Username wajib & password minimal 8 karakter (huruf + angka).", "error"); return; }
    const res = await apiFetch("/api/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, full_name, password, role, department, allowed_doc_types }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.detail || "Gagal membuat user.", "error"); return; }
    document.getElementById("newUserUsername").value = "";
    document.getElementById("newUserFullName").value = "";
    document.getElementById("newUserPassword").value = "";
    newUserPanel?.classList.add("hidden");
    showToast(`Akun '${data.username}' (${data.role}) berhasil dibuat!`, "success");
    loadUsers();
  });

  usersTableBody.addEventListener("click", async (e) => {
    const p = e.target.closest("[data-user-perm]");
    if (p) { openPermModal(p.dataset.userPerm); return; }
    const t = e.target.closest("[data-user-toggle]");
    if (t) {
      const nextState = t.dataset.active !== "true";
      await apiFetch(`/api/admin/users/${t.dataset.userToggle}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: nextState }),
      });
      showToast("Status user diperbarui.", "success");
      loadUsers();
      return;
    }
    const d = e.target.closest("[data-user-del]");
    if (d && confirm("Hapus akun user ini?")) {
      const res = await apiFetch(`/api/admin/users/${d.dataset.userDel}`, { method: "DELETE" });
      if (res.ok) { showToast("User dihapus.", "info"); loadUsers(); }
      else { const err = await res.json(); showToast(err.detail || "Gagal menghapus.", "error"); }
    }
  });

  // ==================== 5b. PENGATURAN SISTEM & RETENSI STORAGE ====================
  async function loadSystemSettings() {
    const res = await apiFetch("/api/admin/storage");
    if (!res.ok) return;
    const payload = await res.json();
    const s = payload.settings || {};
    const st = payload.storage || {};

    document.getElementById("setMaxFileMb").value = s.max_file_size_mb;
    document.getElementById("setMaxPdfPages").value = s.max_pdf_pages;
    document.getElementById("setPdfDpi").value = s.pdf_render_dpi;
    document.getElementById("setDefaultEngine").value = s.default_ocr_engine || "paddleocr";
    const wfStrictEl = document.getElementById("setWorkflowStrict");
    if (wfStrictEl) wfStrictEl.checked = s.workflow_strict_export !== false;
    const dupModeEl = document.getElementById("setDuplicateMode");
    if (dupModeEl) dupModeEl.value = s.duplicate_detection_mode || "warn";
    const allowed = new Set(s.allowed_extensions || []);
    document.querySelectorAll("#setAllowedExts input[type=checkbox]").forEach((cb) => {
      cb.checked = allowed.has(cb.value);
    });

    // Retention & Storage Quota Guard settings
    document.getElementById("setRetEnabled").checked = Boolean(s.retention_enabled);
    document.getElementById("setRetPreviewDays").value = s.retention_preview_days ?? 30;
    document.getElementById("setRetDocDays").value = s.retention_doc_days ?? 90;
    document.getElementById("setRetAuditDays").value = s.retention_audit_days ?? 180;
    document.getElementById("setRetInterval").value = s.retention_cleanup_interval_hours ?? 6;
    const maxStorEl = document.getElementById("setMaxStorageMb");
    if (maxStorEl) maxStorEl.value = s.retention_max_storage_mb ?? 1024;
    const maxDocsEl = document.getElementById("setMaxDbDocs");
    if (maxDocsEl) maxDocsEl.value = s.retention_max_db_documents ?? 5000;
    const hfDaysEl = document.getElementById("setHotfolderDays");
    if (hfDaysEl) hfDaysEl.value = s.retention_hotfolder_days ?? 7;

    document.getElementById("storDbSize").textContent = `${st.db_size_mb ?? 0} MB`;
    document.getElementById("storDbRows").textContent = `${st.documents_count ?? 0}/${s.retention_max_db_documents ?? 5000} dokumen • ${st.audit_logs_count ?? 0} audit log`;
    document.getElementById("storPrevSize").textContent = `${st.total_storage_mb ?? st.preview_size_mb ?? 0} MB`;
    document.getElementById("storPrevFiles").textContent = `${st.preview_files_count ?? 0} preview • ${st.hotfolder_files_count ?? 0} hotfolder • Sisa Drive D: ${st.disk_free_gb ?? 0} GB`;

    const hBadge = document.getElementById("storHealthBadge");
    const hInfo = document.getElementById("storDriveInfo");
    const hBar = document.getElementById("storHealthBar");
    if (hBadge && hInfo && hBar) {
      const hs = st.health_status || "Aman";
      hBadge.textContent = hs;
      const q = st.quotas || {};
      hInfo.textContent = `Kuota Storage: ${q.storage_used_pct ?? 0}% • Kuota DB: ${q.docs_used_pct ?? 0}% • Drive D terpakai: ${st.disk_used_pct ?? 0}% (${st.disk_free_gb ?? 0} GB bebas)`;
      if (hs.includes("Kritis")) {
        hBar.style.background = "#fef2f2"; hBar.style.borderColor = "#fecaca"; hBar.style.color = "#991b1b";
      } else if (hs.includes("Peringatan")) {
        hBar.style.background = "#fffbeb"; hBar.style.borderColor = "#fde68a"; hBar.style.color = "#92400e";
      } else {
        hBar.style.background = "#f0fdf4"; hBar.style.borderColor = "#bbf7d0"; hBar.style.color = "#166534";
      }
    }

    // Load Hot Folder Status
    loadHotfolderStatus();

    // Local Offline LLM Fallback settings
    const llmEnabledEl = document.getElementById("setLlmEnabled");
    if (llmEnabledEl) {
      llmEnabledEl.checked = Boolean(s.llm_fallback_enabled);
      document.getElementById("setLlmEndpoint").value = s.llm_endpoint_url || "http://127.0.0.1:11434";
      document.getElementById("setLlmModel").value = s.llm_model_name || "qwen2.5:3b";
      document.getElementById("setLlmTrigger").value = s.llm_trigger_mode || "fallback";
      document.getElementById("setLlmTimeout").value = s.llm_timeout_seconds ?? 25;
    }
  }

  document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
    const allowed_extensions = Array.from(
      document.querySelectorAll("#setAllowedExts input[type=checkbox]:checked")
    ).map((cb) => cb.value);
    if (!allowed_extensions.length) {
      showToast("Pilih minimal 1 format file yang diizinkan.", "error");
      return;
    }
    const payload = {
      max_file_size_mb: Number(document.getElementById("setMaxFileMb").value),
      max_pdf_pages: Number(document.getElementById("setMaxPdfPages").value),
      pdf_render_dpi: Number(document.getElementById("setPdfDpi").value),
      default_ocr_engine: document.getElementById("setDefaultEngine").value,
      workflow_strict_export: document.getElementById("setWorkflowStrict")?.checked ?? true,
      duplicate_detection_mode: document.getElementById("setDuplicateMode")?.value || "warn",
      allowed_extensions,
    };
    const res = await apiFetch("/api/admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Gagal menyimpan pengaturan.", "error");
      return;
    }
    showToast(`Pengaturan disimpan! Batas file kini ${data.max_file_size_mb} MB & maks ${data.max_pdf_pages} halaman PDF.`, "success", 4000);
  });

  document.getElementById("saveRetentionBtn").addEventListener("click", async () => {
    const payload = {
      retention_enabled: document.getElementById("setRetEnabled").checked,
      retention_preview_days: Number(document.getElementById("setRetPreviewDays").value),
      retention_doc_days: Number(document.getElementById("setRetDocDays").value),
      retention_audit_days: Number(document.getElementById("setRetAuditDays").value),
      retention_cleanup_interval_hours: Number(document.getElementById("setRetInterval").value),
      retention_max_storage_mb: Number(document.getElementById("setMaxStorageMb")?.value ?? 1024),
      retention_max_db_documents: Number(document.getElementById("setMaxDbDocs")?.value ?? 5000),
      retention_hotfolder_days: Number(document.getElementById("setHotfolderDays")?.value ?? 7),
    };
    const res = await apiFetch("/api/admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Gagal menyimpan kebijakan retensi.", "error");
      return;
    }
    showToast("Kebijakan retensi & penjaga kuota storage/DB berhasil disimpan!", "success");
    loadSystemSettings();
  });

  async function loadHotfolderStatus() {
    try {
      const res = await apiFetch("/api/admin/hotfolder/status");
      if (!res.ok) return;
      const hf = await res.json();
      const enEl = document.getElementById("setHotfolderEnabled");
      if (!enEl) return;
      enEl.checked = Boolean(hf.enabled);
      document.getElementById("setHotfolderInbox").value = hf.inbox_dir || "";
      document.getElementById("setHotfolderOutput").value = hf.output_dir || "";
      document.getElementById("setHotfolderPoll").value = hf.poll_seconds ?? 15;
      document.getElementById("setHotfolderFormats").value = hf.export_formats || "json,xlsx,pdf";
      const c = hf.counts || {};
      document.getElementById("hfInboxCnt").textContent = c.inbox_pending ?? 0;
      document.getElementById("hfProcCnt").textContent = c.processed ?? 0;
      document.getElementById("hfOutCnt").textContent = c.output ?? 0;
      document.getElementById("hfErrCnt").textContent = c.error ?? 0;
      const pill = document.getElementById("hfStatusPill");
      if (pill) {
        pill.textContent = hf.enabled ? `Aktif (tiap ${hf.poll_seconds} dtk)` : "Nonaktif";
        pill.className = `status-pill ${hf.enabled ? "status-ready" : ""}`;
      }
    } catch {}
  }

  document.getElementById("saveHotfolderBtn")?.addEventListener("click", async () => {
    const payload = {
      hotfolder_enabled: document.getElementById("setHotfolderEnabled").checked,
      hotfolder_inbox_dir: document.getElementById("setHotfolderInbox").value.trim(),
      hotfolder_output_dir: document.getElementById("setHotfolderOutput").value.trim(),
      hotfolder_poll_seconds: Number(document.getElementById("setHotfolderPoll").value || 15),
      hotfolder_export_formats: document.getElementById("setHotfolderFormats").value.trim() || "json,xlsx,pdf",
    };
    const res = await apiFetch("/api/admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Gagal menyimpan pengaturan Hot Folder.", "error");
      return;
    }
    showToast(`Pengaturan Hot Folder disimpan (${data.hotfolder_enabled ? "Aktif" : "Nonaktif"})!`, "success");
    loadHotfolderStatus();
  });

  document.getElementById("scanHotfolderNowBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("scanHotfolderNowBtn");
    const box = document.getElementById("hfResultBox");
    btn.disabled = true;
    btn.textContent = "⏳ Memindai Inbox...";
    try {
      const res = await apiFetch("/api/admin/hotfolder/scan-now", { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal scan Hot Folder.");
      const sc = data.scan || {};
      box.className = "alert-success";
      box.textContent = `⚡ Scan selesai: ${sc.processed || 0} file diproses, ${sc.errors || 0} error (dari ${sc.scanned || 0} kandidat di Inbox).`;
      box.classList.remove("hidden");
      showToast(`Hot Folder: ${sc.processed || 0} file diproses!`, "success");
      loadHotfolderStatus();
    } catch (err) {
      showToast(err.message || "Gagal scan Hot Folder.", "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "⚡ Scan Inbox Sekarang";
    }
  });

  document.getElementById("saveLlmBtn")?.addEventListener("click", async () => {
    const payload = {
      llm_fallback_enabled: document.getElementById("setLlmEnabled").checked,
      llm_endpoint_url: document.getElementById("setLlmEndpoint").value.trim(),
      llm_model_name: document.getElementById("setLlmModel").value.trim() || "qwen2.5:3b",
      llm_trigger_mode: document.getElementById("setLlmTrigger").value,
      llm_timeout_seconds: Number(document.getElementById("setLlmTimeout").value || 25),
    };
    const res = await apiFetch("/api/admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Gagal menyimpan pengaturan Local LLM.", "error");
      return;
    }
    showToast(
      `Pengaturan Local Offline LLM disimpan (${data.llm_fallback_enabled ? "Aktif" : "Nonaktif"} • ${data.llm_model_name}).`,
      "success",
      4000
    );
  });

  document.getElementById("testLlmConnBtn")?.addEventListener("click", async () => {
    const box = document.getElementById("llmTestResultBox");
    const endpoint_url = document.getElementById("setLlmEndpoint").value.trim();
    box.className = "alert-success";
    box.textContent = "Memeriksa koneksi ke server LLM lokal...";
    box.classList.remove("hidden");
    const res = await apiFetch("/api/admin/llm/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint_url }),
    });
    const data = await res.json();
    if (data.connected) {
      const mlist = (data.models || []).length ? data.models.join(", ") : "(belum ada model terunduh)";
      box.className = "alert-success";
      box.textContent = `✅ Terhubung ke ${data.provider} lokal! Model tersedia: ${mlist}`;
      showToast("Koneksi Local LLM berhasil!", "success");
    } else {
      box.className = "alert-error";
      box.textContent = `❌ ${data.error || "Gagal terhubung ke server LLM lokal."}`;
      showToast("Local LLM belum aktif / tidak dapat dijangkau.", "error");
    }
  });

  async function triggerRetention(dryRun) {
    if (!dryRun && !confirm("Jalankan pembersihan retensi sekarang? Dokumen & file preview yang melewati batas hari akan dihapus permanen.")) {
      return;
    }
    const res = await apiFetch(`/api/admin/retention/cleanup?dry_run=${dryRun ? "true" : "false"}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Gagal menjalankan retensi.", "error");
      return;
    }
    const box = document.getElementById("retentionResultBox");
    const prefix = dryRun ? "Hasil Simulasi (Dry-Run — belum ada data dihapus)" : "Pembersihan Selesai";
    box.innerHTML = `<strong>${prefix}:</strong> ${data.deleted_documents} dokumen, ${data.deleted_preview_files} gambar preview (${data.freed_preview_mb} MB), ${data.deleted_audit_logs} audit log.`;
    box.classList.remove("hidden");
    showToast(dryRun ? "Simulasi retensi selesai." : `Cleanup selesai! ${data.freed_preview_mb} MB dibebaskan.`, "success", 4000);
    if (!dryRun) loadSystemSettings();
  }

  document.getElementById("dryRunRetentionBtn").addEventListener("click", () => triggerRetention(true));
  document.getElementById("runRetentionNowBtn").addEventListener("click", () => triggerRetention(false));

  // Backup & Restore Config JSON
  document.getElementById("exportConfigBtn").addEventListener("click", () => {
    downloadAuthBlob("/api/admin/config/export", "ocr_cms_config_backup.json");
  });
  document.getElementById("importConfigInput").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      const res = await apiFetch("/api/admin/config/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(parsed),
      });
      const d = await res.json();
      if (!res.ok) throw new Error(d.detail || "Gagal mengimpor konfigurasi.");
      const c = d.counts || {};
      showToast(`Backup berhasil diimpor! (${c.classes} class, ${c.templates} template, ${c.learning_rules} learning, ${c.vocabulary_words} kamus)`, "success", 5000);
      loadSystemSettings();
    } catch (err) {
      showToast(err.message || "File JSON tidak valid.", "error");
    } finally {
      e.target.value = "";
    }
  });

  // ==================== 8. ANTREAN VERIFIKASI ====================
  const verifyStatusFilter = document.getElementById("verifyStatusFilter");
  const verifyClassFilter = document.getElementById("verifyClassFilter");
  const verifySearchInput = document.getElementById("verifySearchInput");
  const verifyClassChips = document.getElementById("verifyClassChips");
  const verifyBulkBar = document.getElementById("verifyBulkBar");
  const verifyTableBody = document.getElementById("verifyTableBody");
  const verifySelectAll = document.getElementById("verifySelectAll");
  const bulkApproveVerifyBtn = document.getElementById("bulkApproveVerifyBtn");
  const bulkRejectVerifyBtn = document.getElementById("bulkRejectVerifyBtn");
  const bulkDeleteVerifyBtn = document.getElementById("bulkDeleteVerifyBtn");
  const bulkExportVerifyBtn = document.getElementById("bulkExportVerifyBtn");

  let verifyQueueItems = [];
  let verifyFilteredItems = [];

  const VERIFY_STATUS_LABELS = {
    needs_review: ["Perlu Verifikasi", "badge-warn"],
    approved: ["Disetujui", "badge-ok"],
    auto_approved: ["Auto-Lolos", "badge-ok"],
    rejected: ["Ditolak", "badge-err"],
  };

  function updateVerifyBulkBtn() {
    const checked = verifyTableBody.querySelectorAll(".verify-row-check:checked");
    const all = verifyTableBody.querySelectorAll(".verify-row-check");
    const cnt = checked.length;
    if (verifySelectAll) {
      verifySelectAll.checked = all.length > 0 && cnt === all.length;
      verifySelectAll.indeterminate = cnt > 0 && cnt < all.length;
    }
    if (verifyBulkBar) verifyBulkBar.classList.toggle("hidden", cnt === 0);
    if (bulkApproveVerifyBtn) bulkApproveVerifyBtn.textContent = `✅ Setujui Terpilih (${cnt})`;
    if (bulkRejectVerifyBtn) bulkRejectVerifyBtn.textContent = `✕ Tolak Terpilih (${cnt})`;
    if (bulkExportVerifyBtn) bulkExportVerifyBtn.textContent = `📊 Export Rekap Excel (${cnt})`;
    if (bulkDeleteVerifyBtn) bulkDeleteVerifyBtn.textContent = `🗑️ Hapus Terpilih (${cnt})`;
  }

  function renderVerifyClassChips() {
    if (!verifyClassChips) return;
    const counts = {};
    verifyQueueItems.forEach((d) => {
      const k = (d.doc_type || "general").toLowerCase();
      counts[k] = (counts[k] || 0) + 1;
    });
    const activeCls = (verifyClassFilter?.value || "all").toLowerCase();
    const sorted = Object.entries(counts).sort((a, b) => b[1] - a[1]);

    // Sync dropdown options
    if (verifyClassFilter) {
      const prev = verifyClassFilter.value || "all";
      verifyClassFilter.innerHTML = `<option value="all">Semua Class (${verifyQueueItems.length})</option>` +
        sorted.map(([k, c]) => `<option value="${escapeHtml(k)}">${escapeHtml(k.toUpperCase())} (${c})</option>`).join("");
      verifyClassFilter.value = sorted.some(([k]) => k === prev) ? prev : "all";
    }

    const avgConf = verifyQueueItems.length
      ? (verifyQueueItems.reduce((a, d) => a + Number(d.avg_confidence || 0), 0) / verifyQueueItems.length) * 100
      : 0;
    const chipsHtml = [
      `<button type="button" class="vchip ${activeCls === "all" ? "active" : ""}" data-vcls="all">Semua <span class="vchip-cnt">${verifyQueueItems.length}</span></button>`,
      ...sorted.map(([k, c]) =>
        `<button type="button" class="vchip ${activeCls === k ? "active" : ""}" data-vcls="${escapeHtml(k)}">${escapeHtml(k.toUpperCase())} <span class="vchip-cnt">${c}</span></button>`
      ),
      verifyQueueItems.length ? `<span class="muted" style="font-size:12px;margin-left:6px;">Rata-rata akurasi: <strong>${avgConf.toFixed(1)}%</strong></span>` : "",
    ].join("");
    verifyClassChips.innerHTML = chipsHtml;
  }

  function renderVerificationTable() {
    const cls = (verifyClassFilter?.value || "all").toLowerCase();
    const q = (verifySearchInput?.value || "").trim().toLowerCase();
    verifyFilteredItems = verifyQueueItems.filter((doc) => {
      if (cls !== "all" && (doc.doc_type || "").toLowerCase() !== cls) return false;
      if (q) {
        const hay = `${doc.filename || ""} ${doc.doc_type || ""} ${(doc.validation_issues || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    verifyTableBody.innerHTML = "";
    if (!verifyFilteredItems.length) {
      verifyTableBody.innerHTML = `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px;">Tidak ada dokumen yang cocok dengan filter ini.</td></tr>`;
      updateVerifyBulkBtn();
      return;
    }

    verifyFilteredItems.forEach((doc) => {
      const tr = document.createElement("tr");
      const issues = (doc.validation_issues || []).map((x) => `• ${escapeHtml(x)}`).join("<br/>") || "—";
      const [stLabel, stCls] = VERIFY_STATUS_LABELS[doc.verification_status] || [doc.verification_status, "badge-warn"];
      const confPct = (Number(doc.avg_confidence || 0) * 100);
      const accCls = confPct >= 95 ? "acc-high" : confPct >= 85 ? "acc-mid" : "acc-low";
      tr.innerHTML = `
        <td style="text-align:center;"><input type="checkbox" class="verify-row-check" value="${escapeHtml(doc.id)}" /></td>
        <td>${formatDate(doc.created_at)}</td>
        <td><strong>${escapeHtml(doc.filename)}</strong></td>
        <td><span class="badge">${escapeHtml((doc.doc_type || "general").toUpperCase())}</span></td>
        <td><span class="acc-pill ${accCls}">${confPct.toFixed(1)}%</span></td>
        <td><span class="badge ${stCls}">${escapeHtml(stLabel)}</span></td>
        <td style="font-size:12px;color:#b45309;">${issues}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" data-ver-edit="${doc.id}">Preview / Edit</button>
          ${doc.verification_status !== "approved" ? `<button class="btn btn-success btn-sm" data-ver-app="${doc.id}">Setujui</button>` : ""}
          ${doc.verification_status !== "rejected" ? `<button class="btn btn-danger btn-sm" data-ver-rej="${doc.id}">Tolak</button>` : ""}
        </td>
      `;
      verifyTableBody.appendChild(tr);
    });
    updateVerifyBulkBtn();
  }

  async function loadVerificationQueue() {
    const st = encodeURIComponent(verifyStatusFilter.value || "needs_review");
    const res = await apiFetch(`/api/admin/verification?status=${st}`);
    const data = await res.json();
    verifyQueueItems = data.items || [];
    renderVerifyClassChips();
    renderVerificationTable();
  }

  document.getElementById("refreshVerifyBtn").addEventListener("click", loadVerificationQueue);
  verifyStatusFilter.addEventListener("change", loadVerificationQueue);
  verifyClassFilter?.addEventListener("change", () => {
    renderVerifyClassChips();
    renderVerificationTable();
  });
  verifySearchInput?.addEventListener("input", renderVerificationTable);
  verifyClassChips?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-vcls]");
    if (!btn || !verifyClassFilter) return;
    verifyClassFilter.value = btn.dataset.vcls;
    renderVerifyClassChips();
    renderVerificationTable();
  });
  if (verifySelectAll) {
    verifySelectAll.addEventListener("change", () => {
      verifyTableBody.querySelectorAll(".verify-row-check").forEach((cb) => {
        cb.checked = verifySelectAll.checked;
      });
      updateVerifyBulkBtn();
    });
  }
  verifyTableBody.addEventListener("change", (e) => {
    if (e.target.classList.contains("verify-row-check")) updateVerifyBulkBtn();
  });

  async function runBulkVerifyAction(action) {
    const ids = Array.from(verifyTableBody.querySelectorAll(".verify-row-check:checked")).map((cb) => cb.value);
    if (!ids.length) return;
    const verb = action === "approve" ? "menyetujui" : "menolak";
    if (!confirm(`Yakin ingin ${verb} ${ids.length} dokumen terpilih sekaligus?`)) return;
    const res = await apiFetch("/api/admin/verification/bulk-action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids, action }),
    });
    if (res.ok) {
      const d = await res.json();
      showToast(
        action === "approve"
          ? `✅ ${d.updated_count} dokumen berhasil disetujui & webhook dipicu.`
          : `✕ ${d.updated_count} dokumen ditolak.`,
        action === "approve" ? "success" : "info"
      );
      loadVerificationQueue();
      if (typeof loadDashboard === "function") loadDashboard();
    } else {
      showToast(`Gagal ${verb} dokumen terpilih.`, "error");
    }
  }

  bulkApproveVerifyBtn?.addEventListener("click", () => runBulkVerifyAction("approve"));
  bulkRejectVerifyBtn?.addEventListener("click", () => runBulkVerifyAction("reject"));
  if (bulkExportVerifyBtn) {
    bulkExportVerifyBtn.addEventListener("click", () => {
      const ids = Array.from(verifyTableBody.querySelectorAll(".verify-row-check:checked")).map((cb) => cb.value);
      downloadBulkRekapXlsx(ids, bulkExportVerifyBtn);
    });
  }
  if (bulkDeleteVerifyBtn) {
    bulkDeleteVerifyBtn.addEventListener("click", async () => {
      const ids = Array.from(verifyTableBody.querySelectorAll(".verify-row-check:checked")).map((cb) => cb.value);
      if (!ids.length) return;
      if (!confirm(`Hapus ${ids.length} dokumen terpilih secara permanen dari PostgreSQL?`)) return;
      const res = await apiFetch("/api/history/bulk-delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids }),
      });
      if (res.ok) {
        const d = await res.json();
        showToast(`🗑️ ${d.deleted_count} dokumen berhasil dihapus.`, "success");
        loadVerificationQueue();
        if (typeof loadDashboard === "function") loadDashboard();
      } else {
        showToast("Gagal menghapus dokumen terpilih.", "error");
      }
    });
  }
  verifyTableBody.addEventListener("click", async (e) => {
    const ed = e.target.closest("[data-ver-edit]");
    if (ed) { openEditModal(ed.dataset.verEdit, { fromVerification: true }); return; }
    const app = e.target.closest("[data-ver-app]");
    if (app) {
      await apiFetch(`/api/admin/verification/${app.dataset.verApp}/approve`, { method: "POST" });
      showToast("Dokumen terverifikasi & disetujui!", "success");
      loadVerificationQueue();
      if (typeof loadDashboard === "function") loadDashboard();
      return;
    }
    const rej = e.target.closest("[data-ver-rej]");
    if (rej) {
      await apiFetch(`/api/admin/verification/${rej.dataset.verRej}/reject`, { method: "POST" });
      showToast("Dokumen ditolak.", "info");
      loadVerificationQueue();
      if (typeof loadDashboard === "function") loadDashboard();
    }
  });

  // ==================== 9. CLASS & METADATA DOKUMEN ====================
  const classesCardList = document.getElementById("classesCardList");
  const classFieldsContainer = document.getElementById("classFieldsContainer");
  const classFieldsCountBadge = document.getElementById("classFieldsCountBadge");
  const classFieldsSummary = document.getElementById("classFieldsSummary");
  const classFormIconPreview = document.getElementById("classFormIconPreview");
  const classTypeBadge = document.getElementById("classTypeBadge");
  const clsKeywordsPreview = document.getElementById("clsKeywordsPreview");
  const tplLoadClassSelect = document.getElementById("tplLoadClassSelect");
  const classListSearch = document.getElementById("classListSearch");
  const classFieldSearchInput = document.getElementById("classFieldSearchInput");
  const clsActiveToggle = document.getElementById("clsActiveToggle");
  const clsActiveLabel = document.getElementById("clsActiveLabel");
  const classJsonPreviewBox = document.getElementById("classJsonPreviewBox");
  const classJsonPreviewPre = document.getElementById("classJsonPreviewPre");
  let classesCache = [];
  let editingClassFields = [];
  let selectedClassCode = null;

  function syncActivePillUi() {
    if (!clsActiveToggle) return;
    const on = clsActiveToggle.checked;
    if (clsActiveLabel) clsActiveLabel.textContent = on ? "Aktif" : "Nonaktif";
    clsActiveToggle.closest(".meta-active-pill")?.classList.toggle("is-inactive", !on);
  }
  clsActiveToggle?.addEventListener("change", syncActivePillUi);

  function isValidRegexPattern(pat) {
    if (!pat || !pat.trim()) return true;
    try { new RegExp(pat); return true; } catch { return false; }
  }

  function buildSampleClassJson() {
    const code = (document.getElementById("clsCode")?.value || "custom").trim().toLowerCase() || "custom";
    const fieldsObj = {};
    editingClassFields.forEach((f) => {
      const k = (f.name && f.name.trim()) ? slugifyFieldKey(f.name) : slugifyFieldKey(f.label);
      if (!k) return;
      const ft = f.field_type || f.type || "text";
      if (ft === "number") fieldsObj[k] = "1500000";
      else if (ft === "date") fieldsObj[k] = "15-12-2026";
      else fieldsObj[k] = `Contoh ${f.label || k}`;
    });
    return JSON.stringify({
      doc_type: code,
      avg_confidence: 0.96,
      verification_status: "auto_approved",
      structured_data: {
        document_type: code,
        fields: fieldsObj,
      },
    }, null, 2);
  }

  function renderKeywordChips() {
    if (!clsKeywordsPreview) return;
    const kws = document.getElementById("clsKeywords").value.split(",").map((s) => s.trim()).filter(Boolean);
    clsKeywordsPreview.innerHTML = kws.map((k) => `<span class="meta-kw-tag">${escapeHtml(k)}</span>`).join("");
  }

  function updateFieldsCounter() {
    const total = editingClassFields.length;
    const reqCount = editingClassFields.filter((f) => f.required).length;
    if (classFieldsCountBadge) classFieldsCountBadge.textContent = `${total} Field`;
    if (classFieldsSummary) {
      classFieldsSummary.textContent = total
        ? `${total} field metadata • ${reqCount} wajib diisi`
        : "Belum ada field metadata (dokumen akan menggunakan ekstraksi teks umum)";
    }
  }

  function slugifyFieldKey(text) {
    return String(text || "")
      .toLowerCase()
      .normalize("NFKD")
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
  }

  function uniqueFieldKey(label, selfIdx) {
    const base = slugifyFieldKey(label) || `field_${selfIdx + 1}`;
    const used = new Set(
      editingClassFields
        .filter((_, i) => i !== selfIdx)
        .map((x) => (x.name || "").trim().toLowerCase())
        .filter(Boolean)
    );
    if (!used.has(base)) return base;
    let n = 2;
    while (used.has(`${base}_${n}`)) n += 1;
    return `${base}_${n}`;
  }

  function renderClassFieldsEditor() {
    classFieldsContainer.innerHTML = "";
    updateFieldsCounter();
    if (!editingClassFields.length) {
      classFieldsContainer.innerHTML = `
        <div class="meta-empty-state">
          <div style="font-size:24px;margin-bottom:6px;">🧩</div>
          <div style="font-weight:600;color:#334155;">Belum ada field metadata untuk class ini</div>
          <div style="font-size:12px;margin-top:3px;">Klik <strong>+ Tambah Field</strong> di kanan atas untuk mulai mendefinisikan kolom data yang diekstrak.</div>
        </div>
      `;
      return;
    }
    const fieldQuery = (classFieldSearchInput?.value || "").trim().toLowerCase();
    let shownCount = 0;
    editingClassFields.forEach((f, idx) => {
      if (fieldQuery) {
        const hay = `${f.label || ""} ${f.name || ""} ${f.regex || ""}`.toLowerCase();
        if (!hay.includes(fieldQuery)) return;
      }
      shownCount += 1;
      const card = document.createElement("div");
      card.className = "meta-field-card";
      const fType = f.field_type || f.type || "text";
      const rxOk = isValidRegexPattern(f.regex || "");
      card.innerHTML = `
        <div class="meta-field-card-top">
          <div class="meta-order-col">
            <span class="meta-idx-badge">#${idx + 1}</span>
          </div>
          <div class="meta-col-field">
            <span class="meta-col-label">Label Tampilan</span>
            <input type="text" class="meta-input" placeholder="Misal: Nomor NPWP" value="${escapeHtml(f.label || "")}" data-cf="label" data-idx="${idx}" />
          </div>
          <div class="meta-col-field">
            <span class="meta-col-label">Kode Field (Otomatis)</span>
            <input type="text" class="meta-input meta-mono" style="background:#f8fafc;color:#475569;cursor:default;" placeholder="otomatis dari label" value="${escapeHtml(f.name || "")}" data-cf="name" data-idx="${idx}" readonly tabindex="-1" title="Dibuat otomatis dari Label Tampilan" />
          </div>
          <div class="meta-col-field">
            <span class="meta-col-label">Tipe Data</span>
            <select class="meta-select" data-cf="field_type" data-idx="${idx}">
              <option value="text" ${fType === "text" ? "selected" : ""}>Teks</option>
              <option value="number" ${fType === "number" ? "selected" : ""}>Angka / Nominal</option>
              <option value="date" ${fType === "date" ? "selected" : ""}>Tanggal</option>
            </select>
          </div>
          <div class="meta-col-field">
            <span class="meta-col-label">Wajib Diisi</span>
            <label class="meta-switch-wrap">
              <span class="meta-switch">
                <input type="checkbox" ${f.required ? "checked" : ""} data-cf="required" data-idx="${idx}" />
                <span class="meta-switch-slider"></span>
              </span>
              <span class="meta-switch-text">${f.required ? "Wajib" : "Opsional"}</span>
            </label>
          </div>
          <div class="meta-row-actions">
            <button type="button" class="meta-icon-btn" title="Geser ke atas" data-cf-up="${idx}" ${idx === 0 ? "disabled" : ""}>↑</button>
            <button type="button" class="meta-icon-btn" title="Geser ke bawah" data-cf-down="${idx}" ${idx === editingClassFields.length - 1 ? "disabled" : ""}>↓</button>
            <button type="button" class="meta-icon-btn btn-del" title="Hapus field" data-cf-del="${idx}">✕</button>
          </div>
        </div>
        <div class="meta-field-card-bottom">
          <span class="meta-regex-label">Validasi Format (Opsional):</span>
          <input type="text" class="meta-regex-input${rxOk ? "" : " regex-invalid"}" placeholder="Kosongkan jika bebas, atau klik preset di kanan →" value="${escapeHtml(f.regex || "")}" data-cf="regex" data-idx="${idx}" />
          ${rxOk ? "" : `<span class="meta-regex-err">Regex tidak valid</span>`}
          <div class="meta-preset-group">
            <button type="button" class="meta-preset-pill" data-cf-preset="^\\d{16}$" data-idx="${idx}">16 Digit</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^\\d{2}\\.\\d{3}\\.\\d{3}\\.\\d-\\d{3}\\.\\d{3}$" data-idx="${idx}">NPWP</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^\\d{2}[-/]\\d{2}[-/]\\d{4}$" data-idx="${idx}">Tanggal</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^[\\d.,]+$" data-idx="${idx}">Angka</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$" data-idx="${idx}">Email</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^(\\+62|62|0)8[1-9][0-9]{6,10}$" data-idx="${idx}">No. HP</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^(Rp\\s?)?[\\d.,]+$" data-idx="${idx}">Rupiah</button>
            ${f.regex ? `<button type="button" class="meta-preset-pill" data-cf-preset="" data-idx="${idx}" style="color:#dc2626;border-color:#fecaca;">Bersihkan</button>` : ""}
          </div>
        </div>
      `;
      classFieldsContainer.appendChild(card);
    });
    if (fieldQuery && shownCount === 0) {
      classFieldsContainer.innerHTML = `<div class="meta-empty-state"><div style="font-weight:600;color:#475569;">Tidak ada field yang cocok dengan "${escapeHtml(fieldQuery)}".</div></div>`;
    }
  }

  classFieldsContainer.addEventListener("input", (e) => {
    const k = e.target.dataset.cf;
    const idx = Number(e.target.dataset.idx);
    if (!k || k === "required" || Number.isNaN(idx)) return;
    editingClassFields[idx][k] = e.target.value;
    // Always auto-generate unique snake_case key from Label Tampilan
    if (k === "label") {
      const slug = e.target.value.trim() ? uniqueFieldKey(e.target.value, idx) : "";
      editingClassFields[idx].name = slug;
      const keyInput = classFieldsContainer.querySelector(`input[data-cf="name"][data-idx="${idx}"]`);
      if (keyInput) keyInput.value = slug;
    }
    if (k === "regex") {
      e.target.classList.toggle("regex-invalid", !isValidRegexPattern(e.target.value));
    }
  });
  classFieldsContainer.addEventListener("change", (e) => {
    const k = e.target.dataset.cf;
    const idx = Number(e.target.dataset.idx);
    if (!k || Number.isNaN(idx)) return;
    if (k === "required") {
      editingClassFields[idx].required = e.target.checked;
      const txt = e.target.closest(".meta-switch-wrap")?.querySelector(".meta-switch-text");
      if (txt) txt.textContent = e.target.checked ? "Wajib" : "Opsional";
      updateFieldsCounter();
    } else {
      editingClassFields[idx][k] = e.target.value;
    }
  });
  classFieldsContainer.addEventListener("click", (e) => {
    const del = e.target.closest("[data-cf-del]");
    if (del) {
      editingClassFields.splice(Number(del.dataset.cfDel), 1);
      renderClassFieldsEditor();
      return;
    }
    const up = e.target.closest("[data-cf-up]");
    if (up) {
      const i = Number(up.dataset.cfUp);
      if (i > 0) {
        [editingClassFields[i - 1], editingClassFields[i]] = [editingClassFields[i], editingClassFields[i - 1]];
        renderClassFieldsEditor();
      }
      return;
    }
    const down = e.target.closest("[data-cf-down]");
    if (down) {
      const i = Number(down.dataset.cfDown);
      if (i < editingClassFields.length - 1) {
        [editingClassFields[i + 1], editingClassFields[i]] = [editingClassFields[i], editingClassFields[i + 1]];
        renderClassFieldsEditor();
      }
      return;
    }
    const preset = e.target.closest("[data-cf-preset]");
    if (preset) {
      const i = Number(preset.dataset.idx);
      editingClassFields[i].regex = preset.dataset.cfPreset;
      renderClassFieldsEditor();
    }
  });

  document.getElementById("addClassFieldRowBtn").addEventListener("click", () => {
    editingClassFields.push({ name: "", label: "", field_type: "text", required: false, regex: "", _autoKey: true });
    renderClassFieldsEditor();
    const lastLabel = classFieldsContainer.querySelector(`input[data-cf="label"][data-idx="${editingClassFields.length - 1}"]`);
    if (lastLabel) lastLabel.focus();
  });

  document.getElementById("clsName")?.addEventListener("input", (e) => {
    const codeInp = document.getElementById("clsCode");
    if (codeInp && !codeInp.disabled) {
      codeInp.value = slugifyFieldKey(e.target.value);
    }
  });
  document.getElementById("clsIcon").addEventListener("input", (e) => {
    if (classFormIconPreview) classFormIconPreview.textContent = e.target.value.trim() || "📄";
  });
  document.getElementById("clsEmojiQuick")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-emoji]");
    if (!btn) return;
    document.getElementById("clsIcon").value = btn.dataset.emoji;
    if (classFormIconPreview) classFormIconPreview.textContent = btn.dataset.emoji;
  });
  document.getElementById("clsKeywords").addEventListener("input", renderKeywordChips);

  function selectClassIntoEditor(c) {
    selectedClassCode = c.code;
    document.getElementById("classFormHeading").textContent = c.name;
    if (classFormIconPreview) classFormIconPreview.textContent = c.icon || "📄";
    if (classTypeBadge) {
      classTypeBadge.className = c.is_system ? "meta-chip-system" : "meta-chip-custom";
      classTypeBadge.textContent = c.is_system ? "Class Bawaan" : "Class Kustom";
    }
    document.getElementById("clsCode").value = c.code;
    document.getElementById("clsCode").disabled = true;
    document.getElementById("clsName").value = c.name;
    document.getElementById("clsIcon").value = c.icon || "📄";
    document.getElementById("clsDesc").value = c.description || "";
    document.getElementById("clsKeywords").value = (c.auto_keywords || []).join(", ");
    document.getElementById("clsRetDays").value = c.retention_days ?? "";
    document.getElementById("clsMinConf").value = Math.round((c.min_confidence || 0.85) * 100);
    if (clsActiveToggle) {
      clsActiveToggle.checked = c.is_active !== false;
      syncActivePillUi();
    }
    if (classFieldSearchInput) classFieldSearchInput.value = "";
    classJsonPreviewBox?.classList.add("hidden");
    editingClassFields = JSON.parse(JSON.stringify(c.metadata_schema || [])).map((f) => ({ ...f, _autoKey: false }));
    renderKeywordChips();
    renderClassFieldsEditor();
    renderClassesCardList();
  }

  function resetClassForm() {
    selectedClassCode = null;
    document.getElementById("classFormHeading").textContent = "Buat Class Dokumen Baru";
    if (classFormIconPreview) classFormIconPreview.textContent = "📄";
    if (classTypeBadge) {
      classTypeBadge.className = "meta-chip-neutral";
      classTypeBadge.textContent = "Class Baru";
    }
    document.getElementById("clsCode").value = "";
    document.getElementById("clsCode").disabled = false;
    document.getElementById("clsName").value = "";
    document.getElementById("clsIcon").value = "📄";
    document.getElementById("clsDesc").value = "";
    document.getElementById("clsKeywords").value = "";
    document.getElementById("clsRetDays").value = "";
    document.getElementById("clsMinConf").value = "85";
    if (clsActiveToggle) {
      clsActiveToggle.checked = true;
      syncActivePillUi();
    }
    if (classFieldSearchInput) classFieldSearchInput.value = "";
    classJsonPreviewBox?.classList.add("hidden");
    editingClassFields = [];
    renderKeywordChips();
    renderClassFieldsEditor();
    renderClassesCardList();
  }
  document.getElementById("resetClassFormBtn").addEventListener("click", resetClassForm);
  document.getElementById("cancelClassEditBtn")?.addEventListener("click", resetClassForm);
  classListSearch?.addEventListener("input", renderClassesCardList);
  classFieldSearchInput?.addEventListener("input", renderClassFieldsEditor);

  document.getElementById("cloneClassBtn")?.addEventListener("click", () => {
    const baseCode = (document.getElementById("clsCode").value || "class").trim().toLowerCase();
    const baseName = (document.getElementById("clsName").value || "Class Baru").trim();
    selectedClassCode = null;
    document.getElementById("classFormHeading").textContent = `${baseName} (Salinan)`;
    if (classTypeBadge) {
      classTypeBadge.className = "meta-chip-neutral";
      classTypeBadge.textContent = "Duplikat Baru";
    }
    const codeInp = document.getElementById("clsCode");
    codeInp.disabled = false;
    codeInp.value = `${baseCode}_copy`;
    document.getElementById("clsName").value = `${baseName} (Salinan)`;
    if (clsActiveToggle) { clsActiveToggle.checked = true; syncActivePillUi(); }
    renderClassesCardList();
    codeInp.focus();
    codeInp.select();
    showToast(`📋 Skema (${editingClassFields.length} field) diduplikasi! Ubah Kode Class lalu klik Simpan.`, "info", 3800);
  });

  document.getElementById("previewClassJsonBtn")?.addEventListener("click", () => {
    if (!classJsonPreviewBox || !classJsonPreviewPre) return;
    const isHidden = classJsonPreviewBox.classList.contains("hidden");
    if (isHidden) {
      classJsonPreviewPre.textContent = buildSampleClassJson();
      classJsonPreviewBox.classList.remove("hidden");
    } else {
      classJsonPreviewBox.classList.add("hidden");
    }
  });
  document.getElementById("closeClassJsonBtn")?.addEventListener("click", () => classJsonPreviewBox?.classList.add("hidden"));
  document.getElementById("copyClassJsonBtn")?.addEventListener("click", async () => {
    if (!classJsonPreviewPre) return;
    try {
      await navigator.clipboard.writeText(classJsonPreviewPre.textContent || "");
      showToast("📋 Contoh JSON berhasil disalin!", "success");
    } catch {
      showToast("Gagal menyalin ke clipboard.", "error");
    }
  });

  function renderClassesCardList() {
    if (!classesCardList) return;
    classesCardList.innerHTML = "";
    const q = (classListSearch?.value || "").trim().toLowerCase();
    const filtered = classesCache.filter((c) => {
      if (!q) return true;
      const hay = `${c.name || ""} ${c.code || ""} ${(c.auto_keywords || []).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
    if (!filtered.length) {
      classesCardList.innerHTML = `<div class="muted" style="font-size:12.5px;padding:16px;text-align:center;">Tidak ada class yang cocok.</div>`;
      return;
    }
    filtered.forEach((c) => {
      const isSelected = c.code === selectedClassCode;
      const isInactive = c.is_active === false;
      const retLabel =
        c.retention_days === null || c.retention_days === undefined
          ? "Retensi Global"
          : c.retention_days === 0
            ? "Selamanya"
            : `${c.retention_days} hari`;
      const fieldCount = (c.metadata_schema || []).length;
      const card = document.createElement("div");
      card.className = `meta-class-card${isSelected ? " is-selected" : ""}${isInactive ? " is-inactive" : ""}`;
      card.dataset.clsSelect = c.code;
      card.innerHTML = `
        <div class="meta-class-ico">${escapeHtml(c.icon || "📄")}</div>
        <div class="meta-class-info">
          <div class="meta-class-title-row">
            <span class="meta-class-name">${escapeHtml(c.name)}</span>
            ${c.is_system ? "" : `<button type="button" class="meta-card-del" title="Hapus class" data-cls-del="${c.id}">✕</button>`}
          </div>
          <span class="meta-class-code">${escapeHtml(c.code)}</span>
          <div class="meta-class-pills">
            <span class="meta-mini-pill pill-blue">${fieldCount} field</span>
            <span class="meta-mini-pill">${retLabel}</span>
            <span class="meta-mini-pill">Min ${Math.round((c.min_confidence || 0.85) * 100)}%</span>
            ${isInactive ? `<span class="meta-mini-pill" style="background:#fee2e2;color:#b91c1c;">Nonaktif</span>` : ""}
          </div>
        </div>
      `;
      classesCardList.appendChild(card);
    });
  }

  async function loadDocumentClasses() {
    const res = await apiFetch("/api/classes?active_only=false");
    const data = await res.json();
    classesCache = data.items || [];
    renderClassesCardList();
    // Auto-select previously edited class or the first rich class so the editor is never blank
    const target =
      (selectedClassCode && classesCache.find((x) => x.code === selectedClassCode)) ||
      classesCache.find((x) => (x.metadata_schema || []).length > 0) ||
      classesCache[0];
    if (target) {
      selectClassIntoEditor(target);
    }
  }

  classesCardList.addEventListener("click", async (e) => {
    const del = e.target.closest("[data-cls-del]");
    if (del) {
      e.stopPropagation();
      if (confirm("Hapus class dokumen ini beserta skema metadatanya?")) {
        const res = await apiFetch(`/api/admin/classes/${del.dataset.clsDel}`, { method: "DELETE" });
        if (res.ok) {
          showToast("Class dihapus.", "info");
          selectedClassCode = null;
          loadDocumentClasses();
        }
      }
      return;
    }
    const card = e.target.closest("[data-cls-select]");
    if (card) {
      const c = classesCache.find((x) => x.code === card.dataset.clsSelect);
      if (c) selectClassIntoEditor(c);
    }
  });

  async function handleSaveClass() {
    const code = document.getElementById("clsCode").value.trim().toLowerCase();
    const name = document.getElementById("clsName").value.trim();
    if (!code || !name) { showToast("Kode dan nama class wajib diisi.", "error"); return; }
    const retRaw = document.getElementById("clsRetDays").value.trim();
    const cleanSchema = editingClassFields
      .filter((f) => (f.name && f.name.trim()) || (f.label && f.label.trim()))
      .map((f) => {
        const key = (f.name && f.name.trim()) ? slugifyFieldKey(f.name) : slugifyFieldKey(f.label);
        return {
          name: key,
          label: (f.label || f.name).trim(),
          field_type: f.field_type || "text",
          required: Boolean(f.required),
          regex: (f.regex || "").trim(),
        };
      });
    const badRx = editingClassFields.find((f) => f.regex && !isValidRegexPattern(f.regex));
    if (badRx) {
      showToast(`Pola Regex pada field "${badRx.label || badRx.name}" tidak valid. Mohon perbaiki dulu.`, "error");
      return;
    }
    const res = await apiFetch("/api/admin/classes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code,
        name,
        icon: document.getElementById("clsIcon").value.trim() || "📄",
        description: document.getElementById("clsDesc").value.trim(),
        auto_keywords: document.getElementById("clsKeywords").value.split(",").map((s) => s.trim()).filter(Boolean),
        metadata_schema: cleanSchema,
        retention_days: retRaw === "" ? null : Number(retRaw),
        min_confidence: Number(document.getElementById("clsMinConf").value || 85) / 100,
        is_active: clsActiveToggle ? clsActiveToggle.checked : true,
      }),
    });
    if (res.ok) {
      selectedClassCode = code;
      showToast(`Class '${name}' (${cleanSchema.length} field) berhasil disimpan!`, "success", 4000);
      loadDocumentClasses();
    } else {
      const err = await res.json();
      showToast(err.detail || "Gagal menyimpan class.", "error");
    }
  }

  document.getElementById("saveClassBtn").addEventListener("click", handleSaveClass);
  document.getElementById("saveClassBtnTop")?.addEventListener("click", handleSaveClass);

  // Sync Class fields into Template Layout Quick Pills!
  async function loadTemplateClassOptions() {
    if (!tplLoadClassSelect) return;
    const res = await apiFetch("/api/classes?active_only=true");
    if (!res.ok) return;
    const data = await res.json();
    classesCache = data.items || [];
    tplLoadClassSelect.innerHTML = `<option value="">-- Muat Tombol Field dari Class Dokumen --</option>`;
    classesCache.forEach((c) => {
      if ((c.metadata_schema || []).length > 0) {
        const opt = document.createElement("option");
        opt.value = c.code;
        opt.textContent = `${c.icon} ${c.name} (${c.metadata_schema.length} field)`;
        tplLoadClassSelect.appendChild(opt);
      }
    });
  }
  if (tplLoadClassSelect) {
    tplLoadClassSelect.addEventListener("change", () => {
      const cls = classesCache.find((x) => x.code === tplLoadClassSelect.value);
      if (!cls || !cls.metadata_schema || !cls.metadata_schema.length) return;
      tplQuickPills.innerHTML = "";
      cls.metadata_schema.forEach((f, idx) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = idx === 0 ? "qpill active" : "qpill";
        b.dataset.name = f.name;
        b.dataset.type = f.field_type || "text";
        b.textContent = f.label || f.name;
        tplQuickPills.appendChild(b);
      });
      const customBtn = document.createElement("button");
      customBtn.type = "button";
      customBtn.className = "qpill";
      customBtn.dataset.name = "field_custom";
      customBtn.dataset.type = "text";
      customBtn.textContent = "+ Lainnya";
      tplQuickPills.appendChild(customBtn);
      selectQuickPill(tplQuickPills.querySelector(".qpill"));
      showToast(`Tombol field dimuat dari Class "${cls.name}"!`, "info");
    });
  }

  // ==================== 10. KAMUS & DATASET LOKAL ====================
  const vocabTableBody = document.getElementById("vocabTableBody");
  async function loadVocabulary() {
    const res = await apiFetch("/api/admin/vocabulary");
    const data = await res.json();
    vocabTableBody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      vocabTableBody.innerHTML = `<tr><td colspan="5" class="muted">Belum ada kata tambahan. Tambahkan nama vendor/lokasi/karyawan di atas.</td></tr>`;
      return;
    }
    items.forEach((v) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong><code>${escapeHtml(v.word)}</code></strong></td>
        <td><span class="badge">${escapeHtml(v.category)}</span></td>
        <td>${escapeHtml(v.created_by)}</td>
        <td>${formatDate(v.created_at)}</td>
        <td><button class="btn btn-danger btn-sm" data-vocab-del="${v.id}">Hapus</button></td>
      `;
      vocabTableBody.appendChild(tr);
    });
  }
  document.getElementById("addVocabBtn").addEventListener("click", async () => {
    const raw = document.getElementById("vocabWordsInput").value;
    const words = raw.split(/[,\n]+/).map((s) => s.trim()).filter(Boolean);
    if (!words.length) return;
    const res = await apiFetch("/api/admin/vocabulary", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ words, category: document.getElementById("vocabCategorySelect").value }),
    });
    if (res.ok) {
      document.getElementById("vocabWordsInput").value = "";
      const d = await res.json();
      showToast(`${d.added} kata ditambahkan ke kamus lokal & langsung aktif!`, "success");
      loadVocabulary();
    }
  });
  vocabTableBody.addEventListener("click", async (e) => {
    const d = e.target.closest("[data-vocab-del]");
    if (d) { await apiFetch(`/api/admin/vocabulary/${d.dataset.vocabDel}`, { method: "DELETE" }); loadVocabulary(); }
  });

  // ==================== 11. MONITOR BATCH ====================
  const batchesTableBody = document.getElementById("batchesTableBody");
  const batchesKpiGrid = document.getElementById("batchesKpiGrid");
  const batchSearchInput = document.getElementById("batchSearchInput");
  const batchStatusFilter = document.getElementById("batchStatusFilter");
  const batchMaskPiiToggle = document.getElementById("batchMaskPiiToggle");
  const batchDetailModal = document.getElementById("batchDetailModal");
  const batchDetailTitle = document.getElementById("batchDetailTitle");
  const batchDetailMeta = document.getElementById("batchDetailMeta");
  const batchDetailTableBody = document.getElementById("batchDetailTableBody");
  let batchesCache = [];
  let activeBatchDetailId = null;

  batchMaskPiiToggle?.addEventListener("change", () => {
    batchMaskPiiToggle.closest(".mask-pii-pill")?.classList.toggle("active", batchMaskPiiToggle.checked);
  });

  const BATCH_STATUS_LABEL = {
    completed: ["Selesai", "badge-ok"],
    failed: ["Gagal", "badge-err"],
    processing: ["Diproses", "badge-warn"],
  };

  function renderBatchesTable() {
    const q = (batchSearchInput?.value || "").trim().toLowerCase();
    const stF = batchStatusFilter?.value || "all";
    const items = batchesCache.filter((b) => {
      if (stF !== "all" && (b.status || "").toLowerCase() !== stF) return false;
      if (q) {
        const hay = `${b.name || ""} ${b.doc_type || ""} ${b.created_by || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (batchesKpiGrid) {
      const totBatch = items.length;
      const totFiles = items.reduce((a, b) => a + Number(b.total_files || 0), 0);
      const totOk = items.reduce((a, b) => a + Number(b.completed_files || 0), 0);
      const totFail = items.reduce((a, b) => a + Number(b.failed_files || 0), 0);
      batchesKpiGrid.innerHTML = `
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Total Batch</span><div class="ops-kpi-val">${totBatch}</div><span class="ops-kpi-sub">Antrean tercatat</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Total File Batch</span><div class="ops-kpi-val" style="color:#4f46e5;">${totFiles}</div><span class="ops-kpi-sub">Akumulasi dokumen</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Berhasil Diproses</span><div class="ops-kpi-val" style="color:#059669;">${totOk}</div><span class="ops-kpi-sub">${totFiles ? ((totOk / totFiles) * 100).toFixed(1) : "0.0"}% sukses</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">File Gagal</span><div class="ops-kpi-val" style="color:${totFail > 0 ? "#dc2626" : "#64748b"};">${totFail}</div><span class="ops-kpi-sub">Perlu periksa ulang</span></div>
      `;
    }

    batchesTableBody.innerHTML = "";
    if (!items.length) {
      batchesTableBody.innerHTML = `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px;">Belum ada riwayat batch upload yang cocok.</td></tr>`;
      return;
    }
    items.forEach((b) => {
      const tr = document.createElement("tr");
      const [stLbl, cls] = BATCH_STATUS_LABEL[b.status] || [b.status || "—", "badge-warn"];
      const tot = Math.max(1, Number(b.total_files || 0));
      const pct = Math.min(100, Math.round((Number(b.completed_files || 0) / tot) * 100));
      tr.innerHTML = `
        <td style="white-space:nowrap;">${formatDate(b.created_at)}</td>
        <td><strong>${escapeHtml(b.name)}</strong></td>
        <td><span class="badge">${escapeHtml((b.doc_type || "auto").toUpperCase())}</span></td>
        <td>
          <div class="batch-prog-wrap">
            <div class="batch-prog-bar"><div class="batch-prog-fill" style="width:${pct}%;"></div></div>
            <span style="font-size:12px;font-weight:700;font-variant-numeric:tabular-nums;">${b.completed_files}/${b.total_files}</span>
          </div>
        </td>
        <td>${b.failed_files > 0 ? `<span class="badge badge-err">${b.failed_files}</span>` : `<span class="muted">0</span>`}</td>
        <td><span class="badge ${cls}">${escapeHtml(stLbl)}</span></td>
        <td>${escapeHtml(b.created_by)}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-primary btn-sm" data-batch-detail="${b.id}">👁️ Detail</button>
          <button class="btn btn-outline btn-sm" data-batch-xlsx="${b.id}">.XLSX</button>
          <button class="btn btn-outline btn-sm" data-batch-json="${b.id}">.JSON</button>
        </td>
      `;
      batchesTableBody.appendChild(tr);
    });
  }

  async function openBatchDetailModal(batchId) {
    activeBatchDetailId = batchId;
    const res = await apiFetch(`/api/batches/${batchId}`);
    if (!res.ok) { showToast("Gagal memuat detail batch.", "error"); return; }
    const b = await res.json();
    if (batchDetailTitle) batchDetailTitle.textContent = `📦 ${b.name}`;
    if (batchDetailMeta) batchDetailMeta.textContent = `ID: ${b.id.slice(0, 8)} • Class: ${(b.doc_type || "auto").toUpperCase()} • Selesai: ${b.completed_files}/${b.total_files} • User: ${b.created_by} • ${formatDate(b.created_at)}`;
    const docs = b.documents || [];
    batchDetailTableBody.innerHTML = "";
    if (!docs.length) {
      batchDetailTableBody.innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:20px;">Tidak ada dokumen tersimpan di batch ini (mungkin sudah dihapus).</td></tr>`;
    } else {
      docs.forEach((d, idx) => {
        const tr = document.createElement("tr");
        const pct = Number(d.avg_confidence || 0) * 100;
        const accCls = pct >= 95 ? "acc-high" : pct >= 85 ? "acc-mid" : "acc-low";
        tr.innerHTML = `
          <td>${idx + 1}</td>
          <td><strong>${escapeHtml(d.filename)}</strong></td>
          <td><span class="badge">${escapeHtml((d.doc_type || "general").toUpperCase())}</span></td>
          <td>${d.processed_pages ?? 1}</td>
          <td><span class="acc-pill ${accCls}">${pct.toFixed(1)}%</span></td>
          <td>${d.is_edited ? `<span class="badge badge-warn">Diedit</span>` : `<span class="badge badge-ok">Asli</span>`}</td>
          <td style="white-space:nowrap;"><button class="btn btn-primary btn-sm" data-bdoc-edit="${d.id}">Preview / Edit</button></td>
        `;
        batchDetailTableBody.appendChild(tr);
      });
    }
    batchDetailModal?.classList.remove("hidden");
  }

  batchDetailTableBody?.addEventListener("click", (e) => {
    const b = e.target.closest("[data-bdoc-edit]");
    if (b) {
      batchDetailModal?.classList.add("hidden");
      openEditModal(b.dataset.bdocEdit);
    }
  });
  document.getElementById("closeBatchDetailModal")?.addEventListener("click", () => batchDetailModal?.classList.add("hidden"));
  document.getElementById("batchDetailExpXlsx")?.addEventListener("click", () => {
    if (!activeBatchDetailId) return;
    const m = Boolean(batchMaskPiiToggle?.checked);
    downloadAuthBlob(`/api/batches/${activeBatchDetailId}/export/xlsx?mask_pii=${m}`, `batch_${activeBatchDetailId.slice(0, 8)}${m ? "_masked" : ""}.xlsx`);
  });
  document.getElementById("batchDetailExpJson")?.addEventListener("click", () => {
    if (!activeBatchDetailId) return;
    const m = Boolean(batchMaskPiiToggle?.checked);
    downloadAuthBlob(`/api/batches/${activeBatchDetailId}/export/json?mask_pii=${m}`, `batch_${activeBatchDetailId.slice(0, 8)}${m ? "_masked" : ""}.json`);
  });

  async function loadBatches() {
    const res = await apiFetch("/api/batches?limit=80");
    const data = await res.json();
    batchesCache = data.items || [];
    renderBatchesTable();
  }
  document.getElementById("refreshBatchesBtn").addEventListener("click", loadBatches);
  batchSearchInput?.addEventListener("input", renderBatchesTable);
  batchStatusFilter?.addEventListener("change", renderBatchesTable);
  batchesTableBody.addEventListener("click", (e) => {
    const det = e.target.closest("[data-batch-detail]");
    if (det) { openBatchDetailModal(det.dataset.batchDetail); return; }
    const m = Boolean(batchMaskPiiToggle?.checked);
    const x = e.target.closest("[data-batch-xlsx]");
    if (x) { downloadAuthBlob(`/api/batches/${x.dataset.batchXlsx}/export/xlsx?mask_pii=${m}`, `batch_${x.dataset.batchXlsx.slice(0, 8)}${m ? "_masked" : ""}.xlsx`); return; }
    const j = e.target.closest("[data-batch-json]");
    if (j) downloadAuthBlob(`/api/batches/${j.dataset.batchJson}/export/json?mask_pii=${m}`, `batch_${j.dataset.batchJson.slice(0, 8)}${m ? "_masked" : ""}.json`);
  });

  // ==================== 12. WEBHOOKS ====================
  const webhooksTableBody = document.getElementById("webhooksTableBody");
  async function loadWebhooks() {
    const res = await apiFetch("/api/admin/webhooks");
    const data = await res.json();
    webhooksTableBody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      webhooksTableBody.innerHTML = `<tr><td colspan="7" class="muted">Belum ada webhook terdaftar.</td></tr>`;
      return;
    }
    items.forEach((w) => {
      const tr = document.createElement("tr");
      const lastInfo = w.last_triggered_at
        ? `HTTP ${w.last_status_code || "ERR"} • ${formatDate(w.last_triggered_at)}`
        : "Belum pernah";
      tr.innerHTML = `
        <td><strong>${escapeHtml(w.name)}</strong></td>
        <td><code style="font-size:12px;">${escapeHtml(w.target_url)}</code></td>
        <td><code>${escapeHtml((w.events || []).join(", "))}</code></td>
        <td>${escapeHtml((w.doc_types || []).join(", ") || "Semua")}</td>
        <td>${w.is_active ? `<span class="badge badge-ok">Aktif</span>` : `<span class="badge badge-err">Nonaktif</span>`}</td>
        <td style="font-size:12px;">${escapeHtml(lastInfo)}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" data-wh-test="${w.id}">Test</button>
          <button class="btn btn-outline btn-sm" data-wh-toggle="${w.id}" data-active="${w.is_active}">${w.is_active ? "Matikan" : "Aktifkan"}</button>
          <button class="btn btn-danger btn-sm" data-wh-del="${w.id}">Hapus</button>
        </td>
      `;
      webhooksTableBody.appendChild(tr);
    });
  }
  document.getElementById("createWebhookBtn").addEventListener("click", async () => {
    const name = document.getElementById("whName").value.trim();
    const target_url = document.getElementById("whUrl").value.trim();
    const secret_header = document.getElementById("whSecret").value.trim();
    const doc_types = document.getElementById("whDocTypes").value.split(",").map((s) => s.trim()).filter(Boolean);
    const events = [];
    if (document.getElementById("whEvCompleted").checked) events.push("ocr.completed");
    if (document.getElementById("whEvVerified").checked) events.push("document.verified");
    if (!name || !target_url) { showToast("Nama dan URL webhook wajib diisi.", "error"); return; }
    const res = await apiFetch("/api/admin/webhooks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, target_url, secret_header, events, doc_types }),
    });
    if (res.ok) {
      document.getElementById("whName").value = "";
      document.getElementById("whUrl").value = "";
      document.getElementById("whSecret").value = "";
      showToast("Webhook berhasil ditambahkan!", "success");
      loadWebhooks();
    } else {
      const err = await res.json();
      showToast(err.detail || "Gagal menambahkan webhook.", "error");
    }
  });
  webhooksTableBody.addEventListener("click", async (e) => {
    const ts = e.target.closest("[data-wh-test]");
    if (ts) {
      const res = await apiFetch(`/api/admin/webhooks/${ts.dataset.whTest}/test`, { method: "POST" });
      const d = await res.json();
      showToast(d.ok ? `Ping sukses (HTTP ${d.status_code})!` : `Ping gagal: ${d.error || d.status_code}`, d.ok ? "success" : "error", 4000);
      loadWebhooks();
      return;
    }
    const tg = e.target.closest("[data-wh-toggle]");
    if (tg) {
      await apiFetch(`/api/admin/webhooks/${tg.dataset.whToggle}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: tg.dataset.active !== "true" }),
      });
      loadWebhooks();
      return;
    }
    const dl = e.target.closest("[data-wh-del]");
    if (dl && confirm("Hapus webhook ini?")) {
      await apiFetch(`/api/admin/webhooks/${dl.dataset.whDel}`, { method: "DELETE" });
      loadWebhooks();
    }
  });

  // ==================== 6. API KEYS ====================
  const apiKeysTableBody = document.getElementById("apiKeysTableBody");
  const newKeyAlert = document.getElementById("newKeyAlert");
  async function loadApiKeys() {
    const res = await apiFetch("/api/keys");
    const data = await res.json();
    apiKeysTableBody.innerHTML = "";
    (data.items || []).forEach((k) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${k.id}</td>
        <td><strong>${escapeHtml(k.name)}</strong></td>
        <td><code>${escapeHtml(k.key_prefix)}...</code></td>
        <td>${k.is_active ? `<span class="badge badge-ok">Aktif</span>` : `<span class="badge badge-err">Dicabut</span>`}</td>
        <td>${k.last_used_at ? formatDate(k.last_used_at) : "—"}</td>
        <td>${formatDate(k.created_at)}</td>
        <td>${k.is_active ? `<button class="btn btn-danger btn-sm" data-revoke="${k.id}">Cabut</button>` : "—"}</td>
      `;
      apiKeysTableBody.appendChild(tr);
    });
  }
  document.getElementById("createKeyBtn").addEventListener("click", async () => {
    const inp = document.getElementById("newKeyName");
    const name = inp.value.trim();
    if (!name) return;
    const res = await apiFetch("/api/keys", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    const data = await res.json();
    if (res.ok) {
      inp.value = "";
      newKeyAlert.innerHTML = `<strong>API Key baru (salin sekarang):</strong><br/><code>${escapeHtml(data.api_key)}</code>`;
      newKeyAlert.classList.remove("hidden");
      showToast("API Key berhasil dibuat!", "success");
      loadApiKeys();
    }
  });
  apiKeysTableBody.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-revoke]");
    if (btn && confirm("Cabut API Key ini?")) {
      await apiFetch(`/api/keys/${btn.dataset.revoke}`, { method: "DELETE" });
      showToast("API Key dicabut.", "info");
      loadApiKeys();
    }
  });

  // ==================== 7. AUDIT LOG ====================
  const auditTableBody = document.getElementById("auditTableBody");
  const auditKpiGrid = document.getElementById("auditKpiGrid");
  const auditSearchInput = document.getElementById("auditSearchInput");
  const auditCategoryFilter = document.getElementById("auditCategoryFilter");
  const auditActorFilter = document.getElementById("auditActorFilter");
  let auditLogsCache = [];
  let auditFilteredCache = [];

  function classifyAuditCategory(action) {
    const a = String(action || "").toLowerCase();
    if (a.includes("login") || a.includes("logout") || a.includes("auth") || a.includes("password")) return "auth";
    if (a.includes("export")) return "export";
    if (a.includes("ocr") || a.includes("batch") || a.includes("split")) return "ocr";
    if (a.includes("update") || a.includes("edit") || a.includes("learn") || a.includes("verify") || a.includes("verification")) return "edit";
    return "admin";
  }

  function auditActionBadgeClass(action) {
    const a = String(action || "").toLowerCase();
    if (a.includes("fail") || a.includes("delete") || a.includes("revoke") || a.includes("reject")) return "badge-err";
    if (a.includes("approve") || a.includes("login") || a.includes("create")) return "badge-ok";
    if (a.includes("update") || a.includes("edit") || a.includes("change")) return "badge-warn";
    return "";
  }

  function renderAuditLogsTable() {
    const q = (auditSearchInput?.value || "").trim().toLowerCase();
    const cat = auditCategoryFilter?.value || "all";
    const actor = auditActorFilter?.value || "all";

    auditFilteredCache = auditLogsCache.filter((log) => {
      if (cat !== "all" && classifyAuditCategory(log.action) !== cat) return false;
      if (actor !== "all" && log.actor !== actor) return false;
      if (q) {
        const hay = `${log.actor || ""} ${log.action || ""} ${log.resource_type || ""} ${log.resource_id || ""} ${log.ip_address || ""} ${JSON.stringify(log.details || {})}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (auditKpiGrid) {
      const tot = auditLogsCache.length;
      const authCnt = auditLogsCache.filter((l) => classifyAuditCategory(l.action) === "auth").length;
      const ocrExpCnt = auditLogsCache.filter((l) => ["ocr", "export"].includes(classifyAuditCategory(l.action))).length;
      const adminCnt = auditLogsCache.filter((l) => ["admin", "edit"].includes(classifyAuditCategory(l.action))).length;
      auditKpiGrid.innerHTML = `
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Total Log Terbaru</span><div class="ops-kpi-val">${tot}</div><span class="ops-kpi-sub">${auditFilteredCache.length} cocok filter</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Login &amp; Autentikasi</span><div class="ops-kpi-val" style="color:#059669;">${authCnt}</div><span class="ops-kpi-sub">Akses sesi &amp; password</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Aktivitas OCR &amp; Export</span><div class="ops-kpi-val" style="color:#4f46e5;">${ocrExpCnt}</div><span class="ops-kpi-sub">Proses &amp; unduh data</span></div>
        <div class="ops-kpi-card"><span class="ops-kpi-lbl">Edit &amp; Konfigurasi Admin</span><div class="ops-kpi-val" style="color:#d97706;">${adminCnt}</div><span class="ops-kpi-sub">Koreksi, approval &amp; sistem</span></div>
      `;
    }

    auditTableBody.innerHTML = "";
    if (!auditFilteredCache.length) {
      auditTableBody.innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:24px;">Tidak ada log audit yang cocok dengan filter.</td></tr>`;
      return;
    }
    auditFilteredCache.forEach((log) => {
      const tr = document.createElement("tr");
      const detStr = JSON.stringify(log.details || {});
      const bCls = auditActionBadgeClass(log.action);
      tr.innerHTML = `
        <td style="white-space:nowrap;">${formatDate(log.created_at)}</td>
        <td><strong>${escapeHtml(log.actor)}</strong></td>
        <td><span class="badge">${escapeHtml(log.auth_method)}</span></td>
        <td><span class="badge ${bCls}">${escapeHtml(log.action)}</span></td>
        <td style="white-space:nowrap;">${escapeHtml(log.resource_type)} ${log.resource_id ? `<code style="font-size:11px;">#${escapeHtml(String(log.resource_id).slice(0, 8))}</code>` : ""}</td>
        <td style="white-space:nowrap;font-family:var(--font-mono);font-size:12px;">${escapeHtml(log.ip_address)}</td>
        <td><span class="audit-detail-chip" title="${escapeHtml(detStr)}">${escapeHtml(detStr === "{}" ? "—" : detStr)}</span></td>
      `;
      auditTableBody.appendChild(tr);
    });
  }

  let lastIsoReportCache = null;

  async function loadIsoCompliancePanel() {
    const grid = document.getElementById("isoStandardsGrid");
    const badge = document.getElementById("isoOverallBadge");
    if (!grid) return;
    try {
      const res = await apiFetch("/api/admin/compliance/iso-report");
      if (!res.ok) return;
      const rep = await res.json();
      lastIsoReportCache = rep;
      if (badge) {
        badge.textContent = `Kesiapan ${rep.overall_score_pct}% (${rep.active_controls}/${rep.total_controls} Kontrol Aktif)`;
      }
      grid.innerHTML = (rep.standards || []).map((st) => `
        <div class="iso-std-card">
          <div class="iso-std-head">
            <span class="iso-std-code">${escapeHtml(st.code)}</span>
            <span class="badge badge-ok" style="font-size:10.5px;">✓ ${escapeHtml(st.status)}</span>
          </div>
          <div class="iso-std-title">${escapeHtml(st.title)}</div>
          <div class="iso-ctrl-list">
            ${(st.controls || []).map((c) => `
              <div class="iso-ctrl-item">
                <span style="color:${c.active ? "#059669" : "#d97706"};font-weight:800;">${c.active ? "✓" : "!"}</span>
                <span><strong>${escapeHtml(c.id)}</strong>: ${escapeHtml(c.name)}</span>
              </div>
            `).join("")}
          </div>
        </div>
      `).join("");
    } catch {}
  }

  document.getElementById("downloadIsoReportBtn")?.addEventListener("click", async () => {
    if (!lastIsoReportCache) await loadIsoCompliancePanel();
    if (!lastIsoReportCache) return;
    const blob = new Blob([JSON.stringify(lastIsoReportCache, null, 2)], { type: "application/json;charset=utf-8" });
    const u = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = u;
    a.download = `ISO_Compliance_Report_OCR_OnPremise_${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(u);
    showToast("📄 Laporan Kesiapan ISO (.JSON) berhasil diunduh!", "success");
  });

  async function loadAuditLogs() {
    loadIsoCompliancePanel();
    const res = await apiFetch("/api/audit-logs?limit=250");
    const data = await res.json();
    auditLogsCache = data.items || [];
    if (auditActorFilter) {
      const prev = auditActorFilter.value || "all";
      const actors = Array.from(new Set(auditLogsCache.map((l) => l.actor).filter(Boolean))).sort();
      auditActorFilter.innerHTML = `<option value="all">Semua Aktor (${actors.length})</option>` +
        actors.map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join("");
      auditActorFilter.value = actors.includes(prev) ? prev : "all";
    }
    renderAuditLogsTable();
  }

  document.getElementById("refreshAuditBtn").addEventListener("click", loadAuditLogs);
  auditSearchInput?.addEventListener("input", renderAuditLogsTable);
  auditCategoryFilter?.addEventListener("change", renderAuditLogsTable);
  auditActorFilter?.addEventListener("change", renderAuditLogsTable);
  document.getElementById("exportAuditCsvBtn")?.addEventListener("click", () => {
    if (!auditFilteredCache.length) { showToast("Tidak ada data audit untuk di-export.", "error"); return; }
    const escCsv = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const rows = [
      ["Waktu", "Aktor", "Metode", "Aksi", "Resource Type", "Resource ID", "IP Address", "Detail"].join(","),
      ...auditFilteredCache.map((l) =>
        [l.created_at, l.actor, l.auth_method, l.action, l.resource_type, l.resource_id || "", l.ip_address, JSON.stringify(l.details || {})].map(escCsv).join(",")
      ),
    ];
    const blob = new Blob(["\uFEFF" + rows.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const u = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = u;
    a.download = `audit_log_ocr_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(u);
    showToast(`📥 ${auditFilteredCache.length} baris Audit Log berhasil di-export ke CSV!`, "success");
  });

  // ==================== 12. WORKFLOW BUILDER DINAMIS (VISUAL STUDIO) ====================
  let workflowsCache = [];
  let wfClassesCatalog = [];
  let editingWorkflowId = null;
  let editingWorkflowSteps = [];
  let selectedWfDocTypes = new Set(["*"]);

  const workflowsCardList = document.getElementById("workflowsCardList");
  const wfStepsContainer = document.getElementById("wfStepsContainer");
  const wfFlowPreview = document.getElementById("wfFlowPreview");
  const wfSummaryBadges = document.getElementById("wfSummaryBadges");
  const wfClassChipsPicker = document.getElementById("wfClassChipsPicker");
  const wfTokenPills = document.getElementById("wfTokenPills");
  const wfFilenamePreview = document.getElementById("wfFilenamePreview");
  const wfFieldChipsPicker = document.getElementById("wfFieldChipsPicker");
  const wfSimClassSelect = document.getElementById("wfSimClassSelect");
  const wfSimResultBox = document.getElementById("wfSimResultBox");
  const deleteWorkflowBtn = document.getElementById("deleteWorkflowBtn");
  const duplicateWorkflowBtn = document.getElementById("duplicateWorkflowBtn");

  const WORKFLOW_PRESETS = {
    finance: {
      name: "Alur Finance (Invoice, Faktur Pajak, Kwitansi)",
      description: "Validasi field wajib + matematika Invoice, approval Finance, lalu export Excel/CSV/Searchable PDF.",
      doc_types: ["invoice", "faktur_pajak", "kwitansi"],
      priority: 25,
      is_active: true,
      require_validation_pass: true,
      require_admin_approval: false,
      auto_approve_threshold: 0.90,
      lock_export_until_done: true,
      auto_export_formats: ["xlsx", "csv", "pdf"],
      export_filename_pattern: "{doc_type}_{invoice_number}_{date}",
      export_fields: ["invoice_number", "date", "merchant_or_header", "subtotal", "ppn", "grand_total"],
      steps: [
        { key: "ocr", label: "Scan & OCR", type: "ocr", role: "operator", required: true },
        { key: "validate", label: "Validasi Field & Matematika", type: "validate", role: "operator", required: true },
        { key: "approve", label: "Approval Finance", type: "approval", role: "admin", required: true },
        { key: "export", label: "Export ERP & PDF", type: "export", role: "operator", required: true },
      ],
    },
    identity: {
      name: "Alur Dokumen Identitas (KTP, KK, NPWP, SIM, Paspor)",
      description: "Validasi ketat 16 digit NIK / NPWP / No. KK lalu langsung siap export.",
      doc_types: ["ktp", "kk", "npwp", "sim", "paspor"],
      priority: 20,
      is_active: true,
      require_validation_pass: true,
      require_admin_approval: false,
      auto_approve_threshold: 0.88,
      lock_export_until_done: true,
      auto_export_formats: ["xlsx", "json", "csv", "pdf"],
      export_filename_pattern: "{doc_type}_{nik}_{nama}",
      export_fields: [],
      steps: [
        { key: "ocr", label: "Scan Identitas", type: "ocr", role: "operator", required: true },
        { key: "validate", label: "Validasi NIK / NPWP", type: "validate", role: "operator", required: true },
        { key: "export", label: "Finalisasi & Export", type: "export", role: "operator", required: true },
      ],
    },
    legal: {
      name: "Alur Legal & Kontrak (Approval Bertingkat)",
      description: "Wajib review & persetujuan Admin/Legal sebelum dokumen dapat diekspor.",
      doc_types: ["kontrak", "akta", "bond", "surat_resmi"],
      priority: 30,
      is_active: true,
      require_validation_pass: true,
      require_admin_approval: true,
      auto_approve_threshold: 0.95,
      lock_export_until_done: true,
      auto_export_formats: ["pdf", "json", "xlsx"],
      export_filename_pattern: "{doc_type}_{filename}",
      export_fields: [],
      steps: [
        { key: "ocr", label: "Scan Dokumen Legal", type: "ocr", role: "operator", required: true },
        { key: "validate", label: "Validasi Pihak & Tanggal", type: "validate", role: "operator", required: true },
        { key: "review", label: "Tinjauan Tim Legal", type: "custom", role: "admin", required: true },
        { key: "approve", label: "Approval Admin / Manager", type: "approval", role: "admin", required: true },
        { key: "export", label: "Export Arsip Searchable PDF", type: "export", role: "operator", required: true },
      ],
    },
    fast: {
      name: "Alur Cepat (Bebas Export Langsung)",
      description: "Tanpa kunci export — cocok untuk dokumen umum, catatan, atau struk cepat.",
      doc_types: ["general", "struk_belanja", "surat_jalan"],
      priority: 12,
      is_active: true,
      require_validation_pass: false,
      require_admin_approval: false,
      auto_approve_threshold: 0.75,
      lock_export_until_done: false,
      auto_export_formats: ["txt", "csv", "json", "xlsx", "pdf"],
      export_filename_pattern: "{doc_type}_{filename}",
      export_fields: [],
      steps: [
        { key: "ocr", label: "OCR Cepat", type: "ocr", role: "operator", required: true },
        { key: "export", label: "Langsung Export", type: "export", role: "operator", required: true },
      ],
    },
  };

  function updateWorkflowFilenamePreview() {
    if (!wfFilenamePreview) return;
    const pat = (document.getElementById("wfExpPattern")?.value || "").trim();
    const checkedFmts = Array.from(document.querySelectorAll("#wfExpFormats input[type=checkbox]:checked")).map((c) => c.value);
    const ext = checkedFmts.includes("xlsx") ? "xlsx" : (checkedFmts[0] || "xlsx");
    if (!pat) {
      wfFilenamePreview.textContent = `Contoh nama file: Dokumen_Scan_001.${ext} (nama file asli)`;
      return;
    }
    const sampleVars = {
      doc_type: "INVOICE",
      filename: "Scan_001",
      invoice_number: "9141023811",
      date: "31-Mar-22",
      merchant_or_header: "PT_IPPI",
      grand_total: "104755310",
      nik: "3371022101660001",
      nama: "SUMARNO",
      no_kwitansi: "000702",
      no_npwp: "943717066517000",
    };
    const rendered = pat
      .replace(/\{([A-Za-z0-9_]+)\}/g, (_, k) => sampleVars[k.toLowerCase()] || k.toUpperCase())
      .replace(/[^A-Za-z0-9_\-]+/g, "_")
      .replace(/^_+|_+$/g, "");
    wfFilenamePreview.textContent = `✨ Contoh hasil: ${rendered || "Dokumen"}.${ext}`;
  }

  function renderWorkflowTokenAndFieldChips() {
    const selectedCodes = Array.from(selectedWfDocTypes);
    const fieldSet = new Map();
    const matchingClasses = selectedCodes.includes("*")
      ? wfClassesCatalog.slice(0, 4)
      : wfClassesCatalog.filter((c) => selectedCodes.includes(c.code));
    matchingClasses.forEach((cls) => {
      (cls.metadata_schema || []).forEach((f) => {
        if (f && f.name && !fieldSet.has(f.name)) {
          fieldSet.set(f.name, f.label || f.name);
        }
      });
    });

    // Clickable filename token pills
    if (wfTokenPills) {
      const tokens = ["doc_type", "filename", ...Array.from(fieldSet.keys()).slice(0, 8)];
      wfTokenPills.innerHTML = "";
      tokens.forEach((tk) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn btn-outline btn-sm";
        b.style.cssText = "padding:2px 7px;font-size:11px;border-radius:6px;";
        b.textContent = `+{${tk}}`;
        b.addEventListener("click", () => {
          const inp = document.getElementById("wfExpPattern");
          if (!inp) return;
          inp.value = inp.value ? `${inp.value}_{${tk}}` : `{${tk}}`;
          updateWorkflowFilenamePreview();
        });
        wfTokenPills.appendChild(b);
      });
    }

    // Clickable export column field chips
    if (wfFieldChipsPicker) {
      const curFields = new Set(
        (document.getElementById("wfExpFields")?.value || "")
          .split(",")
          .map((s) => s.trim().toLowerCase())
          .filter(Boolean)
      );
      wfFieldChipsPicker.innerHTML = "";
      if (!fieldSet.size) {
        wfFieldChipsPicker.innerHTML = `<span class="muted" style="font-size:11px;">Pilih Target Class di atas untuk menampilkan daftar kolom otomatis.</span>`;
      } else {
        fieldSet.forEach((lbl, fname) => {
          const active = curFields.has(fname.toLowerCase());
          const chip = document.createElement("button");
          chip.type = "button";
          chip.style.cssText = active
            ? "padding:3px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#4f46e5;color:#fff;border:1px solid #4f46e5;cursor:pointer;"
            : "padding:3px 8px;border-radius:999px;font-size:11px;font-weight:600;background:#fff;color:#334155;border:1px solid #cbd5e1;cursor:pointer;";
          chip.textContent = `${active ? "✓ " : "+ "}${lbl}`;
          chip.title = `Field: ${fname}`;
          chip.addEventListener("click", () => {
            const inp = document.getElementById("wfExpFields");
            if (!inp) return;
            const list = inp.value.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
            const idx = list.indexOf(fname.toLowerCase());
            if (idx >= 0) list.splice(idx, 1);
            else list.push(fname.toLowerCase());
            inp.value = list.join(", ");
            renderWorkflowTokenAndFieldChips();
          });
          wfFieldChipsPicker.appendChild(chip);
        });
      }
    }
    updateWorkflowFilenamePreview();
  }

  function renderWorkflowClassChips() {
    if (!wfClassChipsPicker) return;
    wfClassChipsPicker.innerHTML = "";
    const allItems = [{ code: "*", name: "Semua Class (Default)", icon: "✨" }, ...wfClassesCatalog];
    allItems.forEach((cls) => {
      const isSel = selectedWfDocTypes.has(cls.code);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.style.cssText = isSel
        ? "padding:5px 10px;border-radius:999px;font-size:12px;font-weight:700;background:#4f46e5;color:#fff;border:1px solid #4f46e5;cursor:pointer;"
        : "padding:5px 10px;border-radius:999px;font-size:12px;font-weight:600;background:#fff;color:#334155;border:1px solid #cbd5e1;cursor:pointer;";
      btn.textContent = `${cls.icon || "📄"} ${cls.name}`;
      btn.addEventListener("click", () => {
        if (cls.code === "*") {
          selectedWfDocTypes = new Set(["*"]);
        } else {
          selectedWfDocTypes.delete("*");
          if (selectedWfDocTypes.has(cls.code)) selectedWfDocTypes.delete(cls.code);
          else selectedWfDocTypes.add(cls.code);
          if (selectedWfDocTypes.size === 0) selectedWfDocTypes.add("*");
        }
        document.getElementById("wfDocTypes").value = Array.from(selectedWfDocTypes).join(", ");
        renderWorkflowClassChips();
        renderWorkflowTokenAndFieldChips();
      });
      wfClassChipsPicker.appendChild(btn);
    });
  }

  function renderWorkflowFlowPreview() {
    if (!wfFlowPreview) return;
    if (wfSummaryBadges) {
      const reqAdmin = document.getElementById("wfReqAdmin")?.checked;
      const lockExp = document.getElementById("wfLockExport")?.checked;
      const fmts = Array.from(document.querySelectorAll("#wfExpFormats input[type=checkbox]:checked")).map((c) => `.${c.value.toUpperCase()}`);
      wfSummaryBadges.innerHTML =
        `<span class="badge ${lockExp ? "badge-warn" : "badge-ok"}">${lockExp ? "🔒 Export Terkunci s/d Valid" : "🔓 Export Bebas"}</span>` +
        (reqAdmin ? `<span class="badge badge-err">🛡️ Wajib Admin</span>` : `<span class="badge">⚡ Self-Finalize Operator</span>`) +
        `<span class="badge">${fmts.join(" ") || "Default"}</span>`;
    }
    if (!editingWorkflowSteps.length) {
      wfFlowPreview.innerHTML = `<span class="muted">Belum ada tahap. Klik "+ Tambah Tahap".</span>`;
      return;
    }
    const icoMap = { ocr: "📤", validate: "🔍", verify: "👤", review: "🔎", approval: "✅", revise: "🔄", export: "📦", archive: "🗄️", custom: "⚙️" };
    wfFlowPreview.innerHTML = editingWorkflowSteps
      .map((st, idx) => {
        const ico = icoMap[st.type] || "⚙️";
        const roleTag = st.role === "admin" ? " [Admin]" : "";
        return `<span style="display:inline-flex;align-items:center;gap:5px;padding:6px 11px;border-radius:999px;font-size:12px;font-weight:700;background:#fff;border:1.5px solid #818cf8;color:#312e81;box-shadow:0 1px 2px rgba(79,70,229,0.08);">${ico} ${idx + 1}. ${escapeHtml(st.label || "Tahap")}${roleTag}</span>`;
      })
      .join(`<span style="color:#6366f1;font-weight:800;">→</span>`);
    renderInboundPortalSnippet();
  }

  let activeInboundLang = "curl";
  function renderInboundPortalSnippet() {
    const codeBox = document.getElementById("wfInboundCodeBox");
    const epEl = document.getElementById("wfInboundEndpointUrl");
    const modeBadge = document.getElementById("wfInboundModeBadge");
    if (!codeBox) return;

    const origin = window.location.origin || "http://localhost:8000";
    const endpoint = `${origin}/api/ocr`;
    if (epEl) epEl.textContent = `POST ${endpoint}`;

    const picked = Array.from(selectedWfDocTypes || []).filter((x) => x && x !== "*");
    const docTypeVal = picked.length === 1 ? picked[0] : "auto";

    const reviewTypes = new Set(["verify", "review", "approval"]);
    const hasManualStep = (editingWorkflowSteps || []).some((s) => reviewTypes.has(String(s.type || "").toLowerCase()));
    const reqAdmin = Boolean(document.getElementById("wfReqAdmin")?.checked);
    const isStp = !hasManualStep && !reqAdmin;
    if (modeBadge) {
      modeBadge.className = `badge ${isStp ? "badge-ok" : "badge-warn"}`;
      modeBadge.textContent = isStp
        ? "⚡ Mode STP: Auto-Export Tanpa Klik"
        : "👤 Mode Verifikator: Auto-Export Setelah Disetujui";
    }

    const snippets = {
      curl: `curl -X POST "${endpoint}" \\\n  -H "X-API-Key: <API_KEY_ANDA>" \\\n  -F "file=@dokumen.pdf" \\\n  -F "doc_type=${docTypeVal}" \\\n  -F "external_ref_id=PORTAL-TRX-001"`,
      php: `// PHP / Laravel (Http Client)\n$response = Http::withHeaders([\n    'X-API-Key' => env('OCR_API_KEY'),\n])->attach(\n    'file', file_get_contents($uploadedFile->getRealPath()), $uploadedFile->getClientOriginalName()\n)->post('${endpoint}', [\n    'doc_type'        => '${docTypeVal}',\n    'external_ref_id' => $transaksi->id, // ID asal portal Anda\n]);\n$hasilOcr = $response->json();`,
      node: `// Node.js (fetch + FormData)\nconst form = new FormData();\nform.append("file", new Blob([fs.readFileSync("dokumen.pdf")]), "dokumen.pdf");\nform.append("doc_type", "${docTypeVal}");\nform.append("external_ref_id", "PORTAL-TRX-001");\n\nconst res = await fetch("${endpoint}", {\n  method: "POST",\n  headers: { "X-API-Key": process.env.OCR_API_KEY },\n  body: form,\n});\nconst hasilOcr = await res.json();`,
      python: `# Python (requests)\nimport requests\n\nwith open("dokumen.pdf", "rb") as f:\n    resp = requests.post(\n        "${endpoint}",\n        headers={"X-API-Key": "API_KEY_ANDA"},\n        files={"file": ("dokumen.pdf", f)},\n        data={"doc_type": "${docTypeVal}", "external_ref_id": "PORTAL-TRX-001"},\n        timeout=120,\n    )\nhasil_ocr = resp.json()`,
      csharp: `// C# (.NET HttpClient)\nusing var form = new MultipartFormDataContent();\nform.Add(new ByteArrayContent(File.ReadAllBytes("dokumen.pdf")), "file", "dokumen.pdf");\nform.Add(new StringContent("${docTypeVal}"), "doc_type");\nform.Add(new StringContent("PORTAL-TRX-001"), "external_ref_id");\n\nvar req = new HttpRequestMessage(HttpMethod.Post, "${endpoint}") { Content = form };\nreq.Headers.Add("X-API-Key", "API_KEY_ANDA");\nvar resp = await httpClient.SendAsync(req);\nvar json = await resp.Content.ReadAsStringAsync();`,
    };
    codeBox.textContent = snippets[activeInboundLang] || snippets.curl;
  }

  document.querySelectorAll(".wf-inb-lang").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeInboundLang = btn.dataset.lang || "curl";
      document.querySelectorAll(".wf-inb-lang").forEach((b) => {
        const on = b === btn;
        b.classList.toggle("btn-primary", on);
        b.classList.toggle("btn-outline", !on);
      });
      renderInboundPortalSnippet();
    });
  });

  document.getElementById("wfInboundCopyBtn")?.addEventListener("click", async () => {
    const code = document.getElementById("wfInboundCodeBox")?.textContent || "";
    try {
      await navigator.clipboard.writeText(code);
      showToast("Kode integrasi Portal Klien berhasil disalin!", "success");
    } catch {
      showToast("Gagal menyalin otomatis. Silakan blok & salin manual.", "warn");
    }
  });

  document.getElementById("wfInboundGotoKeysBtn")?.addEventListener("click", () => {
    document.querySelector('.cms-nav-item[data-section="apikeys"]')?.click();
  });

  let editingWorkflowDestinations = [];
  const wfDestinationsContainer = document.getElementById("wfDestinationsContainer");

  function getAvailableOcrSourceFieldsForWorkflow() {
    const sysFields = [
      { key: "_document_id", label: "[Sistem] ID Dokumen (_document_id)", type: "text" },
      { key: "_external_ref_id", label: "[Sistem] ID Referensi Portal Klien (_external_ref_id)", type: "text" },
      { key: "_filename", label: "[Sistem] Nama File (_filename)", type: "text" },
      { key: "_doc_type", label: "[Sistem] Jenis / Class (_doc_type)", type: "text" },
      { key: "_avg_confidence", label: "[Sistem] Akurasi OCR (_avg_confidence)", type: "number" },
      { key: "_verification_status", label: "[Sistem] Status Verifikasi (_verification_status)", type: "text" },
      { key: "_full_text", label: "[Sistem] Teks Lengkap (_full_text)", type: "text" },
      { key: "_structured_json", label: "[Sistem] Seluruh Metadata JSON (_structured_json)", type: "json" },
      { key: "_exported_by", label: "[Sistem] User Pengirim (_exported_by)", type: "text" },
      { key: "_exported_at", label: "[Sistem] Waktu Export (_exported_at)", type: "text" },
    ];
    const picked = Array.from(selectedWfDocTypes || []);
    const useAll = !picked.length || picked.includes("*");
    const seen = new Set(sysFields.map((x) => x.key));
    const metaFields = [];
    (wfClassesCatalog || []).forEach((cls) => {
      if (!useAll && !picked.includes(cls.code)) return;
      (cls.metadata_schema || []).forEach((f) => {
        const k = String(f.name || "").trim();
        if (!k || seen.has(k)) return;
        seen.add(k);
        metaFields.push({
          key: k,
          label: `${f.label || k} (${k})`,
          type: f.field_type || f.type || "text",
        });
      });
    });
    return [...metaFields, ...sysFields];
  }

  function guessTransformFromSqlType(sqlType) {
    const t = String(sqlType || "").toLowerCase();
    if (t.includes("int") || t.includes("serial")) return "integer";
    if (t.includes("num") || t.includes("dec") || t.includes("real") || t.includes("double") || t.includes("float")) return "number";
    if (t.includes("date")) return "date";
    if (t.includes("bool")) return "boolean";
    if (t.includes("json")) return "json";
    return "text";
  }

  function renderWorkflowDestinationsEditor() {
    if (!wfDestinationsContainer) return;
    if (!editingWorkflowDestinations.length) {
      wfDestinationsContainer.innerHTML = `<div class="muted" style="font-size:12px;padding:8px 10px;border:1px dashed #cbd5e1;border-radius:9px;background:#fff;">Belum ada tujuan eksternal (hanya unduh file di browser). Klik <strong>+ Database SQL</strong>, <strong>+ Folder / NAS</strong>, atau <strong>+ REST API</strong> di atas untuk menambah.</div>`;
      return;
    }
    const ocrSources = getAvailableOcrSourceFieldsForWorkflow();
    wfDestinationsContainer.innerHTML = "";

    editingWorkflowDestinations.forEach((d, idx) => {
      if (!Array.isArray(d.column_mapping)) d.column_mapping = [];
      const card = document.createElement("div");
      card.style.cssText = "padding:12px 14px;border:1px solid #cbd5e1;border-radius:11px;background:#fff;display:flex;flex-direction:column;gap:10px;box-shadow:var(--shadow-xs);";
      const icon = d.type === "sql" ? "🗄️ SQL Database" : d.type === "folder" ? "📂 Folder / NAS" : d.type === "dms" ? "🗂️ Enterprise DMS" : "🌐 REST API / Webhook";

      let fieldsHtml = "";
      if (d.type === "sql") {
        const inspectedCols = Array.isArray(d._inspected_cols) ? d._inspected_cols : [];
        const inspectedTables = Array.isArray(d._inspected_tables) ? d._inspected_tables : [];
        const dlColsId = `wfSqlCols_${idx}`;
        const dlTblsId = `wfSqlTbls_${idx}`;
        const mappingRowsHtml = d.column_mapping.length
          ? d.column_mapping.map((m, mi) => `
              <div class="wf-map-row" data-mi="${mi}" style="display:grid;grid-template-columns:1.35fr 20px 1.15fr 135px 100px auto;gap:6px;align-items:center;">
                <select class="wf-map-src input-select" style="font-size:12px;padding:5px 6px;">
                  <option value="">-- Pilih Field OCR --</option>
                  ${ocrSources.map((sf) => `<option value="${escapeHtml(sf.key)}" ${m.source_field === sf.key ? "selected" : ""}>${escapeHtml(sf.label)}</option>`).join("")}
                  ${m.source_field && !ocrSources.some((sf) => sf.key === m.source_field) ? `<option value="${escapeHtml(m.source_field)}" selected>${escapeHtml(m.source_field)}</option>` : ""}
                </select>
                <span style="text-align:center;color:#6366f1;font-weight:800;">→</span>
                <input type="text" class="wf-map-tgt" value="${escapeHtml(m.target_column || "")}" placeholder="kolom_db_target" style="padding:5px 7px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;font-family:var(--font-mono);" />
                <select class="wf-map-tr input-select" style="font-size:11.5px;padding:5px 6px;">
                  <option value="text" ${(m.transform || "text") === "text" ? "selected" : ""}>Teks (String)</option>
                  <option value="number" ${m.transform === "number" ? "selected" : ""}>Angka (Decimal)</option>
                  <option value="integer" ${m.transform === "integer" ? "selected" : ""}>Bulat (Integer)</option>
                  <option value="date" ${m.transform === "date" ? "selected" : ""}>Tanggal (YYYY-MM-DD)</option>
                  <option value="json" ${m.transform === "json" ? "selected" : ""}>JSON / JSONB</option>
                  <option value="boolean" ${m.transform === "boolean" ? "selected" : ""}>Boolean</option>
                </select>
                <input type="text" class="wf-map-def" value="${escapeHtml(m.default_value || "")}" placeholder="Default" title="Nilai default jika field OCR kosong" style="padding:5px 7px;border:1px solid #cbd5e1;border-radius:7px;font-size:11.5px;" />
                <button type="button" class="btn btn-danger btn-xs wf-map-rm" title="Hapus baris">✕</button>
              </div>
            `).join("")
          : `<div class="muted" style="font-size:11.5px;padding:6px 8px;background:#f8fafc;border-radius:7px;">Belum ada mapping kolom khusus — akan memakai 8 kolom standar otomatis (<code>document_id, filename, doc_type, structured_json, full_text, ...</code>). Klik <strong>🔍 Muat Kolom DB</strong> atau <strong>+ Tambah Mapping</strong> untuk memetakan ke tabel ERP Anda.</div>`;

        fieldsHtml = `
          <div style="display:grid;grid-template-columns:125px 1.8fr 95px 1.1fr;gap:8px;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Tipe Database</label>
              <select class="wf-dest-dbtype input-select" style="font-size:12px;">
                <option value="postgresql" ${d.db_type !== "sqlite" ? "selected" : ""}>PostgreSQL</option>
                <option value="sqlite" ${d.db_type === "sqlite" ? "selected" : ""}>SQLite File</option>
              </select>
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Connection String (DSN)</label>
              <input type="text" class="wf-dest-dsn" value="${escapeHtml(d.dsn || "")}" placeholder="postgresql://user:pass@192.168.1.10:5432/erp_db atau D:\\export\\erp.db" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Schema</label>
              <input type="text" class="wf-dest-schema" value="${escapeHtml(d.schema_name || "public")}" placeholder="public" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Nama Tabel Target</label>
              <input type="text" class="wf-dest-table" value="${escapeHtml(d.table_name || "ocr_exported_documents")}" placeholder="tr_invoices" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;font-family:var(--font-mono);" />
            </div>
          </div>

          <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Mode Penulisan SQL</label>
              <select class="wf-dest-wmode input-select" style="font-size:12px;">
                <option value="upsert" ${(d.write_mode || "upsert") === "upsert" ? "selected" : ""}>Upsert (Update jika data sudah ada)</option>
                <option value="insert" ${d.write_mode === "insert" ? "selected" : ""}>Insert Baru (Selalu tambah baris)</option>
              </select>
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Kolom Kunci Upsert / Primary Key (opsional)</label>
              <input type="text" class="wf-dest-conflict" value="${escapeHtml(d.conflict_column || "")}" placeholder="Contoh: inv_no atau document_id" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;font-family:var(--font-mono);" />
            </div>
            <label class="check-item" style="font-size:12px;padding-bottom:6px;">
              <input type="checkbox" class="wf-dest-autocreate" ${d.auto_create_table !== false ? "checked" : ""} />
              <span>Auto-Create Tabel</span>
            </label>
          </div>

          <!-- Visual SQL Column Mapping Table -->
          <div style="padding:10px;border-radius:9px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
              <span style="font-size:12px;font-weight:750;color:#1e293b;">🔗 Pemetaan Kolom (Field OCR → Kolom Tabel SQL) ${inspectedCols.length ? `<span class="badge badge-ok" style="font-size:10.5px;margin-left:4px;">${inspectedCols.length} kolom DB terbaca</span>` : ""}</span>
              <div style="display:flex;gap:5px;flex-wrap:wrap;">
                <button type="button" class="btn btn-outline btn-xs wf-sql-inspect">🔍 Muat Kolom DB</button>
                <button type="button" class="btn btn-outline btn-xs wf-sql-automap">✨ Auto-Map Cerdas</button>
                <button type="button" class="btn btn-primary btn-xs wf-sql-addmap">+ Tambah Mapping</button>
              </div>
            </div>
            <div class="wf-map-list" style="display:flex;flex-direction:column;gap:6px;">${mappingRowsHtml}</div>
          </div>
        `;
      } else if (d.type === "dms") {
        fieldsHtml = `
          <div style="display:grid;grid-template-columns:1.2fr 1fr;gap:8px;align-items:end;padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Nilai Status Selesai di DMS</label>
              <input type="text" class="wf-dest-dms-done" value="${escapeHtml(d.done_value || "Done")}" placeholder="Done" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <label class="check-item" style="font-size:12px;padding-bottom:6px;">
              <input type="checkbox" class="wf-dest-dms-pdf" ${d.upload_searchable_pdf !== false ? "checked" : ""} />
              <span>Upload Searchable PDF ke DMS</span>
            </label>
            <div style="grid-column:1/-1;font-size:11.5px;color:#475569;">
              Menggunakan koneksi Server DMS &amp; Pemetaan Metadata yang dikonfigurasi di menu <strong>Enterprise &amp; Lisensi → Enterprise DMS Connector</strong>. Saat dokumen disetujui, metadata hasil koreksi &amp; status selesai otomatis dikirim balik ke DMS.
            </div>
          </div>
        `;
      } else if (d.type === "folder") {
        const selFmts = new Set(Array.isArray(d.formats) && d.formats.length ? d.formats : [d.format || "json"]);
        fieldsHtml = `
          <div style="display:grid;grid-template-columns:1.8fr 1.2fr;gap:8px;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Path Folder Lokal / Shared Folder / NAS</label>
              <input type="text" class="wf-dest-folder" value="${escapeHtml(d.folder_path || "")}" placeholder="Contoh: D:\\Export_ERP\\Invoice atau \\\\192.168.1.50\\share\\ocr" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Subfolder Otomatis Dinamis (opsional)</label>
              <input type="text" class="wf-dest-subfolder" value="${escapeHtml(d.subfolder_pattern || "")}" placeholder="{doc_type}/{year}/{month}" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;font-family:var(--font-mono);" />
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1.2fr 1fr;gap:8px;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Pola Nama File Khusus Folder Ini (opsional)</label>
              <input type="text" class="wf-dest-fpat" value="${escapeHtml(d.filename_pattern || "")}" placeholder="Kosong = ikut pola global workflow" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Aturan Jika File Sudah Ada</label>
              <select class="wf-dest-conflict-pol input-select" style="font-size:12px;">
                <option value="overwrite" ${(d.conflict_policy || "overwrite") === "overwrite" ? "selected" : ""}>Timpa File Lama (Overwrite)</option>
                <option value="timestamp" ${d.conflict_policy === "timestamp" ? "selected" : ""}>Tambah Timestamp Unik</option>
                <option value="skip" ${d.conflict_policy === "skip" ? "selected" : ""}>Lewati (Skip)</option>
              </select>
            </div>
          </div>
          <div style="padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
            <span style="font-size:11.5px;font-weight:700;color:#334155;">Format File Disimpan (bisa pilih lebih dari 1):</span>
            ${["json", "xlsx", "csv", "pdf", "txt"].map((f) => `
              <label class="check-item" style="font-size:12px;">
                <input type="checkbox" class="wf-dest-mfmt" value="${f}" ${selFmts.has(f) ? "checked" : ""} />
                <span>.${f.toUpperCase()}</span>
              </label>
            `).join("")}
          </div>
        `;
      } else {
        const at = d.auth_type || "api_key";
        fieldsHtml = `
          <div style="display:grid;grid-template-columns:95px 1.8fr 85px 85px;gap:8px;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Method</label>
              <select class="wf-dest-method input-select" style="font-size:12px;">
                <option value="POST" ${(d.method || "POST") === "POST" ? "selected" : ""}>POST</option>
                <option value="PUT" ${d.method === "PUT" ? "selected" : ""}>PUT</option>
                <option value="PATCH" ${d.method === "PATCH" ? "selected" : ""}>PATCH</option>
              </select>
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Target URL REST API / ERP / Webhook</label>
              <input type="url" class="wf-dest-url" value="${escapeHtml(d.url || "")}" placeholder="http://192.168.1.50:8069/api/ocr-ingest" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Timeout (s)</label>
              <input type="number" min="3" max="120" class="wf-dest-timeout" value="${Number(d.timeout_seconds || 15)}" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Retry</label>
              <select class="wf-dest-retry input-select" style="font-size:12px;">
                <option value="0" ${Number(d.retry_count || 0) === 0 ? "selected" : ""}>0×</option>
                <option value="1" ${Number(d.retry_count || 0) === 1 ? "selected" : ""}>1×</option>
                <option value="2" ${Number(d.retry_count || 0) === 2 ? "selected" : ""}>2×</option>
                <option value="3" ${Number(d.retry_count || 0) === 3 ? "selected" : ""}>3×</option>
              </select>
            </div>
          </div>

          <div style="display:grid;grid-template-columns:150px 1fr 1fr;gap:8px;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Jenis Autentikasi</label>
              <select class="wf-dest-authtype input-select" style="font-size:12px;">
                <option value="none" ${at === "none" ? "selected" : ""}>Tanpa Auth</option>
                <option value="api_key" ${at === "api_key" ? "selected" : ""}>API Key Header</option>
                <option value="bearer" ${at === "bearer" ? "selected" : ""}>Bearer Token</option>
                <option value="basic" ${at === "basic" ? "selected" : ""}>Basic Auth</option>
              </select>
            </div>
            ${at === "basic" ? `
              <div>
                <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Username Basic Auth</label>
                <input type="text" class="wf-dest-buser" value="${escapeHtml(d.auth_username || "")}" placeholder="erp_user" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
              </div>
              <div>
                <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Password Basic Auth</label>
                <input type="password" class="wf-dest-bpass" value="${escapeHtml(d.auth_password || "")}" placeholder="••••••••" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
              </div>
            ` : at === "bearer" ? `
              <div style="grid-column:span 2;">
                <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Bearer Token (Authorization: Bearer ...)</label>
                <input type="text" class="wf-dest-hval" value="${escapeHtml(d.auth_header_value || "")}" placeholder="eyJhbGciOi..." style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
              </div>
            ` : at === "api_key" ? `
              <div>
                <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Nama Header Auth</label>
                <input type="text" class="wf-dest-hname" value="${escapeHtml(d.auth_header_name || "X-API-Key")}" placeholder="X-API-Key" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
              </div>
              <div>
                <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Nilai API Key / Secret</label>
                <input type="text" class="wf-dest-hval" value="${escapeHtml(d.auth_header_value || "")}" placeholder="secret_token_erp" style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;" />
              </div>
            ` : `<div style="grid-column:span 2;display:flex;align-items:center;" class="muted"><span style="font-size:11.5px;">Request dikirim tanpa header autentikasi tambahan.</span></div>`}
          </div>

          <div style="display:grid;grid-template-columns:1fr 1.5fr;gap:8px;">
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Custom Headers Tambahan (JSON, opsional)</label>
              <textarea class="wf-dest-xhdrs" rows="3" placeholder='{"X-Company-Code": "PT01"}' style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:11.5px;font-family:var(--font-mono);">${escapeHtml(d.custom_headers_json || "")}</textarea>
            </div>
            <div>
              <label style="font-size:11px;font-weight:700;color:#475569;display:block;margin-bottom:3px;">Custom JSON Body Template (kosong = struktur default)</label>
              <textarea class="wf-dest-tpl" rows="3" placeholder='{"ref_id": "{{_external_ref_id}}", "no_inv": "{{invoice_number}}", "total": "{{grand_total}}", "file": "{{_filename}}"}' style="width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:11.5px;font-family:var(--font-mono);">${escapeHtml(d.payload_template || "")}</textarea>
            </div>
          </div>
        `;
      }

      card.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:8px;flex:1;flex-wrap:wrap;">
            <span class="badge">${icon}</span>
            <input type="text" class="wf-dest-name" value="${escapeHtml(d.name || "")}" placeholder="Nama tujuan (mis. DB ERP Finance)" style="padding:4px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12.5px;font-weight:600;max-width:220px;" />
            <label class="check-item" style="font-size:11.5px;"><input type="checkbox" class="wf-dest-en" ${d.enabled !== false ? "checked" : ""} /><span>Aktif</span></label>
            <label class="check-item" style="font-size:11.5px;"><input type="checkbox" class="wf-dest-pii" ${d.mask_pii ? "checked" : ""} /><span>🛡️ Sensor PII</span></label>
          </div>
          <div style="display:flex;gap:5px;">
            <button type="button" class="btn btn-outline btn-xs wf-dest-test">🧪 Test Koneksi</button>
            <button type="button" class="btn btn-danger btn-xs wf-dest-rm">✕</button>
          </div>
        </div>
        ${fieldsHtml}
      `;

      card.querySelector(".wf-dest-name").addEventListener("input", (e) => { editingWorkflowDestinations[idx].name = e.target.value; });
      card.querySelector(".wf-dest-en").addEventListener("change", (e) => { editingWorkflowDestinations[idx].enabled = e.target.checked; });
      card.querySelector(".wf-dest-pii").addEventListener("change", (e) => { editingWorkflowDestinations[idx].mask_pii = e.target.checked; });
      card.querySelector(".wf-dest-dbtype")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].db_type = e.target.value; });
      card.querySelector(".wf-dest-dsn")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].dsn = e.target.value; });
      card.querySelector(".wf-dest-schema")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].schema_name = e.target.value; });
      card.querySelector(".wf-dest-table")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].table_name = e.target.value; });
      card.querySelector(".wf-dest-wmode")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].write_mode = e.target.value; });
      card.querySelector(".wf-dest-conflict")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].conflict_column = e.target.value; });
      card.querySelector(".wf-dest-autocreate")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].auto_create_table = e.target.checked; });
      card.querySelector(".wf-dest-folder")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].folder_path = e.target.value; });
      card.querySelector(".wf-dest-subfolder")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].subfolder_pattern = e.target.value; });
      card.querySelector(".wf-dest-fpat")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].filename_pattern = e.target.value; });
      card.querySelector(".wf-dest-conflict-pol")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].conflict_policy = e.target.value; });
      card.querySelectorAll(".wf-dest-mfmt").forEach((cb) => {
        cb.addEventListener("change", () => {
          const picked = Array.from(card.querySelectorAll(".wf-dest-mfmt:checked")).map((c) => c.value);
          editingWorkflowDestinations[idx].formats = picked.length ? picked : ["json"];
          editingWorkflowDestinations[idx].format = editingWorkflowDestinations[idx].formats[0];
        });
      });
      card.querySelector(".wf-dest-method")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].method = e.target.value; });
      card.querySelector(".wf-dest-url")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].url = e.target.value; });
      card.querySelector(".wf-dest-timeout")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].timeout_seconds = Number(e.target.value || 15); });
      card.querySelector(".wf-dest-retry")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].retry_count = Number(e.target.value || 0); });
      card.querySelector(".wf-dest-authtype")?.addEventListener("change", (e) => {
        editingWorkflowDestinations[idx].auth_type = e.target.value;
        renderWorkflowDestinationsEditor();
      });
      card.querySelector(".wf-dest-hname")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].auth_header_name = e.target.value; });
      card.querySelector(".wf-dest-hval")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].auth_header_value = e.target.value; });
      card.querySelector(".wf-dest-buser")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].auth_username = e.target.value; });
      card.querySelector(".wf-dest-bpass")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].auth_password = e.target.value; });
      card.querySelector(".wf-dest-xhdrs")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].custom_headers_json = e.target.value; });
      card.querySelector(".wf-dest-tpl")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].payload_template = e.target.value; });
      card.querySelector(".wf-dest-dms-done")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].done_value = e.target.value; });
      card.querySelector(".wf-dest-dms-pdf")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].upload_searchable_pdf = e.target.checked; });

      // SQL Column Mapping row listeners
      card.querySelectorAll(".wf-map-row").forEach((mr) => {
        const mi = Number(mr.dataset.mi);
        mr.querySelector(".wf-map-src")?.addEventListener("change", (e) => {
          editingWorkflowDestinations[idx].column_mapping[mi].source_field = e.target.value;
          if (!editingWorkflowDestinations[idx].column_mapping[mi].target_column && e.target.value) {
            const cleanCol = e.target.value.replace(/^_/, "");
            editingWorkflowDestinations[idx].column_mapping[mi].target_column = cleanCol;
            mr.querySelector(".wf-map-tgt").value = cleanCol;
          }
        });
        mr.querySelector(".wf-map-tgt")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].column_mapping[mi].target_column = e.target.value; });
        mr.querySelector(".wf-map-tr")?.addEventListener("change", (e) => { editingWorkflowDestinations[idx].column_mapping[mi].transform = e.target.value; });
        mr.querySelector(".wf-map-def")?.addEventListener("input", (e) => { editingWorkflowDestinations[idx].column_mapping[mi].default_value = e.target.value; });
        mr.querySelector(".wf-map-rm")?.addEventListener("click", () => {
          editingWorkflowDestinations[idx].column_mapping.splice(mi, 1);
          renderWorkflowDestinationsEditor();
        });
      });

      card.querySelector(".wf-sql-addmap")?.addEventListener("click", () => {
        editingWorkflowDestinations[idx].column_mapping.push({ source_field: "", target_column: "", transform: "text", default_value: "" });
        renderWorkflowDestinationsEditor();
      });

      card.querySelector(".wf-sql-inspect")?.addEventListener("click", async (ev) => {
        const b = ev.currentTarget;
        b.disabled = true; b.textContent = "⏳ Memuat...";
        try {
          const r = await apiFetch("/api/admin/workflows/inspect-sql", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(editingWorkflowDestinations[idx]),
          });
          const res = await r.json();
          if (res.ok) {
            editingWorkflowDestinations[idx]._inspected_cols = res.columns || [];
            editingWorkflowDestinations[idx]._inspected_tables = res.tables || [];
            showToast(`✅ ${res.detail}`, "success", 3600);
            renderWorkflowDestinationsEditor();
          } else {
            showToast(`❌ ${res.detail}`, "error", 4000);
          }
        } catch {
          showToast("Gagal membaca skema tabel SQL.", "error");
        } finally {
          b.disabled = false; b.textContent = "🔍 Muat Kolom DB";
        }
      });

      card.querySelector(".wf-sql-automap")?.addEventListener("click", () => {
        const inspected = editingWorkflowDestinations[idx]._inspected_cols || [];
        const newMap = [];
        if (inspected.length) {
          inspected.forEach((col) => {
            const cn = col.name.toLowerCase();
            const match = ocrSources.find((sf) => sf.key.toLowerCase() === cn || sf.key.replace(/^_/, "").toLowerCase() === cn);
            newMap.push({
              source_field: match ? match.key : "",
              target_column: col.name,
              transform: guessTransformFromSqlType(col.data_type),
              default_value: "",
            });
          });
        } else {
          // Auto-generate mapping from selected OCR Class fields + _document_id & _filename
          newMap.push({ source_field: "_document_id", target_column: "document_id", transform: "text", default_value: "" });
          newMap.push({ source_field: "_filename", target_column: "filename", transform: "text", default_value: "" });
          ocrSources.filter((s) => !s.key.startsWith("_")).slice(0, 12).forEach((sf) => {
            newMap.push({ source_field: sf.key, target_column: sf.key, transform: sf.type === "number" ? "number" : (sf.type === "date" ? "date" : "text"), default_value: "" });
          });
          if (!editingWorkflowDestinations[idx].conflict_column) {
            editingWorkflowDestinations[idx].conflict_column = "document_id";
          }
        }
        editingWorkflowDestinations[idx].column_mapping = newMap;
        showToast(`✨ ${newMap.length} baris mapping kolom dibuat otomatis!`, "success", 3000);
        renderWorkflowDestinationsEditor();
      });

      card.querySelector(".wf-dest-rm").addEventListener("click", () => {
        editingWorkflowDestinations.splice(idx, 1);
        renderWorkflowDestinationsEditor();
      });
      card.querySelector(".wf-dest-test").addEventListener("click", async (ev) => {
        const b = ev.currentTarget;
        b.disabled = true; b.textContent = "⏳...";
        try {
          const r = await apiFetch("/api/admin/workflows/test-destination", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(editingWorkflowDestinations[idx]),
          });
          const res = await r.json();
          showToast(res.ok ? `✅ ${res.detail}` : `❌ ${res.detail}`, res.ok ? "success" : "error", 4000);
        } catch {
          showToast("Gagal mengetes koneksi tujuan export.", "error");
        } finally {
          b.disabled = false; b.textContent = "🧪 Test Koneksi";
        }
      });
      wfDestinationsContainer.appendChild(card);
    });
  }

  document.querySelectorAll(".wf-add-dest").forEach((btn) => {
    btn.addEventListener("click", () => {
      const t = btn.dataset.destType;
      if (t === "sql") {
        editingWorkflowDestinations.push({
          type: "sql",
          name: "Database SQL Target",
          enabled: true,
          mask_pii: false,
          db_type: "postgresql",
          dsn: "",
          schema_name: "public",
          table_name: "ocr_exported_documents",
          write_mode: "upsert",
          conflict_column: "document_id",
          auto_create_table: true,
          column_mapping: [],
        });
      } else if (t === "folder") {
        editingWorkflowDestinations.push({
          type: "folder",
          name: "Folder Export ERP",
          enabled: true,
          mask_pii: false,
          folder_path: "D:\\Aplikasi ngoding\\OCR Onpremise\\storage\\hotfolder\\output",
          formats: ["xlsx", "json"],
          format: "xlsx",
          subfolder_pattern: "{doc_type}/{year}/{month}",
          conflict_policy: "overwrite",
          filename_pattern: "",
        });
      } else if (t === "dms") {
        editingWorkflowDestinations.push({
          type: "dms",
          name: "Enterprise DMS Auto-Sync (Push Back)",
          enabled: true,
          mask_pii: false,
          done_value: "Done",
          upload_searchable_pdf: true,
        });
      } else {
        editingWorkflowDestinations.push({
          type: "webhook",
          name: "REST API / ERP",
          enabled: true,
          mask_pii: false,
          method: "POST",
          url: "",
          timeout_seconds: 15,
          retry_count: 1,
          auth_type: "api_key",
          auth_header_name: "X-API-Key",
          auth_header_value: "",
          auth_username: "",
          auth_password: "",
          custom_headers_json: "",
          payload_template: "",
        });
      }
      renderWorkflowDestinationsEditor();
    });
  });

  function renderWorkflowStepsEditor() {
    if (!wfStepsContainer) return;
    wfStepsContainer.innerHTML = "";
    editingWorkflowSteps.forEach((st, idx) => {
      const row = document.createElement("div");
      row.style.cssText = "display:grid;grid-template-columns:30px 1.3fr 1fr 95px 1fr 1.15fr auto;gap:6px;align-items:center;padding:8px 10px;border:1px solid var(--border);border-radius:10px;background:#f8fafc;";
      row.innerHTML = `
        <span style="font-weight:800;color:#4f46e5;text-align:center;">#${idx + 1}</span>
        <input type="text" class="wf-st-label" value="${escapeHtml(st.label || "")}" placeholder="Nama tahap (mis. Verifikator 1)" style="padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12.5px;background:#fff;" />
        <select class="wf-st-type input-select" style="padding:6px 6px;font-size:12px;">
          <option value="ocr" ${st.type === "ocr" ? "selected" : ""}>📤 Scan &amp; OCR</option>
          <option value="validate" ${st.type === "validate" ? "selected" : ""}>🔍 Validasi Otomatis</option>
          <option value="verify" ${st.type === "verify" ? "selected" : ""}>👤 Verifikator (Checker)</option>
          <option value="review" ${st.type === "review" ? "selected" : ""}>🔎 Review Legal / Pajak</option>
          <option value="approval" ${st.type === "approval" ? "selected" : ""}>✅ Approval Akhir</option>
          <option value="revise" ${st.type === "revise" ? "selected" : ""}>🔄 Revisi / Perbaikan</option>
          <option value="export" ${st.type === "export" ? "selected" : ""}>📦 Siap Export / Integrasi</option>
          <option value="archive" ${st.type === "archive" ? "selected" : ""}>🗄️ Arsip / Selesai</option>
          <option value="custom" ${st.type === "custom" ? "selected" : ""}>⚙️ Tahap Kustom</option>
        </select>
        <select class="wf-st-role input-select" style="padding:6px 6px;font-size:12px;">
          <option value="operator" ${st.role !== "admin" ? "selected" : ""}>Operator</option>
          <option value="admin" ${st.role === "admin" ? "selected" : ""}>Admin</option>
        </select>
        <input type="text" class="wf-st-assignee" value="${escapeHtml(st.assignee || "")}" placeholder="PIC / Grup (opsional)" style="padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;" />
        <select class="wf-st-reject input-select" style="padding:6px 6px;font-size:11.5px;" title="Aksi jika tahap ini di-Reject">
          <option value="reject_final" ${(st.reject_action || "reject_final") === "reject_final" ? "selected" : ""}>❌ Reject: Tolak Final</option>
          <option value="return_previous" ${st.reject_action === "return_previous" ? "selected" : ""}>↩️ Reject: Tahap Sebelumnya</option>
          <option value="return_start" ${st.reject_action === "return_start" ? "selected" : ""}>⏮️ Reject: Kembalikan Awal</option>
        </select>
        <div style="display:flex;gap:3px;">
          <button type="button" class="btn btn-outline btn-xs wf-up" title="Naik" ${idx === 0 ? "disabled" : ""}>↑</button>
          <button type="button" class="btn btn-outline btn-xs wf-dn" title="Turun" ${idx === editingWorkflowSteps.length - 1 ? "disabled" : ""}>↓</button>
          <button type="button" class="btn btn-danger btn-xs wf-rm" title="Hapus">✕</button>
        </div>
      `;
      row.querySelector(".wf-st-label").addEventListener("input", (e) => {
        editingWorkflowSteps[idx].label = e.target.value;
        renderWorkflowFlowPreview();
      });
      row.querySelector(".wf-st-type").addEventListener("change", (e) => {
        editingWorkflowSteps[idx].type = e.target.value;
        renderWorkflowFlowPreview();
      });
      row.querySelector(".wf-st-role").addEventListener("change", (e) => {
        editingWorkflowSteps[idx].role = e.target.value;
        renderWorkflowFlowPreview();
      });
      row.querySelector(".wf-st-assignee").addEventListener("input", (e) => {
        editingWorkflowSteps[idx].assignee = e.target.value;
      });
      row.querySelector(".wf-st-reject").addEventListener("change", (e) => {
        editingWorkflowSteps[idx].reject_action = e.target.value;
        editingWorkflowSteps[idx].allow_reject = true;
      });
      row.querySelector(".wf-up").addEventListener("click", () => {
        if (idx <= 0) return;
        [editingWorkflowSteps[idx - 1], editingWorkflowSteps[idx]] = [editingWorkflowSteps[idx], editingWorkflowSteps[idx - 1]];
        renderWorkflowStepsEditor();
      });
      row.querySelector(".wf-dn").addEventListener("click", () => {
        if (idx >= editingWorkflowSteps.length - 1) return;
        [editingWorkflowSteps[idx + 1], editingWorkflowSteps[idx]] = [editingWorkflowSteps[idx], editingWorkflowSteps[idx + 1]];
        renderWorkflowStepsEditor();
      });
      row.querySelector(".wf-rm").addEventListener("click", () => {
        editingWorkflowSteps.splice(idx, 1);
        renderWorkflowStepsEditor();
      });
      wfStepsContainer.appendChild(row);
    });
    renderWorkflowFlowPreview();
  }

  function populateWorkflowForm(wf) {
    editingWorkflowId = wf && wf.id ? wf.id : null;
    document.getElementById("wfEditorHeading").textContent = editingWorkflowId ? `Edit Workflow: ${wf.name}` : "Buat Workflow Dinamis Baru";
    document.getElementById("wfName").value = wf ? (wf.name || "") : "";
    document.getElementById("wfDesc").value = wf ? (wf.description || "") : "";
    const dts = wf && Array.isArray(wf.doc_types) && wf.doc_types.length ? wf.doc_types : ["*"];
    selectedWfDocTypes = new Set(dts);
    document.getElementById("wfDocTypes").value = dts.join(", ");
    document.getElementById("wfPriority").value = wf ? (wf.priority ?? 10) : 25;
    document.getElementById("wfAutoApprovePct").value = wf ? Math.round((wf.auto_approve_threshold ?? 0.88) * 100) : 90;
    document.getElementById("wfActive").checked = wf ? Boolean(wf.is_active) : true;
    document.getElementById("wfReqVal").checked = wf ? Boolean(wf.require_validation_pass) : true;
    document.getElementById("wfReqAdmin").checked = wf ? Boolean(wf.require_admin_approval) : false;
    document.getElementById("wfLockExport").checked = wf ? Boolean(wf.lock_export_until_done) : true;
    const allowedFmts = new Set((wf && wf.auto_export_formats) || ["txt", "csv", "json", "xlsx", "pdf"]);
    document.querySelectorAll("#wfExpFormats input[type=checkbox]").forEach((cb) => {
      cb.checked = allowedFmts.has(cb.value);
    });
    const patEl = document.getElementById("wfExpPattern");
    if (patEl) patEl.value = wf ? (wf.export_filename_pattern || "") : "";
    const fldEl = document.getElementById("wfExpFields");
    if (fldEl) fldEl.value = wf && Array.isArray(wf.export_fields) ? wf.export_fields.join(", ") : "";
    if (deleteWorkflowBtn) deleteWorkflowBtn.classList.toggle("hidden", !editingWorkflowId);
    if (duplicateWorkflowBtn) duplicateWorkflowBtn.classList.toggle("hidden", !editingWorkflowId);

    editingWorkflowSteps = wf && Array.isArray(wf.steps) && wf.steps.length
      ? wf.steps.map((s) => ({ ...s }))
      : [
          { key: "ocr", label: "Scan & OCR", type: "ocr", role: "operator", required: true },
          { key: "validate", label: "Validasi Data", type: "validate", role: "operator", required: true },
          { key: "approve", label: "Approval / Finalisasi", type: "approval", role: "admin", required: true },
          { key: "export", label: "Siap Export", type: "export", role: "operator", required: true },
        ];
    editingWorkflowDestinations = wf && Array.isArray(wf.export_destinations)
      ? wf.export_destinations.map((d) => ({ ...d }))
      : [];
    renderWorkflowClassChips();
    renderWorkflowTokenAndFieldChips();
    renderWorkflowStepsEditor();
    renderWorkflowDestinationsEditor();
    renderWorkflowCardsList();
  }

  const wfListSearch = document.getElementById("wfListSearch");
  wfListSearch?.addEventListener("input", renderWorkflowCardsList);

  function renderWorkflowCardsList() {
    if (!workflowsCardList) return;
    workflowsCardList.innerHTML = "";
    const q = (wfListSearch?.value || "").trim().toLowerCase();
    const list = workflowsCache.filter((wf) => {
      if (!q) return true;
      const hay = `${wf.name || ""} ${wf.description || ""} ${(wf.doc_types || []).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
    if (!list.length) {
      workflowsCardList.innerHTML = `<div class="muted" style="font-size:12.5px;padding:16px;text-align:center;">Tidak ada workflow yang cocok.</div>`;
      return;
    }
    list.forEach((wf) => {
      const card = document.createElement("div");
      const isSel = String(wf.id) === String(editingWorkflowId);
      card.style.cssText = `padding:10px 12px;border-radius:10px;border:1.5px solid ${isSel ? "#4f46e5" : "#e2e8f0"};background:${isSel ? "#eef2ff" : "#fff"};cursor:pointer;margin-bottom:8px;transition:all 0.15s;`;
      const dtBadges = (wf.doc_types || ["*"]).map((d) => `<span class="badge" style="font-size:10.5px;">${escapeHtml(d === "*" ? "✨ SEMUA" : d.toUpperCase())}</span>`).join(" ");
      const fmtsTxt = (wf.auto_export_formats || []).map((f) => `.${f.toUpperCase()}`).join(" ");
      card.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
          <strong style="font-size:13px;color:#0f172a;">${escapeHtml(wf.name)}</strong>
          <span class="badge ${wf.is_active ? "badge-ok" : "badge-err"}" style="font-size:10px;">${wf.is_active ? "Aktif" : "Off"}</span>
        </div>
        <div style="margin-top:6px;display:flex;gap:4px;flex-wrap:wrap;">${dtBadges}</div>
        <div class="muted" style="font-size:11.5px;margin-top:5px;">${(wf.steps || []).length} tahap • Prio ${wf.priority}${wf.require_admin_approval ? " • 🛡️ Admin" : ""}</div>
        ${fmtsTxt ? `<div style="font-size:10.5px;color:#4f46e5;margin-top:3px;font-weight:600;">📦 ${escapeHtml(fmtsTxt)}</div>` : ""}
      `;
      card.addEventListener("click", () => populateWorkflowForm(wf));
      workflowsCardList.appendChild(card);
    });
  }

  async function loadWorkflows() {
    const [wfRes, clsRes] = await Promise.all([
      apiFetch("/api/admin/workflows"),
      apiFetch("/api/classes?active_only=true"),
    ]);
    if (clsRes.ok) {
      const cd = await clsRes.json();
      wfClassesCatalog = cd.items || [];
      if (wfSimClassSelect) {
        wfSimClassSelect.innerHTML = wfClassesCatalog
          .map((c) => `<option value="${escapeHtml(c.code)}">${escapeHtml(c.icon || "📄")} ${escapeHtml(c.name)}</option>`)
          .join("");
      }
    }
    if (!wfRes.ok) return;
    const data = await wfRes.json();
    workflowsCache = data.items || [];
    renderWorkflowCardsList();
    if (workflowsCache.length) {
      const cur = workflowsCache.find((w) => String(w.id) === String(editingWorkflowId)) || workflowsCache[0];
      populateWorkflowForm(cur);
    } else {
      populateWorkflowForm(null);
    }
  }

  // Preset quick-start buttons
  document.querySelectorAll(".wf-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = WORKFLOW_PRESETS[btn.dataset.wfPreset];
      if (!p) return;
      populateWorkflowForm({ ...p, id: null });
      showToast(`⚡ Template '${p.name}' dimuat! Sesuaikan lalu klik Simpan Workflow.`, "info", 2800);
    });
  });

  // Quick step buttons
  document.querySelectorAll(".wf-quick-step").forEach((btn) => {
    btn.addEventListener("click", () => {
      editingWorkflowSteps.push({
        key: `${btn.dataset.stType}_${Date.now().toString(36)}`,
        label: btn.dataset.stLabel || "Tahap Baru",
        type: btn.dataset.stType || "validate",
        role: btn.dataset.stType === "approval" ? "admin" : "operator",
        required: true,
      });
      renderWorkflowStepsEditor();
    });
  });

  // Live preview updates on checkbox/pattern edits
  ["wfReqAdmin", "wfLockExport"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", renderWorkflowFlowPreview);
  });
  document.getElementById("wfExpFormats")?.addEventListener("change", () => {
    renderWorkflowFlowPreview();
    updateWorkflowFilenamePreview();
  });
  document.getElementById("wfExpPattern")?.addEventListener("input", updateWorkflowFilenamePreview);
  document.getElementById("wfExpFields")?.addEventListener("input", renderWorkflowTokenAndFieldChips);

  // Simulator: check which active workflow matches a Class
  document.getElementById("wfRunSimBtn")?.addEventListener("click", () => {
    if (!wfSimClassSelect || !wfSimResultBox) return;
    const dt = wfSimClassSelect.value;
    const activeWfs = workflowsCache.filter((w) => w.is_active).sort((a, b) => (b.priority || 0) - (a.priority || 0));
    const exact = activeWfs.find((w) => (w.doc_types || []).includes(dt));
    const wild = activeWfs.find((w) => (w.doc_types || []).includes("*"));
    const winner = exact || wild;
    wfSimResultBox.classList.remove("hidden");
    if (!winner) {
      wfSimResultBox.innerHTML = `⚠️ Tidak ada workflow aktif untuk <strong>${escapeHtml(dt.toUpperCase())}</strong>.`;
      return;
    }
    const flowTxt = (winner.steps || []).map((s, i) => `${i + 1}. ${escapeHtml(s.label)}`).join(" → ");
    const fmtsTxt = (winner.auto_export_formats || []).map((f) => `.${f.toUpperCase()}`).join(", ");
    wfSimResultBox.innerHTML =
      `🧪 Dokumen <strong>${escapeHtml(dt.toUpperCase())}</strong> akan memakai workflow <strong>${escapeHtml(winner.name)}</strong> ` +
      `(Prioritas ${winner.priority})<br/>` +
      `<strong>Alur:</strong> ${flowTxt} • <strong>Export:</strong> ${escapeHtml(fmtsTxt || "Semua")} • ` +
      `<strong>Kunci Export:</strong> ${winner.lock_export_until_done ? "Ya 🔒" : "Tidak 🔓"}`;
  });

  document.getElementById("newWorkflowBtn")?.addEventListener("click", () => populateWorkflowForm(null));
  duplicateWorkflowBtn?.addEventListener("click", () => {
    const cur = workflowsCache.find((w) => String(w.id) === String(editingWorkflowId));
    if (!cur) return;
    populateWorkflowForm({ ...cur, id: null, name: `${cur.name} (Salinan)` });
    showToast("⧉ Salinan siap diedit — klik Simpan Workflow untuk menyimpan sebagai workflow baru.", "info", 2800);
  });
  document.getElementById("addWfStepBtn")?.addEventListener("click", () => {
    editingWorkflowSteps.push({
      key: `step_${Date.now().toString(36)}`,
      label: `Tahap ${editingWorkflowSteps.length + 1}`,
      type: "custom",
      role: "operator",
      required: true,
    });
    renderWorkflowStepsEditor();
  });

  document.getElementById("saveWorkflowBtn")?.addEventListener("click", async () => {
    const name = document.getElementById("wfName").value.trim();
    if (!name) { showToast("Nama workflow wajib diisi.", "error"); return; }
    const docTypes = Array.from(selectedWfDocTypes);
    const expFormats = Array.from(document.querySelectorAll("#wfExpFormats input[type=checkbox]:checked")).map((cb) => cb.value);
    const expFields = (document.getElementById("wfExpFields")?.value || "")
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean);
    const payload = {
      name,
      description: document.getElementById("wfDesc").value.trim(),
      doc_types: docTypes.length ? docTypes : ["*"],
      priority: Number(document.getElementById("wfPriority").value || 10),
      is_active: document.getElementById("wfActive").checked,
      require_validation_pass: document.getElementById("wfReqVal").checked,
      require_admin_approval: document.getElementById("wfReqAdmin").checked,
      auto_approve_threshold: Number(document.getElementById("wfAutoApprovePct").value || 88) / 100,
      lock_export_until_done: document.getElementById("wfLockExport").checked,
      auto_export_formats: expFormats.length ? expFormats : ["xlsx", "pdf"],
      export_fields: expFields,
      export_filename_pattern: (document.getElementById("wfExpPattern")?.value || "").trim(),
      export_destinations: editingWorkflowDestinations,
      steps: editingWorkflowSteps,
    };
    const url = editingWorkflowId ? `/api/admin/workflows/${editingWorkflowId}` : "/api/admin/workflows";
    const method = editingWorkflowId ? "PUT" : "POST";
    const res = await apiFetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.detail || "Gagal menyimpan workflow.", "error"); return; }
    editingWorkflowId = data.id;
    showToast(`🔀 Workflow '${data.name}' berhasil disimpan & langsung aktif di Portal User!`, "success", 3600);
    loadWorkflows();
  });

  deleteWorkflowBtn?.addEventListener("click", async () => {
    if (!editingWorkflowId) return;
    if (!confirm("Hapus workflow ini secara permanen?")) return;
    const res = await apiFetch(`/api/admin/workflows/${editingWorkflowId}`, { method: "DELETE" });
    if (res.ok) {
      editingWorkflowId = null;
      showToast("Workflow dihapus.", "info");
      loadWorkflows();
    } else {
      showToast("Gagal menghapus workflow.", "error");
    }
  });

  function formatDate(iso) { return iso ? new Date(iso).toLocaleString("id-ID") : "—"; }
  function formatBytes(bytes) {
    const b = Number(bytes || 0);
    if (b >= 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(2)} MB`;
    if (b >= 1024) return `${(b / 1024).toFixed(1)} KB`;
    return `${b} B`;
  }
  function escapeHtml(str) {
    return String(str ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  // Sidebar collapse toggle (persisted in localStorage)
  const cmsShell = document.querySelector(".cms-shell");
  const sidebarCollapseBtn = document.getElementById("sidebarCollapseBtn");
  if (cmsShell && sidebarCollapseBtn) {
    if (localStorage.getItem("ocr_cms_sidebar_collapsed") === "1") {
      cmsShell.classList.add("sidebar-collapsed");
    }
    sidebarCollapseBtn.addEventListener("click", () => {
      const collapsed = cmsShell.classList.toggle("sidebar-collapsed");
      localStorage.setItem("ocr_cms_sidebar_collapsed", collapsed ? "1" : "0");
    });
  }

  // ==================== 13. DELIVERY LOG & ASYNC OCR QUEUE ====================
  async function loadDeliveriesAndAsync() {
    const statusFilter = document.getElementById("deliveryStatusFilter")?.value || "";
    const delBody = document.getElementById("deliveryTableBody");
    const kpiGrid = document.getElementById("deliveryKpiGrid");
    const jobBody = document.getElementById("asyncJobsTableBody");
    try {
      const [delRes, jobRes] = await Promise.all([
        apiFetch(`/api/admin/export-deliveries?status=${encodeURIComponent(statusFilter)}&limit=100`),
        apiFetch("/api/ocr/jobs?limit=50"),
      ]);
      const delData = await delRes.json();
      const jobData = await jobRes.json();
      const st = delData.stats || {};
      if (kpiGrid) {
        kpiGrid.innerHTML = `
          <div class="ops-kpi-card"><div class="ops-kpi-val">${Number(st.total || 0)}</div><div class="ops-kpi-lbl">Total Pengiriman Export</div></div>
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="color:#059669;">${Number(st.success_cnt || 0)}</div><div class="ops-kpi-lbl">Berhasil Terkirim</div></div>
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="color:#dc2626;">${Number(st.failed_cnt || 0)}</div><div class="ops-kpi-lbl">Gagal (DLQ)</div></div>
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="color:#4f46e5;">${(jobData.items || []).length}</div><div class="ops-kpi-lbl">Async OCR Jobs</div></div>
        `;
      }
      if (delBody) {
        const items = delData.items || [];
        delBody.innerHTML = items.length
          ? items.map((d) => `
              <tr>
                <td>#${d.id}</td>
                <td style="font-size:11.5px;">${formatDate(d.last_attempt_at || d.created_at)}</td>
                <td><code>${escapeHtml(d.external_ref_id || "—")}</code></td>
                <td><strong>${escapeHtml(d.destination_name)}</strong><div style="font-size:11px;color:#64748b;">${escapeHtml((d.destination_type || "").toUpperCase())} • ${escapeHtml(d.workflow_name || "Workflow")}</div></td>
                <td>${d.status === "success" ? `<span class="badge badge-ok">Berhasil</span>` : `<span class="badge badge-err">Gagal</span>`}</td>
                <td>${d.attempts} / ${d.max_attempts}</td>
                <td style="font-size:11.5px;max-width:280px;word-break:break-word;">${escapeHtml(d.detail || "—")}</td>
                <td><button class="btn btn-outline btn-xs" data-retry-del="${d.id}">🔁 Retry</button></td>
              </tr>`).join("")
          : `<tr><td colspan="8" class="muted" style="text-align:center;">Belum ada riwayat pengiriman export eksternal.</td></tr>`;
      }
      if (jobBody) {
        const jobs = jobData.items || [];
        jobBody.innerHTML = jobs.length
          ? jobs.map((j) => {
              const badgeCls = j.status === "completed" ? "badge-ok" : j.status === "failed" ? "badge-err" : "badge-warn";
              return `
                <tr>
                  <td><code style="font-size:11px;">${escapeHtml(String(j.id).slice(0, 8))}…</code></td>
                  <td style="font-size:11.5px;">${formatDate(j.created_at)}</td>
                  <td><strong>${escapeHtml(j.filename)}</strong></td>
                  <td><span class="badge">${escapeHtml((j.doc_type || "auto").toUpperCase())}</span></td>
                  <td><code>${escapeHtml(j.external_ref_id || "—")}</code></td>
                  <td><span class="badge ${badgeCls}">${escapeHtml(j.status)}</span></td>
                  <td>${escapeHtml(j.created_by || "api")}</td>
                  <td style="font-size:11.5px;">${escapeHtml(j.error_message || (j.document_id ? `Doc: ${String(j.document_id).slice(0, 8)}…` : "Sedang diproses"))}</td>
                </tr>`;
            }).join("")
          : `<tr><td colspan="8" class="muted" style="text-align:center;">Belum ada Async OCR Job. Portal klien dapat memanggil <code>POST /api/ocr/async</code>.</td></tr>`;
      }
    } catch (err) {
      showToast(err.message || "Gagal memuat Delivery Log.", "error");
    }
  }

  document.getElementById("deliveryStatusFilter")?.addEventListener("change", loadDeliveriesAndAsync);
  document.getElementById("refreshDeliveriesBtn")?.addEventListener("click", loadDeliveriesAndAsync);
  document.getElementById("refreshAsyncJobsBtn")?.addEventListener("click", loadDeliveriesAndAsync);
  document.getElementById("retryAllFailedBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/export-deliveries/retry-all-failed", { method: "POST" });
    const d = await res.json();
    showToast(`Retry selesai: ${d.success || 0} berhasil, ${d.failed || 0} gagal.`, d.failed ? "warn" : "success");
    loadDeliveriesAndAsync();
  });
  document.getElementById("deliveryTableBody")?.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-retry-del]");
    if (!btn) return;
    btn.disabled = true;
    const res = await apiFetch(`/api/admin/export-deliveries/${btn.dataset.retryDel}/retry`, { method: "POST" });
    const d = await res.json();
    showToast(d.ok ? `Berhasil dikirim ulang: ${d.detail}` : `Gagal retry: ${d.detail}`, d.ok ? "success" : "error");
    loadDeliveriesAndAsync();
  });

  // ==================== 14. ENTERPRISE HUB (LISENSI, IMAP, LDAP) ====================
  let currentMachineId = "";
  async function loadEnterpriseHub() {
    try {
      const [licRes, imapRes, ldapRes, clsRes, dmsRes] = await Promise.all([
        apiFetch("/api/admin/license/status"),
        apiFetch("/api/admin/imap/status"),
        apiFetch("/api/admin/ldap/config"),
        apiFetch("/api/classes?active_only=false"),
        apiFetch("/api/admin/dms/status"),
      ]);
      const lic = await licRes.json();
      const imap = await imapRes.json();
      const ldap = await ldapRes.json();
      const clsData = await clsRes.json();
      const dms = dmsRes.ok ? await dmsRes.json() : {};

      currentMachineId = lic.machine_id || "";
      const licBadge = document.getElementById("licStatusBadge");
      if (licBadge) {
        licBadge.className = `badge ${lic.valid ? (lic.mode === "licensed" ? "badge-ok" : "badge-warn") : "badge-err"}`;
        licBadge.textContent = lic.status || "Status";
      }
      const licAlg = document.getElementById("licAlgBadge");
      if (licAlg) licAlg.textContent = `🔐 ${lic.algorithm || "Ed25519 Asymmetric"}`;
      const enfCb = document.getElementById("licEnforceToggle");
      const enfWrap = document.getElementById("licEnforceWrap");
      const isClientMode = lic.deployment_role === "client";
      const isEnfLocked = Boolean(lic.enforcement_locked_by_env || isClientMode);
      if (enfCb) {
        enfCb.checked = Boolean(lic.enforce_strict);
        enfCb.disabled = isEnfLocked;
      }
      if (enfWrap && isEnfLocked) {
        enfWrap.title = "Terkunci oleh server produksi klien (OCR_DEPLOYMENT_ROLE=client / OCR_LICENSE_ENFORCE=true)";
        enfWrap.style.opacity = "0.85";
        enfWrap.style.background = "#f0fdf4";
        enfWrap.style.borderColor = "#86efac";
      }
      const packExportCard = document.getElementById("packExportVendorCard");
      if (packExportCard) {
        packExportCard.style.display = isClientMode ? "none" : "";
      }
      const licGrid = document.getElementById("licInfoGrid");
      if (licGrid) {
        const uMax = lic.max_users ? `${lic.active_users_count || 0} / ${lic.max_users}` : `${lic.active_users_count || 0} / Unlimited`;
        const dMax = lic.max_docs_per_month ? `${lic.docs_used_this_month || 0} / ${lic.max_docs_per_month}` : `${lic.docs_used_this_month || 0} / Unlimited`;
        licGrid.innerHTML = `
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="font-size:13.5px;font-family:var(--font-mono);">${escapeHtml(lic.machine_id || "—")}</div><div class="ops-kpi-lbl">Hardware ID Server Ini</div></div>
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="font-size:14.5px;">${escapeHtml(lic.company || "—")}</div><div class="ops-kpi-lbl">Paket: ${escapeHtml(lic.tier || "Eval")} • s/d ${escapeHtml(lic.expires_at || "—")}</div></div>
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="font-size:14.5px;">${uMax}</div><div class="ops-kpi-lbl">User Aktif • Worker: ${lic.max_workers || 4} Node</div></div>
          <div class="ops-kpi-card"><div class="ops-kpi-val" style="font-size:14.5px;">${dMax}</div><div class="ops-kpi-lbl">Dokumen Bulan Ini • Class: ${lic.active_classes_count || 0}</div></div>
        `;
      }
      const packsGrid = document.getElementById("licPacksGrid");
      if (packsGrid) {
        const packs = lic.packs_detail || [];
        packsGrid.innerHTML = packs.map((p) => `
          <div style="padding:9px 11px;border-radius:10px;border:1px solid ${p.unlocked ? "#86efac" : "#e2e8f0"};background:${p.unlocked ? "#f0fdf4" : "#f8fafc"};opacity:${p.unlocked ? "1" : "0.72"};">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
              <strong style="font-size:12.5px;">${p.icon || "📦"} ${escapeHtml(p.name)}</strong>
              <span class="badge ${p.unlocked ? "badge-ok" : ""}" style="font-size:10px;">${p.unlocked ? "✅ Aktif" : "🔒 Terkunci"}</span>
            </div>
            <div style="font-size:11px;color:#475569;margin-top:3px;">${escapeHtml(p.description || "")}</div>
          </div>`).join("");
      }
      const featRow = document.getElementById("licFeaturesRow");
      if (featRow) {
        const feats = lic.features || [];
        const allowedCls = lic.allowed_classes || ["*"];
        const clsBadges = allowedCls.includes("*")
          ? `<span class="badge badge-ok" style="font-size:10.5px;">📚 Class Aktif: Semua Class (*)</span>`
          : allowedCls.map((c) => `<span class="badge badge-ok" style="font-size:10.5px;">🪪 Class: ${escapeHtml(String(c).toUpperCase())}</span>`).join("");
        featRow.innerHTML = clsBadges + feats.map((f) => `<span class="badge" style="font-size:10.5px;background:#eef2ff;color:#3730a3;">✨ ${escapeHtml(f)}</span>`).join("");
      }
      const packClsEl = document.getElementById("packClassCheckList");
      if (packClsEl) {
        const items = clsData.items || [];
        window.__ocrClassCatalog = items;
        if (typeof populateDmsClassAndFieldDropdowns === "function") populateDmsClassAndFieldDropdowns(items);
        packClsEl.innerHTML = items.length
          ? items.map((c) => `
              <label class="check-item" style="font-size:11.5px;padding:4px 8px;border:1px solid #cbd5e1;border-radius:7px;background:#f8fafc;cursor:pointer;">
                <input type="checkbox" class="pack-cls-cb" value="${escapeHtml(c.code)}" checked />
                <span>${escapeHtml(c.icon || "📄")} ${escapeHtml(c.name)}</span>
              </label>`).join("")
          : `<span class="muted" style="font-size:11.5px;">Belum ada Class dokumen terdaftar.</span>`;
      }

      const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ""; };
      const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
      setChk("imapEnabled", imap.enabled);
      setVal("imapHost", imap.host);
      setVal("imapPort", imap.port || 993);
      setChk("imapSsl", imap.use_ssl !== false);
      setVal("imapUser", imap.username);
      setVal("imapFolder", imap.folder || "INBOX");
      setVal("imapPollSec", imap.poll_seconds || 60);
      const imapBox = document.getElementById("imapStatusBox");
      if (imapBox) {
        imapBox.textContent = `Total diproses: ${imap.total_attachments_processed || 0} lampiran dari ${imap.total_emails_processed || 0} email` + (imap.last_error ? ` • Error terakhir: ${imap.last_error}` : "");
      }

      setChk("ldapEnabled", ldap.ldap_enabled);
      setVal("ldapUrl", ldap.ldap_server_url);
      setVal("ldapBaseDn", ldap.ldap_base_dn);
      setVal("ldapBindTpl", ldap.ldap_user_dn_template || "{username}@corp.local");
      setVal("ldapDefRole", ldap.ldap_default_role || "operator");
      setVal("ldapDefDept", ldap.ldap_default_department || "Umum");

      // Enterprise DMS / ECM Auto-Sync Connector
      setChk("dmsEnabled", dms.enabled);
      setVal("dmsProvider", dms.provider || "mfiles_rest");
      setVal("dmsBaseUrl", dms.base_url);
      setVal("dmsRepositoryId", dms.repository_id);
      setVal("dmsUser", dms.username);
      setVal("dmsEngine", dms.engine || "hybrid");
      setVal("dmsDocType", dms.doc_type || "auto");
      setVal("dmsPollSec", dms.poll_seconds || 30);
      setChk("dmsVerifySsl", dms.verify_ssl);
      setChk("dmsUploadPdf", dms.upload_searchable_pdf);
      setVal("dmsStatusMode", dms.status_mode || "lookup");
      setVal("dmsSearchPropId", dms.search_property_id || "1099");
      setVal("dmsSearchVal", dms.search_value || "2");
      setVal("dmsInProgressVal", dms.in_progress_value || "");
      setVal("dmsDoneVal", dms.done_value || "1");
      setVal("dmsWfStateDoneId", dms.workflow_state_done_id || "");
      if (typeof syncDmsStatusModeUi === "function") syncDmsStatusModeUi();
      setVal("dmsFieldMapping", dms.field_mapping_json || "{}");
      if (typeof renderDmsMappingTable === "function") renderDmsMappingTable();

      const dmsBadge = document.getElementById("dmsStatusBadge");
      if (dmsBadge) {
        dmsBadge.className = `badge ${dms.enabled ? "badge-ok" : ""}`;
        dmsBadge.textContent = dms.enabled ? "🟢 Aktif (Auto-Sync)" : "⚪ Nonaktif";
      }
      const kpiSynced = document.getElementById("dmsKpiSynced");
      if (kpiSynced) kpiSynced.textContent = String(dms.total_objects_processed || 0);
      const kpiFailed = document.getElementById("dmsKpiFailed");
      if (kpiFailed) kpiFailed.textContent = String(dms.total_objects_failed || 0);
      const kpiPoll = document.getElementById("dmsKpiLastPoll");
      if (kpiPoll) {
        kpiPoll.textContent = dms.last_poll_at ? new Date(dms.last_poll_at).toLocaleString("id-ID") : "Belum pernah";
      }
      const dmsBox = document.getElementById("dmsStatusBox");
      if (dmsBox) {
        if (dms.last_error) {
          dmsBox.classList.remove("hidden");
          dmsBox.style.background = "#fef2f2";
          dmsBox.style.border = "1px solid #fecaca";
          dmsBox.style.color = "#991b1b";
          dmsBox.innerHTML = `<strong>⚠️ Peringatan Sinkronisasi Terakhir:</strong> ${escapeHtml(dms.last_error)}`;
        } else {
          dmsBox.classList.add("hidden");
        }
      }
    } catch (err) {
      showToast(err.message || "Gagal memuat Enterprise Hub.", "error");
    }
  }

  document.getElementById("copyMachineIdBtn")?.addEventListener("click", async () => {
    if (!currentMachineId) return;
    await navigator.clipboard.writeText(currentMachineId);
    showToast(`Hardware ID ${currentMachineId} disalin!`, "success");
  });

  document.getElementById("licEnforceToggle")?.addEventListener("change", async (e) => {
    const enforce_strict = Boolean(e.target.checked);
    const res = await apiFetch("/api/admin/license/enforcement", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enforce_strict }),
    });
    showToast(
      res.ok
        ? (enforce_strict ? "Hard Enforcement AKTIF: OCR akan diblokir jika lisensi tidak valid/expired." : "Hard Enforcement dinonaktifkan (mode monitor).")
        : "Gagal mengubah mode enforcement.",
      res.ok ? "success" : "error"
    );
    loadEnterpriseHub();
  });

  document.getElementById("activateLicBtn")?.addEventListener("click", async () => {
    const license_key = (document.getElementById("licKeyInput")?.value || "").trim();
    const res = await apiFetch("/api/admin/license/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ license_key }),
    });
    const d = await res.json();
    if (!res.ok) { showToast(d.detail || "Gagal aktivasi lisensi.", "error"); return; }
    showToast(d.detail || "Lisensi berhasil diaktivasi!", "success");
    document.getElementById("licKeyInput").value = "";
    loadEnterpriseHub();
  });

  function readImapForm() {
    return {
      imap_enabled: Boolean(document.getElementById("imapEnabled")?.checked),
      imap_host: (document.getElementById("imapHost")?.value || "").trim(),
      imap_port: Number(document.getElementById("imapPort")?.value || 993),
      imap_use_ssl: Boolean(document.getElementById("imapSsl")?.checked),
      imap_username: (document.getElementById("imapUser")?.value || "").trim(),
      imap_password: document.getElementById("imapPass")?.value || "",
      imap_folder: (document.getElementById("imapFolder")?.value || "INBOX").trim(),
      imap_poll_seconds: Number(document.getElementById("imapPollSec")?.value || 60),
    };
  }
  document.getElementById("saveImapBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/imap/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readImapForm()) });
    showToast(res.ok ? "Pengaturan IMAP disimpan!" : "Gagal menyimpan IMAP.", res.ok ? "success" : "error");
    loadEnterpriseHub();
  });
  document.getElementById("testImapBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/imap/test", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readImapForm()) });
    const d = await res.json();
    showToast(d.detail || (d.ok ? "Koneksi IMAP sukses" : "Koneksi IMAP gagal"), d.ok ? "success" : "error", 4500);
  });
  document.getElementById("pollImapNowBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/imap/poll-now", { method: "POST" });
    const d = await res.json();
    showToast(d.detail || "Selesai cek email.", d.ok ? "success" : "error", 4500);
    loadEnterpriseHub();
  });

  function readLdapForm() {
    return {
      ldap_enabled: Boolean(document.getElementById("ldapEnabled")?.checked),
      ldap_server_url: (document.getElementById("ldapUrl")?.value || "").trim(),
      ldap_base_dn: (document.getElementById("ldapBaseDn")?.value || "").trim(),
      ldap_user_dn_template: (document.getElementById("ldapBindTpl")?.value || "{username}@corp.local").trim(),
      ldap_default_role: document.getElementById("ldapDefRole")?.value || "operator",
      ldap_default_department: (document.getElementById("ldapDefDept")?.value || "Umum").trim(),
    };
  }
  document.getElementById("saveLdapBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/ldap/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readLdapForm()) });
    showToast(res.ok ? "Pengaturan LDAP/AD disimpan!" : "Gagal menyimpan LDAP.", res.ok ? "success" : "error");
  });
  document.getElementById("testLdapBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/ldap/test", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readLdapForm()) });
    const d = await res.json();
    showToast(d.detail || (d.ok ? "Koneksi LDAP sukses" : "Koneksi LDAP gagal"), d.ok ? "success" : "error", 4500);
  });

  let activeDmsMapClass = "ktp";
  let lastFocusedDmsPropInput = null;
  const DMS_FALLBACK_FIELDS = {
    ktp: ["nik", "nama", "tempat_lahir", "tanggal_lahir", "jenis_kelamin", "alamat", "rt_rw", "kel_desa", "kecamatan", "agama", "status_perkawinan", "pekerjaan"],
    npwp: ["no_npwp", "nama_wajib_pajak", "nik", "alamat", "kpp"],
    kk: ["no_kk", "nama_kepala_keluarga", "alamat", "rt_rw", "desa_kelurahan", "kecamatan", "kabupaten_kota", "provinsi"],
    paspor: ["no_paspor", "nama_lengkap", "kewarganegaraan", "tanggal_lahir", "tempat_lahir", "jenis_kelamin", "tanggal_pengeluaran", "tanggal_habis_berlaku", "kantor_penerbit"],
    invoice: ["invoice_number", "merchant_or_header", "date", "due_date", "subtotal", "tax", "total", "currency"],
    faktur_pajak: ["nomor_faktur", "tanggal_faktur", "nama_pkp", "npwp_pkp", "nama_pembeli", "npwp_pembeli", "dpp", "ppn", "total"],
    stnk: ["nomor_registrasi", "nama_pemilik", "alamat", "merk", "tipe", "tahun_pembuatan", "nomor_rangka", "nomor_mesin", "berlaku_sampai"],
    kontrak: ["nomor_kontrak", "judul_kontrak", "tanggal_kontrak", "pihak_pertama", "pihak_kedua", "nilai_kontrak", "jangka_waktu"],
    "*": ["invoice_number", "merchant_or_header", "total", "date", "nik", "nama", "alamat", "no_npwp", "no_kk", "no_paspor"],
  };

  function getDmsClassList() {
    const catalog = Array.isArray(window.__ocrClassCatalog) && window.__ocrClassCatalog.length
      ? window.__ocrClassCatalog.map((c) => {
          const rawSchema = Array.isArray(c.metadata_schema) && c.metadata_schema.length
            ? c.metadata_schema
            : (Array.isArray(c.fields) ? c.fields : []);
          const fields = rawSchema
            .map((f) => typeof f === "string"
              ? { key: f, label: f.replace(/_/g, " ") }
              : { key: String(f.name || f.key || "").trim(), label: String(f.label || f.name || f.key || "").trim() })
            .filter((f) => f.key);
          return {
            code: c.code,
            name: c.name || c.code.toUpperCase(),
            icon: c.icon || "📄",
            fields,
          };
        })
      : [
          { code: "ktp", name: "KTP / e-KTP", icon: "🪪", fields: DMS_FALLBACK_FIELDS.ktp.map((k) => ({ key: k, label: k.replace(/_/g, " ") })) },
          { code: "npwp", name: "NPWP", icon: "💳", fields: DMS_FALLBACK_FIELDS.npwp.map((k) => ({ key: k, label: k.replace(/_/g, " ") })) },
          { code: "kk", name: "Kartu Keluarga", icon: "👨‍👩‍👧", fields: DMS_FALLBACK_FIELDS.kk.map((k) => ({ key: k, label: k.replace(/_/g, " ") })) },
          { code: "paspor", name: "Paspor", icon: "🛂", fields: DMS_FALLBACK_FIELDS.paspor.map((k) => ({ key: k, label: k.replace(/_/g, " ") })) },
          { code: "invoice", name: "Invoice", icon: "🧾", fields: DMS_FALLBACK_FIELDS.invoice.map((k) => ({ key: k, label: k.replace(/_/g, " ") })) },
        ];
    return [...catalog, { code: "*", name: "Default / Semua Dokumen", icon: "🌐", fields: DMS_FALLBACK_FIELDS["*"].map((k) => ({ key: k, label: k.replace(/_/g, " ") })) }];
  }

  function parseDmsMappingObj() {
    try {
      const parsed = JSON.parse((document.getElementById("dmsFieldMapping")?.value || "{}").trim() || "{}");
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch {
      return {};
    }
  }
  function saveDmsMappingObj(obj, rerenderAll = true) {
    const el = document.getElementById("dmsFieldMapping");
    if (el) el.value = JSON.stringify(obj, null, 2);
    if (rerenderAll) renderDmsMappingTable();
    else renderDmsClassSidebar();
  }
  function populateDmsClassAndFieldDropdowns() {
    const classes = getDmsClassList();
    if (!classes.some((c) => c.code === activeDmsMapClass) && classes.length) {
      activeDmsMapClass = classes[0].code;
    }
    renderDmsMappingTable();
  }

  function renderDmsClassSidebar() {
    const listEl = document.getElementById("dmsMapClassList");
    if (!listEl) return;
    const q = (document.getElementById("dmsMapClassSearch")?.value || "").trim().toLowerCase();
    const mapping = parseDmsMappingObj();
    const classes = getDmsClassList().filter((c) => !q || c.name.toLowerCase().includes(q) || c.code.toLowerCase().includes(q));
    listEl.innerHTML = classes.map((c) => {
      const mappedCount = mapping[c.code] && typeof mapping[c.code] === "object" ? Object.keys(mapping[c.code]).length : 0;
      const isActive = c.code === activeDmsMapClass;
      return `
        <button type="button" class="dms-cls-item" data-cls="${escapeHtml(c.code)}" style="display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;text-align:left;padding:8px 10px;border-radius:8px;border:1px solid ${isActive ? "#3b82f6" : "transparent"};background:${isActive ? "#eff6ff" : "#ffffff"};color:${isActive ? "#1d4ed8" : "#334155"};font-weight:${isActive ? "700" : "500"};font-size:12.5px;cursor:pointer;transition:all .12s;">
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(c.icon)} ${escapeHtml(c.name)}</span>
          <span class="badge" style="font-size:10.5px;min-width:22px;text-align:center;background:${mappedCount > 0 ? "#dcfce7" : "#f1f5f9"};color:${mappedCount > 0 ? "#166534" : "#64748b"};">${mappedCount}</span>
        </button>
      `;
    }).join("") || `<div class="muted" style="padding:12px;font-size:12px;text-align:center;">Tidak ditemukan.</div>`;

    listEl.querySelectorAll(".dms-cls-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeDmsMapClass = btn.getAttribute("data-cls") || "ktp";
        renderDmsMappingTable();
      });
    });
  }

  function renderDmsMappingTable() {
    renderDmsClassSidebar();
    const tbody = document.getElementById("dmsMapTableBody");
    const titleEl = document.getElementById("dmsSelectedClassTitle");
    const subEl = document.getElementById("dmsSelectedClassSub");
    if (!tbody) return;

    const classes = getDmsClassList();
    const clsObj = classes.find((c) => c.code === activeDmsMapClass) || classes[0];
    if (!clsObj) return;
    activeDmsMapClass = clsObj.code;

    const mapping = parseDmsMappingObj();
    const clsMap = (mapping[clsObj.code] && typeof mapping[clsObj.code] === "object") ? mapping[clsObj.code] : {};
    const baseFieldObjs = clsObj.fields.length
      ? clsObj.fields
      : (DMS_FALLBACK_FIELDS[clsObj.code] || DMS_FALLBACK_FIELDS["*"]).map((k) => ({ key: k, label: k.replace(/_/g, " ") }));
    const labelByKey = {};
    baseFieldObjs.forEach((f) => { labelByKey[f.key] = f.label || f.key; });
    const allFields = Array.from(new Set([...baseFieldObjs.map((f) => f.key), ...Object.keys(clsMap)]));
    const mappedCount = Object.keys(clsMap).length;

    if (titleEl) titleEl.textContent = `${clsObj.icon} ${clsObj.name} (${clsObj.code})`;
    if (subEl) subEl.textContent = `${mappedCount} dari ${allFields.length} field metadata OCR dipetakan • Isi angka Property ID DMS pada baris yang diinginkan (kosong = tidak dikirim).`;

    // Populate bottom "+ Tambah" dropdown with all OCR metadata fields from all classes + standard OCR attributes
    const extraSel = document.getElementById("dmsCustomFieldSelect");
    if (extraSel) {
      const seen = new Set(allFields);
      const extraOpts = [];
      const stdMeta = [
        { key: "filename", label: "Nama File Asli" },
        { key: "doc_type", label: "Jenis Dokumen (Class)" },
        { key: "avg_confidence", label: "Skor Akurasi OCR (%)" },
        { key: "full_text", label: "Teks Lengkap OCR" },
      ];
      stdMeta.forEach((m) => { if (!seen.has(m.key)) { seen.add(m.key); extraOpts.push(m); } });
      classes.forEach((c) => {
        (c.fields || []).forEach((f) => {
          if (!seen.has(f.key)) {
            seen.add(f.key);
            extraOpts.push({ key: f.key, label: `${f.label} (${c.name})` });
          }
        });
      });
      extraSel.innerHTML = `<option value="">+ Tambah field lain dari Metadata OCR...</option>`
        + extraOpts.map((o) => `<option value="${escapeHtml(o.key)}">${escapeHtml(o.label)} — ${escapeHtml(o.key)}</option>`).join("")
        + `<option value="__custom__">✏️ Ketik Kode Field Custom...</option>`;
      const customInp = document.getElementById("dmsCustomFieldName");
      if (customInp) { customInp.classList.add("hidden"); customInp.value = ""; }
    }

    tbody.innerHTML = allFields.map((fld) => {
      const val = clsMap[fld] !== undefined ? String(clsMap[fld]) : "";
      const isMapped = val !== "";
      const niceLabel = labelByKey[fld] || fld.replace(/_/g, " ");
      return `
        <tr style="background:${isMapped ? "#f0fdf4" : "#ffffff"};">
          <td>
            <div style="font-weight:600;font-size:12.5px;color:#0f172a;">${escapeHtml(niceLabel)}</div>
            <code style="font-size:11px;color:#64748b;">${escapeHtml(fld)}</code>
          </td>
          <td>
            <input type="text" class="dms-inline-prop-input" data-field="${escapeHtml(fld)}" value="${escapeHtml(val)}" placeholder="Isi Property ID (mis. 1050)" style="width:100%;box-sizing:border-box;height:31px;font-size:12.5px;font-family:var(--font-mono);padding:0 9px;border:1px solid ${isMapped ? "#86efac" : "#cbd5e1"};border-radius:7px;background:#ffffff;" />
          </td>
          <td style="text-align:center;">
            <span class="dms-row-status badge" style="font-size:10.5px;background:${isMapped ? "#dcfce7" : "#f1f5f9"};color:${isMapped ? "#166534" : "#64748b"};">${isMapped ? "✅ Aktif" : "— Skip"}</span>
          </td>
        </tr>
      `;
    }).join("");

    tbody.querySelectorAll(".dms-inline-prop-input").forEach((inp) => {
      inp.addEventListener("focus", () => { lastFocusedDmsPropInput = inp; });
      inp.addEventListener("input", () => {
        const fld = inp.getAttribute("data-field");
        const raw = inp.value.trim();
        const cur = parseDmsMappingObj();
        if (!cur[activeDmsMapClass] || typeof cur[activeDmsMapClass] !== "object") cur[activeDmsMapClass] = {};
        if (raw === "") {
          delete cur[activeDmsMapClass][fld];
          if (Object.keys(cur[activeDmsMapClass]).length === 0) delete cur[activeDmsMapClass];
        } else {
          cur[activeDmsMapClass][fld] = /^\d+$/.test(raw) ? Number(raw) : raw;
        }
        const tr = inp.closest("tr");
        const st = tr?.querySelector(".dms-row-status");
        const mapped = raw !== "";
        if (tr) tr.style.background = mapped ? "#f0fdf4" : "#ffffff";
        inp.style.borderColor = mapped ? "#86efac" : "#cbd5e1";
        if (st) {
          st.textContent = mapped ? "✅ Aktif" : "— Skip";
          st.style.background = mapped ? "#dcfce7" : "#f1f5f9";
          st.style.color = mapped ? "#166534" : "#64748b";
        }
        saveDmsMappingObj(cur, false);
        const cnt = cur[activeDmsMapClass] ? Object.keys(cur[activeDmsMapClass]).length : 0;
        if (subEl) subEl.textContent = `${cnt} dari ${allFields.length} field dipetakan • Isi angka Property ID DMS pada baris yang diinginkan (kosong = tidak dikirim).`;
      });
    });
  }

  document.getElementById("dmsMapClassSearch")?.addEventListener("input", renderDmsClassSidebar);
  document.getElementById("clearDmsClassMapBtn")?.addEventListener("click", () => {
    const cur = parseDmsMappingObj();
    delete cur[activeDmsMapClass];
    saveDmsMappingObj(cur, true);
    showToast(`Mapping untuk ${activeDmsMapClass.toUpperCase()} direset.`, "info", 2500);
  });
  document.getElementById("dmsCustomFieldSelect")?.addEventListener("change", (e) => {
    const customInp = document.getElementById("dmsCustomFieldName");
    if (!customInp) return;
    if (e.target.value === "__custom__") {
      customInp.classList.remove("hidden");
      customInp.focus();
    } else {
      customInp.classList.add("hidden");
      customInp.value = "";
    }
  });
  document.getElementById("addDmsMapRowBtn")?.addEventListener("click", () => {
    const selVal = (document.getElementById("dmsCustomFieldSelect")?.value || "").trim();
    const fld = selVal === "__custom__"
      ? (document.getElementById("dmsCustomFieldName")?.value || "").trim()
      : selVal;
    const rawPid = (document.getElementById("dmsCustomPropId")?.value || "").trim();
    if (!fld || !rawPid) {
      showToast("Pilih field dari Metadata OCR dan isi Property / Field ID DMS terlebih dahulu.", "warn");
      return;
    }
    const cur = parseDmsMappingObj();
    if (!cur[activeDmsMapClass] || typeof cur[activeDmsMapClass] !== "object") cur[activeDmsMapClass] = {};
    cur[activeDmsMapClass][fld] = /^\d+$/.test(rawPid) ? Number(rawPid) : rawPid;
    saveDmsMappingObj(cur, true);
    document.getElementById("dmsCustomFieldName").value = "";
    document.getElementById("dmsCustomPropId").value = "";
  });
  document.getElementById("toggleDmsJsonBtn")?.addEventListener("click", () => {
    const wrap = document.getElementById("dmsJsonEditorWrap");
    if (!wrap) return;
    wrap.classList.toggle("hidden");
    if (wrap.classList.contains("hidden")) renderDmsMappingTable();
  });
  document.getElementById("dmsFieldMapping")?.addEventListener("blur", () => {
    renderDmsMappingTable();
  });
  document.getElementById("toggleDmsPassBtn")?.addEventListener("click", () => {
    const inp = document.getElementById("dmsPass");
    if (!inp) return;
    inp.type = inp.type === "password" ? "text" : "password";
  });
  renderDmsMappingTable();

  function syncDmsStatusModeUi() {
    const mode = (document.getElementById("dmsStatusMode")?.value || "lookup").trim();
    const propGrp = document.getElementById("dmsSearchPropGroup");
    const propLbl = document.getElementById("dmsSearchPropLabel");
    const flowLbl = document.getElementById("dmsStatusFlowLabel");
    const hint = document.getElementById("dmsStatusHint");
    const sVal = document.getElementById("dmsSearchVal");
    const ipVal = document.getElementById("dmsInProgressVal");
    const dVal = document.getElementById("dmsDoneVal");
    const wfGrp = document.getElementById("dmsWfStateDoneGroup");

    if (mode === "workflow_state") {
      if (propGrp) propGrp.style.opacity = "0.55";
      if (propLbl) propLbl.textContent = "Property ID (Otomatis: 39 = Workflow State)";
      if (flowLbl) flowLbl.textContent = "Alur State Workflow DMS (State ID Antrean → State ID Proses [opsional] → State ID Selesai)";
      if (sVal) sVal.placeholder = "State ID Antrean (mis. 101)";
      if (ipVal) ipVal.placeholder = "State ID Proses / Opsional (mis. 102)";
      if (dVal) dVal.placeholder = "State ID Selesai (mis. 103)";
      if (hint) hint.innerHTML = "Mode Workflow State: OCR otomatis mencari objek berdasarkan <strong>Workflow State ID (Property 39)</strong> dan memindahkannya ke State ID Selesai setelah OCR beres.";
      if (wfGrp) wfGrp.classList.add("hidden");
    } else if (mode === "text") {
      if (propGrp) propGrp.style.opacity = "1";
      if (propLbl) propLbl.textContent = "Property / Field ID Status (Teks)";
      if (flowLbl) flowLbl.textContent = "Alur Perubahan Teks Status (Antrean → Sedang Proses [opsional] → Selesai)";
      if (sVal) sVal.placeholder = "Mis. Pending";
      if (ipVal) ipVal.placeholder = "Opsional (mis. Processing)";
      if (dVal) dVal.placeholder = "Mis. Done";
      if (hint) hint.innerHTML = "Mode Teks Biasa: cocok untuk field bertipe Text (DataType 1), mis. <code>Pending</code> → <code>Done</code>.";
      if (wfGrp) wfGrp.classList.remove("hidden");
    } else {
      if (propGrp) propGrp.style.opacity = "1";
      if (propLbl) propLbl.textContent = "Property ID Field Status (Dropdown / Value List)";
      if (flowLbl) flowLbl.textContent = "Alur Perubahan ID Value List (ID Antrean → ID Sedang Proses [opsional] → ID Selesai)";
      if (sVal) sVal.placeholder = "ID Antrean (mis. 2 = Waiting)";
      if (ipVal) ipVal.placeholder = "ID Proses / Opsional (mis. 5 = In Progress)";
      if (dVal) dVal.placeholder = "ID Selesai (mis. 1 = Process is Complete)";
      if (hint) hint.innerHTML = "Mode Dropdown / Value List (DataType 9 Lookup): masukkan angka <strong>ID Item</strong> dari Value List DMS (contoh: <code>2</code> = Waiting, <code>5</code> = In Progress, <code>1</code> = Process is Complete).";
      if (wfGrp) wfGrp.classList.remove("hidden");
    }
  }
  document.getElementById("dmsStatusMode")?.addEventListener("change", syncDmsStatusModeUi);
  syncDmsStatusModeUi();

  function readDmsForm() {
    return {
      dms_enabled: Boolean(document.getElementById("dmsEnabled")?.checked),
      dms_provider: document.getElementById("dmsProvider")?.value || "mfiles_rest",
      dms_base_url: (document.getElementById("dmsBaseUrl")?.value || "").trim(),
      dms_repository_id: (document.getElementById("dmsRepositoryId")?.value || "").trim(),
      dms_username: (document.getElementById("dmsUser")?.value || "").trim(),
      dms_password: document.getElementById("dmsPass")?.value || "",
      dms_engine: document.getElementById("dmsEngine")?.value || "hybrid",
      dms_doc_type: document.getElementById("dmsDocType")?.value || "auto",
      dms_poll_seconds: Number(document.getElementById("dmsPollSec")?.value || 30),
      dms_verify_ssl: Boolean(document.getElementById("dmsVerifySsl")?.checked),
      dms_upload_searchable_pdf: Boolean(document.getElementById("dmsUploadPdf")?.checked),
      dms_status_mode: document.getElementById("dmsStatusMode")?.value || "lookup",
      dms_search_property_id: (document.getElementById("dmsSearchPropId")?.value || "1099").trim(),
      dms_search_value: (document.getElementById("dmsSearchVal")?.value || "").trim(),
      dms_in_progress_value: (document.getElementById("dmsInProgressVal")?.value || "").trim(),
      dms_done_value: (document.getElementById("dmsDoneVal")?.value || "").trim(),
      dms_workflow_state_done_id: (document.getElementById("dmsWfStateDoneId")?.value || "").trim(),
      dms_field_mapping_json: (document.getElementById("dmsFieldMapping")?.value || "{}").trim(),
    };
  }
  // Restore missing section comment header for section 8 handled in HTML
  let cachedDmsDiscovery = null;
  function normMatchKey(s) {
    return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  }
  const DMS_SYNONYM_MAP = {
    keldesa: ["kelurahan", "desa", "kelurahandesa", "keldesa"],
    rtrw: ["rtrw", "rt"],
    tanggallahir: ["tanggallahir", "tgllahir", "dob", "birthdate"],
    tempatlahir: ["tempatlahir", "birthplace"],
    jeniskelamin: ["jeniskelamin", "kelamin", "gender", "sex"],
    statusperkawinan: ["statusperkawinan", "perkawinan", "maritalstatus"],
    kabupatenkota: ["kabupatenkota", "kabupaten", "kota", "city"],
    goldarah: ["goldarah", "golongandarah"],
    namalengkap: ["nama", "namalengkap", "fullname"],
    nama: ["nama", "namalengkap", "fullname"],
    invoicenumber: ["invoicenumber", "noinvoice", "nomorinvoice", "invno"],
    merchantorheader: ["vendorname", "vendor", "supplier", "merchant", "namavendor"],
    total: ["totalamount", "total", "grandtotal", "jumlah"],
    nomorfaktur: ["nomorfaktur", "nofaktur", "nsfp"],
    nonpwp: ["npwp", "nonpwp", "nomornpwp"],
    nokk: ["nokk", "nomorkk", "kartukeluarga"],
    nopaspor: ["nopaspor", "nomorpaspor", "passportno"],
  };

  async function fetchDmsDiscovery(showToastFlag = true) {
    const res = await apiFetch("/api/admin/dms/discover", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readDmsForm()),
    });
    const d = await res.json();
    if (!res.ok || !d.ok) {
      if (showToastFlag) showToast(d.detail || "Gagal memuat schema DMS.", "error", 4500);
      return null;
    }
    cachedDmsDiscovery = d;
    renderDmsDiscoveryStatusPanel(d);
    if (showToastFlag) showToast(d.detail || "Schema DMS berhasil dimuat!", "success", 4000);
    return d;
  }

  function renderDmsDiscoveryStatusPanel(d) {
    const panel = document.getElementById("dmsDiscoverStatusPanel");
    if (!panel) return;
    const vls = d.status_value_lists || [];
    const wfs = d.workflows || [];
    if (!vls.length && !wfs.length) {
      panel.classList.add("hidden");
      return;
    }
    let html = `<div style="font-weight:700;color:#1e3a8a;margin-bottom:6px;">✨ Status &amp; Workflow Terdeteksi dari DMS (Klik untuk pilih otomatis):</div>`;
    vls.forEach((vl) => {
      const itemsHtml = (vl.items || []).map((it) => `
        <span style="display:inline-flex;align-items:center;gap:3px;background:#fff;border:1px solid #cbd5e1;border-radius:7px;padding:3px 7px;margin:2px;font-size:11.5px;">
          <strong>${escapeHtml(String(it.id))}</strong>: ${escapeHtml(it.name)}
          <button type="button" class="btn btn-outline btn-xs dms-set-st" data-slot="search" data-pid="${vl.property_id}" data-val="${it.id}" title="Jadikan Status Antrean" style="padding:1px 5px;font-size:10px;">Antrean</button>
          <button type="button" class="btn btn-outline btn-xs dms-set-st" data-slot="progress" data-pid="${vl.property_id}" data-val="${it.id}" title="Jadikan Status Proses" style="padding:1px 5px;font-size:10px;">Proses</button>
          <button type="button" class="btn btn-outline btn-xs dms-set-st" data-slot="done" data-pid="${vl.property_id}" data-val="${it.id}" title="Jadikan Status Selesai" style="padding:1px 5px;font-size:10px;color:#15803d;">Selesai</button>
        </span>
      `).join("");
      html += `<div style="margin-bottom:6px;"><span class="badge" style="background:#dbeafe;color:#1d4ed8;">Property ID ${vl.property_id}: ${escapeHtml(vl.property_name)}</span><div style="margin-top:4px;">${itemsHtml}</div></div>`;
    });
    wfs.slice(0, 4).forEach((wf) => {
      if (!wf.states || !wf.states.length) return;
      const stHtml = wf.states.map((st) => `
        <span style="display:inline-flex;align-items:center;gap:3px;background:#fff;border:1px solid #cbd5e1;border-radius:7px;padding:3px 7px;margin:2px;font-size:11.5px;">
          <strong>${escapeHtml(String(st.id))}</strong>: ${escapeHtml(st.name)}
          <button type="button" class="btn btn-outline btn-xs dms-set-wf" data-slot="search" data-val="${st.id}" style="padding:1px 5px;font-size:10px;">Antrean</button>
          <button type="button" class="btn btn-outline btn-xs dms-set-wf" data-slot="done" data-val="${st.id}" style="padding:1px 5px;font-size:10px;color:#15803d;">Selesai</button>
        </span>
      `).join("");
      html += `<div style="margin-top:6px;"><span class="badge" style="background:#f3e8ff;color:#6b21a8;">Workflow: ${escapeHtml(wf.name)}</span><div style="margin-top:4px;">${stHtml}</div></div>`;
    });
    panel.innerHTML = html;
    panel.classList.remove("hidden");

    panel.querySelectorAll(".dms-set-st").forEach((b) => {
      b.addEventListener("click", () => {
        const slot = b.getAttribute("data-slot");
        const pid = b.getAttribute("data-pid");
        const val = b.getAttribute("data-val");
        document.getElementById("dmsStatusMode").value = "lookup";
        document.getElementById("dmsSearchPropId").value = pid;
        if (slot === "search") document.getElementById("dmsSearchVal").value = val;
        if (slot === "progress") document.getElementById("dmsInProgressVal").value = val;
        if (slot === "done") document.getElementById("dmsDoneVal").value = val;
        syncDmsStatusModeUi();
        showToast(`Status ${slot.toUpperCase()} diset ke ID ${val} (Property ${pid})!`, "success", 2500);
      });
    });
    panel.querySelectorAll(".dms-set-wf").forEach((b) => {
      b.addEventListener("click", () => {
        const slot = b.getAttribute("data-slot");
        const val = b.getAttribute("data-val");
        document.getElementById("dmsStatusMode").value = "workflow_state";
        if (slot === "search") document.getElementById("dmsSearchVal").value = val;
        if (slot === "done") document.getElementById("dmsDoneVal").value = val;
        syncDmsStatusModeUi();
        showToast(`Workflow State ${slot.toUpperCase()} diset ke State ID ${val}!`, "success", 2500);
      });
    });
  }

  document.getElementById("discoverDmsSchemaBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("discoverDmsSchemaBtn");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Memuat dari DMS..."; }
    try {
      await fetchDmsDiscovery(true);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "🔍 Muat Daftar Status & Property dari DMS"; }
    }
  });

  document.getElementById("autoMapDmsBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("autoMapDmsBtn");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Auto-Mapping..."; }
    try {
      const disc = cachedDmsDiscovery || (await fetchDmsDiscovery(false));
      if (!disc || !disc.properties || !disc.properties.length) {
        showToast("Tidak ada daftar Property dari DMS. Pastikan URL & kredensial DMS benar.", "warn", 4000);
        return;
      }
      const classes = getDmsClassList();
      const clsObj = classes.find((c) => c.code === activeDmsMapClass);
      if (!clsObj) return;
      const baseFields = clsObj.fields.length
        ? clsObj.fields
        : (DMS_FALLBACK_FIELDS[clsObj.code] || DMS_FALLBACK_FIELDS["*"]).map((k) => ({ key: k, label: k.replace(/_/g, " ") }));
      const dmsProps = disc.properties.filter((p) => p.id >= 1000 || p.id === 0);
      const cur = parseDmsMappingObj();
      if (!cur[activeDmsMapClass] || typeof cur[activeDmsMapClass] !== "object") cur[activeDmsMapClass] = {};

      let matched = 0;
      baseFields.forEach((f) => {
        const nk = normMatchKey(f.key);
        const nl = normMatchKey(f.label);
        const candidates = Array.from(new Set([nk, nl, ...(DMS_SYNONYM_MAP[nk] || [])])).filter(Boolean);
        let hit = dmsProps.find((p) => candidates.includes(normMatchKey(p.name)));
        if (!hit) {
          hit = dmsProps.find((p) => {
            const pn = normMatchKey(p.name);
            return pn.length >= 4 && candidates.some((c) => c.length >= 4 && (pn.includes(c) || c.includes(pn)));
          });
        }
        if (hit) {
          cur[activeDmsMapClass][f.key] = hit.id;
          matched++;
        }
      });
      saveDmsMappingObj(cur, true);
      showToast(
        matched > 0
          ? `✨ Auto-Map berhasil! ${matched} field ${clsObj.name} otomatis dipetakan ke Property ID DMS.`
          : `Tidak ditemukan nama Property DMS yang cocok otomatis untuk ${clsObj.name}.`,
        matched > 0 ? "success" : "warn",
        4500
      );
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "✨ Auto-Map 1-Klik dari DMS"; }
    }
  });

  // 1-Click Environment Configuration Migration Snapshot (Dev -> Staging -> Production)
  document.getElementById("exportSnapshotBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("exportSnapshotBtn");
    const box = document.getElementById("snapshotResultBox");
    const snapshot_name = (document.getElementById("snapshotExportName")?.value || "OCR On-Premise Snapshot").trim();
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Mengemas..."; }
    try {
      const res = await apiFetch("/api/admin/config/snapshot/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ snapshot_name }),
      });
      const bundle = await res.json();
      if (!res.ok) { showToast(bundle.detail || "Gagal export snapshot.", "error"); return; }
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${snapshot_name.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      const c = bundle.counts || {};
      const msg = `✅ Snapshot diekspor: ${c.classes || 0} Class, ${c.workflows || 0} Workflow, ${c.templates || 0} Template, ${c.learning_rules || 0} Learning Rules, ${c.vocabulary || 0} Kamus, ${c.settings || 0} Pengaturan DMS/Sistem.`;
      if (box) { box.textContent = msg; box.classList.remove("hidden"); }
      showToast(msg, "success", 5000);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "📦 Export Snapshot (.JSON)"; }
    }
  });

  document.getElementById("importSnapshotBtn")?.addEventListener("click", async () => {
    const inp = document.getElementById("snapshotImportFile");
    const box = document.getElementById("snapshotResultBox");
    const btn = document.getElementById("importSnapshotBtn");
    const file = inp?.files?.[0];
    if (!file) { showToast("Pilih file Snapshot .JSON terlebih dahulu.", "warn"); return; }
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Menerapkan..."; }
    try {
      const bundle = JSON.parse(await file.text());
      const res = await apiFetch("/api/admin/config/snapshot/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bundle }),
      });
      const d = await res.json();
      if (!res.ok) { showToast(d.detail || "Gagal import snapshot.", "error", 5000); return; }
      if (box) { box.textContent = `✅ ${d.detail}`; box.classList.remove("hidden"); }
      showToast(d.detail || "Snapshot berhasil diterapkan!", "success", 5500);
      loadEnterpriseHub();
    } catch (err) {
      showToast(`File Snapshot JSON tidak valid: ${err.message}`, "error");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "📥 Import & Terapkan"; }
    }
  });

  document.getElementById("fillDmsPresetBtn")?.addEventListener("click", () => {
    const preset = {
      ktp: { nik: 1025, nama: 1026, alamat: 1027 },
      npwp: { no_npwp: 1030, nama_wajib_pajak: 1031 },
      kk: { no_kk: 1035, nama_kepala_keluarga: 1036 },
      paspor: { no_paspor: 1040, nama_lengkap: 1041 },
      invoice: { invoice_number: 1050, merchant_or_header: 1051, total: 1052 },
    };
    saveDmsMappingObj(preset);
    showToast("Contoh Field Mapping DMS diisikan. Sesuaikan Property / Field ID dengan Repository DMS Anda.", "info", 4000);
  });
  document.getElementById("saveDmsBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/dms/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readDmsForm()),
    });
    const d = await res.json();
    if (!res.ok) {
      showToast(d.detail || "Gagal menyimpan konfigurasi Konektor DMS.", "error", 4500);
      return;
    }
    showToast("Konfigurasi Enterprise DMS Connector disimpan!", "success");
    loadEnterpriseHub();
  });
  document.getElementById("testDmsBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("testDmsBtn");
    const box = document.getElementById("dmsTestDetailBox");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Menghubungi Server DMS..."; }
    if (box) {
      box.classList.remove("hidden");
      box.style.background = "#f8fafc";
      box.style.border = "1px solid #cbd5e1";
      box.style.color = "#334155";
      box.textContent = "Sedang melakukan autentikasi & memeriksa struktur Repository DMS...";
    }
    try {
      const res = await apiFetch("/api/admin/dms/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readDmsForm()),
      });
      const d = await res.json();
      showToast(d.ok ? "Koneksi DMS berhasil!" : "Koneksi DMS gagal — lihat detail di bawah.", d.ok ? "success" : "error", 4500);
      if (box) {
        if (d.ok) {
          box.style.background = "#f0fdf4";
          box.style.border = "1px solid #86efac";
          box.style.color = "#166534";
          const clsBadges = (d.classes_sample || []).slice(0, 8)
            .map((c) => `<span class="badge" style="background:#dcfce7;color:#166534;margin:2px;">${escapeHtml(String(c.id))}: ${escapeHtml(String(c.name))}</span>`).join(" ");
          const propBadges = (d.properties_sample || []).slice(0, 15)
            .map((p) => `<button type="button" class="badge dms-pick-prop-btn" data-pid="${escapeHtml(String(p.id))}" title="Klik untuk memasukkan ID ${escapeHtml(String(p.id))} ke kolom Property ID" style="background:#e0f2fe;color:#075985;border:1px solid #bae6fd;cursor:pointer;margin:2px;">${escapeHtml(String(p.id))}: ${escapeHtml(String(p.name))}</button>`).join(" ");
          box.innerHTML = `<div><strong>✅ ${escapeHtml(d.detail || "Koneksi DMS berhasil!")}</strong></div>`
            + (clsBadges ? `<div style="margin-top:6px;"><strong>Class Terdeteksi:</strong> ${clsBadges}</div>` : "")
            + (propBadges ? `<div style="margin-top:6px;"><strong>Property ID Terdeteksi (klik untuk pilih):</strong> ${propBadges}</div>` : "");
          box.querySelectorAll(".dms-pick-prop-btn").forEach((b) => {
            b.addEventListener("click", () => {
              const pid = b.getAttribute("data-pid") || "";
              const target = (lastFocusedDmsPropInput && document.body.contains(lastFocusedDmsPropInput))
                ? lastFocusedDmsPropInput
                : document.getElementById("dmsCustomPropId");
              if (target) {
                target.value = pid;
                target.dispatchEvent(new Event("input", { bubbles: true }));
                target.focus();
                showToast(`Property ID ${pid} dimasukkan!`, "info", 2200);
              }
            });
          });
        } else {
          box.style.background = "#fef2f2";
          box.style.border = "1px solid #fecaca";
          box.style.color = "#991b1b";
          box.innerHTML = `<strong>❌ Koneksi Gagal:</strong> ${escapeHtml(d.detail || "Tidak dapat terhubung ke server DMS.")}`;
        }
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "🧪 Tes Koneksi & Cek Repository"; }
    }
  });
  document.getElementById("pollDmsNowBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("pollDmsNowBtn");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Memindai & Memproses..."; }
    try {
      const res = await apiFetch("/api/admin/dms/poll-now", { method: "POST" });
      const d = await res.json();
      showToast(d.detail || "Selesai scan DMS.", d.ok ? "success" : "error", 5000);
      loadEnterpriseHub();
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "🔄 Scan & Proses DMS Sekarang"; }
    }
  });

  document.getElementById("exportClassPackBtn")?.addEventListener("click", async () => {
    const pack_name = (document.getElementById("packExportName")?.value || "Pre-Trained OCR Pack").trim();
    const class_codes = Array.from(document.querySelectorAll(".pack-cls-cb:checked")).map((cb) => cb.value);
    const res = await apiFetch("/api/admin/packs/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pack_name, class_codes }),
    });
    const bundle = await res.json();
    if (!res.ok) { showToast(bundle.detail || "Gagal export pack.", "error"); return; }
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${pack_name.toLowerCase().replace(/[^a-z0-9]+/g, "_")}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    const c = bundle.counts || {};
    showToast(`Pack diekspor: ${c.classes || 0} Class, ${c.learning_rules || 0} Rules, ${c.field_aliases || 0} Aliases, ${c.workflows || 0} Workflows!`, "success", 4500);
  });

  document.getElementById("importClassPackBtn")?.addEventListener("click", async () => {
    const inp = document.getElementById("packImportFileInput");
    const box = document.getElementById("packImportResultBox");
    const file = inp?.files?.[0];
    if (!file) { showToast("Pilih file .JSON Pre-Trained Pack terlebih dahulu.", "warn"); return; }
    try {
      const bundle = JSON.parse(await file.text());
      const res = await apiFetch("/api/admin/packs/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bundle }),
      });
      const d = await res.json();
      if (!res.ok) { showToast(d.detail || "Gagal import pack.", "error"); return; }
      const imp = d.imported || {};
      const msg = `✅ Pack '${d.pack_name}' aktif! Dipasang: ${imp.classes || 0} Class, ${imp.learning_rules || 0} Learning Rules, ${imp.field_aliases || 0} Field Aliases, ${imp.workflows || 0} Workflows + ML dilatih ulang.`;
      if (box) box.textContent = msg;
      showToast(msg, "success", 5000);
      loadEnterpriseHub();
    } catch (err) {
      showToast(`File JSON tidak valid: ${err.message}`, "error");
    }
  });

  // ==================== SMART IDP INTELLIGENCE HANDLERS ====================
  let lastDiscoveredRawText = "";

  // 1. Class & Metadata: Auto-Discover Schema + Live Extraction Test
  document.getElementById("clsAutoDiscoverBtn")?.addEventListener("click", async () => {
    const inp = document.getElementById("clsAutoDiscoverFile");
    const box = document.getElementById("clsAutoDiscoverResult");
    const file = inp?.files?.[0];
    if (!file) { showToast("Pilih 1 file contoh PDF/JPG terlebih dahulu.", "warn"); return; }
    const btn = document.getElementById("clsAutoDiscoverBtn");
    btn.disabled = true;
    btn.textContent = "⏳ Menganalisis dokumen...";
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/admin/classes/auto-discover", { method: "POST", body: fd });
      const d = await res.json();
      if (!res.ok) { showToast(d.detail || "Gagal menganalisis dokumen.", "error"); return; }
      lastDiscoveredRawText = d.raw_text || "";
      if (!selectedClassCode && !document.getElementById("clsName").value.trim()) {
        document.getElementById("clsName").value = d.suggested_name || "";
        document.getElementById("clsCode").value = d.suggested_code || "";
        if (d.suggested_icon) {
          document.getElementById("clsIcon").value = d.suggested_icon;
          if (classFormIconPreview) classFormIconPreview.textContent = d.suggested_icon;
        }
      }
      const curKw = document.getElementById("clsKeywords").value.split(",").map((x) => x.trim()).filter(Boolean);
      const mergedKw = Array.from(new Set([...curKw, ...(d.auto_keywords || [])]));
      document.getElementById("clsKeywords").value = mergedKw.join(", ");
      renderKeywordChips();

      const existingKeys = new Set(editingClassFields.map((f) => f.name));
      (d.metadata_schema || []).forEach((f) => {
        if (!existingKeys.has(f.name)) {
          editingClassFields.push({ ...f, _autoKey: false });
          existingKeys.add(f.name);
        }
      });
      renderClassFieldsEditor();
      if (box) {
        box.classList.remove("hidden");
        box.innerHTML = `✅ <strong>Berhasil mendeteksi ${(d.metadata_schema || []).length} field &amp; ${(d.auto_keywords || []).length} keyword</strong> dari <code>${escapeHtml(d.filename || file.name)}</code>. Silakan cek daftar field di bawah atau klik <strong>Uji Ekstraksi Schema</strong>.`;
      }
      showToast(`Deteksi otomatis selesai: ${(d.metadata_schema || []).length} field ditambahkan!`, "success");
    } finally {
      btn.disabled = false;
      btn.textContent = "✨ Deteksi Otomatis Field & Keyword";
    }
  });

  document.getElementById("clsLiveTestSchemaBtn")?.addEventListener("click", async () => {
    const box = document.getElementById("clsAutoDiscoverResult");
    if (!lastDiscoveredRawText) {
      showToast("Unggah & jalankan 'Deteksi Otomatis' pada 1 file contoh dulu agar ada teks untuk diuji.", "warn");
      return;
    }
    const res = await apiFetch("/api/admin/classes/test-schema", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_text: lastDiscoveredRawText, metadata_schema: editingClassFields }),
    });
    const d = await res.json();
    if (box) {
      box.classList.remove("hidden");
      const rows = Object.entries(d.extracted || {}).map(([k, v]) => `<div><code>${escapeHtml(k)}</code>: <strong>${escapeHtml(v || "— (kosong)")}</strong></div>`).join("");
      const iss = (d.issues || []).length ? `<div style="color:#b91c1c;margin-top:4px;">⚠️ ${d.issues.map(escapeHtml).join(" • ")}</div>` : `<div style="color:#047857;margin-top:4px;">✅ Semua field wajib &amp; regex lolos!</div>`;
      box.innerHTML = `<div style="margin-bottom:4px;"><strong>🧪 Hasil Uji Ekstraksi (${d.filled_count}/${d.total_fields} terisi • ${d.match_rate_pct}%):</strong></div>${rows}${iss}`;
    }
  });

  // 2. Template Layout: Live Test Template Extraction (with Smart Anchor support)
  document.getElementById("testTplExtractBtn")?.addEventListener("click", async () => {
    const box = document.getElementById("tplLiveTestBox");
    const file = tplSampleFile || document.getElementById("tplSampleInput")?.files?.[0];
    if (!file) { showToast("Pilih gambar/PDF contoh di langkah 1 terlebih dahulu.", "warn"); return; }
    if (!tplBoxes.length) { showToast("Tandai minimal 1 kotak field atau isi Anchor Teks dulu.", "warn"); return; }
    const fd = new FormData();
    fd.append("file", file);
    fd.append("fields_schema_json", JSON.stringify(tplBoxes));
    const res = await apiFetch("/api/admin/templates/test-extract", { method: "POST", body: fd });
    const d = await res.json();
    if (!res.ok) { showToast(d.detail || "Gagal uji template.", "error"); return; }
    if (box) {
      box.classList.remove("hidden");
      const winners = (d.ensemble && d.ensemble.field_winners) || {};
      const lines = Object.entries(d.fields || {}).map(([k, v]) => {
        const src = winners[k]?.winner_source || "crop";
        return `<div><code>${escapeHtml(k)}</code>: <strong>${escapeHtml(v || "—")}</strong> <span class="muted">(${escapeHtml(src)})</span></div>`;
      }).join("");
      box.innerHTML = `<strong>🧪 Hasil Uji Template Live:</strong><div style="margin-top:4px;">${lines || "Tidak ada field."}</div>`;
    }
    showToast("Uji Template selesai!", "success");
  });

  // 3. Learning Center: Health, Conflict Detector & Rule Simulator
  async function loadLearningHealth() {
    const badge = document.getElementById("learningConflictBadge");
    const confBox = document.getElementById("learningConflictsBox");
    const grid = document.getElementById("learningClassHealthGrid");
    if (!grid) return;
    try {
      const res = await apiFetch("/api/admin/learning/health");
      const d = await res.json();
      if (badge) {
        badge.className = `badge ${d.conflict_count > 0 || d.drift_alerts > 0 ? "badge-err" : "badge-ok"}`;
        badge.textContent = d.conflict_count > 0
          ? `⚠️ ${d.conflict_count} Konflik Aturan • ${d.drift_alerts} Drift`
          : (d.drift_alerts > 0 ? `⚠️ ${d.drift_alerts} Class Perlu Perhatian` : "✅ Sehat (0 Konflik)");
      }
      if (confBox) {
        if ((d.conflicts || []).length) {
          confBox.classList.remove("hidden");
          confBox.innerHTML = `<strong>⚠️ Konflik Aturan Terdeteksi:</strong> ` + d.conflicts.map((c) =>
            `<code>${escapeHtml(c.doc_type)}.${escapeHtml(c.field_name)}</code> ("${escapeHtml(c.wrong_value)}" → ${c.targets.map((t) => `"${escapeHtml(t)}"`).join(" vs ")})`
          ).join(" | ");
        } else {
          confBox.classList.add("hidden");
        }
      }
      const ch = d.class_health || [];
      grid.innerHTML = ch.length
        ? ch.slice(0, 8).map((c) => {
            const clr = c.status === "drift_warning" ? "#dc2626" : c.status === "watch" ? "#d97706" : "#059669";
            const driftTxt = c.drift === 0 ? "Stabil" : `${c.drift > 0 ? "+" : ""}${c.drift}%`;
            return `<div style="padding:8px 10px;border-radius:8px;border:1px solid #e2e8f0;background:#fff;">
              <div style="display:flex;justify-content:space-between;align-items:center;"><strong style="font-size:12px;">${escapeHtml(c.doc_type.toUpperCase())}</strong><span style="font-size:11px;font-weight:800;color:${clr};">${c.recent_acc}%</span></div>
              <div style="font-size:10.5px;color:#64748b;margin-top:2px;">${c.total_docs} dok • Drift: ${driftTxt} • Edit: ${c.edit_rate_pct}%</div>
            </div>`;
          }).join("")
        : `<span class="muted" style="font-size:11.5px;">Belum ada cukup dokumen untuk analisis drift.</span>`;
    } catch {}
  }

  document.getElementById("runSimLearnBtn")?.addEventListener("click", async () => {
    const val = (document.getElementById("simLearnValInput")?.value || "").trim();
    const outEl = document.getElementById("simLearnOut");
    if (!val) return;
    const res = await apiFetch("/api/admin/learning/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ doc_type: "all", field_name: "", sample_value: val }),
    });
    const d = await res.json();
    if (outEl) {
      outEl.textContent = d.changed
        ? `→ "${d.output}" (${(d.matched_rules || []).length} aturan aktif)`
        : `→ Tidak berubah (0 aturan cocok)`;
    }
  });

  // 4. Vocabulary: Bulk CSV/TXT Import, Auto-Harvest & Fuzzy Match Tester
  document.getElementById("vocabBulkFile")?.addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    document.getElementById("vocabBulkInput").value = await f.text();
  });
  document.getElementById("vocabBulkImportBtn")?.addEventListener("click", async () => {
    const raw_text = (document.getElementById("vocabBulkInput")?.value || "").trim();
    const category = document.getElementById("vocabCategorySelect")?.value || "general";
    if (!raw_text) { showToast("Tempel daftar kata atau pilih file CSV/TXT dulu.", "warn"); return; }
    const res = await apiFetch("/api/admin/vocabulary/bulk-import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_text, category }),
    });
    const d = await res.json();
    showToast(`Import selesai: ${d.inserted || 0} kata baru ditambahkan (${d.skipped || 0} duplikat dilewati).`, "success");
    document.getElementById("vocabBulkInput").value = "";
    loadVocabulary();
  });
  document.getElementById("vocabHarvestBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/vocabulary/harvest", { method: "POST" });
    const d = await res.json();
    showToast(`🌾 Panen otomatis selesai: ${d.inserted || 0} kosakata baru dari ${d.scanned_candidates || 0} entitas terverifikasi!`, "success");
    loadVocabulary();
  });
  document.getElementById("vocabFuzzyTestBtn")?.addEventListener("click", async () => {
    const query = (document.getElementById("vocabFuzzyInput")?.value || "").trim();
    const box = document.getElementById("vocabFuzzyResult");
    if (!query) return;
    const res = await apiFetch("/api/admin/vocabulary/test-fuzzy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
    const d = await res.json();
    if (box) {
      box.innerHTML = (d.matches || []).length
        ? d.matches.map((m) => `<span class="badge badge-ok" style="margin-right:4px;">${escapeHtml(m.word)} (${m.similarity_pct}%)</span>`).join("")
        : `<span class="muted">Tidak ada kecocokan ≥ 55% di kamus lokal.</span>`;
    }
  });

  // ==================== GEMINI VISION AI ENGINE SETTINGS ====================
  async function loadGeminiSettings() {
    try {
      const res = await apiFetch("/api/admin/gemini/config");
      const g = await res.json();
      const cb = document.getElementById("setGeminiEnabled");
      const mdl = document.getElementById("setGeminiModel");
      const mdlCustom = document.getElementById("setGeminiModelCustom");
      const to = document.getElementById("setGeminiTimeout");
      const hint = document.getElementById("geminiKeyHint");
      const badge = document.getElementById("geminiStatusBadge");
      if (cb) cb.checked = Boolean(g.enabled);
      if (mdl && g.model) {
        const hasOpt = Array.from(mdl.options).some((o) => o.value === g.model);
        if (hasOpt) {
          mdl.value = g.model;
          mdlCustom?.classList.add("hidden");
        } else {
          mdl.value = "__custom__";
          if (mdlCustom) { mdlCustom.value = g.model; mdlCustom.classList.remove("hidden"); }
        }
      }
      if (to && g.timeout_seconds) to.value = g.timeout_seconds;
      if (hint) hint.textContent = g.has_api_key ? `(Tersimpan: ${g.api_key_masked})` : "(Belum diisi)";
      if (badge) {
        badge.className = `badge ${g.ready ? "badge-ok" : (g.enabled ? "badge-warn" : "")}`;
        badge.textContent = g.ready
          ? `✨ Aktif (${g.model})`
          : (g.enabled ? "⚠️ Aktif tapi API Key kosong" : "🔒 Nonaktif (Mode 100% Offline)");
      }
    } catch {}
  }

  document.getElementById("setGeminiModel")?.addEventListener("change", (e) => {
    const customInp = document.getElementById("setGeminiModelCustom");
    if (!customInp) return;
    if (e.target.value === "__custom__") {
      customInp.classList.remove("hidden");
      customInp.focus();
    } else {
      customInp.classList.add("hidden");
    }
  });

  function readGeminiForm() {
    const selVal = document.getElementById("setGeminiModel")?.value || "gemini-3.5-flash-lite";
    const customVal = (document.getElementById("setGeminiModelCustom")?.value || "").trim();
    const effModel = selVal === "__custom__" ? (customVal || "gemini-3.5-flash-lite") : selVal;
    return {
      gemini_enabled: Boolean(document.getElementById("setGeminiEnabled")?.checked),
      gemini_api_key: (document.getElementById("setGeminiApiKey")?.value || "").trim(),
      gemini_model: effModel,
      gemini_timeout_seconds: Number(document.getElementById("setGeminiTimeout")?.value || 60),
    };
  }

  document.getElementById("saveGeminiBtn")?.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/gemini/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readGeminiForm()),
    });
    if (res.ok) {
      document.getElementById("setGeminiApiKey").value = "";
      showToast("Pengaturan Gemini Vision AI berhasil disimpan!", "success");
      loadGeminiSettings();
    } else {
      showToast("Gagal menyimpan pengaturan Gemini.", "error");
    }
  });

  document.getElementById("testGeminiConnBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("testGeminiConnBtn");
    btn.disabled = true;
    btn.textContent = "⏳ Menguji...";
    try {
      const res = await apiFetch("/api/admin/gemini/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readGeminiForm()),
      });
      const d = await res.json();
      showToast(d.detail || (d.ok ? "Koneksi Gemini sukses!" : "Koneksi Gemini gagal."), d.ok ? "success" : "error", 5000);
    } finally {
      btn.disabled = false;
      btn.textContent = "🧪 Test Koneksi Gemini";
    }
  });

  document.querySelectorAll(".js-enrich-id-pack").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = "⏳ Memperkaya...";
      try {
        const res = await apiFetch("/api/admin/id-knowledge/enrich", { method: "POST" });
        const d = await res.json();
        if (res.ok) {
          showToast(
            `✨ Paket Indonesia aktif! +${d.templates_added || 0} Template, +${d.learning_rules_added || 0} Learning Rules, +${d.vocabulary_added || 0} Kamus (cakupan ${d.classes_covered || 0} Class).`,
            "success",
            5500
          );
          if (typeof loadTemplates === "function") loadTemplates();
          if (typeof loadLearning === "function") loadLearning();
          if (typeof loadVocabulary === "function") loadVocabulary();
        } else {
          showToast(d.detail || "Gagal memperkaya paket Indonesia.", "error");
        }
      } catch (err) {
        showToast("Gagal memperkaya paket Indonesia: " + err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    });
  });

  // Sidebar collapsible nav groups (default collapsed so sidebar stays compact) & anti-autofill quick menu search
  (function initSidebarMenuUx() {
    const STORAGE_KEY = "ocr_admin_nav_collapsed_v2";
    let collapsed = {};
    try { collapsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}"); } catch {}

    document.querySelectorAll(".cms-nav-section[data-nav-group]").forEach((sec) => {
      const gid = sec.getAttribute("data-nav-group");
      const btn = sec.querySelector(".cms-nav-group-toggle");
      if (!btn) return;
      // Default to collapsed (true) unless user explicitly opened it before
      const isCol = collapsed[gid] !== undefined ? Boolean(collapsed[gid]) : true;
      sec.classList.toggle("group-collapsed", isCol);
      btn.setAttribute("aria-expanded", isCol ? "false" : "true");

      btn.addEventListener("click", () => {
        const nowCol = sec.classList.toggle("group-collapsed");
        btn.setAttribute("aria-expanded", nowCol ? "false" : "true");
        collapsed[gid] = nowCol;
        try { localStorage.setItem(STORAGE_KEY, JSON.stringify(collapsed)); } catch {}
      });
    });

    const searchInp = document.getElementById("sidebarMenuSearch");
    if (searchInp) {
      // Prevent browser password manager autofill ("admin") on load
      searchInp.value = "";
      searchInp.addEventListener("focus", () => { searchInp.removeAttribute("readonly"); });
      searchInp.addEventListener("mousedown", () => { searchInp.removeAttribute("readonly"); });
      setTimeout(() => {
        if (document.activeElement !== searchInp && searchInp.value) searchInp.value = "";
      }, 400);

      searchInp.addEventListener("input", () => {
        const q = searchInp.value.trim().toLowerCase();
        document.querySelectorAll(".cms-nav-section").forEach((sec) => {
          let visibleCount = 0;
          sec.querySelectorAll(".cms-nav-item").forEach((item) => {
            const label = (item.textContent || "").toLowerCase();
            const kw = (item.getAttribute("data-keywords") || "").toLowerCase();
            const match = !q || label.includes(q) || kw.includes(q);
            item.style.display = match ? "" : "none";
            if (match) visibleCount++;
          });
          sec.style.display = visibleCount > 0 ? "" : "none";
          if (q && visibleCount > 0) {
            sec.classList.remove("group-collapsed");
          } else if (!q) {
            const gid = sec.getAttribute("data-nav-group");
            const btn = sec.querySelector(".cms-nav-group-toggle");
            if (btn) {
              const isCol = collapsed[gid] !== undefined ? Boolean(collapsed[gid]) : true;
              sec.classList.toggle("group-collapsed", isCol);
            }
          }
        });
      });
    }
  })();

  bootstrapAdmin();
})();
