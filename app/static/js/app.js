(() => {
  "use strict";

  const cfg = window.DOCKETBRIDGE || {};
  const $ = (id) => document.getElementById(id);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const state = {
    view: "overview",
    harFile: null,
    docFile: null,
    harHints: [],
    lastReport: null,
    selectedRunId: null,
  };

  const viewTitles = {
    overview: "Overview",
    har: "HAR Reverse Engineering Studio",
    endpoints: "Endpoint Inventory",
    replay: "Request Replay",
    cases: "Legal Case Search",
    documents: "Legal Document Extraction",
    verification: "Verification Workspace",
    activity: "Activity and Error Logs",
  };

  class ApiError extends Error {
    constructor(message, status, payload) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.payload = payload;
    }
  }

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[char]);
  }

  function pretty(value) {
    try {
      return JSON.stringify(value, null, 2);
    } catch (error) {
      return String(value);
    }
  }

  function fmtDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return esc(value);
    return esc(date.toLocaleString());
  }

  function statusPill(status) {
    return `<span class="status-pill status-${esc(status)}">${esc(status)}</span>`;
  }

  function outcomeChip(outcome) {
    const map = {
      success: ["ok", "Success"],
      auth_required: ["warn", "Auth required"],
      redirect: ["pending", "Redirect"],
      failed: ["bad", "Failed"],
      VERIFIED: ["ok", "VERIFIED"],
      PENDING_CAPTURE: ["pending", "PENDING_CAPTURE"],
      AUTH_REQUIRED: ["warn", "AUTH_REQUIRED"],
      FAILED: ["bad", "FAILED"],
    };
    const [cls, label] = map[outcome] || ["neutral", outcome || "Unknown"];
    return `<span class="chip ${cls}">${esc(label)}</span>`;
  }

  let toastTimer = null;
  function toast(message, type = "info") {
    const node = $("toast");
    if (!node) return;
    node.textContent = message;
    node.className = `toast show ${type === "error" ? "error" : ""}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { node.className = "toast"; }, 4200);
  }

  async function api(path, options = {}) {
    const response = await fetch(path, options);
    const contentType = response.headers.get("content-type") || "";
    let payload;
    if (contentType.includes("application/json")) {
      payload = await response.json().catch(() => null);
    } else {
      payload = await response.text();
    }
    if (!response.ok) {
      const detail = payload && payload.error ? payload.error : {};
      const message = detail.message || (typeof payload === "string" ? payload : `Request failed (${response.status})`);
      throw new ApiError(message, response.status, payload);
    }
    return payload;
  }

  function showError(id, message) {
    const node = $(id);
    if (!node) return;
    node.textContent = message;
    node.classList.remove("hidden");
  }

  function hideError(id) {
    const node = $(id);
    if (node) node.classList.add("hidden");
  }

  function emptyRow(cols, message) {
    return `<tr><td colspan="${cols}" class="empty">${esc(message)}</td></tr>`;
  }

  function bindViewNavigation() {
    $$(".nav-item").forEach((button) => {
      button.addEventListener("click", () => showView(button.dataset.view));
    });
    $$("[data-goto]").forEach((link) => {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        showView(link.dataset.goto);
      });
    });
  }

  function showView(name) {
    if (!name) return;
    state.view = name;
    $$(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
    $$(".view").forEach((section) => section.classList.toggle("active", section.dataset.view === name));
    $("view-title").textContent = viewTitles[name] || "DocketBridge";
    if (name === "overview") loadOverview();
    if (name === "har") { /* loaded on demand */ }
    if (name === "endpoints") loadEndpoints();
    if (name === "verification") loadVerification();
    if (name === "activity") loadActivity();
    if (name === "cases" && !$("case-table").dataset.loaded) loadCases("meridian", false);
  }

  /* ------------------------------------------------------------------ */
  /* Overview                                                            */
  /* ------------------------------------------------------------------ */

  async function loadOverview() {
    try {
      const [health, providers, report, activity] = await Promise.all([
        api("/health"),
        api("/api/providers"),
        api("/api/verification/report"),
        api("/api/activity?limit=8"),
      ]);
      renderHealth(health);
      state.lastReport = report;
      $("stat-providers").textContent = providers.count;
      $("stat-endpoints").textContent = report.summary.total;
      $("stat-verified").textContent = report.summary.verified;
      $("stat-attention").textContent = report.summary.failed + report.summary.auth_required;
      renderProviderList(providers.providers);
      renderOverviewStatus(report);
      renderActivity($("overview-activity"), activity.items, true);
    } catch (error) {
      toast(error.message, "error");
      $("provider-list").innerHTML = `<div class="empty">${esc(error.message)}</div>`;
    }
  }

  function renderHealth(health) {
    const chip = $("health-chip");
    const court = health.mock_portal?.court?.reachable;
    const gst = health.mock_portal?.gst?.reachable;
    if (court && gst) {
      chip.className = "chip ok";
      chip.textContent = "Portals online";
    } else if (court || gst) {
      chip.className = "chip warn";
      chip.textContent = "Portal partially available";
    } else {
      chip.className = "chip bad";
      chip.textContent = "Portals offline";
    }
  }

  function renderProviderList(providers) {
    const node = $("provider-list");
    if (!providers.length) {
      node.innerHTML = '<div class="empty">No providers configured.</div>';
      return;
    }
    node.innerHTML = providers.map((provider) => {
      const counts = provider.endpoint_counts || {};
      const countChips = Object.keys(counts).length
        ? Object.entries(counts).map(([status, count]) => `${statusPill(status)} <span class="small">${esc(count)}</span>`).join(" ")
        : '<span class="hint">No endpoints registered</span>';
      const caps = (provider.capabilities || []).map((cap) => `<span class="cap">${esc(cap)}</span>`).join("");
      return `
        <article class="provider-card">
          <div class="row">
            <strong>${esc(provider.display_name)}</strong>
            <span class="chip ${provider.configured ? "ok" : "bad"}">${provider.configured ? "configured" : "not configured"}</span>
          </div>
          <p>${esc(provider.description)}</p>
          <p class="mono small">${esc(provider.base_url)}</p>
          <div class="cap-list">${caps}</div>
          <div class="small">${countChips}</div>
        </article>`;
    }).join("");
  }

  function renderOverviewStatus(report) {
    const node = $("overview-status");
    const providers = report.providers || {};
    const names = Object.keys(providers);
    if (!names.length) {
      node.innerHTML = '<div class="empty">No verification data yet. Run verification to create evidence.</div>';
      return;
    }
    node.innerHTML = names.map((name) => {
      const summary = providers[name];
      return `
        <div class="status-row">
          <div>
            <div class="name">${esc(name)}</div>
            <div class="small">${summary.total} endpoints · ${summary.pending_capture} pending</div>
          </div>
          <div class="filters">
            <span class="chip ok no-dot">${summary.verified} verified</span>
            <span class="chip bad no-dot">${summary.failed} failed</span>
            <span class="chip warn no-dot">${summary.auth_required} auth</span>
          </div>
        </div>`;
    }).join("");
  }

  /* ------------------------------------------------------------------ */
  /* Activity                                                            */
  /* ------------------------------------------------------------------ */

  function renderActivity(node, items, compact = false) {
    if (!node) return;
    if (!items || !items.length) {
      node.innerHTML = '<div class="empty">No activity recorded.</div>';
      return;
    }
    const rows = (compact ? items.slice(0, 6) : items).map((item) => {
      const details = item.details
        ? `<details><summary class="hint">details</summary><pre class="json small">${esc(pretty(item.details))}</pre></details>`
        : "";
      return `
        <div class="activity-row">
          <span class="dot ${esc(item.level)}"></span>
          <div>
            <div class="msg">${esc(item.message)}</div>
            <div class="meta">${fmtDate(item.created_at)}${item.status ? ` · ${esc(item.status)}` : ""}${details ? " · " + details : ""}</div>
          </div>
          <span class="cat">${esc(item.category)}</span>
        </div>`;
    });
    node.innerHTML = rows.join("");
  }

  async function loadActivity() {
    hideError("activity-error");
    const level = $("activity-level").value;
    try {
      const query = level ? `?limit=100&level=${encodeURIComponent(level)}` : "?limit=100";
      const data = await api(`/api/activity${query}`);
      renderActivity($("activity-list"), data.items, false);
    } catch (error) {
      showError("activity-error", error.message);
    }
  }

  /* ------------------------------------------------------------------ */
  /* HAR Studio                                                          */
  /* ------------------------------------------------------------------ */

  function initialiseDropzone(dropId, inputId, labelId, onFile) {
    const drop = $(dropId);
    const input = $(inputId);
    const label = $(labelId);
    const select = (file) => {
      if (!file) return;
      onFile(file);
      label.textContent = `${file.name} · ${Math.max(1, Math.round(file.size / 1024))} KB`;
    };
    drop.addEventListener("click", () => input.click());
    drop.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); input.click(); }
    });
    input.addEventListener("change", () => select(input.files[0]));
    ["dragenter", "dragover"].forEach((name) => {
      drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.add("dragover"); });
    });
    ["dragleave", "drop"].forEach((name) => {
      drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.remove("dragover"); });
    });
    drop.addEventListener("drop", (event) => {
      const file = event.dataTransfer?.files?.[0];
      if (file) select(file);
    });
  }

  async function analyseHar() {
    if (!state.harFile) return;
    hideError("har-error");
    $("har-results").classList.add("hidden");
    const button = $("har-analyse");
    button.disabled = true;
    button.textContent = "Analysing…";
    try {
      const form = new FormData();
      form.append("file", state.harFile);
      const data = await api("/api/har/analyse", { method: "POST", body: form });
      renderHar(data);
    } catch (error) {
      showError("har-error", error.message);
    } finally {
      button.disabled = false;
      button.textContent = "Analyse HAR";
    }
  }

  function renderHar(data) {
    const analysis = data.analysis;
    const summary = analysis.summary;
    $("har-results").classList.remove("hidden");
    $("har-summary").innerHTML = [
      ["Requests", summary.total_requests],
      ["XHR / fetch", summary.xhr_fetch_count],
      ["Hosts", summary.host_count],
      ["Failed", summary.failed_count],
      ["Redactions", analysis.redactions_applied],
      ["Timing", `${summary.total_timing_ms} ms`],
    ].map(([label, value]) => `<article class="card"><span class="card-label">${esc(label)}</span><strong>${esc(value)}</strong></article>`).join("");

    const warnings = $("har-warnings");
    if (analysis.warnings.length) {
      warnings.classList.remove("hidden");
      warnings.innerHTML = `<strong>Validation notes</strong><ul>${analysis.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`;
    } else {
      warnings.classList.add("hidden");
    }

    $("har-hosts").innerHTML = analysis.hosts.length
      ? analysis.hosts.map((host) => `
          <div class="mini-row">
            <div><div class="mono">${esc(host.host)}</div><div class="small">${host.request_count} requests · ${host.xhr_fetch_count} XHR/fetch</div></div>
            <div class="small">${esc(host.methods.join(" · "))}</div>
          </div>`).join("")
      : '<div class="empty">No hosts.</div>';

    $("har-repeats").innerHTML = analysis.repeated_endpoints.length
      ? analysis.repeated_endpoints.map((item) => `
          <div class="mini-row">
            <div class="path"><span class="method">${esc(item.method)}</span> ${esc(item.path)}<div class="small">${esc(item.host)}</div></div>
            <strong>${item.count}×</strong>
          </div>`).join("")
      : '<div class="empty">No repeated endpoints.</div>';

    $("har-inventory-count").textContent = `${analysis.endpoint_inventory.length} unique endpoint(s)`;
    const inventoryBody = $("har-inventory").querySelector("tbody");
    inventoryBody.innerHTML = analysis.endpoint_inventory.length
      ? analysis.endpoint_inventory.map((row) => `
          <tr>
            <td class="mono">${esc(row.host)}</td>
            <td><span class="method">${esc(row.method)}</span></td>
            <td class="mono">${esc(row.path)}</td>
            <td>${row.request_count}</td>
            <td>${row.status_codes.map((status) => `<span class="chip ${status >= 400 || status === 0 ? "bad" : "ok"} no-dot">${status}</span>`).join(" ")}</td>
            <td class="small">${row.xhr_fetch_count ? "XHR/fetch" : "other"}</td>
          </tr>`).join("")
      : emptyRow(6, "No endpoints in this HAR.");

    state.harHints = analysis.entries.map((entry) => entry.replay_hint);
    $("har-entries").innerHTML = analysis.entries.map((entry) => {
      const req = entry.request;
      const res = entry.response;
      const statusClass = res.failed ? "bad" : "ok";
      return `
        <details class="entry">
          <summary>
            <span class="idx">#${String(entry.index).padStart(2, "0")}</span>
            <span class="method">${esc(req.method)}</span>
            <span class="grow path">${esc(req.host)}${esc(req.path)}</span>
            <span class="chip ${statusClass} no-dot">${res.status || "ERR"}</span>
            <span class="small">${entry.timing_ms != null ? `${entry.timing_ms} ms` : ""}</span>
          </summary>
          <div class="entry-body">
            <div class="detail-grid">
              <div><span class="label">URL</span><span class="mono">${esc(req.url)}</span></div>
              <div><span class="label">Resource type</span>${esc(req.resource_type)}</div>
              <div><span class="label">Content type</span>${esc(res.content_type || "—")}</div>
              <div><span class="label">Payload</span>${esc(req.payload.type)}</div>
              <div><span class="label">Cookie names</span>${esc(req.cookie_names.join(", ") || "none")}</div>
              <div><span class="label">CSRF header names</span>${esc(req.csrf_header_names.join(", ") || "none")}</div>
            </div>
            <h4>Query parameters (sensitive values redacted)</h4>
            <pre class="json small">${esc(pretty(req.query_parameters))}</pre>
            <h4>Request headers</h4>
            <pre class="json small">${esc(pretty(req.headers))}</pre>
            <h4>Payload summary</h4>
            <pre class="json small">${esc(pretty(req.payload))}</pre>
            <h4>Replay hint</h4>
            <pre class="json small">${esc(pretty(entry.replay_hint))}</pre>
            <button class="btn ghost small" type="button" data-use-replay="${entry.index}">Load in replay form</button>
          </div>
        </details>`;
    }).join("") || '<div class="empty">No request entries.</div>';

    $$("[data-use-replay]", $("har-entries")).forEach((button) => {
      button.addEventListener("click", () => {
        const hint = state.harHints[Number(button.dataset.useReplay)];
        if (!hint) return;
        useReplayHint(hint);
      });
    });
  }

  function useReplayHint(hint) {
    showView("replay");
    $("replay-method").value = ["GET", "POST", "PUT", "PATCH", "DELETE"].includes(hint.method) ? hint.method : "GET";
    $("replay-url").value = hint.url;
    $("replay-auth").value = hint.auth_required ? "portal_login" : "none";
    $("replay-headers").value = pretty(hint.headers || {});
    $("replay-body-type").value = "none";
    $("replay-body").value = "";
    toast("Replay form populated from HAR metadata. Review before sending.");
  }

  /* ------------------------------------------------------------------ */
  /* Endpoints                                                           */
  /* ------------------------------------------------------------------ */

  async function loadEndpoints() {
    hideError("endpoints-error");
    const status = $("endpoint-status-filter").value;
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    const body = $("endpoints-table").querySelector("tbody");
    body.innerHTML = '<tr><td colspan="6" class="loading">Loading endpoints</td></tr>';
    try {
      const data = await api(`/api/endpoints${query}`);
      body.innerHTML = data.items.length
        ? data.items.map((endpoint) => `
            <tr class="clickable" data-endpoint-id="${endpoint.id}">
              <td>${esc(endpoint.provider)}</td>
              <td>${esc(endpoint.name)}</td>
              <td><span class="method">${esc(endpoint.method)}</span></td>
              <td class="mono">${esc(endpoint.path)}</td>
              <td>${statusPill(endpoint.status)}</td>
              <td class="small">${fmtDate(endpoint.last_tested_at)}</td>
            </tr>`).join("")
        : emptyRow(6, "No endpoints match this filter.");
      $$("tr[data-endpoint-id]", body).forEach((row) => {
        row.addEventListener("click", () => loadEndpointDetail(row.dataset.endpointId));
      });
    } catch (error) {
      body.innerHTML = emptyRow(6, error.message);
      showError("endpoints-error", error.message);
    }
  }

  async function loadEndpointDetail(id) {
    const box = $("endpoint-detail");
    box.classList.remove("hidden");
    box.innerHTML = '<div class="loading">Loading endpoint detail</div>';
    try {
      const endpoint = await api(`/api/endpoints/${id}`);
      box.innerHTML = `
        <h3>${esc(endpoint.provider)} · ${esc(endpoint.name)} ${statusPill(endpoint.status)}</h3>
        <p class="muted">${esc(endpoint.description)}</p>
        <div class="detail-grid">
          <div><span class="label">Method / path</span>${esc(endpoint.method)} <code>${esc(endpoint.path)}</code></div>
          <div><span class="label">Implemented</span>${endpoint.implemented ? "yes" : "no"}</div>
          <div><span class="label">Last tested</span>${fmtDate(endpoint.last_tested_at)}</div>
          <div><span class="label">Evidence</span>${esc(endpoint.evidence_ref || "none")}</div>
        </div>
        ${endpoint.error_details ? `<div class="alert error">${esc(endpoint.error_details)}</div>` : ""}
        <h4>Expected schema</h4>
        <pre class="json small">${esc(pretty(endpoint.expected_schema))}</pre>
        <h4>Last result</h4>
        <pre class="json small">${esc(pretty(endpoint.last_result || {}))}</pre>`;
    } catch (error) {
      box.innerHTML = `<div class="alert error">${esc(error.message)}</div>`;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Replay                                                              */
  /* ------------------------------------------------------------------ */

  function parseJsonField(value, label) {
    if (!value || !value.trim()) return {};
    try {
      const parsed = JSON.parse(value);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error(`${label} must be a JSON object.`);
      }
      return parsed;
    } catch (error) {
      throw new Error(`${label}: ${error.message}`);
    }
  }

  async function submitReplay(event) {
    event.preventDefault();
    hideError("replay-error");
    const outcome = $("replay-outcome");
    outcome.className = "chip neutral";
    outcome.textContent = "Running";
    $("replay-result").innerHTML = '<div class="loading">Replaying request</div>';
    try {
      const bodyType = $("replay-body-type").value;
      const bodyValue = parseJsonField($("replay-body").value, "body");
      const body = { type: bodyType };
      if (bodyType === "json") body.json = bodyValue;
      if (bodyType === "form") body.form = bodyValue;
      if (bodyType === "multipart") body.multipart = bodyValue;
      const payload = {
        method: $("replay-method").value,
        url: $("replay-url").value.trim(),
        headers: parseJsonField($("replay-headers").value, "headers"),
        body,
        auth: { strategy: $("replay-auth").value },
        allow_redirects: $("replay-redirects").checked,
      };
      const result = await api("/api/replay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      renderReplay(result);
    } catch (error) {
      outcome.className = "chip bad";
      outcome.textContent = "Error";
      $("replay-result").innerHTML = "";
      showError("replay-error", error.message);
    }
  }

  function renderReplay(result) {
    const outcome = $("replay-outcome");
    const map = { success: ["ok", "Success"], auth_required: ["warn", "Auth required"], redirect: ["pending", "Redirect"], failed: ["bad", "Failed"] };
    const [cls, label] = map[result.outcome] || ["neutral", result.outcome];
    outcome.className = `chip ${cls}`;
    outcome.textContent = label;
    const response = result.response;
    const bodyText = response.json_body != null ? pretty(response.json_body) : response.body_preview;
    const redirects = result.redirects && result.redirects.length
      ? `<h4>Redirects</h4><pre class="json small">${esc(pretty(result.redirects))}</pre>`
      : "";
    $("replay-result").innerHTML = `
      <div class="detail-grid">
        <div><span class="label">Status</span>${response.status} ${esc(response.status_text)}</div>
        <div><span class="label">Elapsed</span>${response.elapsed_ms} ms</div>
        <div><span class="label">Content type</span>${esc(response.content_type || "—")}</div>
        <div><span class="label">Size</span>${response.size_bytes} bytes</div>
        <div><span class="label">Final URL</span><span class="mono">${esc(response.final_url)}</span></div>
        <div><span class="label">Auth failure</span>${response.auth_failure ? "yes" : "no"}</div>
      </div>
      <h4>Request summary</h4>
      <pre class="json small">${esc(pretty(result.request))}</pre>
      <h4>Response headers</h4>
      <pre class="json small">${esc(pretty(response.headers))}</pre>
      <h4>Response body (redacted)</h4>
      <pre class="json">${esc(bodyText)}</pre>
      ${redirects}`;
  }

  /* ------------------------------------------------------------------ */
  /* Cases                                                               */
  /* ------------------------------------------------------------------ */

  async function loadCases(query, renderDetail = true) {
    hideError("case-error");
    const body = $("case-table").querySelector("tbody");
    body.innerHTML = '<tr><td colspan="4" class="loading">Searching case records</td></tr>';
    try {
      const data = await api("/api/cases/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, page: 1, page_size: 10 }),
      });
      $("case-table").dataset.loaded = "true";
      body.innerHTML = data.cases.length
        ? data.cases.map((record) => `
            <tr class="clickable" data-case-id="${esc(record.case_id)}">
              <td><strong>${esc(record.case_number)}</strong><div class="small">${esc(record.title)}</div></td>
              <td>${esc(record.court)}</td>
              <td>${esc(record.status)}</td>
              <td>${esc(record.next_hearing_date || "—")}</td>
            </tr>`).join("")
        : emptyRow(4, "No synthetic cases matched this query.");
      $$("tr[data-case-id]", body).forEach((row) => {
        row.addEventListener("click", () => loadCaseDetail(row.dataset.caseId));
      });
      if (renderDetail && data.cases.length === 1) loadCaseDetail(data.cases[0].case_id);
    } catch (error) {
      body.innerHTML = emptyRow(4, error.message);
      showError("case-error", error.message);
    }
  }

  async function loadCaseDetail(caseId) {
    const panel = $("case-detail");
    panel.classList.remove("hidden");
    panel.innerHTML = '<div class="loading">Loading case detail</div>';
    try {
      const [detail, hearings] = await Promise.all([
        api(`/api/cases/${encodeURIComponent(caseId)}`),
        api(`/api/cases/${encodeURIComponent(caseId)}/hearings`),
      ]);
      const parties = (detail.parties || []).map((party) => `<li><strong>${esc(party.role)}</strong> · ${esc(party.name)}</li>`).join("");
      const orders = (detail.orders || []).length
        ? detail.orders.map((order) => `
            <div class="mini-row">
              <div><strong>${esc(order.order_date)} · ${esc(order.title)}</strong><div class="small">${esc(order.summary)}</div></div>
              <a class="btn ghost small" href="/api/cases/${encodeURIComponent(caseId)}/order" target="_blank" rel="noopener">PDF</a>
            </div>`).join("")
        : '<div class="empty">No orders published.</div>';
      const hearingRows = (hearings.hearings || []).map((hearing) => `
        <tr><td>${esc(hearing.hearing_date)}</td><td>${esc(hearing.purpose)}</td><td>${esc(hearing.courtroom)}</td><td>${esc(hearing.judge || "—")}</td><td>${esc(hearing.status)}</td></tr>`).join("");
      panel.innerHTML = `
        <div class="panel-head">
          <div><h2>${esc(detail.case_number)}</h2><p class="muted">${esc(detail.title)}</p></div>
          <span class="chip ok">${esc(detail.provider)}</span>
        </div>
        <div class="detail-grid">
          <div><span class="label">Court</span>${esc(detail.court)}</div>
          <div><span class="label">Jurisdiction</span>${esc(detail.jurisdiction)}</div>
          <div><span class="label">Type</span>${esc(detail.case_type)}</div>
          <div><span class="label">Status</span>${esc(detail.status)}</div>
          <div><span class="label">Filed</span>${esc(detail.filing_date)}</div>
          <div><span class="label">Judge</span>${esc(detail.judge || "—")}</div>
        </div>
        <h3>Parties</h3><ul class="list">${parties || "<li>No parties recorded</li>"}</ul>
        <h3>Orders</h3><div class="mini-list">${orders}</div>
        <h3>Hearing history</h3>
        <div class="table-wrap"><table><thead><tr><th>Date</th><th>Purpose</th><th>Courtroom</th><th>Judge</th><th>Status</th></tr></thead><tbody>${hearingRows || emptyRow(5, "No hearings recorded.")}</tbody></table></div>`;
    } catch (error) {
      panel.innerHTML = `<div class="alert error">${esc(error.message)}</div>`;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Documents                                                           */
  /* ------------------------------------------------------------------ */

  async function extractDocument() {
    if (!state.docFile) return;
    hideError("doc-error");
    const status = $("doc-status");
    status.className = "chip neutral";
    status.textContent = "Extracting";
    $("doc-result").innerHTML = '<div class="loading">Extracting text layer</div>';
    const button = $("doc-extract");
    button.disabled = true;
    button.textContent = "Extracting…";
    try {
      const form = new FormData();
      form.append("file", state.docFile);
      const data = await api("/api/documents/extract", { method: "POST", body: form });
      renderDocument(data);
    } catch (error) {
      status.className = "chip bad";
      status.textContent = "Error";
      $("doc-result").innerHTML = "";
      showError("doc-error", error.message);
    } finally {
      button.disabled = false;
      button.textContent = "Extract fields";
    }
  }

  function renderDocument(data) {
    const fields = data.fields;
    const status = $("doc-status");
    if (data.pending_verification.length) {
      status.className = "chip warn";
      status.textContent = `${data.pending_verification.length} pending`;
    } else {
      status.className = "chip ok";
      status.textContent = "Extracted";
    }
    const displayValue = (value) => {
      if (value === null || value === undefined) return '<span class="muted">null</span>';
      if (Array.isArray(value)) return esc(value.join(", "));
      return esc(value);
    };
    const rows = Object.keys(fields).map((key) => {
      const pending = data.pending_verification.includes(key);
      return `<tr><td class="mono">${esc(key)}</td><td>${displayValue(fields[key])}</td><td class="small">${esc(data.field_evidence[key] || "—")}</td><td>${pending ? '<span class="chip warn no-dot">pending</span>' : '<span class="chip ok no-dot">found</span>'}</td></tr>`;
    }).join("");
    const warnings = data.warnings.length
      ? `<div class="alert warn"><strong>Warnings</strong><ul>${data.warnings.map((warning) => `<li>${esc(warning)}</li>`).join("")}</ul></div>`
      : "";
    const limitations = `<div class="alert info"><strong>Limitations</strong><ul>${data.limitations.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>`;
    $("doc-result").innerHTML = `
      <div class="detail-grid">
        <div><span class="label">File</span>${esc(data.filename)}</div>
        <div><span class="label">Pages</span>${data.page_count}</div>
        <div><span class="label">Characters</span>${data.character_count}</div>
        <div><span class="label">OCR supported</span>${data.ocr_supported ? "yes" : "no"}</div>
      </div>
      ${warnings}
      <div class="table-wrap"><table><thead><tr><th>Field</th><th>Value</th><th>Evidence</th><th>State</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${limitations}
      <h4>Text preview</h4>
      <pre class="json small">${esc(data.text_preview || "[no extractable text]")}</pre>`;
  }

  /* ------------------------------------------------------------------ */
  /* Verification                                                        */
  /* ------------------------------------------------------------------ */

  async function loadVerification() {
    hideError("verification-error");
    await Promise.all([
      loadVerificationReport(),
      loadRunHistory(),
      loadIntegrity(),
    ]);
  }

  async function loadVerificationReport() {
    try {
      const report = await api("/api/verification/report");
      renderVerification(report);
    } catch (error) {
      showError("verification-error", error.message);
    }
  }

  async function loadIntegrity() {
    hideError("integrity-error");
    const badge = $("integrity-badge");
    const counts = $("integrity-counts");
    badge.className = "chip neutral";
    badge.textContent = "Checking chain…";
    counts.textContent = "";
    try {
      const result = await api("/api/verification/integrity");
      if (result.ok) {
        badge.className = "chip ok";
        badge.textContent = "Chain OK";
      } else {
        badge.className = "chip bad";
        badge.textContent = "Chain broken";
      }
      const brokenPart = result.first_broken_evidence_id != null
        ? ` · first broken #${result.first_broken_evidence_id}`
        : "";
      counts.textContent = `${result.checked_count} checked · ${result.broken_count} broken · ${result.unhashed_count} unhashed${brokenPart}`;
    } catch (error) {
      badge.className = "chip warn";
      badge.textContent = "Chain check failed";
      showError("integrity-error", error.message);
    }
  }

  async function loadRunHistory(preferredRunId = null) {
    hideError("run-history-error");
    const list = $("run-history-list");
    list.innerHTML = '<div class="loading">Loading run history</div>';
    try {
      const data = await api("/api/verification/runs?limit=20");
      const items = data.items || [];
      if (!items.length) {
        state.selectedRunId = null;
        $("export-audit-btn").disabled = true;
        $("selected-run-meta").textContent = "No run selected";
        $("run-drift-summary").innerHTML = "";
        $("run-drift-content").innerHTML = '<div class="empty">Select a verification run to inspect drift.</div>';
        $("selected-run-items-wrap").classList.add("hidden");
        list.innerHTML = '<div class="empty">No verification runs recorded yet. Run verification to create a ledger entry.</div>';
        return;
      }

      const targetRunId = (preferredRunId && items.some((run) => run.run_id === preferredRunId))
        ? preferredRunId
        : (state.selectedRunId && items.some((run) => run.run_id === state.selectedRunId)
            ? state.selectedRunId
            : items[0].run_id);

      list.innerHTML = items.map((run) => {
        const s = run.summary;
        const scope = run.provider || "all";
        const active = run.run_id === targetRunId ? "active" : "";
        return `
          <button type="button" class="run-row ${active}" data-run-id="${esc(run.run_id)}">
            <div class="row">
              <strong>${fmtDate(run.started_at)}</strong>
              <span class="chip neutral no-dot">${esc(scope)}</span>
            </div>
            <div class="row">
              <span class="mono small">${esc(run.run_id.slice(0, 12))}</span>
              <div class="chips">
                <span class="chip ok no-dot">${esc(s.verified)} verified</span>
                <span class="chip pending no-dot">${esc(s.pending_capture)} pending</span>
                ${s.auth_required ? `<span class="chip warn no-dot">${esc(s.auth_required)} auth</span>` : ""}
                ${s.failed ? `<span class="chip bad no-dot">${esc(s.failed)} failed</span>` : ""}
              </div>
            </div>
          </button>`;
      }).join("");

      $$("[data-run-id]", list).forEach((button) => {
        button.addEventListener("click", () => selectRun(button.dataset.runId));
      });

      await selectRun(targetRunId);
    } catch (error) {
      list.innerHTML = `<div class="empty">${esc(error.message)}</div>`;
      showError("run-history-error", error.message);
    }
  }

  async function selectRun(runId) {
    if (!runId) return;
    state.selectedRunId = runId;
    $$("[data-run-id]", $("run-history-list")).forEach((node) => {
      node.classList.toggle("active", node.dataset.runId === runId);
    });
    $("export-audit-btn").disabled = false;
    hideError("run-drift-error");
    $("run-drift-summary").innerHTML = "";
    $("run-drift-content").innerHTML = '<div class="loading">Loading run details and drift</div>';
    $("selected-run-items-wrap").classList.add("hidden");

    try {
      const [detail, diff] = await Promise.all([
        api(`/api/verification/runs/${encodeURIComponent(runId)}`),
        api(`/api/verification/runs/${encodeURIComponent(runId)}/diff`),
      ]);
      renderSelectedRun(detail, diff);
    } catch (error) {
      $("run-drift-content").innerHTML = "";
      showError("run-drift-error", error.message);
    }
  }

  function renderSelectedRun(detail, diff) {
    const run = detail.run;
    const scope = run.provider || "all";
    const baseLabel = diff.base_run_id ? `vs ${diff.base_run_id.slice(0, 8)}` : "baseline run";
    $("selected-run-meta").textContent = `Run ${run.run_id.slice(0, 8)} · ${scope} · ${baseLabel}`;

    const ds = diff.summary;
    $("run-drift-summary").innerHTML = [
      ["Changed", ds.changed, ds.changed ? "warn" : "ok"],
      ["Status changes", ds.status_changes, ds.status_changes ? "bad" : ""],
      ["Response changes", ds.response_changes, ds.response_changes ? "warn" : ""],
      ["Added", ds.added, ""],
      ["Removed", ds.removed, ""],
    ].map(([label, value, cls]) => `<article class="card ${cls}"><span class="card-label">${esc(label)}</span><strong>${esc(value)}</strong></article>`).join("");

    const driftContent = $("run-drift-content");
    if (!diff.changes.length) {
      driftContent.innerHTML = '<div class="empty">No drift detected.</div>';
    } else {
      const rows = diff.changes.map((change) => {
        const prevFp = change.previous_fingerprint || "";
        const currFp = change.current_fingerprint || "";
        const fpChanged = prevFp !== currFp;
        const fpText = fpChanged
          ? `Changed (${prevFp ? prevFp.slice(0, 8) : "none"} → ${currFp ? currFp.slice(0, 8) : "none"})`
          : "Unchanged";
        const prevBadge = change.previous_status ? statusPill(change.previous_status) : '<span class="muted">—</span>';
        const currBadge = change.current_status ? statusPill(change.current_status) : '<span class="muted">—</span>';
        return `
          <tr>
            <td>${esc(change.provider)}</td>
            <td><strong>${esc(change.endpoint_name)}</strong></td>
            <td class="mono small">${esc(change.change_types.join(", "))}</td>
            <td>${prevBadge} → ${currBadge}</td>
            <td class="small mono">${esc(fpText)}</td>
          </tr>`;
      }).join("");
      driftContent.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead><tr><th>Provider</th><th>Endpoint</th><th>Change type</th><th>Status</th><th>Fingerprint</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>`;
    }

    const itemsWrap = $("selected-run-items-wrap");
    const itemsBody = $("selected-run-items-table").querySelector("tbody");
    $("selected-run-items-count").textContent = `${detail.items.length} item(s)`;
    itemsBody.innerHTML = detail.items.length
      ? detail.items.map((item) => `
          <tr>
            <td>${esc(item.provider)}</td>
            <td><strong>${esc(item.endpoint_name)}</strong></td>
            <td>${statusPill(item.status)}</td>
            <td class="small mono">${esc(item.response_fingerprint ? `${item.response_fingerprint.slice(0, 12)}…` : "—")}</td>
            <td class="small mono">${esc(item.evidence_ref || "—")}</td>
          </tr>`).join("")
      : emptyRow(5, "No items recorded for this run.");
    itemsWrap.classList.remove("hidden");
  }

  async function exportAuditBundle() {
    const runId = state.selectedRunId;
    if (!runId) return;
    const button = $("export-audit-btn");
    button.disabled = true;
    button.textContent = "Exporting…";
    try {
      const response = await fetch(`/api/verification/runs/${encodeURIComponent(runId)}/export`);
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        const detail = payload && payload.error ? payload.error : {};
        throw new Error(detail.message || `Export failed (${response.status})`);
      }
      const disposition = response.headers.get("content-disposition") || "";
      const match = disposition.match(/filename="([^"]+)"/);
      const filename = match ? match[1] : `docketbridge-verification-${runId}.json`;
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      try {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
      } finally {
        URL.revokeObjectURL(url);
      }
      toast("Audit bundle downloaded.");
    } catch (error) {
      showError("run-drift-error", error.message);
      toast(error.message, "error");
    } finally {
      button.disabled = !state.selectedRunId;
      button.textContent = "Export audit bundle";
    }
  }

  function renderVerification(report) {
    state.lastReport = report;
    const summary = report.summary;
    $("verification-summary").innerHTML = [
      ["Total", summary.total, ""],
      ["Verified", summary.verified, "ok"],
      ["Pending capture", summary.pending_capture, "pending"],
      ["Auth required", summary.auth_required, "warn"],
      ["Failed", summary.failed, "bad"],
    ].map(([label, value, cls]) => `<article class="card ${cls}"><span class="card-label">${esc(label)}</span><strong>${esc(value)}</strong></article>`).join("");
    $("verification-notes").innerHTML = report.notes.map((note) => `<p>${esc(note)}</p>`).join("");

    const body = $("verification-table").querySelector("tbody");
    body.innerHTML = report.endpoints.length
      ? report.endpoints.map((endpoint) => `
          <tr>
            <td>${esc(endpoint.provider)}</td>
            <td><strong>${esc(endpoint.name)}</strong><div class="small mono">${esc(endpoint.method)} ${esc(endpoint.path)}</div></td>
            <td>${statusPill(endpoint.status)}</td>
            <td class="small">${fmtDate(endpoint.last_tested_at)}</td>
            <td class="small mono">${esc(endpoint.evidence_ref || "—")}</td>
          </tr>`).join("")
      : emptyRow(5, "No endpoints registered.");

    const evidence = $("evidence-list");
    evidence.innerHTML = report.evidence.length
      ? report.evidence.map((item) => `
          <details class="entry">
            <summary>
              <span class="idx">${esc(item.evidence_ref || `#${item.id}`)}</span>
              <span class="grow"><strong>${esc(item.provider)}</strong> · ${esc(item.endpoint_name)}</span>
              ${statusPill(item.status)}
              <span class="small">${fmtDate(item.tested_at)}</span>
            </summary>
            <div class="entry-body">
              ${item.error_details ? `<div class="alert error">${esc(item.error_details)}</div>` : ""}
              <h4>Request summary</h4>
              <pre class="json small">${esc(pretty(item.request_summary))}</pre>
              <h4>Response summary</h4>
              <pre class="json small">${esc(pretty(item.response_summary))}</pre>
              <h4>Schema validation</h4>
              <pre class="json small">${esc(pretty(item.schema_validation))}</pre>
            </div>
          </details>`).join("")
      : '<div class="empty">No evidence recorded. Run verification to create evidence.</div>';
  }

  async function runVerification(provider) {
    hideError("verification-error");
    const buttons = $$("[data-run-verification]");
    buttons.forEach((button) => { button.disabled = true; });
    toast(provider ? `Running ${provider} verification…` : "Running all verification checks…");
    try {
      const result = await api("/api/verification/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(provider ? { provider } : {}),
      });
      renderVerification(result);
      await Promise.all([
        loadRunHistory(result.run_id || null),
        loadIntegrity(),
      ]);
      toast("Verification run complete.");
    } catch (error) {
      showError("verification-error", error.message);
      toast(error.message, "error");
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  /* ------------------------------------------------------------------ */
  /* Wiring                                                              */
  /* ------------------------------------------------------------------ */

  function bindEvents() {
    bindViewNavigation();

    $("refresh-view").addEventListener("click", () => {
      if (state.view === "overview") loadOverview();
      else if (state.view === "endpoints") loadEndpoints();
      else if (state.view === "verification") loadVerification();
      else if (state.view === "activity") loadActivity();
      else if (state.view === "cases") loadCases($("case-query").value || "", false);
      else toast("This view has no background refresh.");
    });

    initialiseDropzone("har-drop", "har-file", "har-filename", (file) => {
      state.harFile = file;
      $("har-analyse").disabled = false;
    });
    $("har-analyse").addEventListener("click", analyseHar);

    $("endpoint-status-filter").addEventListener("change", loadEndpoints);
    $("endpoints-refresh").addEventListener("click", loadEndpoints);

    $("replay-form").addEventListener("submit", submitReplay);

    $("case-form").addEventListener("submit", (event) => {
      event.preventDefault();
      $("case-detail").classList.add("hidden");
      loadCases($("case-query").value || "", false);
    });

    initialiseDropzone("doc-drop", "doc-file", "doc-filename", (file) => {
      state.docFile = file;
      $("doc-extract").disabled = false;
    });
    $("doc-extract").addEventListener("click", extractDocument);

    $$("[data-run-verification]").forEach((button) => {
      button.addEventListener("click", () => runVerification(button.dataset.runVerification));
    });
    $("export-audit-btn").addEventListener("click", exportAuditBundle);

    $("activity-level").addEventListener("change", loadActivity);
    $("activity-refresh").addEventListener("click", loadActivity);
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    loadOverview();
  });
})();
