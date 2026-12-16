(() => {
  let openapi = null;
  let endpoints = [];
  let selectedEp = null;
  let activeLang = "curl";
  let activeRespCode = "200";

  const navList = document.getElementById("docNavList");
  const mainCanvas = document.getElementById("docMainCanvas");
  const searchInput = document.getElementById("docSearchInput");
  const methodFilter = document.getElementById("docMethodFilter");
  const totalEpBadge = document.getElementById("totalEpBadge");
  const authModal = document.getElementById("authModal");
  const authStatusLbl = document.getElementById("authStatusLbl");

  const getApiKey = () => sessionStorage.getItem("ocr_docs_apikey") || "";
  const getBearer = () => sessionStorage.getItem("ocr_docs_bearer") || localStorage.getItem("ocr_onprem_token") || "";

  function esc(s) {
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function updateAuthLabel() {
    if (getApiKey()) authStatusLbl.textContent = "API Key Aktif";
    else if (getBearer()) authStatusLbl.textContent = "Bearer Token Aktif";
    else authStatusLbl.textContent = "Belum Set";
  }

  function resolveRef(schema) {
    if (!schema || typeof schema !== "object") return {};
    if (schema.$ref) {
      const parts = String(schema.$ref).replace(/^#\//, "").split("/");
      let cur = openapi;
      for (const p of parts) cur = cur && cur[p];
      return cur || {};
    }
    return schema;
  }

  function buildSampleJson(schema, depth = 0) {
    if (depth > 4) return {};
    const s = resolveRef(schema);
    if (s.example !== undefined) return s.example;
    if (s.default !== undefined && s.default !== null) return s.default;
    if (Array.isArray(s.anyOf)) {
      const nonNull = s.anyOf.map(resolveRef).find((x) => x.type !== "null");
      if (nonNull) return buildSampleJson(nonNull, depth + 1);
    }
    if (s.type === "object" || s.properties) {
      const out = {};
      Object.entries(s.properties || {}).forEach(([k, v]) => {
        out[k] = buildSampleJson(v, depth + 1);
      });
      return out;
    }
    if (s.type === "array") return [buildSampleJson(s.items || { type: "string" }, depth + 1)];
    if (s.type === "integer") return 1;
    if (s.type === "number") return 0.95;
    if (s.type === "boolean") return true;
    return "string";
  }

  function buildCodeSnippet(ep, lang) {
    const origin = window.location.origin || "http://localhost:8000";
    const url = `${origin}${ep.path}`;
    const apiKey = getApiKey() || "YOUR_API_KEY";
    const bearer = getBearer();
    const authHeaderKey = getApiKey() ? "X-API-Key" : (bearer ? "Authorization" : "X-API-Key");
    const authHeaderVal = getApiKey() ? apiKey : (bearer ? `Bearer ${bearer}` : "YOUR_API_KEY");

    const rb = ep.op.requestBody?.content || {};
    const isJson = Boolean(rb["application/json"]);
    const isMultipart = Boolean(rb["multipart/form-data"]);
    const sampleObj = isJson ? buildSampleJson(rb["application/json"].schema) : null;
    const jsonStr = sampleObj ? JSON.stringify(sampleObj, null, 2) : "";

    if (lang === "curl") {
      let cmd = `curl -X ${ep.method} "${url}" \\\n  -H "${authHeaderKey}: ${authHeaderVal}"`;
      if (isJson) cmd += ` \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(sampleObj)}'`;
      else if (isMultipart) {
        const props = resolveRef(rb["multipart/form-data"].schema).properties || {};
        Object.entries(props).slice(0, 4).forEach(([k, v]) => {
          const rv = resolveRef(v);
          const isFile = rv.format === "binary" || (rv.type === "array" && resolveRef(rv.items).format === "binary");
          cmd += isFile ? ` \\\n  -F "${k}=@dokumen.pdf"` : ` \\\n  -F "${k}=${rv.default ?? "auto"}"`;
        });
      }
      return cmd;
    }

    if (lang === "javascript") {
      if (isMultipart) {
        return `const form = new FormData();\nform.append("file", fileInput.files[0]);\nform.append("doc_type", "auto");\nform.append("external_ref_id", "PORTAL-001");\n\nconst res = await fetch("${url}", {\n  method: "${ep.method}",\n  headers: { "${authHeaderKey}": "${authHeaderVal}" },\n  body: form\n});\nconst data = await res.json();\nconsole.log(data);`;
      }
      return `const res = await fetch("${url}", {\n  method: "${ep.method}",\n  headers: {\n    "${authHeaderKey}": "${authHeaderVal}"${isJson ? ',\n    "Content-Type": "application/json"' : ""}\n  }${isJson ? `,\n  body: JSON.stringify(${jsonStr})` : ""}\n});\nconst data = await res.json();\nconsole.log(data);`;
    }

    if (lang === "python") {
      if (isMultipart) {
        return `import requests\n\nwith open("dokumen.pdf", "rb") as f:\n    resp = requests.${ep.method.toLowerCase()}(\n        "${url}",\n        headers={"${authHeaderKey}": "${authHeaderVal}"},\n        files={"file": ("dokumen.pdf", f)},\n        data={"doc_type": "auto", "external_ref_id": "PORTAL-001"},\n        timeout=120,\n    )\nprint(resp.status_code, resp.json())`;
      }
      return `import requests\n\nresp = requests.${ep.method.toLowerCase()}(\n    "${url}",\n    headers={"${authHeaderKey}": "${authHeaderVal}"}${isJson ? `,\n    json=${jsonStr}` : ""}\n)\nprint(resp.status_code, resp.json())`;
    }

    if (lang === "php") {
      if (isMultipart) {
        return `// PHP / Laravel Http Client\n$response = Http::withHeaders([\n    '${authHeaderKey}' => '${authHeaderVal}',\n])->attach('file', file_get_contents('dokumen.pdf'), 'dokumen.pdf')\n  ->post('${url}', [\n      'doc_type' => 'auto',\n      'external_ref_id' => 'PORTAL-001',\n  ]);\nreturn $response->json();`;
      }
      return `// PHP / Laravel Http Client\n$response = Http::withHeaders([\n    '${authHeaderKey}' => '${authHeaderVal}',\n])->${ep.method.toLowerCase()}('${url}'${isJson ? `, ${jsonStr}` : ""});\nreturn $response->json();`;
    }

    // Go
    return `// Go (net/http)\nreq, _ := http.NewRequest("${ep.method}", "${url}", ${isJson ? "bytes.NewBufferString(`" + jsonStr + "`)" : "nil"})\nreq.Header.Set("${authHeaderKey}", "${authHeaderVal}")${isJson ? '\nreq.Header.Set("Content-Type", "application/json")' : ""}\nresp, err := (&http.Client{Timeout: 60 * time.Second}).Do(req)`;
  }

  function renderNav() {
    const q = (searchInput.value || "").trim().toLowerCase();
    const mf = methodFilter.value || "ALL";
    const filtered = endpoints.filter((ep) => {
      if (mf !== "ALL" && ep.method !== mf) return false;
      if (!q) return true;
      return ep.path.toLowerCase().includes(q) || (ep.summary || "").toLowerCase().includes(q) || ep.tag.toLowerCase().includes(q);
    });

    const grouped = {};
    filtered.forEach((ep) => {
      if (!grouped[ep.tag]) grouped[ep.tag] = [];
      grouped[ep.tag].push(ep);
    });

    navList.innerHTML = "";
    Object.entries(grouped).sort((a, b) => a[0].localeCompare(b[0])).forEach(([tag, list]) => {
      const hdr = document.createElement("div");
      hdr.className = "nav-cat";
      hdr.innerHTML = `<span>${esc(tag)}</span><span>${list.length}</span>`;
      navList.appendChild(hdr);
      list.forEach((ep) => {
        const item = document.createElement("div");
        item.className = `nav-item ${selectedEp && selectedEp.id === ep.id ? "active" : ""}`;
        item.innerHTML = `<span class="m-badge m-${ep.method}">${ep.method}</span><span class="nav-path" title="${esc(ep.path)}">${esc(ep.path)}</span>`;
        item.addEventListener("click", () => {
          selectedEp = ep;
          const codes = Object.keys(ep.op.responses || {});
          activeRespCode = codes.includes("202") ? "202" : (codes.includes("200") ? "200" : (codes[0] || "200"));
          renderNav();
          renderDetail();
        });
        navList.appendChild(item);
      });
    });
  }

  function renderDetail() {
    if (!selectedEp) return;
    const ep = selectedEp;
    const params = (ep.op.parameters || []).filter((p) => !["authorization", "x-api-key"].includes(String(p.name || "").toLowerCase()));
    const rb = ep.op.requestBody?.content || {};
    const isJson = Boolean(rb["application/json"]);
    const isMultipart = Boolean(rb["multipart/form-data"]);
    const responses = ep.op.responses || {};
    const respCodes = Object.keys(responses);
    if (!responses[activeRespCode] && respCodes.length) activeRespCode = respCodes[0];

    // Parameters table
    let paramsHtml = `<div class="muted" style="font-size:12px;">Tidak ada parameter path/query tambahan.</div>`;
    if (params.length) {
      paramsHtml = `<table class="spec-table"><thead><tr><th>Nama</th><th>Lokasi</th><th>Tipe</th><th>Wajib</th></tr></thead><tbody>` +
        params.map((p) => `<tr><td><code>${esc(p.name)}</code></td><td>${esc(p.in)}</td><td>${esc(resolveRef(p.schema).type || "string")}</td><td>${p.required ? '<span class="req-pill">Wajib</span>' : '<span class="opt-pill">Opsional</span>'}</td></tr>`).join("") +
        `</tbody></table>`;
    }

    // Request Body Schema table
    let reqBodyHtml = "";
    if (isJson) {
      const sc = resolveRef(rb["application/json"].schema);
      const reqSet = new Set(sc.required || []);
      const rows = Object.entries(sc.properties || {}).map(([k, v]) => {
        const rv = resolveRef(v);
        return `<tr><td><code>${esc(k)}</code></td><td>${esc(rv.type || "any")}</td><td>${reqSet.has(k) ? '<span class="req-pill">Wajib</span>' : '<span class="opt-pill">Opsional</span>'}</td></tr>`;
      }).join("");
      reqBodyHtml = `<div class="card"><h3 class="card-title">Request Body <code>application/json</code></h3>` +
        (rows ? `<table class="spec-table"><thead><tr><th>Field</th><th>Tipe</th><th>Wajib</th></tr></thead><tbody>${rows}</tbody></table>` : "") +
        `</div>`;
    } else if (isMultipart) {
      const sc = resolveRef(rb["multipart/form-data"].schema);
      const reqSet = new Set(sc.required || []);
      const rows = Object.entries(sc.properties || {}).map(([k, v]) => {
        const rv = resolveRef(v);
        const isFile = rv.format === "binary" || (rv.type === "array" && resolveRef(rv.items).format === "binary");
        return `<tr><td><code>${esc(k)}</code></td><td>${isFile ? "📎 File (binary)" : esc(rv.type || "string")}</td><td>${reqSet.has(k) ? '<span class="req-pill">Wajib</span>' : '<span class="opt-pill">Opsional</span>'}</td></tr>`;
      }).join("");
      reqBodyHtml = `<div class="card"><h3 class="card-title">Request Body <code>multipart/form-data</code></h3><table class="spec-table"><thead><tr><th>Field</th><th>Tipe</th><th>Wajib</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    }

    // Response Examples Tabs
    const respTabs = respCodes.map((code) => {
      const ok = String(code).startsWith("2");
      return `<button type="button" class="tab-btn ${ok ? "status-200" : "status-err"} ${code === activeRespCode ? "active" : ""}" data-resp-code="${esc(code)}">HTTP ${esc(code)}</button>`;
    }).join("");
    const activeResp = responses[activeRespCode] || {};
    const respEx = activeResp.content?.["application/json"]?.example ?? { detail: activeResp.description || "OK" };

    // Try It Out form inputs
    let tryInputsHtml = "";
    params.forEach((p) => {
      tryInputsHtml += `<div class="try-field"><label>${esc(p.in.toUpperCase())}: <code>${esc(p.name)}</code></label><input type="text" data-try-param="${esc(p.name)}" data-try-in="${esc(p.in)}" placeholder="${esc(p.description || p.name)}" /></div>`;
    });
    if (isJson) {
      const sampleJson = JSON.stringify(buildSampleJson(rb["application/json"].schema), null, 2);
      tryInputsHtml += `<div class="try-field"><label>JSON Body</label><textarea id="tryJsonBody">${esc(sampleJson)}</textarea></div>`;
    } else if (isMultipart) {
      const sc = resolveRef(rb["multipart/form-data"].schema);
      Object.entries(sc.properties || {}).slice(0, 6).forEach(([k, v]) => {
        const rv = resolveRef(v);
        const isFile = rv.format === "binary" || (rv.type === "array" && resolveRef(rv.items).format === "binary");
        if (isFile) {
          tryInputsHtml += `<div class="try-field"><label>📎 File: <code>${esc(k)}</code></label><input type="file" data-try-file="${esc(k)}" /></div>`;
        } else {
          tryInputsHtml += `<div class="try-field"><label>Form Field: <code>${esc(k)}</code></label><input type="text" data-try-form="${esc(k)}" value="${esc(rv.default ?? "")}" /></div>`;
        }
      });
    }

    mainCanvas.innerHTML = `
      <div class="ep-header">
        <div class="ep-title-row">
          <span class="m-badge m-${ep.method}" style="font-size:12px;padding:4px 10px;">${ep.method}</span>
          <span class="ep-path-hero">${esc(ep.path)}</span>
          <span class="opt-pill">${esc(ep.tag)}</span>
        </div>
        <p class="ep-desc"><strong>${esc(ep.summary)}</strong>${ep.op.description ? ` — ${esc(ep.op.description)}` : ""}</p>
      </div>

      <div class="ep-grid">
        <div>
          <div class="card">
            <h3 class="card-title">Parameters (Path &amp; Query)</h3>
            ${paramsHtml}
          </div>
          ${reqBodyHtml}
          <div class="card">
            <h3 class="card-title">Responses &amp; Contoh Output JSON</h3>
            <div class="tab-row">${respTabs}</div>
            <div style="font-size:12px;color:#475569;margin-bottom:8px;">${esc(activeResp.description || "")}</div>
            <pre class="code-box">${esc(JSON.stringify(respEx, null, 2))}</pre>
          </div>
        </div>

        <div>
          <div class="card">
            <h3 class="card-title">
              <span>💻 Contoh Kode Integrasi</span>
              <button id="copySnippetBtn" type="button" class="btn btn-outline btn-xs">📋 Salin</button>
            </h3>
            <div class="tab-row">
              ${["curl", "javascript", "python", "php", "go"].map((l) => `<button type="button" class="tab-btn ${activeLang === l ? "active" : ""}" data-code-lang="${l}">${l === "curl" ? "cURL" : l === "javascript" ? "JavaScript" : l === "php" ? "PHP / Laravel" : l === "go" ? "Go" : "Python"}</button>`).join("")}
            </div>
            <pre id="codeSnippetPre" class="code-box">${esc(buildCodeSnippet(ep, activeLang))}</pre>
          </div>

          <div class="card">
            <h3 class="card-title">
              <span>⚡ Live Try It Out (Uji Langsung)</span>
              <button id="sendTryBtn" type="button" class="btn btn-primary btn-xs">▶ Kirim Request</button>
            </h3>
            ${tryInputsHtml || '<div class="muted" style="font-size:12px;margin-bottom:8px;">Langsung klik Kirim Request untuk menguji endpoint ini.</div>'}
            <div id="tryResultWrap" style="margin-top:10px;display:none;">
              <div id="tryStatusLine" style="font-size:12px;font-weight:800;margin-bottom:6px;"></div>
              <pre id="tryResponsePre" class="code-box"></pre>
            </div>
          </div>
        </div>
      </div>
    `;

    // Bind response tabs
    mainCanvas.querySelectorAll("[data-resp-code]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeRespCode = btn.dataset.respCode;
        renderDetail();
      });
    });
    // Bind code lang tabs
    mainCanvas.querySelectorAll("[data-code-lang]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeLang = btn.dataset.codeLang;
        renderDetail();
      });
    });
    document.getElementById("copySnippetBtn")?.addEventListener("click", async () => {
      await navigator.clipboard.writeText(document.getElementById("codeSnippetPre")?.textContent || "");
      const b = document.getElementById("copySnippetBtn");
      b.textContent = "✅ Tersalin!";
      setTimeout(() => { b.textContent = "📋 Salin"; }, 1500);
    });

    // Bind Live Try It Out
    document.getElementById("sendTryBtn")?.addEventListener("click", async () => {
      const btn = document.getElementById("sendTryBtn");
      const wrap = document.getElementById("tryResultWrap");
      const stLine = document.getElementById("tryStatusLine");
      const outPre = document.getElementById("tryResponsePre");
      btn.disabled = true;
      btn.textContent = "⏳ Mengirim...";
      const t0 = performance.now();
      try {
        let targetUrl = ep.path;
        const qp = new URLSearchParams();
        mainCanvas.querySelectorAll("[data-try-param]").forEach((inp) => {
          const val = inp.value.trim();
          if (inp.dataset.tryIn === "path") targetUrl = targetUrl.replace(`{${inp.dataset.tryParam}}`, encodeURIComponent(val || "test"));
          else if (val) qp.set(inp.dataset.tryParam, val);
        });
        if (qp.toString()) targetUrl += `?${qp.toString()}`;

        const headers = {};
        if (getApiKey()) headers["X-API-Key"] = getApiKey();
        else if (getBearer()) headers["Authorization"] = `Bearer ${getBearer()}`;

        const fetchOpts = { method: ep.method, headers };
        if (isJson) {
          headers["Content-Type"] = "application/json";
          fetchOpts.body = document.getElementById("tryJsonBody")?.value || "{}";
        } else if (isMultipart) {
          const fd = new FormData();
          mainCanvas.querySelectorAll("[data-try-file]").forEach((fi) => {
            if (fi.files?.[0]) fd.append(fi.dataset.tryFile, fi.files[0]);
          });
          mainCanvas.querySelectorAll("[data-try-form]").forEach((fi) => {
            if (fi.value !== "") fd.append(fi.dataset.tryForm, fi.value);
          });
          fetchOpts.body = fd;
        }

        const resp = await fetch(targetUrl, fetchOpts);
        const ms = Math.round(performance.now() - t0);
        const txt = await resp.text();
        let pretty = txt;
        try { pretty = JSON.stringify(JSON.parse(txt), null, 2); } catch {}
        wrap.style.display = "block";
        stLine.style.color = resp.ok ? "#15803d" : "#b91c1c";
        stLine.textContent = `HTTP ${resp.status} ${resp.statusText} • ${ms} ms`;
        outPre.textContent = pretty;
      } catch (err) {
        wrap.style.display = "block";
        stLine.style.color = "#b91c1c";
        stLine.textContent = `Network Error`;
        outPre.textContent = String(err);
      } finally {
        btn.disabled = false;
        btn.textContent = "▶ Kirim Request";
      }
    });
  }

  // Auth modal bindings
  document.getElementById("openAuthModalBtn").addEventListener("click", () => {
    document.getElementById("authApiKeyInput").value = getApiKey();
    document.getElementById("authBearerInput").value = getBearer();
    authModal.classList.remove("hidden");
  });
  document.getElementById("closeAuthModalBtn").addEventListener("click", () => authModal.classList.add("hidden"));
  document.getElementById("clearAuthBtn").addEventListener("click", () => {
    sessionStorage.removeItem("ocr_docs_apikey");
    sessionStorage.removeItem("ocr_docs_bearer");
    document.getElementById("authApiKeyInput").value = "";
    document.getElementById("authBearerInput").value = "";
    updateAuthLabel();
    renderDetail();
  });
  document.getElementById("saveAuthBtn").addEventListener("click", () => {
    sessionStorage.setItem("ocr_docs_apikey", document.getElementById("authApiKeyInput").value.trim());
    sessionStorage.setItem("ocr_docs_bearer", document.getElementById("authBearerInput").value.trim());
    updateAuthLabel();
    authModal.classList.add("hidden");
    renderDetail();
  });

  searchInput.addEventListener("input", renderNav);
  methodFilter.addEventListener("change", renderNav);

  async function init() {
    updateAuthLabel();
    const res = await fetch("/api/docs/openapi.json");
    openapi = await res.json();
    endpoints = [];
    let idx = 0;
    Object.entries(openapi.paths || {}).forEach(([path, methods]) => {
      Object.entries(methods || {}).forEach(([m, op]) => {
        const method = m.toUpperCase();
        if (!["GET", "POST", "PUT", "PATCH", "DELETE"].includes(method)) return;
        endpoints.push({
          id: ++idx,
          method,
          path,
          summary: op.summary || path,
          tag: (op.tags && op.tags[0]) || "9. Lainnya",
          op,
        });
      });
    });
    totalEpBadge.textContent = `${endpoints.length} Endpoint Global`;
    // Default select POST /api/ocr if present
    selectedEp = endpoints.find((e) => e.method === "POST" && e.path === "/api/ocr") || endpoints[0];
    renderNav();
    renderDetail();
  }

  init();
})();
