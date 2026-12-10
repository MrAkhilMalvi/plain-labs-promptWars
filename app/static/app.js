import { UI_STRINGS } from "/static/i18n.js";

const state = {
  language: "en",
  catalog: [],
  samples: {},
  rows: [
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
  ],
  analysis: null,
  activeFilter: "all",
  searchQuery: "",
  checkedQuestions: new Set(),
  customQuestions: [],
  imagePreviewUrl: null,
  imageZoom: 1,
  compareEarlier: [
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
  ],
  compareRecent: [
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
  ],
  compareResult: null,
};

const $ = (id) => document.getElementById(id);

function t(key) {
  return (UI_STRINGS[state.language] && UI_STRINGS[state.language][key]) || UI_STRINGS.en[key] || key;
}

function showToast(msg) {
  const el = $("toastEl");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// --- Language & UI Strings ---
function applyTranslations() {
  document.documentElement.lang = state.language;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key && UI_STRINGS[state.language]?.[key]) {
      el.textContent = UI_STRINGS[state.language][key];
    }
  });
  $("resultSearchInput").placeholder = t("searchPlaceholder");
  $("customQuestionInput").placeholder = t("addCustomQuestionPlaceholder");
  $("patientNotesInput").placeholder = t("notesPlaceholder");
}

async function setLanguage(lang) {
  state.language = lang;
  document.querySelectorAll(".lang-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.lang === lang);
  });
  applyTranslations();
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
    state.samples = data.samples || {};
    const dl = $("testSuggestions");
    dl.innerHTML = state.catalog
      .map((item) => `<option value="${escapeHtml(item.english_name)}">${escapeHtml(item.name)} (${escapeHtml(item.default_unit)})</option>`)
      .join("");
  } catch {
    // Graceful silent ignore if offline
  }
}

// --- Tabs ---
function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const isTarget = btn.dataset.tab === tabName;
    btn.classList.toggle("active", isTarget);
    btn.setAttribute("aria-selected", String(isTarget));
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== `panel-${tabName}`);
  });
}

// --- Tab 1: Editable Input Table ---
function renderEntryTable() {
  const tbody = $("entryTableBody");
  tbody.innerHTML = state.rows
    .map(
      (row, idx) => `
      <tr data-row="${idx}">
        <td>
          <input type="text" class="inp-name" list="testSuggestions" placeholder="e.g. Hemoglobin" value="${escapeHtml(row.test_name)}" />
        </td>
        <td>
          <input type="text" class="inp-val" placeholder="e.g. 13.4" value="${escapeHtml(row.value)}" />
        </td>
        <td>
          <input type="text" class="inp-unit" placeholder="e.g. g/dL" value="${escapeHtml(row.unit)}" />
        </td>
        <td>
          <input type="text" class="inp-range" placeholder="e.g. 12.0 - 16.0 or < 100" value="${escapeHtml(row.reference_range)}" />
        </td>
        <td>
          <button type="button" class="remove-row-btn" title="Remove row" aria-label="Remove row">✕</button>
        </td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll("tr").forEach((tr) => {
    const idx = Number(tr.dataset.row);
    const nameEl = tr.querySelector(".inp-name");
    const valEl = tr.querySelector(".inp-val");
    const unitEl = tr.querySelector(".inp-unit");
    const rangeEl = tr.querySelector(".inp-range");

    nameEl.addEventListener("input", () => {
      state.rows[idx].test_name = nameEl.value;
    });
    nameEl.addEventListener("change", () => {
      const match = state.catalog.find(
        (c) =>
          c.english_name.toLowerCase() === nameEl.value.trim().toLowerCase() ||
          c.name.toLowerCase() === nameEl.value.trim().toLowerCase()
      );
      if (match && !unitEl.value.trim()) {
        unitEl.value = match.default_unit;
        state.rows[idx].unit = match.default_unit;
      }
    });
    valEl.addEventListener("input", () => {
      state.rows[idx].value = valEl.value;
    });
    unitEl.addEventListener("input", () => {
      state.rows[idx].unit = unitEl.value;
    });
    rangeEl.addEventListener("input", () => {
      state.rows[idx].reference_range = rangeEl.value;
    });
    tr.querySelector(".remove-row-btn").addEventListener("click", () => {
      if (state.rows.length <= 1) {
        state.rows[0] = { test_name: "", value: "", unit: "", reference_range: "" };
      } else {
        state.rows.splice(idx, 1);
      }
      renderEntryTable();
    });
  });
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
  showUploadStatus("Parsing uploaded report in memory...");
  try {
    const base64DataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("Could not read file."));
      reader.readAsDataURL(file);
    });
    const res = await fetch("/api/parse-upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: file.name,
        content_base64: base64DataUrl,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      showUploadStatus(data.detail || "Upload failed.");
      return;
    }
    showUploadStatus(data.message);
    if (data.report_date && /^\d{4}-\d{2}-\d{2}$/.test(data.report_date)) {
      $("reportDateInput").value = data.report_date;
    }
    if (data.image_data_url) {
      updateImagePreview(data.image_data_url);
    } else {
      updateImagePreview(null);
    }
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
  } catch (err) {
    showUploadStatus("Could not process that file. Please try another file or enter values below.");
  }
}

async function handleExtractPastedText() {
  const text = $("pasteTextArea").value.trim();
  if (!text) return;
  const res = await fetch("/api/parse-text", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  const data = await res.json();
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
  showToast("Sample report loaded. Click \"Explain My Report\" when ready.");
}

// --- Tab 2: Analyze & Render Results ---
async function runAnalysis({ switchToTab = true } = {}) {
  const validRows = state.rows.filter((r) => r.test_name.trim() && r.value.trim());
  if (validRows.length === 0) {
    showToast("Please enter at least one test name and result value.");
    return;
  }

  const payload = {
    report_title: $("reportTitleInput").value.trim() || "Lab Report",
    report_date: $("reportDateInput").value || null,
    language: state.language,
    tests: validRows,
  };

  const res = await fetch("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    showToast("Could not analyze report rows. Check inputs and try again.");
    return;
  }
  state.analysis = await res.json();

  // Initialize checked questions with high-priority + general questions
  state.checkedQuestions = new Set(
    state.analysis.doctor_questions
      .filter((q) => q.priority === "high" || state.analysis.counts.outside_range === 0)
      .map((q) => q.question)
  );
  if (state.checkedQuestions.size === 0 && state.analysis.doctor_questions.length > 0) {
    state.checkedQuestions.add(state.analysis.doctor_questions[0].question);
  }

  renderAnalysis();
  if (switchToTab) {
    switchTab("results");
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
    <div class="range-bar" aria-label="Result position relative to reference range">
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

  const filtered = getFilteredResults();
  const tbody = $("resultsTableBody");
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
          <td>${escapeHtml(r.reference_range_raw || "Not listed")}</td>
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

  // Plain-language explanation cards
  const grid = $("explanationsGrid");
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
              <span class="status-badge status-${r.status}" style="margin-top:5px;">
                ${statusIcon(r.status)} ${escapeHtml(r.status_label)}
              </span>
            </div>
            <button type="button" class="btn-ghost-sm speak-card-btn no-print" data-test-id="${r.id}">
              🔊 ${escapeHtml(t("listenTest"))}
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

  grid.querySelectorAll(".speak-card-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = a.results.find((x) => x.id === btn.dataset.testId);
      if (item) {
        speakText(`${item.display_name}. ${item.value_raw} ${item.unit}. ${item.what_it_measures} ${item.range_context}`);
      }
    });
  });

  renderQuestionsList();

  // Glossary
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
      category: "My Question",
      related_test: null,
      question: q,
      priority: "standard",
    })),
  ];

  const ul = $("questionsList");
  ul.innerHTML = allQuestions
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

  ul.querySelectorAll("input[type='checkbox']").forEach((chk) => {
    chk.addEventListener("change", () => {
      const qText = chk.dataset.q;
      if (chk.checked) state.checkedQuestions.add(qText);
      else state.checkedQuestions.delete(qText);
    });
  });
}

// --- Text-to-Speech (Accessibility) ---
function speakText(text) {
  if (!("speechSynthesis" in window)) {
    showToast("Text-to-speech is not supported in this browser.");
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
    showToast("PDF export failed.");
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
}

async function copyTextToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(t("copiedToast"));
  } catch {
    showToast("Copy unavailable in this browser.");
  }
}

// --- Tab 3: Two-Report Comparison ---
function renderCompareRows(list, containerId) {
  const wrap = $(containerId);
  wrap.innerHTML = list
    .map(
      (r, idx) => `
      <div class="mini-row" data-idx="${idx}">
        <input type="text" class="c-name" list="testSuggestions" placeholder="Test" value="${escapeHtml(r.test_name)}" />
        <input type="text" class="c-val" placeholder="Value" value="${escapeHtml(r.value)}" />
        <input type="text" class="c-unit" placeholder="Unit" value="${escapeHtml(r.unit)}" />
        <input type="text" class="c-range" placeholder="Range" value="${escapeHtml(r.reference_range)}" />
        <button type="button" class="remove-row-btn" aria-label="Remove">✕</button>
      </div>`
    )
    .join("");

  wrap.querySelectorAll(".mini-row").forEach((rowEl) => {
    const idx = Number(rowEl.dataset.idx);
    rowEl.querySelector(".c-name").addEventListener("input", (e) => (list[idx].test_name = e.target.value));
    rowEl.querySelector(".c-val").addEventListener("input", (e) => (list[idx].value = e.target.value));
    rowEl.querySelector(".c-unit").addEventListener("input", (e) => (list[idx].unit = e.target.value));
    rowEl.querySelector(".c-range").addEventListener("input", (e) => (list[idx].reference_range = e.target.value));
    rowEl.querySelector(".remove-row-btn").addEventListener("click", () => {
      if (list.length > 1) list.splice(idx, 1);
      else list[0] = { test_name: "", value: "", unit: "", reference_range: "" };
      renderCompareRows(list, containerId);
    });
  });
}

async function handleCompareFileUpload(file, targetList, containerId, labelInputId, dateInputId) {
  if (!file) return;
  const base64DataUrl = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
  const res = await fetch("/api/parse-upload", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename: file.name, content_base64: base64DataUrl }),
  });
  const data = await res.json();
  if (data.tests && data.tests.length) {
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
    showToast(`Loaded ${data.tests.length} tests from ${file.name}.`);
  } else {
    showToast("Could not extract rows from that file.");
  }
}

async function runComparison() {
  const earlier = state.compareEarlier.filter((r) => r.test_name.trim() && r.value.trim());
  const recent = state.compareRecent.filter((r) => r.test_name.trim() && r.value.trim());
  if (!earlier.length || !recent.length) {
    showToast("Please enter at least one test in both Earlier and More Recent reports.");
    return;
  }

  const res = await fetch("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      language: state.language,
      earlier_label: $("earlierLabelInput").value.trim() || "Earlier Report",
      earlier_date: $("earlierDateInput").value || null,
      earlier_tests: earlier,
      recent_label: $("recentLabelInput").value.trim() || "More Recent Report",
      recent_date: $("recentDateInput").value || null,
      recent_tests: recent,
    }),
  });
  if (!res.ok) {
    showToast("Comparison failed. Check entered rows.");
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
        changeTxt = "Unit mismatch";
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
  if (data.unmatched_earlier.length) unmatchedParts.push(`Only in earlier report: ${data.unmatched_earlier.join(", ")}`);
  if (data.unmatched_recent.length) unmatchedParts.push(`Only in recent report: ${data.unmatched_recent.join(", ")}`);
  $("compareUnmatchedBox").textContent = unmatchedParts.join(" | ");

  if (data.comparison_questions.length) {
    $("compareQuestionsBox").innerHTML = `
      <h4>Questions to Ask About These Trends</h4>
      <ul class="factors-list">${data.comparison_questions.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}</ul>
    `;
  } else {
    $("compareQuestionsBox").innerHTML = "";
  }
}

// --- Privacy Wipe ---
async function wipeAllData() {
  stopSpeech();
  state.rows = [
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
  ];
  state.analysis = null;
  state.checkedQuestions = new Set();
  state.customQuestions = [];
  state.compareEarlier = [
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
  ];
  state.compareRecent = [
    { test_name: "", value: "", unit: "", reference_range: "" },
    { test_name: "", value: "", unit: "", reference_range: "" },
  ];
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
  $("privacyModal").classList.add("hidden");
  switchTab("input");
  showToast(t("wipedToast"));
}

// --- Initialization ---
function initEvents() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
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
    $("pasteAreaWrap").classList.toggle("hidden");
  });
  $("extractTextBtn").addEventListener("click", handleExtractPastedText);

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

  // Entry table controls
  $("addRowBtn").addEventListener("click", () => {
    state.rows.push({ test_name: "", value: "", unit: "", reference_range: "" });
    renderEntryTable();
  });
  $("clearRowsBtn").addEventListener("click", () => {
    state.rows = [{ test_name: "", value: "", unit: "", reference_range: "" }];
    renderEntryTable();
  });
  $("explainBtn").addEventListener("click", () => runAnalysis({ switchToTab: true }));

  // Results toolbar
  document.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeFilter = btn.dataset.filter;
      document.querySelectorAll(".filter-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderAnalysis();
    });
  });
  $("resultSearchInput").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderAnalysis();
  });
  $("listenSummaryBtn").addEventListener("click", () => {
    if (!state.analysis) return;
    speakText(`${state.analysis.summary_headline}. ${state.analysis.summary_details}`);
  });
  $("ttsStopBtn").addEventListener("click", stopSpeech);
  $("exportPdfBtn").addEventListener("click", downloadPdfSummary);
  $("printBtn").addEventListener("click", () => window.print());
  $("copySummaryBtn").addEventListener("click", () => {
    if (!state.analysis) return;
    const lines = [
      `${state.analysis.report_title} (${state.analysis.report_date || "No date"})`,
      state.analysis.summary_headline,
      "",
      ...state.analysis.results.map(
        (r) => `- ${r.display_name}: ${r.value_raw} ${r.unit} [Range: ${r.reference_range_raw || "N/A"}] -> ${r.status_label}`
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
      showToast("Check at least one question to copy.");
      return;
    }
    copyTextToClipboard(chosen.map((q, i) => `${i + 1}. ${q}`).join("\n"));
  });

  // Compare tab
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
      showToast("Tab 1 has no filled rows yet.");
      return;
    }
    state.compareRecent = valid.map((x) => ({ ...x }));
    $("recentLabelInput").value = $("reportTitleInput").value || "More Recent Report";
    $("recentDateInput").value = $("reportDateInput").value || "";
    renderCompareRows(state.compareRecent, "recentRowsWrap");
    showToast("Copied Tab 1 tests into More Recent Report.");
  });
  $("addEarlierRowBtn").addEventListener("click", () => {
    state.compareEarlier.push({ test_name: "", value: "", unit: "", reference_range: "" });
    renderCompareRows(state.compareEarlier, "earlierRowsWrap");
  });
  $("addRecentRowBtn").addEventListener("click", () => {
    state.compareRecent.push({ test_name: "", value: "", unit: "", reference_range: "" });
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
  $("runCompareBtn").addEventListener("click", runComparison);

  // Privacy Modal & Wipe
  $("privacyOpenBtn").addEventListener("click", () => $("privacyModal").classList.remove("hidden"));
  $("closePrivacyBtn").addEventListener("click", () => $("privacyModal").classList.add("hidden"));
  $("privacyModal").addEventListener("click", (e) => {
    if (e.target === $("privacyModal")) $("privacyModal").classList.add("hidden");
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
