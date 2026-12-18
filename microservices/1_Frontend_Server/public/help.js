/**
 * Pusat Bantuan Interaktif (Help Center) — 100% Offline, Role-Aware
 * Bekerja otomatis di Portal User (/user) & Admin CMS (/admin).
 * Pintasan keyboard: tekan F1 untuk membuka, Esc untuk menutup.
 */
(() => {
  if (window.__OCR_HELP_INITIALIZED__) return;
  window.__OCR_HELP_INITIALIZED__ = true;

  const isAdminPage = window.location.pathname.startsWith("/admin");

  const HELP_CSS = `
    .ocr-help-overlay {
      position: fixed; inset: 0; z-index: 9990;
      background: rgba(15, 23, 42, 0.62);
      backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
      display: none; align-items: center; justify-content: center;
      padding: 20px;
      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
    }
    .ocr-help-overlay.open { display: flex; }
    .ocr-help-modal {
      width: 100%; max-width: 980px; max-height: 90vh;
      background: #ffffff; border-radius: 18px;
      box-shadow: 0 28px 64px -16px rgba(15, 23, 42, 0.35);
      border: 1px solid #e2e8f0;
      display: flex; flex-direction: column; overflow: hidden;
    }
    .ocr-help-head {
      background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 100%);
      color: #f8fafc; padding: 18px 24px;
      display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;
    }
    .ocr-help-head h2 { margin: 0; font-size: 18px; font-weight: 800; letter-spacing: -0.01em; color: #fff; }
    .ocr-help-head p { margin: 3px 0 0; font-size: 12.5px; color: #94a3b8; }
    .ocr-help-close {
      border: 1px solid rgba(148,163,184,0.35); background: rgba(255,255,255,0.08);
      color: #fff; border-radius: 9px; padding: 6px 12px; cursor: pointer;
      font-weight: 700; font-size: 12.5px; font-family: inherit;
    }
    .ocr-help-close:hover { background: rgba(255,255,255,0.18); }

    .ocr-help-bar {
      padding: 14px 24px; background: #f8fafc; border-bottom: 1px solid #e2e8f0;
      display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    }
    .ocr-help-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
    .ocr-help-tab {
      border: 1px solid #cbd5e1; background: #fff; color: #475569;
      padding: 7px 13px; border-radius: 9px; font-size: 12.5px; font-weight: 700;
      cursor: pointer; font-family: inherit; transition: 0.15s;
    }
    .ocr-help-tab:hover { border-color: #6366f1; color: #312e81; }
    .ocr-help-tab.active { background: #4f46e5; border-color: #4f46e5; color: #fff; }

    .ocr-help-search {
      flex: 1; min-width: 220px; max-width: 310px; height: 35px;
      padding: 0 12px; border-radius: 9px; border: 1.5px solid #cbd5e1;
      font-size: 13px; font-family: inherit; color: #0f172a; outline: none;
    }
    .ocr-help-search:focus { border-color: #4f46e5; box-shadow: 0 0 0 3px rgba(79,70,229,0.12); }

    .ocr-help-body {
      padding: 20px 24px 26px; overflow-y: auto; flex: 1; background: #ffffff;
    }
    .ocr-help-panel { display: none; }
    .ocr-help-panel.active { display: block; }

    .ocr-help-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(275px, 1fr)); gap: 12px;
      margin-bottom: 16px;
    }
    .ocr-help-card {
      border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px 16px;
      background: #f8fafc; transition: border-color 0.15s;
    }
    .ocr-help-card:hover { border-color: #a5b4fc; }
    .ocr-help-card h4 {
      margin: 0 0 6px; font-size: 13.5px; font-weight: 800; color: #0f172a;
      display: flex; align-items: center; gap: 7px;
    }
    .ocr-help-card p, .ocr-help-card li {
      margin: 0; font-size: 12.5px; color: #334155; line-height: 1.55;
    }
    .ocr-help-card ul { margin: 6px 0 0; padding-left: 17px; }
    .ocr-help-card li { margin-bottom: 4px; }
    .ocr-help-sec-title {
      margin: 18px 0 10px; font-size: 14px; font-weight: 800; color: #1e1b4b;
      display: flex; align-items: center; gap: 8px;
    }
    .ocr-help-sec-title:first-child { margin-top: 0; }
    .ocr-help-pill {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 11px; font-weight: 700; background: #eef2ff; color: #3730a3;
    }
    .ocr-help-faq {
      border: 1px solid #e2e8f0; border-radius: 11px; margin-bottom: 9px; overflow: hidden;
    }
    .ocr-help-faq summary {
      padding: 12px 15px; font-size: 13px; font-weight: 700; color: #0f172a;
      cursor: pointer; background: #f8fafc; list-style: none;
    }
    .ocr-help-faq summary::-webkit-details-marker { display: none; }
    .ocr-help-faq summary::before { content: "▸ "; color: #4f46e5; font-weight: 900; }
    .ocr-help-faq[open] summary::before { content: "▾ "; }
    .ocr-help-faq .faq-ans {
      padding: 11px 15px 13px; font-size: 12.5px; color: #334155; line-height: 1.6;
      border-top: 1px solid #e2e8f0; background: #fff;
    }
    .ocr-help-diag-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 14px;
    }
    .ocr-help-diag-card {
      border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; background: #f8fafc;
      cursor: pointer; transition: transform 0.15s, box-shadow 0.15s;
    }
    .ocr-help-diag-card:hover { transform: translateY(-2px); box-shadow: 0 10px 24px rgba(15,23,42,0.10); }
    .ocr-help-diag-card img { width: 100%; height: auto; display: block; border-bottom: 1px solid #e2e8f0; }
    .ocr-help-diag-cap { padding: 10px 13px; display: flex; justify-content: space-between; align-items: center; gap: 8px; }
    .ocr-help-diag-cap strong { font-size: 12.5px; color: #0f172a; }
    .ocr-help-diag-cap span { font-size: 11px; color: #4f46e5; font-weight: 700; }

    .ocr-help-foot {
      padding: 11px 24px; background: #f8fafc; border-top: 1px solid #e2e8f0;
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
      font-size: 12px; color: #64748b;
    }
    .ocr-help-foot kbd {
      background: #e2e8f0; color: #0f172a; padding: 1px 6px; border-radius: 5px;
      font-size: 11px; font-weight: 700; font-family: inherit;
    }
    .ocr-help-lightbox {
      position: fixed; inset: 0; z-index: 10000;
      background: rgba(15, 23, 42, 0.88);
      display: none; align-items: center; justify-content: center; padding: 24px; cursor: zoom-out;
    }
    .ocr-help-lightbox.open { display: flex; }
    .ocr-help-lightbox img {
      max-width: 96vw; max-height: 92vh; border-radius: 12px;
      box-shadow: 0 24px 60px rgba(0,0,0,0.5);
    }
    .ocr-help-empty {
      display: none; text-align: center; padding: 28px; color: #64748b; font-size: 13px;
    }
  `;

  const HELP_HTML = `
    <div id="ocrHelpOverlay" class="ocr-help-overlay" role="dialog" aria-modal="true" aria-label="Pusat Bantuan OCR On-Premise">
      <div class="ocr-help-modal">
        <div class="ocr-help-head">
          <div>
            <h2>📘 Pusat Bantuan &amp; Panduan OCR On-Premise</h2>
            <p>100% Offline • Panduan Cepat User, Admin CMS, Solusi Kendala &amp; Diagram Alur</p>
          </div>
          <button type="button" id="ocrHelpCloseBtn" class="ocr-help-close">✕ Tutup (Esc)</button>
        </div>

        <div class="ocr-help-bar">
          <div class="ocr-help-tabs" id="ocrHelpTabs">
            <button type="button" class="ocr-help-tab" data-htab="user">🚀 Panduan User</button>
            <button type="button" class="ocr-help-tab" data-htab="admin">⚙️ Panduan Admin</button>
            <button type="button" class="ocr-help-tab" data-htab="faq">🛠️ FAQ &amp; Solusi</button>
            <button type="button" class="ocr-help-tab" data-htab="diagrams">🗺️ Diagram Alur</button>
          </div>
          <input id="ocrHelpSearch" class="ocr-help-search" type="search" placeholder="🔍 Cari topik (mis. Zonal, PII, Batch, STNK)..." />
        </div>

        <div class="ocr-help-body" id="ocrHelpBody">
          <!-- TAB 1: PANDUAN USER -->
          <div class="ocr-help-panel" data-hpanel="user">
            <div class="ocr-help-sec-title">Alur Kerja Cepat Portal User (6 Langkah)</div>
            <div class="ocr-help-grid">
              <div class="ocr-help-card" data-hsearch="unggah upload single batch pdf jpg png tiff rentang halaman crop putar auto split">
                <h4><span class="ocr-help-pill">1</span> Unggah &amp; Siapkan File</h4>
                <ul>
                  <li>Pilih mode <strong>Single File</strong> atau <strong>Batch Upload</strong> (JPG, PNG, TIFF, WebP, PDF).</li>
                  <li>Untuk PDF banyak halaman, klik <strong>Lihat &amp; Pilih Halaman</strong> agar hemat CPU (mis. <code>1-3, 5</code>).</li>
                  <li>Gunakan <strong>Putar / Crop Cepat</strong> jika foto dokumen miring atau latar terlalu lebar.</li>
                </ul>
              </div>
              <div class="ocr-help-card" data-hsearch="engine paddleocr tesseract hybrid gemini ai on premise offline">
                <h4><span class="ocr-help-pill">2</span> Pilih Engine OCR yang Tepat</h4>
                <ul>
                  <li><strong>PaddleOCR</strong>: Tercepat (100% lokal), ideal untuk scan cetak bersih &amp; volume besar.</li>
                  <li><strong>Hybrid CPU</strong>: Akurasi tertinggi 100% offline untuk dokumen sulit, KTP, atau struk pudar.</li>
                  <li><strong>Tesseract</strong>: Alternatif standar lokal (<code>ind+eng</code>).</li>
                  <li><strong>Gemini Vision AI</strong> <em>(opsional)</em>: Untuk tulisan tangan/layout sangat rumit jika diaktifkan Admin.</li>
                </ul>
              </div>
              <div class="ocr-help-card" data-hsearch="jenis dokumen auto deteksi class ktp npwp kk invoice faktur pajak stnk bpjs struk bond">
                <h4><span class="ocr-help-pill">3</span> Auto-Deteksi 21+ Class RI</h4>
                <p>Biarkan pada <strong>Auto-Deteksi Jenis Dokumen</strong> atau pilih langsung (KTP, NPWP, KK, SIM, Paspor, STNK, BPJS/KIS, Invoice/PO, Faktur Pajak, Kwitansi, Struk SPBU/POS, Bond, Kontrak, Slip Gaji, Rekening Koran, dll.).</p>
              </div>
              <div class="ocr-help-card" data-hsearch="highlight sync klik field kotak kuning zonal ocr tarik kotak tanda tangan materai qr">
                <h4><span class="ocr-help-pill">4</span> Highlight-Sync &amp; Zonal OCR</h4>
                <ul>
                  <li>Klik kolom hasil ekstraksi → preview otomatis menyorot teks aslinya di gambar.</li>
                  <li>Jika nilai kurang tepat, klik ikon <strong>🎯 (Zonal OCR)</strong> lalu tarik kotak di gambar untuk menangkap ulang &amp; melatih sistem.</li>
                  <li><strong>Tanda Tangan (TTD)</strong>, <strong>Materai</strong>, &amp; <strong>QR Code</strong> terdeteksi otomatis.</li>
                </ul>
              </div>
              <div class="ocr-help-card" data-hsearch="indikator akurasi warna hijau kuning merah validasi simpan koreksi learning">
                <h4><span class="ocr-help-pill">5</span> Arti Warna Akurasi &amp; Koreksi</h4>
                <ul>
                  <li>🟢 <strong>Hijau (≥90%)</strong>: Keyakinan tinggi.</li>
                  <li>🟡 <strong>Kuning (72–89%)</strong>: Sebaiknya dicek sekilas.</li>
                  <li>🔴 <strong>Merah (&lt;72% / Kosong)</strong>: Wajib diperiksa atau isi via Zonal OCR.</li>
                  <li>Klik <strong>Simpan Koreksi</strong> agar perubahan tersimpan &amp; masuk kandidat Self-Learning.</li>
                </ul>
              </div>
              <div class="ocr-help-card" data-hsearch="export excel xlsx json txt searchable pdf sensor pii uu pdp masking nik npwp">
                <h4><span class="ocr-help-pill">6</span> Export &amp; Sensor PII (UU PDP)</h4>
                <ul>
                  <li>Export ke <strong>Excel (.XLSX)</strong>, <strong>JSON</strong>, <strong>TXT</strong>, atau <strong>Searchable PDF</strong>.</li>
                  <li>Centang <strong>Sensor PII (UU PDP)</strong> sebelum export untuk menyamarkan NIK/NPWP/Rekening secara otomatis (mis. <code>337411******0004</code>).</li>
                </ul>
              </div>
            </div>
          </div>

          <!-- TAB 2: PANDUAN ADMIN -->
          <div class="ocr-help-panel" data-hpanel="admin">
            <div class="ocr-help-sec-title">Panduan Pengelolaan Admin CMS &amp; Cluster</div>
            <div class="ocr-help-grid">
              <div class="ocr-help-card" data-hsearch="class metadata schema auto discover class pack import export">
                <h4>🏷️ Class &amp; Metadata Schema</h4>
                <p>Buat jenis dokumen baru dalam hitungan detik memakai <strong>Auto-Discover Schema</strong> dari 1 contoh file. Gunakan <strong>Export/Import Class Pack</strong> untuk memindahkan Class + Template + Learning ke server klien baru.</p>
              </div>
              <div class="ocr-help-card" data-hsearch="template layout smart anchor kotak zona geser miring">
                <h4>📐 Template Layout (Smart Anchor)</h4>
                <p>Tarik kotak field &amp; isi <strong>Anchor Text</strong> (mis. <code>TOTAL PO</code> arah <em>right</em>) agar posisi baca tetap akurat meski hasil scan bergeser atau miring. Tersedia tombol <strong>✨ Perkaya Paket Indonesia</strong> untuk 21+ class RI.</p>
              </div>
              <div class="ocr-help-card" data-hsearch="workflow builder approval verifikator reject export sql database rest api erp nas folder">
                <h4>🔀 Workflow Builder &amp; Export ERP</h4>
                <p>Atur alur approval dinamis (bisa &gt;1 verifikator + tombol Reject) serta pemetaan export otomatis ke <strong>Database SQL</strong>, <strong>REST API ERP</strong>, atau <strong>Folder NAS</strong>.</p>
              </div>
              <div class="ocr-help-card" data-hsearch="learning center approve konflik kamus dataset csv panen otomatis">
                <h4>✨ Learning Center &amp; Kamus RI</h4>
                <p>Tinjau koreksi user lalu klik <strong>Approve</strong> agar aturan langsung aktif untuk OCR berikutnya. Gunakan <strong>Deteksi Konflik</strong>, <strong>Import CSV Massal</strong>, &amp; <strong>Panen Otomatis</strong> di menu Kamus &amp; Dataset.</p>
              </div>
              <div class="ocr-help-card" data-hsearch="delivery log dlq retry async queue monitor batch riwayat audit log iso">
                <h4>🔄 Delivery Log (DLQ) &amp; Audit ISO</h4>
                <p>Pantau pengiriman ke ERP/DB (otomatis <em>retry</em> jika server tujuan sedang down), antrean <strong>Async OCR Queue</strong>, <strong>Monitor Batch</strong>, serta <strong>Audit Log</strong> standar ISO untuk seluruh aktivitas CRUD.</p>
              </div>
              <div class="ocr-help-card" data-hsearch="user permission departemen ldap ad lisensi offline ed25519 cluster 3-tier lb dashboard">
                <h4>🛡️ User, Lisensi &amp; Cluster 3-Tier</h4>
                <p>Batasi akses user per departemen/Class, hubungkan <strong>LDAP/AD</strong>, kelola <strong>Lisensi Offline Ed25519</strong>, dan pantau/atur IP <strong>Frontend ↔ Backend ↔ OCR Engine 1..N</strong> secara live di menu <strong>Cluster &amp; 3-Tier</strong> (<code>/lb/dashboard</code>).</p>
              </div>
            </div>
          </div>

          <!-- TAB 3: FAQ & SOLUSI -->
          <div class="ocr-help-panel" data-hpanel="faq">
            <div class="ocr-help-sec-title">Pertanyaan Umum &amp; Troubleshooting Cepat</div>

            <details class="ocr-help-faq" open data-hsearch="struk spbu thermal dot matrix pudar total bayar tidak terbaca">
              <summary>Struk thermal / dot-matrix pudar (seperti struk SPBU) hasilnya kurang rapi?</summary>
              <div class="faq-ans">Gunakan engine <strong>Hybrid CPU</strong> (sudah dilengkapi <em>Auto Dot-Matrix/Thermal Ink Restore</em> &amp; fallback hitung <code>Liter × Harga</code>). Jika ada 1–2 huruf tetap typo (mis. nama toko), cukup perbaiki 1x lalu klik <strong>Simpan Koreksi</strong> dan Approve di Learning Center agar struk berikutnya otomatis benar.</div>
            </details>

            <details class="ocr-help-faq" data-hsearch="ktp npwp kk sim stnk paspor miring anchor typo kosong">
              <summary>Foto KTP / NPWP / KK agak miring atau labelnya buram sehingga ada field kosong?</summary>
              <div class="faq-ans">Sistem sudah memakai <strong>Fixed-Structure Positional Slot Engine</strong> untuk 7 dokumen baku RI (e-KTP, NPWP, KK, SIM, BPJS/KIS, STNK, Paspor) plus decoder NIK &amp; MRZ. Jika foto terlalu jauh/banyak background meja, gunakan tombol <strong>✂️ Putar / Crop Gambar Sebelum OCR</strong> untuk memotong area kartu saja.</div>
            </details>

            <details class="ocr-help-faq" data-hsearch="batch upload lama timeout 503 lonjakan 10 user worker">
              <summary>Mengunggah banyak file (Batch) atau ramai 10 user bersamaan?</summary>
              <div class="faq-ans">Timeout Load Balancer untuk Batch sudah disetel <strong>30 menit</strong> agar tidak terputus. Untuk volume tinggi (2.000–50.000+ halaman/hari), gunakan arsitektur <strong>3-Tier Microservices</strong> dengan 2–4 node <strong>Tier 3 OCR Engine</strong> atau kirim via <code>POST /api/ocr/async</code> (respon &lt;100ms, proses latar belakang).</div>
            </details>

            <details class="ocr-help-faq" data-hsearch="gemini 503 sibuk error cloud on premise offline">
              <summary>Muncul pesan "Server Gemini API sedang sibuk (503)"?</summary>
              <div class="faq-ans">Itu lonjakan trafik sementara di server cloud Google. Sistem sudah otomatis melakukan <em>auto-retry</em> dan pindah ke model Gemini cadangan. Untuk operasional 100% bebas gangguan internet/cloud, gunakan engine lokal <strong>PaddleOCR</strong> atau <strong>Hybrid CPU</strong>.</div>
            </details>

            <details class="ocr-help-faq" data-hsearch="pindah server baru class custom belajar database export class pack">
              <summary>Bagaimana cara memindahkan Class custom, Template &amp; Learning ke server klien baru?</summary>
              <div class="faq-ans">Di Admin CMS, buka menu <strong>Class &amp; Metadata</strong> → export <strong>Class Pack (.json)</strong> yang memuat seluruh Class, Schema, Template Layout, Learning Rules, dan Kamus, lalu tinggal <strong>Import</strong> di server klien. Untuk deploy lintas OS (Windows/Linux), tersedia paket <strong>Docker Offline</strong> dan <strong>Native Service Installer</strong> di folder <code>microservices/deploy/</code>.</div>
            </details>
          </div>

          <!-- TAB 4: DIAGRAM ALUR -->
          <div class="ocr-help-panel" data-hpanel="diagrams">
            <div class="ocr-help-sec-title">Diagram Alur &amp; Arsitektur Sistem (Klik gambar untuk memperbesar)</div>
            <div class="ocr-help-diag-grid">
              <div class="ocr-help-diag-card" data-hsearch="diagram alur user proses ocr" data-zoom-img="/static/img/help/alur_proses_ocr_user.png">
                <img src="/static/img/help/alur_proses_ocr_user.png" alt="Alur Proses OCR Sisi User" loading="lazy" />
                <div class="ocr-help-diag-cap"><strong>1. Alur Proses OCR (Sisi User)</strong><span>🔍 Perbesar</span></div>
              </div>
              <div class="ocr-help-diag-card" data-hsearch="diagram alur admin cms tata kelola" data-zoom-img="/static/img/help/alur_proses_admin_cms.png">
                <img src="/static/img/help/alur_proses_admin_cms.png" alt="Alur Proses Admin CMS" loading="lazy" />
                <div class="ocr-help-diag-cap"><strong>2. Alur Proses &amp; Tata Kelola Admin CMS</strong><span>🔍 Perbesar</span></div>
              </div>
              <div class="ocr-help-diag-card" data-hsearch="diagram arsitektur 3-tier microservices server" data-zoom-img="/static/img/help/arsitektur_3tier_microservices.png">
                <img src="/static/img/help/arsitektur_3tier_microservices.png" alt="Arsitektur 3-Tier Microservices" loading="lazy" />
                <div class="ocr-help-diag-cap"><strong>3. Arsitektur 3-Tier Microservices</strong><span>🔍 Perbesar</span></div>
              </div>
              <div class="ocr-help-diag-card" data-hsearch="diagram lonjakan 10 user scaling worker capacity" data-zoom-img="/static/img/help/skenario_lonjakan_scaling_ocr.png">
                <img src="/static/img/help/skenario_lonjakan_scaling_ocr.png" alt="Skenario Lonjakan & Scaling Worker" loading="lazy" />
                <div class="ocr-help-diag-cap"><strong>4. Skenario Lonjakan &amp; Sizing Worker</strong><span>🔍 Perbesar</span></div>
              </div>
              <div class="ocr-help-diag-card" data-hsearch="diagram internal engine ocr paddleocr tesseract ollama qwen 2.5 gemini pipeline" data-zoom-img="/static/img/help/arsitektur_engine_ocr_ollama_qwen.png">
                <img src="/static/img/help/arsitektur_engine_ocr_ollama_qwen.png" alt="Alur Internal Engine OCR & Ollama Qwen" loading="lazy" />
                <div class="ocr-help-diag-cap"><strong>5. Alur Internal Engine OCR &amp; Ollama (Qwen 2.5)</strong><span>🔍 Perbesar</span></div>
              </div>
            </div>
          </div>

          <div id="ocrHelpEmpty" class="ocr-help-empty">Tidak ditemukan topik yang cocok dengan kata kunci tersebut.</div>
        </div>

        <div class="ocr-help-foot">
          <div>Pintasan: Tekan <kbd>F1</kbd> kapan saja untuk membuka Bantuan • <kbd>Esc</kbd> untuk menutup</div>
          <div><a href="/docs" target="_blank" style="color:#4f46e5;font-weight:700;text-decoration:none;">Buka Dokumentasi REST API (/docs) →</a></div>
        </div>
      </div>
    </div>
    <div id="ocrHelpLightbox" class="ocr-help-lightbox" title="Klik di mana saja untuk menutup">
      <img id="ocrHelpLightboxImg" src="" alt="Preview Diagram" />
    </div>
  `;

  function mountHelp() {
    if (document.getElementById("ocrHelpOverlay")) return;
    const styleEl = document.createElement("style");
    styleEl.textContent = HELP_CSS;
    document.head.appendChild(styleEl);

    const wrap = document.createElement("div");
    wrap.innerHTML = HELP_HTML;
    while (wrap.firstChild) document.body.appendChild(wrap.firstChild);

    const overlay = document.getElementById("ocrHelpOverlay");
    const closeBtn = document.getElementById("ocrHelpCloseBtn");
    const searchInput = document.getElementById("ocrHelpSearch");
    const emptyMsg = document.getElementById("ocrHelpEmpty");
    const lightbox = document.getElementById("ocrHelpLightbox");
    const lightboxImg = document.getElementById("ocrHelpLightboxImg");
    const tabs = overlay.querySelectorAll(".ocr-help-tab");
    const panels = overlay.querySelectorAll(".ocr-help-panel");

    let activeTab = isAdminPage ? "admin" : "user";

    function setTab(tabName) {
      activeTab = tabName;
      searchInput.value = "";
      emptyMsg.style.display = "none";
      tabs.forEach((t) => t.classList.toggle("active", t.dataset.htab === tabName));
      panels.forEach((p) => {
        const show = p.dataset.hpanel === tabName;
        p.classList.toggle("active", show);
        p.querySelectorAll("[data-hsearch]").forEach((el) => { el.style.display = ""; });
      });
    }

    tabs.forEach((t) => t.addEventListener("click", () => setTab(t.dataset.htab)));

    // Live cross-tab search
    searchInput.addEventListener("input", () => {
      const q = searchInput.value.trim().toLowerCase();
      if (!q) {
        setTab(activeTab);
        return;
      }
      let totalHits = 0;
      panels.forEach((p) => {
        let panelHits = 0;
        p.querySelectorAll("[data-hsearch]").forEach((el) => {
          const hay = (el.getAttribute("data-hsearch") + " " + el.textContent).toLowerCase();
          const match = hay.includes(q);
          el.style.display = match ? "" : "none";
          if (match) {
            panelHits++;
            totalHits++;
            if (el.tagName === "DETAILS") el.open = true;
          }
        });
        p.classList.toggle("active", panelHits > 0);
      });
      tabs.forEach((t) => t.classList.remove("active"));
      emptyMsg.style.display = totalHits === 0 ? "block" : "none";
    });

    // Diagram lightbox zoom
    overlay.querySelectorAll("[data-zoom-img]").forEach((card) => {
      card.addEventListener("click", () => {
        lightboxImg.src = card.getAttribute("data-zoom-img");
        lightbox.classList.add("open");
      });
    });
    lightbox.addEventListener("click", () => lightbox.classList.remove("open"));

    function openHelp(tab) {
      setTab(tab || (isAdminPage ? "admin" : "user"));
      overlay.classList.add("open");
      setTimeout(() => searchInput.focus(), 50);
    }
    function closeHelp() {
      lightbox.classList.remove("open");
      overlay.classList.remove("open");
    }

    window.openOcrHelp = openHelp;
    closeBtn.addEventListener("click", closeHelp);
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) closeHelp();
    });

    document.addEventListener("click", (e) => {
      const trigger = e.target.closest("[data-open-help]");
      if (trigger) {
        e.preventDefault();
        openHelp(trigger.getAttribute("data-open-help") || undefined);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "F1") {
        e.preventDefault();
        openHelp();
      } else if (e.key === "Escape") {
        if (lightbox.classList.contains("open")) lightbox.classList.remove("open");
        else if (overlay.classList.contains("open")) closeHelp();
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountHelp);
  } else {
    mountHelp();
  }
})();
