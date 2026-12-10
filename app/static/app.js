import { UI_STRINGS } from "/static/i18n.js";

const createEmptyRow = () => ({ test_name: "", value: "", unit: "", reference_range: "" });
const createEmptyRows = (count) => Array.from({ length: count }, createEmptyRow);

const state = {
  language: "en",
  catalog: [],
  catalogByName: new Map(),
  samples: {},
  rows: createEmptyRows(3),
  analysis: null,
  activeFilter: "all",
  searchQuery: "",
  checkedQuestions: new Set(),
  customQuestions: [],
  imagePreviewUrl: null,
  imageZoom: 1,
  compareEarlier: createEmptyRows(2),
  compareRecent: createEmptyRows(2),
  compareResult: null,
};

const $ = (id) => document.getElementById(id);

function t(key, vars = null) {
  let str =
    (UI_STRINGS[state.language] && UI_STRINGS[state.language][key]) ||
    UI_STRINGS.en[key] ||
    key;
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      str = str.replaceAll(`{${k}}`, String(v));
    }
  }
  return str;
}

function showToast(msg) {
  const el = $("toastEl");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function announceSr(msg) {
  const el = $("srAnnouncer");
  if (!el) return;
  el.textContent = "";
  requestAnimationFrame(() => {
    el.textContent = msg;
  });
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function debounce(fn, delayMs) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delayMs);
  };
}

async function withButtonBusy(btn, task) {
  if (!btn) return task();
  if (btn.disabled) return;
  btn.disabled = true;
  try {
    return await task();
  } finally {
    btn.disabled = false;
  }
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("Could not read file."));
    reader.readAsDataURL(file);
  });
}

async function uploadReportFile(file) {
  const base64DataUrl = await readFileAsDataUrl(file);
  const res = await fetch("/api/parse-upload", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename: file.name, content_base64: base64DataUrl }),
  });
  const data = await res.json();
  return { ok: res.ok, data };
}

// --- Language & UI Strings ---
function applyTranslations() {
  document.documentElement.lang = state.language;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key) {
      el.textContent = t(key);
    }
  });
  $("resultSearchInput").placeholder = t("searchPlaceholder");
  $("customQuestionInput").placeholder = t("addCustomQuestionPlaceholder");
  $("patientNotesInput").placeholder = t("notesPlaceholder");
  $("zoomOutBtn").setAttribute("aria-label", t("zoomOutAria"));
  $("zoomResetBtn").setAttribute("aria-label", t("zoomResetAria"));
  $("zoomInBtn").setAttribute("aria-label", t("zoomInAria"));
  $("removePreviewBtn").setAttribute("aria-label", t("hidePreviewAria"));
}

async function setLanguage(lang) {
  state.language = lang;
  document.querySelectorAll(".lang-btn").forEach((b) => {
    const isActive = b.dataset.lang === lang;
    b.classList.toggle("active", isActive);
    b.setAttribute("aria-pressed", String(isActive));
  });
  applyTranslations();
  renderEntryTable();
  renderCompareRows(state.compareEarlier, "earlierRowsWrap");
  renderCompareRows(state.compareRecent, "recentRowsWrap");
  await loadCatalog();
  if (state.analysis) {
    await runAnalysis({ switchToTab: false });
  }
  if (state.compareResult) {
    await runComparison();
  }
}

// --- Catalog & Samples ---
async function loadCatalog() {
  try {
    const res = await fetch(`/api/catalog?language=${encodeURIComponent(state.language)}`);
    if (!res.ok) return;
    const data = await res.json();
    state.catalog = data.tests || [];
    state.catalogByName = new Map();
    for (const item of state.catalog) {
      state.catalogByName.set(item.english_name.toLowerCase(), item);
      state.catalogByName.set(item.name.toLowerCase(), item);
    }
    state.samples = data.samples || {};
    $("testSuggestions").innerHTML = state.catalog
      .map(
        (item) =>
          `<option value="${escapeHtml(item.english_name)}">${escapeHtml(item.name)} (${escapeHtml(item.default_unit)})</option>`
      )
      .join("");
  } catch {
    // Graceful silent ignore if offline
  }
}

// --- Tabs (WAI-ARIA compliant) ---
function switchTab(tabName, { focusTab = false } = {}) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const isTarget = btn.dataset.tab === tabName;
    btn.classList.toggle("active", isTarget);
    btn.setAttribute("aria-selected", String(isTarget));
    btn.setAttribute("tabindex", isTarget ? "0" : "-1");
    if (isTarget && focusTab) btn.focus();
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const isTarget = panel.id === `panel-${tabName}`;
    panel.classList.toggle("hidden", !isTarget);
    panel.hidden = !isTarget;
  });
}

// --- Tab 1: Editable Input Table ---
function renderEntryTable() {
  const tbody = $("entryTableBody");
  tbody.innerHTML = state.rows
    .map((row, idx) => {
      const rowNum = idx + 1;
      return `
      <tr data-row="${idx}">
        <td>
          <input type="text" class="inp-name" data-field="test_name" list="testSuggestions" placeholder="e.g. Hemoglobin" aria-label="${escapeHtml(t("rowTestAria", { num: rowNum }))}" value="${escapeHtml(row.test_name)}" />
        </td>
        <td>
          <input type="text" class="inp-val" data-field="value" placeholder="e.g. 13.4" aria-label="${escapeHtml(t("rowValueAria", { num: rowNum }))}" value="${escapeHtml(row.value)}" />
        </td>
        <td>
          <input type="text" class="inp-unit" data-field="unit" placeholder="e.g. g/dL" aria-label="${escapeHtml(t("rowUnitAria", { num: rowNum }))}" value="${escapeHtml(row.unit)}" />
        </td>
        <td>
          <input type="text" class="inp-range" data-field="reference_range" placeholder="e.g. 12.0 - 16.0 or &lt; 100" aria-label="${escapeHtml(t("rowRangeAria", { num: rowNum }))}" value="${escapeHtml(row.reference_range)}" />
        </td>
        <td>
          <button type="button" class="remove-row-btn" title="${escapeHtml(t("removeRowAria", { num: rowNum }))}" aria-label="${escapeHtml(t("removeRowAria", { num: rowNum }))}">✕</button>
        </td>
      </tr>`;
    })
    .join("");
}

function updateImagePreview(dataUrl) {
  state.imagePreviewUrl = dataUrl;
  state.imageZoom = 1;
  const layout = $("editorLayout");
  const card = $("imagePreviewCard");
  const img = $("uploadedImageEl");
  if (dataUrl) {
    img.src = dataUrl;
    img.style.transform = "scale(1)";
    card.classList.remove("hidden");
    layout.classList.add("with-preview");
  } else {
    img.removeAttribute("src");
    card.classList.add("hidden");
    layout.classList.remove("with-preview");
  }
}

function showUploadStatus(msg) {
  const el = $("uploadStatusBanner");
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
  } else {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
}

async function handleFileUpload(file) {
  if (!file) return;
  showUploadStatus(t("parsingFile"));
  try {
    const { ok, data } = await uploadReportFile(file);
    if (!ok) {
      showUploadStatus(data.detail || t("uploadFailed"));
      return;
    }
    showUploadStatus(data.message);
    if (data.report_date && /^\d{4}-\d{2}-\d{2}$/.test(data.report_date)) {
      $("reportDateInput").value = data.report_date;
    }
    updateImagePreview(data.image_data_url || null);
    if (data.tests && data.tests.length > 0) {
      state.rows = data.tests.map((item) => ({
        test_name: item.test_name || "",
        value: item.value || "",
        unit: item.unit || "",
        reference_range: item.reference_range || "",
      }));
      $("reportTitleInput").value = file.name.replace(/\.[^.]+$/, "");
      renderEntryTable();
    }
  } catch {
    showUploadStatus(t("fileProcessError"));
  }
}

async function handleExtractPastedText() {
  const text = $("pasteTextArea").value.trim();
  if (!text) return;
  try {
    const res = await fetch("/api/parse-text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const data = await res.json();
    if (!res.ok) {
      showUploadStatus(data.detail || t("textExtractErrorToast"));
      return;
    }
    showUploadStatus(data.message);
    if (data.report_date && /^\d{4}-\d{2}-\d{2}$/.test(data.report_date)) {
      $("reportDateInput").value = data.report_date;
    }
    if (data.tests && data.tests.length > 0) {
      state.rows = data.tests.map((x) => ({
        test_name: x.test_name,
        value: x.value,
        unit: x.unit,
        reference_range: x.reference_range,
      }));
      renderEntryTable();
    }
  } catch {
    showUploadStatus(t("textExtractErrorToast"));
  }
}

function loadSamplePreset(presetId) {
  const sample = state.samples[presetId];
  if (!sample) return;
  state.rows = sample.tests.map((x) => ({ ...x }));
  $("reportTitleInput").value = sample.title[state.language] || sample.title.en;
  $("reportDateInput").value = sample.report_date || "";
  updateImagePreview(null);
  showUploadStatus("");
  renderEntryTable();
  showToast(t("sampleLoadedToast"));
}

// --- Tab 2: Analyze & Render Results ---
async function runAnalysis({ switchToTab = true } = {}) {
  const validRows = state.rows.filter((r) => r.test_name.trim() && r.value.trim());
  if (validRows.length === 0) {
    showToast(t("enterOneRowToast"));
    return;
  }

  const payload = {
    report_title: $("reportTitleInput").value.trim() || "Lab Report",
    report_date: $("reportDateInput").value || null,
    language: state.language,
    tests: validRows,
  };

  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      showToast(t("analyzeErrorToast"));
      return;
    }
    state.analysis = await res.json();

    state.checkedQuestions = new Set(
      state.analysis.doctor_questions
        .filter((q) => q.priority === "high" || state.analysis.counts.outside_range === 0)
        .map((q) => q.question)
    );
    if (state.checkedQuestions.size === 0 && state.analysis.doctor_questions.length > 0) {
      state.checkedQuestions.add(state.analysis.doctor_questions[0].question);
    }

    renderAnalysis();
    announceSr(t("analysisReadySr", { headline: state.analysis.summary_headline }));
    if (switchToTab) {
      switchTab("results");
    }
  } catch {
    showToast(t("analyzeErrorToast"));
  }
}

function statusIcon(status) {
  if (status === "in_range") return "✓";
  if (status === "below_range") return "↓";
  if (status === "above_range") return "↑";
  return "•";
}

function renderRangeBar(res) {
  if (res.gauge_percent == null || res.range_start_percent == null || res.range_end_percent == null) {
    return `<span class="muted small">—</span>`;
  }
  const widthPct = Math.max(4, res.range_end_percent - res.range_start_percent);
  const markerCls = res.status === "in_range" ? "in_range" : "outside";
  return `
    <div class="range-bar" role="img" aria-label="${escapeHtml(t("rangeBarAria"))}">
      <div class="range-safe-zone" style="left:${res.range_start_percent}%; width:${widthPct}%;"></div>
      <div class="range-marker ${markerCls}" style="left:${res.gauge_percent}%;"></div>
    </div>
  `;
}

function getFilteredResults() {
  if (!state.analysis) return [];
  let list = [...state.analysis.results];
  const q = state.searchQuery.trim().toLowerCase();
  if (q) {
    list = list.filter(
      (r) =>
        r.display_name.toLowerCase().includes(q) ||
        r.test_name.toLowerCase().includes(q) ||
        r.category.toLowerCase().includes(q)
    );
  }
  if (state.activeFilter === "outside") {
    list.sort((a, b) => {
      const aOut = a.status === "above_range" || a.status === "below_range" ? 0 : 1;
      const bOut = b.status === "above_range" || b.status === "below_range" ? 0 : 1;
      return aOut - bOut;
    });
  } else if (state.activeFilter === "in_range") {
    list = list.filter((r) => r.status === "in_range");
  }
  return list;
}

function renderFilteredResults() {
  const a = state.analysis;
  if (!a) return;

  const filtered = getFilteredResults();
  const tbody = $("resultsTableBody");
  const grid = $("explanationsGrid");

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="muted">${escapeHtml(t("noMatchesFilter"))}</td></tr>`;
    grid.innerHTML = `<p class="muted">${escapeHtml(t("noMatchesFilter"))}</p>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((r) => {
      const isOut = r.status === "above_range" || r.status === "below_range";
      return `
        <tr class="${isOut ? "row-outside" : ""}">
          <td>
            <strong>${escapeHtml(r.display_name)}</strong>
            <span class="cat-sub">${escapeHtml(r.category)}</span>
          </td>
          <td class="val-cell">${escapeHtml(r.value_raw)} <span class="muted small">${escapeHtml(r.unit)}</span></td>
          <td>${escapeHtml(r.reference_range_raw || t("notListed"))}</td>
          <td>${renderRangeBar(r)}</td>
          <td>
            <span class="status-badge status-${r.status}">
              <span aria-hidden="true">${statusIcon(r.status)}</span>
              <span>${escapeHtml(r.status_label)}</span>
            </span>
          </td>
        </tr>`;
    })
    .join("");

  grid.innerHTML = filtered
    .map((r) => {
      const isOut = r.status === "above_range" || r.status === "below_range";
      const factorsHtml = r.common_non_diagnostic_factors.length
        ? `<div class="exp-block-label">${escapeHtml(t("commonFactors"))}</div>
           <ul class="factors-list">${r.common_non_diagnostic_factors.map((f) => `<li>${escapeHtml(f)}</li>`).join("")}</ul>`
        : "";
      return `
        <article class="exp-card ${isOut ? "outside" : r.status === "in_range" ? "in_range" : ""}">
          <div class="exp-card-head">
            <div>
              <h4>${escapeHtml(r.display_name)} — ${escapeHtml(r.value_raw)} ${escapeHtml(r.unit)}</h4>
              <span class="status-badge status-${r.status} status-badge-card">
                <span aria-hidden="true">${statusIcon(r.status)}</span>
                <span>${escapeHtml(r.status_label)}</span>
              </span>
            </div>
            <button type="button" class="btn-ghost-sm speak-card-btn no-print" data-test-id="${escapeHtml(r.id)}" aria-label="${escapeHtml(t("listenTest"))}: ${escapeHtml(r.display_name)}">
              <span aria-hidden="true">🔊</span> ${escapeHtml(t("listenTest"))}
            </button>
          </div>
          <div class="exp-block-label">${escapeHtml(t("whatItMeasures"))}</div>
          <p>${escapeHtml(r.what_it_measures)}</p>
          <div class="exp-block-label">${escapeHtml(t("rangeReading"))}</div>
          <p>${escapeHtml(r.range_context)}</p>
          ${factorsHtml}
        </article>`;
    })
    .join("");
}

function renderAnalysis() {
  const a = state.analysis;
  if (!a) {
    $("emptyResultsState").classList.remove("hidden");
    $("resultsContent").classList.add("hidden");
    return;
  }
  $("emptyResultsState").classList.add("hidden");
  $("resultsContent").classList.remove("hidden");

  $("summaryHeadline").textContent = a.summary_headline;
  $("summaryDetails").textContent = a.summary_details;
  $("summaryMetaLine").textContent = [a.report_title, a.report_date].filter(Boolean).join(" • ");
  $("kpiTotal").textContent = a.counts.total;
  $("kpiIn").textContent = a.counts.in_range;
  $("kpiOut").textContent = a.counts.outside_range;

  renderFilteredResults();
  renderQuestionsList();

  $("glossaryGrid").innerHTML = a.glossary
    .map(
      (g) => `
      <div class="glossary-item">
        <strong>${escapeHtml(g.term)}</strong>
        <p>${escapeHtml(g.definition)}</p>
      </div>`
    )
    .join("");
}

function renderQuestionsList() {
  if (!state.analysis) return;
  const allQuestions = [
    ...state.analysis.doctor_questions,
    ...state.customQuestions.map((q, idx) => ({
      id: `custom-${idx}`,
      category: t("myQuestionTag"),
      related_test: null,
      question: q,
      priority: "standard",
    })),
  ];

  $("questionsList").innerHTML = allQuestions
    .map((q, i) => {
      const checked = state.checkedQuestions.has(q.question) ? "checked" : "";
      const tag = q.related_test ? `${q.category} • ${q.related_test}` : q.category;
      return `
        <li class="question-item ${q.priority === "high" ? "priority-high" : ""}">
          <input type="checkbox" id="q-chk-${i}" data-q="${escapeHtml(q.question)}" ${checked} />
          <label for="q-chk-${i}">
            <span class="q-meta">${escapeHtml(tag)}</span>
            <div>${escapeHtml(q.question)}</div>
          </label>
        </li>`;
    })
    .join("");
}

// --- Text-to-Speech (Accessibility) ---
function speakText(text) {
  if (!("speechSynthesis" in window)) {
    showToast(t("ttsUnsupportedToast"));
    return;
  }
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  const langMap = { en: "en-US", es: "es-ES", hi: "hi-IN" };
  utter.lang = langMap[state.language] || "en-US";
  utter.rate = Number($("ttsRate").value) || 1;
  $("ttsStopBtn").classList.remove("hidden");
  utter.onend = () => $("ttsStopBtn").classList.add("hidden");
  utter.onerror = () => $("ttsStopBtn").classList.add("hidden");
  window.speechSynthesis.speak(utter);
}

function stopSpeech() {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  $("ttsStopBtn").classList.add("hidden");
}

// --- Export PDF & Copy ---
async function downloadPdfSummary() {
  if (!state.analysis) return;
  try {
    const selected = Array.from(state.checkedQuestions);
    const res = await fetch("/api/export-pdf", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        analysis: state.analysis,
        selected_questions: selected,
        patient_notes: $("patientNotesInput").value.trim() || null,
      }),
    });
    if (!res.ok) {
      showToast(t("pdfFailedToast"));
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "PlainLabs_Summary.pdf";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch {
    showToast(t("pdfFailedToast"));
  }
}

async function copyTextToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(t("copiedToast"));
  } catch {
    showToast(t("copyUnsupportedToast"));
  }
}

// --- Tab 3: Two-Report Comparison ---
function renderCompareRows(list, containerId) {
  $(containerId).innerHTML = list
    .map((r, idx) => {
      const rowNum = idx + 1;
      return `
      <div class="mini-row" data-idx="${idx}">
        <input type="text" class="c-name" data-field="test_name" list="testSuggestions" placeholder="${escapeHtml(t("thTest"))}" aria-label="${escapeHtml(t("rowTestAria", { num: rowNum }))}" value="${escapeHtml(r.test_name)}" />
        <input type="text" class="c-val" data-field="value" placeholder="${escapeHtml(t("colValue"))}" aria-label="${escapeHtml(t("rowValueAria", { num: rowNum }))}" value="${escapeHtml(r.value)}" />
        <input type="text" class="c-unit" data-field="unit" placeholder="${escapeHtml(t("colUnit"))}" aria-label="${escapeHtml(t("rowUnitAria", { num: rowNum }))}" value="${escapeHtml(r.unit)}" />
        <input type="text" class="c-range" data-field="reference_range" placeholder="${escapeHtml(t("thRange"))}" aria-label="${escapeHtml(t("rowRangeAria", { num: rowNum }))}" value="${escapeHtml(r.reference_range)}" />
        <button type="button" class="remove-row-btn" aria-label="${escapeHtml(t("removeRowAria", { num: rowNum }))}">✕</button>
      </div>`;
    })
    .join("");
}

function bindCompareListDelegation(containerId, getList) {
  const wrap = $(containerId);
  wrap.addEventListener("input", (e) => {
    const field = e.target.dataset?.field;
    const rowEl = e.target.closest(".mini-row");
    if (!field || !rowEl) return;
    const idx = Number(rowEl.dataset.idx);
    const list = getList();
    if (list[idx]) list[idx][field] = e.target.value;
  });
  wrap.addEventListener("click", (e) => {
    const btn = e.target.closest(".remove-row-btn");
    if (!btn) return;
    const rowEl = btn.closest(".mini-row");
    if (!rowEl) return;
    const idx = Number(rowEl.dataset.idx);
    const list = getList();
    if (list.length > 1) list.splice(idx, 1);
    else list[0] = createEmptyRow();
    renderCompareRows(list, containerId);
  });
}

async function handleCompareFileUpload(file, targetList, containerId, labelInputId, dateInputId) {
  if (!file) return;
  try {
    const { ok, data } = await uploadReportFile(file);
    if (ok && data.tests && data.tests.length) {
      targetList.length = 0;
      data.tests.forEach((item) =>
        targetList.push({
          test_name: item.test_name,
          value: item.value,
          unit: item.unit,
          reference_range: item.reference_range,
        })
      );
      $(labelInputId).value = file.name.replace(/\.[^.]+$/, "");
      if (data.report_date && /^\d{4}-\d{2}-\d{2}$/.test(data.report_date)) {
        $(dateInputId).value = data.report_date;
      }
      renderCompareRows(targetList, containerId);
      showToast(t("loadedFileTestsToast", { count: data.tests.length, file: file.name }));
    } else {
      showToast(t("extractFailedToast"));
    }
  } catch {
    showToast(t("extractFailedToast"));
  }
}

async function runComparison() {
  const earlier = state.compareEarlier.filter((r) => r.test_name.trim() && r.value.trim());
  const recent = state.compareRecent.filter((r) => r.test_name.trim() && r.value.trim());
  if (!earlier.length || !recent.length) {
    showToast(t("compareNeedBothToast"));
    return;
  }

  try {
    const res = await fetch("/api/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        language: state.language,
        earlier_label: $("earlierLabelInput").value.trim() || t("earlierHeading"),
        earlier_date: $("earlierDateInput").value || null,
        earlier_tests: earlier,
        recent_label: $("recentLabelInput").value.trim() || t("recentHeading"),
        recent_date: $("recentDateInput").value || null,
        recent_tests: recent,
      }),
    });
    if (!res.ok) {
      showToast(t("compareFailedToast"));
      return;
    }
    const data = await res.json();
    state.compareResult = data;

    $("compareOutputCard").classList.remove("hidden");
    $("compareHeadline").textContent = data.headline;
    $("compareTableBody").innerHTML = data.comparisons
      .map((c) => {
        let changeTxt = "—";
        if (c.direction === "unit_mismatch") {
          changeTxt = t("unitMismatchLabel");
        } else if (c.absolute_change != null) {
          const sign = c.absolute_change > 0 ? "+" : "";
          const pct = c.percent_change != null ? ` (${sign}${c.percent_change}%)` : "";
          changeTxt = `${sign}${c.absolute_change}${pct}`;
        }
        return `
          <tr>
            <td><strong>${escapeHtml(c.display_name)}</strong><span class="cat-sub">${escapeHtml(c.category)}</span></td>
            <td>${escapeHtml(c.earlier_value_raw)} ${escapeHtml(c.unit_earlier)}<span class="cat-sub">${escapeHtml(c.earlier_status_label)}</span></td>
            <td>${escapeHtml(c.recent_value_raw)} ${escapeHtml(c.unit_recent)}<span class="cat-sub">${escapeHtml(c.recent_status_label)}</span></td>
            <td class="val-cell">${escapeHtml(changeTxt)}</td>
            <td>${escapeHtml(c.trend_summary)}</td>
          </tr>`;
      })
      .join("");

    const unmatchedParts = [];
    if (data.unmatched_earlier.length) {
      unmatchedParts.push(`${t("onlyInEarlier")} ${data.unmatched_earlier.join(", ")}`);
    }
    if (data.unmatched_recent.length) {
      unmatchedParts.push(`${t("onlyInRecent")} ${data.unmatched_recent.join(", ")}`);
    }
    $("compareUnmatchedBox").textContent = unmatchedParts.join(" | ");

    if (data.comparison_questions.length) {
      $("compareQuestionsBox").innerHTML = `
        <h4>${escapeHtml(t("compareQuestionsTitle"))}</h4>
        <ul class="factors-list">${data.comparison_questions.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}</ul>
      `;
    } else {
      $("compareQuestionsBox").innerHTML = "";
    }
    announceSr(t("compareReadySr", { headline: data.headline }));
  } catch {
    showToast(t("compareFailedToast"));
  }
}

// --- Privacy Modal Focus Management & Wipe ---
let lastFocusedBeforeModal = null;

function openPrivacyModal() {
  lastFocusedBeforeModal = document.activeElement;
  const modal = $("privacyModal");
  modal.classList.remove("hidden");
  $("closePrivacyBtn").focus();
}

function closePrivacyModal() {
  const modal = $("privacyModal");
  if (modal.classList.contains("hidden")) return;
  modal.classList.add("hidden");
  if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === "function") {
    lastFocusedBeforeModal.focus();
  }
}

async function wipeAllData() {
  stopSpeech();
  state.rows = createEmptyRows(3);
  state.analysis = null;
  state.checkedQuestions = new Set();
  state.customQuestions = [];
  state.compareEarlier = createEmptyRows(2);
  state.compareRecent = createEmptyRows(2);
  state.compareResult = null;

  $("fileInput").value = "";
  $("pasteTextArea").value = "";
  $("reportTitleInput").value = "My Lab Report";
  $("reportDateInput").value = "";
  $("patientNotesInput").value = "";
  $("customQuestionInput").value = "";
  $("resultSearchInput").value = "";
  $("compareOutputCard").classList.add("hidden");
  updateImagePreview(null);
  showUploadStatus("");

  try {
    sessionStorage.clear();
    localStorage.clear();
    await fetch("/api/privacy/wipe-ack", { method: "POST" });
  } catch {
    // Offline fallback
  }

  renderEntryTable();
  renderAnalysis();
  renderCompareRows(state.compareEarlier, "earlierRowsWrap");
  renderCompareRows(state.compareRecent, "recentRowsWrap");
  closePrivacyModal();
  switchTab("input");
  showToast(t("wipedToast"));
}

// --- Initialization ---
function initEvents() {
  const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));
  tabBtns.forEach((btn, idx) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    btn.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabBtns.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabBtns.length) % tabBtns.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabBtns.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        switchTab(tabBtns[nextIdx].dataset.tab, { focusTab: true });
      }
    });
  });

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => setLanguage(btn.dataset.lang));
  });

  // Upload interactions
  const dropZone = $("dropZone");
  const fileInput = $("fileInput");
  $("browseBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    fileInput.click();
  });
  dropZone.addEventListener("click", () => fileInput.click());
  dropZone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("dragover");
  });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) handleFileUpload(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files?.[0]) handleFileUpload(fileInput.files[0]);
  });

  $("togglePasteBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    const wrap = $("pasteAreaWrap");
    const isHidden = wrap.classList.toggle("hidden");
    e.currentTarget.setAttribute("aria-expanded", String(!isHidden));
  });
  $("extractTextBtn").addEventListener("click", (e) =>
    withButtonBusy(e.currentTarget, handleExtractPastedText)
  );

  document.querySelectorAll("[data-sample]").forEach((btn) => {
    btn.addEventListener("click", () => loadSamplePreset(btn.dataset.sample));
  });

  // Image viewer zoom
  $("zoomInBtn").addEventListener("click", () => {
    state.imageZoom = Math.min(2.5, state.imageZoom + 0.25);
    $("uploadedImageEl").style.transform = `scale(${state.imageZoom})`;
  });
  $("zoomOutBtn").addEventListener("click", () => {
    state.imageZoom = Math.max(0.5, state.imageZoom - 0.25);
    $("uploadedImageEl").style.transform = `scale(${state.imageZoom})`;
  });
  $("zoomResetBtn").addEventListener("click", () => {
    state.imageZoom = 1;
    $("uploadedImageEl").style.transform = "scale(1)";
  });
  $("removePreviewBtn").addEventListener("click", () => updateImagePreview(null));

  // Entry table delegation & controls
  const entryBody = $("entryTableBody");
  entryBody.addEventListener("input", (e) => {
    const field = e.target.dataset?.field;
    const tr = e.target.closest("tr");
    if (!field || !tr) return;
    const idx = Number(tr.dataset.row);
    if (state.rows[idx]) state.rows[idx][field] = e.target.value;
  });
  entryBody.addEventListener("change", (e) => {
    if (!e.target.classList.contains("inp-name")) return;
    const tr = e.target.closest("tr");
    if (!tr) return;
    const idx = Number(tr.dataset.row);
    const match = state.catalogByName.get(e.target.value.trim().toLowerCase());
    const unitEl = tr.querySelector(".inp-unit");
    if (match && unitEl && !unitEl.value.trim()) {
      unitEl.value = match.default_unit;
      state.rows[idx].unit = match.default_unit;
    }
  });
  entryBody.addEventListener("click", (e) => {
    const btn = e.target.closest(".remove-row-btn");
    if (!btn) return;
    const tr = btn.closest("tr");
    if (!tr) return;
    const idx = Number(tr.dataset.row);
    if (state.rows.length <= 1) {
      state.rows[0] = createEmptyRow();
    } else {
      state.rows.splice(idx, 1);
    }
    renderEntryTable();
  });

  $("addRowBtn").addEventListener("click", () => {
    state.rows.push(createEmptyRow());
    renderEntryTable();
  });
  $("clearRowsBtn").addEventListener("click", () => {
    state.rows = createEmptyRows(1);
    renderEntryTable();
  });
  $("explainBtn").addEventListener("click", (e) =>
    withButtonBusy(e.currentTarget, () => runAnalysis({ switchToTab: true }))
  );

  // Results toolbar & delegated card/question events
  document.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeFilter = btn.dataset.filter;
      document.querySelectorAll(".filter-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      renderFilteredResults();
    });
  });

  const debouncedSearch = debounce((val) => {
    state.searchQuery = val;
    renderFilteredResults();
  }, 150);
  $("resultSearchInput").addEventListener("input", (e) => debouncedSearch(e.target.value));

  $("explanationsGrid").addEventListener("click", (e) => {
    const btn = e.target.closest(".speak-card-btn");
    if (!btn || !state.analysis) return;
    const item = state.analysis.results.find((x) => x.id === btn.dataset.testId);
    if (item) {
      speakText(`${item.display_name}. ${item.value_raw} ${item.unit}. ${item.what_it_measures} ${item.range_context}`);
    }
  });

  $("questionsList").addEventListener("change", (e) => {
    if (e.target.type !== "checkbox") return;
    const qText = e.target.dataset.q;
    if (!qText) return;
    if (e.target.checked) state.checkedQuestions.add(qText);
    else state.checkedQuestions.delete(qText);
  });

  $("listenSummaryBtn").addEventListener("click", () => {
    if (!state.analysis) return;
    speakText(`${state.analysis.summary_headline}. ${state.analysis.summary_details}`);
  });
  $("ttsStopBtn").addEventListener("click", stopSpeech);
  $("exportPdfBtn").addEventListener("click", (e) => withButtonBusy(e.currentTarget, downloadPdfSummary));
  $("printBtn").addEventListener("click", () => window.print());
  $("copySummaryBtn").addEventListener("click", () => {
    if (!state.analysis) return;
    const lines = [
      `${state.analysis.report_title} (${state.analysis.report_date || t("noDate")})`,
      state.analysis.summary_headline,
      "",
      ...state.analysis.results.map(
        (r) => `- ${r.display_name}: ${r.value_raw} ${r.unit} [Range: ${r.reference_range_raw || t("notListed")}] -> ${r.status_label}`
      ),
      "",
      state.analysis.disclaimer,
    ];
    copyTextToClipboard(lines.join("\n"));
  });

  // Questions
  $("addQuestionBtn").addEventListener("click", () => {
    const val = $("customQuestionInput").value.trim();
    if (!val) return;
    state.customQuestions.push(val);
    state.checkedQuestions.add(val);
    $("customQuestionInput").value = "";
    renderQuestionsList();
  });
  $("copyQuestionsBtn").addEventListener("click", () => {
    const chosen = Array.from(state.checkedQuestions);
    if (!chosen.length) {
      showToast(t("checkQuestionToast"));
      return;
    }
    copyTextToClipboard(chosen.map((q, i) => `${i + 1}. ${q}`).join("\n"));
  });

  // Compare tab delegation & controls
  bindCompareListDelegation("earlierRowsWrap", () => state.compareEarlier);
  bindCompareListDelegation("recentRowsWrap", () => state.compareRecent);

  $("loadCompareSampleBtn").addEventListener("click", () => {
    const pair = state.samples.comparison_pair;
    if (!pair) return;
    $("earlierLabelInput").value = pair.earlier_label;
    $("earlierDateInput").value = pair.earlier_date;
    $("recentLabelInput").value = pair.recent_label;
    $("recentDateInput").value = pair.recent_date;
    state.compareEarlier = pair.earlier_tests.map((x) => ({ ...x }));
    state.compareRecent = pair.recent_tests.map((x) => ({ ...x }));
    renderCompareRows(state.compareEarlier, "earlierRowsWrap");
    renderCompareRows(state.compareRecent, "recentRowsWrap");
    runComparison();
  });
  $("copyTab1ToRecentBtn").addEventListener("click", () => {
    const valid = state.rows.filter((r) => r.test_name.trim() && r.value.trim());
    if (!valid.length) {
      showToast(t("copyTab1MissingToast"));
      return;
    }
    state.compareRecent = valid.map((x) => ({ ...x }));
    $("recentLabelInput").value = $("reportTitleInput").value || t("recentHeading");
    $("recentDateInput").value = $("reportDateInput").value || "";
    renderCompareRows(state.compareRecent, "recentRowsWrap");
    showToast(t("copyTab1DoneToast"));
  });
  $("addEarlierRowBtn").addEventListener("click", () => {
    state.compareEarlier.push(createEmptyRow());
    renderCompareRows(state.compareEarlier, "earlierRowsWrap");
  });
  $("addRecentRowBtn").addEventListener("click", () => {
    state.compareRecent.push(createEmptyRow());
    renderCompareRows(state.compareRecent, "recentRowsWrap");
  });
  $("compareUploadEarlier").addEventListener("change", (e) => {
    if (e.target.files?.[0]) {
      handleCompareFileUpload(e.target.files[0], state.compareEarlier, "earlierRowsWrap", "earlierLabelInput", "earlierDateInput");
    }
  });
  $("compareUploadRecent").addEventListener("change", (e) => {
    if (e.target.files?.[0]) {
      handleCompareFileUpload(e.target.files[0], state.compareRecent, "recentRowsWrap", "recentLabelInput", "recentDateInput");
    }
  });
  $("runCompareBtn").addEventListener("click", (e) => withButtonBusy(e.currentTarget, runComparison));

  // Privacy Modal (Escape + Focus Trap) & Wipe
  const privacyModal = $("privacyModal");
  $("privacyOpenBtn").addEventListener("click", openPrivacyModal);
  $("closePrivacyBtn").addEventListener("click", closePrivacyModal);
  privacyModal.addEventListener("click", (e) => {
    if (e.target === privacyModal) closePrivacyModal();
  });
  privacyModal.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closePrivacyModal();
      return;
    }
    if (e.key === "Tab") {
      const focusables = privacyModal.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])");
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });
  $("deleteAllBtn").addEventListener("click", wipeAllData);
  $("modalWipeBtn").addEventListener("click", wipeAllData);
}

(async function boot() {
  applyTranslations();
  renderEntryTable();
  renderCompareRows(state.compareEarlier, "earlierRowsWrap");
  renderCompareRows(state.compareRecent, "recentRowsWrap");
  initEvents();
  await loadCatalog();
})();
