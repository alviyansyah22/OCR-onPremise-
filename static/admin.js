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
    webhooks: ["Webhooks & Integrasi", "Kirim JSON hasil OCR secara otomatis ke ERP, Laravel, Odoo, atau n8n."],
    users: ["User & Permission", "Kelola akun Administrator/Operator dan atur izin akses granular per user."],
    settings: ["Pengaturan & Backup", "Atur ukuran file, halaman PDF, retensi storage, serta backup/restore konfigurasi CMS."],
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
          loginOverlay.classList.remove("hidden");
          return;
        }
        const meRes = await apiFetch("/api/auth/me");
        const me = await meRes.json();
        adminUserLabel.textContent = me.actor;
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
      loadSection(activeSection);
    } catch (err) {
      loginError.textContent = err.message;
      loginError.classList.remove("hidden");
    }
  });

  async function doLogout() {
    try { await apiFetch("/api/auth/logout", { method: "POST" }); } catch {}
    localStorage.removeItem(TOKEN_KEY);
    forbiddenOverlay.classList.add("hidden");
    loginOverlay.classList.remove("hidden");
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
    if (sec === "learning") loadLearningRules();
    if (sec === "vocabulary") loadVocabulary();
    if (sec === "history") loadHistory();
    if (sec === "batches") loadBatches();
    if (sec === "webhooks") loadWebhooks();
    if (sec === "users") loadUsers();
    if (sec === "settings") loadSystemSettings();
    if (sec === "apikeys") loadApiKeys();
    if (sec === "audit") loadAuditLogs();
  }

  document.getElementById("cmsNav").addEventListener("click", (e) => {
    const btn = e.target.closest(".cms-nav-item");
    if (btn) switchSection(btn.dataset.section);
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
    if (historySelectAll) {
      historySelectAll.checked = all.length > 0 && checked.length === all.length;
      historySelectAll.indeterminate = checked.length > 0 && checked.length < all.length;
    }
    if (bulkDeleteHistoryBtn) {
      bulkDeleteHistoryBtn.textContent = `🗑️ Hapus Terpilih (${checked.length})`;
      bulkDeleteHistoryBtn.classList.toggle("hidden", checked.length === 0);
    }
    if (bulkExportHistoryBtn) {
      bulkExportHistoryBtn.textContent = `📊 Export Rekap Excel (${checked.length})`;
      bulkExportHistoryBtn.classList.toggle("hidden", checked.length === 0);
    }
  }
  const editModal = document.getElementById("editModal");
  const editModalTitle = document.getElementById("editModalTitle");
  const editModalMeta = document.getElementById("editModalMeta");
  const editFullText = document.getElementById("editFullText");
  const editStructuredJson = document.getElementById("editStructuredJson");
  const editModalPreviewImg = document.getElementById("editModalPreviewImg");
  const editModalNoImg = document.getElementById("editModalNoImg");

  async function loadHistory() {
    const q = encodeURIComponent(historySearch.value.trim());
    const dt = encodeURIComponent(historyDocType.value);
    const res = await apiFetch(`/api/history?q=${q}&doc_type=${dt}&limit=50`);
    const data = await res.json();
    historyTableBody.innerHTML = "";
    if (!data.items || !data.items.length) {
      historyTableBody.innerHTML = `<tr><td colspan="9" class="muted">Belum ada riwayat dokumen.</td></tr>`;
      updateHistoryBulkBtn();
      return;
    }
    data.items.forEach((doc) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td style="text-align:center;"><input type="checkbox" class="history-row-check" value="${escapeHtml(doc.id)}" /></td>
        <td>${formatDate(doc.created_at)}</td>
        <td><strong>${escapeHtml(doc.filename)}</strong></td>
        <td>${formatBytes(doc.file_size_bytes)}</td>
        <td><span class="badge">${escapeHtml(doc.doc_type.toUpperCase())}</span></td>
        <td>${(doc.avg_confidence * 100).toFixed(1)}%</td>
        <td>${doc.is_edited ? `<span class="badge badge-warn">Diedit</span>` : `<span class="badge badge-ok">Asli</span>`}</td>
        <td style="max-width:300px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(doc.snippet || "")}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" data-edit="${doc.id}">Edit / Preview</button>
          <button class="btn btn-danger btn-sm" data-del="${doc.id}">Hapus</button>
        </td>
      `;
      historyTableBody.appendChild(tr);
    });
    updateHistoryBulkBtn();
  }

  document.getElementById("refreshHistoryBtn").addEventListener("click", loadHistory);
  historySearch.addEventListener("keydown", (e) => { if (e.key === "Enter") loadHistory(); });
  historyDocType.addEventListener("change", loadHistory);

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
    const delBtn = e.target.closest("[data-del]");
    if (delBtn && confirm("Hapus dokumen ini dari PostgreSQL?")) {
      await apiFetch(`/api/history/${delBtn.dataset.del}`, { method: "DELETE" });
      showToast("Dokumen dihapus.", "info");
      loadHistory();
    }
  });

  async function openEditModal(docId) {
    editingDocId = docId;
    editModalPreviewImg.classList.add("hidden");
    editModalNoImg.classList.remove("hidden");
    const res = await apiFetch(`/api/history/${docId}`);
    const doc = await res.json();
    editModalTitle.textContent = doc.filename;
    editModalMeta.textContent = `Jenis: ${doc.doc_type.toUpperCase()} • Akurasi: ${(doc.avg_confidence * 100).toFixed(1)}% • User: ${doc.created_by} • ${formatDate(doc.created_at)}`;
    editFullText.value = doc.full_text || "";
    editStructuredJson.value = JSON.stringify(doc.structured_data || {}, null, 2);
    editModal.classList.remove("hidden");

    if (doc.has_preview) {
      const imgRes = await apiFetch(`/api/history/${docId}/preview`);
      if (imgRes.ok) {
        editModalPreviewImg.src = URL.createObjectURL(await imgRes.blob());
        editModalPreviewImg.classList.remove("hidden");
        editModalNoImg.classList.add("hidden");
      }
    }
  }

  document.getElementById("closeEditModal").addEventListener("click", () => editModal.classList.add("hidden"));
  document.getElementById("saveModalBtn").addEventListener("click", async () => {
    if (!editingDocId) return;
    let parsedStruct;
    try { parsedStruct = JSON.parse(editStructuredJson.value || "{}"); } catch {
      showToast("Format JSON Data Terstruktur tidak valid.", "error");
      return;
    }
    const res = await apiFetch(`/api/history/${editingDocId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_text: editFullText.value, structured_data: parsedStruct }),
    });
    if (res.ok) {
      const d = await res.json();
      showToast(
        d.captured_learning_count
          ? `Tersimpan! ${d.captured_learning_count} aturan baru masuk ke Learning Center.`
          : "Perubahan disimpan ke PostgreSQL!",
        "success"
      );
      loadHistory();
    }
  });
  document.getElementById("modalExpTxt").addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/txt`, `${editModalTitle.textContent}.txt`));
  document.getElementById("modalExpJson").addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/json`, `${editModalTitle.textContent}.json`));
  document.getElementById("modalExpXlsx").addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/xlsx`, `${editModalTitle.textContent}.xlsx`));
  document.getElementById("modalExpPdf")?.addEventListener("click", () => editingDocId && downloadAuthBlob(`/api/history/${editingDocId}/export/pdf`, `${editModalTitle.textContent}_searchable.pdf`));

  // ==================== 3. LEARNING CENTER ====================
  const learningStatusFilter = document.getElementById("learningStatusFilter");
  const learningTableBody = document.getElementById("learningTableBody");
  const learningPreviewModal = document.getElementById("learningPreviewModal");

  async function loadLearningRules() {
    const st = encodeURIComponent(learningStatusFilter.value || "all");
    const res = await apiFetch(`/api/learning?status=${st}`);
    const data = await res.json();
    learningRulesCache = data.items || [];
    learningTableBody.innerHTML = "";
    if (!learningRulesCache.length) {
      learningTableBody.innerHTML = `<tr><td colspan="7" class="muted">Belum ada aturan learning.</td></tr>`;
      return;
    }
    learningRulesCache.forEach((r) => {
      const tr = document.createElement("tr");
      const badgeCls = r.status === "approved" ? "badge-ok" : r.status === "pending" ? "badge-warn" : "badge-err";
      const actions = [`<button class="btn btn-outline btn-sm" data-learn-preview="${r.id}">Preview</button>`];
      if (r.status !== "approved") actions.push(`<button class="btn btn-success btn-sm" data-learn-approve="${r.id}">Setujui</button>`);
      if (r.status !== "rejected") actions.push(`<button class="btn btn-outline btn-sm" data-learn-reject="${r.id}">Tolak</button>`);
      actions.push(`<button class="btn btn-danger btn-sm" data-learn-del="${r.id}">Hapus</button>`);
      tr.innerHTML = `
        <td><span class="badge ${badgeCls}">${escapeHtml(r.status.toUpperCase())}</span></td>
        <td><code>${escapeHtml(r.doc_type)}</code> / <code>${escapeHtml(r.field_name)}</code></td>
        <td>${escapeHtml(r.raw_value)}</td>
        <td><strong>${escapeHtml(r.corrected_value)}</strong></td>
        <td><strong>${r.hit_count}</strong>${r.last_applied_at ? `<br/><span class="muted" style="font-size:11px;">${formatDate(r.last_applied_at)}</span>` : ""}</td>
        <td>${escapeHtml(r.created_by)}</td>
        <td style="white-space:nowrap;">${actions.join(" ")}</td>
      `;
      learningTableBody.appendChild(tr);
    });
  }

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

  async function loadTemplates() {
    const res = await apiFetch("/api/templates");
    const data = await res.json();
    templatesTableBody.innerHTML = "";
    if (!data.items || !data.items.length) {
      templatesTableBody.innerHTML = `<tr><td colspan="5" class="muted">Belum ada template tersimpan.</td></tr>`;
      return;
    }
    data.items.forEach((t) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(t.name)}</strong></td>
        <td><code>${escapeHtml((t.match_keywords || []).join(", ") || "—")}</code></td>
        <td>${(t.fields_schema || []).length} field</td>
        <td>${formatDate(t.created_at)}</td>
        <td><button class="btn btn-danger btn-sm" data-tpl-del="${t.id}">Hapus</button></td>
      `;
      templatesTableBody.appendChild(tr);
    });
  }
  templatesTableBody.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-tpl-del]");
    if (btn && confirm("Hapus template layout ini?")) {
      await apiFetch(`/api/templates/${btn.dataset.tplDel}`, { method: "DELETE" });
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
        ${b.preview_text ? `<div class="tpl-preview-read">${escapeHtml(b.preview_text)}</div>` : ""}
      `;
      tplFieldsList.appendChild(card);
    });
  }
  tplFieldsList.addEventListener("input", (e) => { if (e.target.dataset.boxName !== undefined) { tplBoxes[Number(e.target.dataset.boxName)].name = e.target.value; redrawTplCanvas(); } });
  tplFieldsList.addEventListener("change", (e) => { if (e.target.dataset.boxType !== undefined) tplBoxes[Number(e.target.dataset.boxType)].field_type = e.target.value; });
  tplFieldsList.addEventListener("click", (e) => { const btn = e.target.closest("[data-box-del]"); if (btn) { tplBoxes.splice(Number(btn.dataset.boxDel), 1); renderTplFieldsList(); redrawTplCanvas(); } });
  document.getElementById("undoTplBoxBtn").addEventListener("click", () => { tplBoxes.pop(); renderTplFieldsList(); redrawTplCanvas(); });
  document.getElementById("clearTplBoxesBtn").addEventListener("click", () => { tplBoxes = []; renderTplFieldsList(); redrawTplCanvas(); });
  document.getElementById("saveTplBtn").addEventListener("click", async () => {
    const name = tplNameInput.value.trim();
    const keywords = tplKeywordsInput.value.split(",").map((s) => s.trim()).filter(Boolean);
    if (!name || !tplBoxes.length) { showToast("Isi nama template dan tandai minimal 1 kotak field.", "error"); return; }
    const res = await apiFetch("/api/templates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, doc_type: "custom", match_keywords: keywords, fields_schema: tplBoxes }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.detail || "Gagal menyimpan template.", "error"); return; }
    showToast(`Template '${data.name}' tersimpan!`, "success");
    tplNameInput.value = ""; tplKeywordsInput.value = ""; tplBoxes = [];
    renderTplFieldsList(); redrawTplCanvas(); loadTemplates();
  });

  // ==================== 5. MANAJEMEN USER & PERMISSIONS ====================
  const usersTableBody = document.getElementById("usersTableBody");
  const permModal = document.getElementById("permModal");
  const permModalTitle = document.getElementById("permModalTitle");
  const permModalMeta = document.getElementById("permModalMeta");
  const permRoleSelect = document.getElementById("permRoleSelect");
  let usersCache = [];
  let editingPermUserId = null;

  const PRESET_OPERATOR = {
    can_ocr_single: true, can_ocr_batch: true, can_edit_result: true, can_export: true, can_use_hybrid: true,
    can_view_history: false, can_approve_learning: false, can_manage_templates: false,
    can_manage_users: false, can_manage_settings: false, can_manage_api_keys: false, can_view_audit: false,
  };
  const PRESET_ADMIN = {
    can_ocr_single: true, can_ocr_batch: true, can_edit_result: true, can_export: true, can_use_hybrid: true,
    can_view_history: true, can_approve_learning: true, can_manage_templates: true,
    can_manage_users: true, can_manage_settings: true, can_manage_api_keys: true, can_view_audit: true,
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

  async function loadUsers() {
    const res = await apiFetch("/api/admin/users");
    const data = await res.json();
    usersCache = data.items || [];
    usersTableBody.innerHTML = "";
    usersCache.forEach((u) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${u.id}</td>
        <td><strong>${escapeHtml(u.username)}</strong></td>
        <td>${escapeHtml(u.full_name || "—")}</td>
        <td><span class="badge ${u.role === "admin" ? "badge-warn" : ""}">${escapeHtml(u.role.toUpperCase())}</span></td>
        <td style="font-size:12px;">${escapeHtml(summarizePermissions(u.permissions))}</td>
        <td>${u.is_active ? `<span class="badge badge-ok">Aktif</span>` : `<span class="badge badge-err">Nonaktif</span>`}</td>
        <td>${u.last_login_at ? formatDate(u.last_login_at) : "—"}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-primary btn-sm" data-user-perm="${u.id}">Permission</button>
          <button class="btn btn-outline btn-sm" data-user-toggle="${u.id}" data-active="${u.is_active}">${u.is_active ? "Nonaktifkan" : "Aktifkan"}</button>
          <button class="btn btn-danger btn-sm" data-user-del="${u.id}">Hapus</button>
        </td>
      `;
      usersTableBody.appendChild(tr);
    });
  }

  function openPermModal(userId) {
    const u = usersCache.find((x) => String(x.id) === String(userId));
    if (!u) return;
    editingPermUserId = u.id;
    permModalTitle.textContent = `Atur Permission — ${u.username}`;
    permModalMeta.textContent = `${u.full_name || u.username} • Role saat ini: ${u.role.toUpperCase()}`;
    permRoleSelect.value = u.role;
    setPermCheckboxes(u.permissions || (u.role === "admin" ? PRESET_ADMIN : PRESET_OPERATOR));
    permModal.classList.remove("hidden");
  }

  document.getElementById("closePermModal").addEventListener("click", () => permModal.classList.add("hidden"));
  document.getElementById("presetOperatorBtn").addEventListener("click", () => {
    permRoleSelect.value = "operator";
    setPermCheckboxes(PRESET_OPERATOR);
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
    const res = await apiFetch(`/api/admin/users/${editingPermUserId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: permRoleSelect.value, permissions: perms }),
    });
    if (res.ok) {
      permModal.classList.add("hidden");
      showToast("Permission user berhasil disimpan!", "success");
      loadUsers();
    } else {
      const err = await res.json();
      showToast(err.detail || "Gagal menyimpan permission.", "error");
    }
  });

  document.getElementById("createUserBtn").addEventListener("click", async () => {
    const username = document.getElementById("newUserUsername").value.trim();
    const full_name = document.getElementById("newUserFullName").value.trim();
    const password = document.getElementById("newUserPassword").value;
    const role = document.getElementById("newUserRole").value;
    if (!username || password.length < 6) { showToast("Username wajib & password minimal 6 karakter.", "error"); return; }
    const res = await apiFetch("/api/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, full_name, password, role }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.detail || "Gagal membuat user.", "error"); return; }
    document.getElementById("newUserUsername").value = "";
    document.getElementById("newUserFullName").value = "";
    document.getElementById("newUserPassword").value = "";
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
  const verifyTableBody = document.getElementById("verifyTableBody");
  const verifySelectAll = document.getElementById("verifySelectAll");
  const bulkDeleteVerifyBtn = document.getElementById("bulkDeleteVerifyBtn");
  const bulkExportVerifyBtn = document.getElementById("bulkExportVerifyBtn");

  function updateVerifyBulkBtn() {
    const checked = verifyTableBody.querySelectorAll(".verify-row-check:checked");
    const all = verifyTableBody.querySelectorAll(".verify-row-check");
    if (verifySelectAll) {
      verifySelectAll.checked = all.length > 0 && checked.length === all.length;
      verifySelectAll.indeterminate = checked.length > 0 && checked.length < all.length;
    }
    if (bulkDeleteVerifyBtn) {
      bulkDeleteVerifyBtn.textContent = `🗑️ Hapus Terpilih (${checked.length})`;
      bulkDeleteVerifyBtn.classList.toggle("hidden", checked.length === 0);
    }
    if (bulkExportVerifyBtn) {
      bulkExportVerifyBtn.textContent = `📊 Export Rekap Excel (${checked.length})`;
      bulkExportVerifyBtn.classList.toggle("hidden", checked.length === 0);
    }
  }

  async function loadVerificationQueue() {
    const st = encodeURIComponent(verifyStatusFilter.value || "needs_review");
    const res = await apiFetch(`/api/admin/verification?status=${st}`);
    const data = await res.json();
    verifyTableBody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      verifyTableBody.innerHTML = `<tr><td colspan="8" class="muted">Tidak ada dokumen pada status ini.</td></tr>`;
      updateVerifyBulkBtn();
      return;
    }
    items.forEach((doc) => {
      const tr = document.createElement("tr");
      const issues = (doc.validation_issues || []).map((x) => `• ${escapeHtml(x)}`).join("<br/>") || "—";
      const stCls = doc.verification_status === "approved" ? "badge-ok" : doc.verification_status === "needs_review" ? "badge-warn" : "badge-err";
      tr.innerHTML = `
        <td style="text-align:center;"><input type="checkbox" class="verify-row-check" value="${escapeHtml(doc.id)}" /></td>
        <td>${formatDate(doc.created_at)}</td>
        <td><strong>${escapeHtml(doc.filename)}</strong></td>
        <td><span class="badge">${escapeHtml(doc.doc_type.toUpperCase())}</span></td>
        <td>${(doc.avg_confidence * 100).toFixed(1)}%</td>
        <td><span class="badge ${stCls}">${escapeHtml(doc.verification_status)}</span></td>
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
  document.getElementById("refreshVerifyBtn").addEventListener("click", loadVerificationQueue);
  verifyStatusFilter.addEventListener("change", loadVerificationQueue);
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
    if (ed) { openEditModal(ed.dataset.verEdit); return; }
    const app = e.target.closest("[data-ver-app]");
    if (app) {
      await apiFetch(`/api/admin/verification/${app.dataset.verApp}/approve`, { method: "POST" });
      showToast("Dokumen terverifikasi & disetujui!", "success");
      loadVerificationQueue();
      return;
    }
    const rej = e.target.closest("[data-ver-rej]");
    if (rej) {
      await apiFetch(`/api/admin/verification/${rej.dataset.verRej}/reject`, { method: "POST" });
      showToast("Dokumen ditolak.", "info");
      loadVerificationQueue();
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
  let classesCache = [];
  let editingClassFields = [];
  let selectedClassCode = null;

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
    editingClassFields.forEach((f, idx) => {
      const card = document.createElement("div");
      card.className = "meta-field-card";
      const fType = f.field_type || f.type || "text";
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
            <span class="meta-col-label">Kode Field (Key)</span>
            <input type="text" class="meta-input meta-mono" placeholder="misal: no_npwp" value="${escapeHtml(f.name || "")}" data-cf="name" data-idx="${idx}" />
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
          <input type="text" class="meta-regex-input" placeholder="Kosongkan jika bebas, atau klik preset di kanan →" value="${escapeHtml(f.regex || "")}" data-cf="regex" data-idx="${idx}" />
          <div class="meta-preset-group">
            <button type="button" class="meta-preset-pill" data-cf-preset="^\\d{16}$" data-idx="${idx}">16 Digit</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^\\d{2}\\.\\d{3}\\.\\d{3}\\.\\d-\\d{3}\\.\\d{3}$" data-idx="${idx}">NPWP</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^\\d{2}[-/]\\d{2}[-/]\\d{4}$" data-idx="${idx}">Tanggal</button>
            <button type="button" class="meta-preset-pill" data-cf-preset="^[\\d.,]+$" data-idx="${idx}">Angka</button>
            ${f.regex ? `<button type="button" class="meta-preset-pill" data-cf-preset="" data-idx="${idx}" style="color:#dc2626;border-color:#fecaca;">Bersihkan</button>` : ""}
          </div>
        </div>
      `;
      classFieldsContainer.appendChild(card);
    });
  }

  classFieldsContainer.addEventListener("input", (e) => {
    const k = e.target.dataset.cf;
    const idx = Number(e.target.dataset.idx);
    if (!k || k === "required" || Number.isNaN(idx)) return;
    editingClassFields[idx][k] = e.target.value;
    // Auto-fill key when typing Label on a brand new empty-key field
    if (k === "label" && editingClassFields[idx]._autoKey) {
      const slug = slugifyFieldKey(e.target.value);
      editingClassFields[idx].name = slug;
      const keyInput = classFieldsContainer.querySelector(`input[data-cf="name"][data-idx="${idx}"]`);
      if (keyInput) keyInput.value = slug;
    }
    if (k === "name") {
      editingClassFields[idx]._autoKey = false;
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
    editingClassFields = [];
    renderKeywordChips();
    renderClassFieldsEditor();
    renderClassesCardList();
  }
  document.getElementById("resetClassFormBtn").addEventListener("click", resetClassForm);
  document.getElementById("cancelClassEditBtn")?.addEventListener("click", resetClassForm);

  function renderClassesCardList() {
    if (!classesCardList) return;
    classesCardList.innerHTML = "";
    classesCache.forEach((c) => {
      const isSelected = c.code === selectedClassCode;
      const retLabel =
        c.retention_days === null || c.retention_days === undefined
          ? "Retensi Global"
          : c.retention_days === 0
            ? "Selamanya"
            : `${c.retention_days} hari`;
      const fieldCount = (c.metadata_schema || []).length;
      const card = document.createElement("div");
      card.className = `meta-class-card${isSelected ? " is-selected" : ""}`;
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
        is_active: true,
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
  async function loadBatches() {
    const res = await apiFetch("/api/batches?limit=50");
    const data = await res.json();
    batchesTableBody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      batchesTableBody.innerHTML = `<tr><td colspan="8" class="muted">Belum ada riwayat batch upload.</td></tr>`;
      return;
    }
    items.forEach((b) => {
      const tr = document.createElement("tr");
      const cls = b.status === "completed" ? "badge-ok" : b.status === "failed" ? "badge-err" : "badge-warn";
      tr.innerHTML = `
        <td>${formatDate(b.created_at)}</td>
        <td><strong>${escapeHtml(b.name)}</strong></td>
        <td><span class="badge">${escapeHtml(b.doc_type.toUpperCase())}</span></td>
        <td>${b.completed_files} / ${b.total_files}</td>
        <td>${b.failed_files}</td>
        <td><span class="badge ${cls}">${escapeHtml(b.status)}</span></td>
        <td>${escapeHtml(b.created_by)}</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" data-batch-xlsx="${b.id}">.XLSX</button>
          <button class="btn btn-outline btn-sm" data-batch-json="${b.id}">.JSON</button>
        </td>
      `;
      batchesTableBody.appendChild(tr);
    });
  }
  document.getElementById("refreshBatchesBtn").addEventListener("click", loadBatches);
  batchesTableBody.addEventListener("click", (e) => {
    const x = e.target.closest("[data-batch-xlsx]");
    if (x) { downloadAuthBlob(`/api/batches/${x.dataset.batchXlsx}/export/xlsx`, `batch_${x.dataset.batchXlsx.slice(0, 8)}.xlsx`); return; }
    const j = e.target.closest("[data-batch-json]");
    if (j) downloadAuthBlob(`/api/batches/${j.dataset.batchJson}/export/json`, `batch_${j.dataset.batchJson.slice(0, 8)}.json`);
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
  async function loadAuditLogs() {
    const res = await apiFetch("/api/audit-logs?limit=120");
    const data = await res.json();
    auditTableBody.innerHTML = "";
    (data.items || []).forEach((log) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${formatDate(log.created_at)}</td>
        <td><strong>${escapeHtml(log.actor)}</strong></td>
        <td><span class="badge">${escapeHtml(log.auth_method)}</span></td>
        <td><code>${escapeHtml(log.action)}</code></td>
        <td>${escapeHtml(log.resource_type)} ${log.resource_id ? "#" + escapeHtml(log.resource_id.slice(0, 8)) : ""}</td>
        <td>${escapeHtml(log.ip_address)}</td>
        <td><code>${escapeHtml(JSON.stringify(log.details || {}))}</code></td>
      `;
      auditTableBody.appendChild(tr);
    });
  }
  document.getElementById("refreshAuditBtn").addEventListener("click", loadAuditLogs);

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
    const icoMap = { ocr: "📤", validate: "🔍", approval: "✅", export: "📦", custom: "⚙️" };
    wfFlowPreview.innerHTML = editingWorkflowSteps
      .map((st, idx) => {
        const ico = icoMap[st.type] || "⚙️";
        const roleTag = st.role === "admin" ? " [Admin]" : "";
        return `<span style="display:inline-flex;align-items:center;gap:5px;padding:6px 11px;border-radius:999px;font-size:12px;font-weight:700;background:#fff;border:1.5px solid #818cf8;color:#312e81;box-shadow:0 1px 2px rgba(79,70,229,0.08);">${ico} ${idx + 1}. ${escapeHtml(st.label || "Tahap")}${roleTag}</span>`;
      })
      .join(`<span style="color:#6366f1;font-weight:800;">→</span>`);
  }

  function renderWorkflowStepsEditor() {
    if (!wfStepsContainer) return;
    wfStepsContainer.innerHTML = "";
    editingWorkflowSteps.forEach((st, idx) => {
      const row = document.createElement("div");
      row.style.cssText = "display:grid;grid-template-columns:34px 1.6fr 1fr 110px auto;gap:8px;align-items:center;padding:8px 10px;border:1px solid var(--border);border-radius:10px;background:#f8fafc;";
      row.innerHTML = `
        <span style="font-weight:800;color:#4f46e5;text-align:center;">#${idx + 1}</span>
        <input type="text" class="wf-st-label" value="${escapeHtml(st.label || "")}" placeholder="Nama tahap (mis. Cek Pajak)" style="padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:13px;background:#fff;" />
        <select class="wf-st-type input-select" style="padding:6px 8px;font-size:12.5px;">
          <option value="ocr" ${st.type === "ocr" ? "selected" : ""}>📤 Scan &amp; OCR</option>
          <option value="validate" ${st.type === "validate" ? "selected" : ""}>🔍 Validasi Data</option>
          <option value="approval" ${st.type === "approval" ? "selected" : ""}>✅ Approval / Finalisasi</option>
          <option value="export" ${st.type === "export" ? "selected" : ""}>📦 Siap Export</option>
          <option value="custom" ${st.type === "custom" ? "selected" : ""}>⚙️ Tahap Kustom</option>
        </select>
        <select class="wf-st-role input-select" style="padding:6px 8px;font-size:12.5px;">
          <option value="operator" ${st.role !== "admin" ? "selected" : ""}>Operator</option>
          <option value="admin" ${st.role === "admin" ? "selected" : ""}>Admin</option>
        </select>
        <div style="display:flex;gap:4px;">
          <button type="button" class="btn btn-outline btn-sm wf-up" title="Naik" ${idx === 0 ? "disabled" : ""}>↑</button>
          <button type="button" class="btn btn-outline btn-sm wf-dn" title="Turun" ${idx === editingWorkflowSteps.length - 1 ? "disabled" : ""}>↓</button>
          <button type="button" class="btn btn-danger btn-sm wf-rm" title="Hapus">✕</button>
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
    renderWorkflowClassChips();
    renderWorkflowTokenAndFieldChips();
    renderWorkflowStepsEditor();
    renderWorkflowCardsList();
  }

  function renderWorkflowCardsList() {
    if (!workflowsCardList) return;
    workflowsCardList.innerHTML = "";
    workflowsCache.forEach((wf) => {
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

  bootstrapAdmin();
})();
