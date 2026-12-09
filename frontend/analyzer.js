(function (global) {
  const MAX_BYTES = 5 * 1024 * 1024;
  const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".txt"];

  function escapeText(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function hasAllowedExtension(filename) {
    const lower = String(filename || "").toLowerCase();
    return ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  }

  function formatBytes(bytes) {
    if (!bytes) return "0 KB";
    if (bytes < 1024 * 1024) {
      return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    }
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function getScoreTheme(score) {
    if (score >= 75) return { color: "#10b981", label: "Strong match" };
    if (score >= 50) return { color: "#f59e0b", label: "Good start" };
    return { color: "#ef4444", label: "Needs work" };
  }

  function initResumeAnalyzer(mountEl, options = {}) {
    if (!mountEl) return null;

    const apiBaseUrl =
      typeof options.apiBaseUrl === "string" ? options.apiBaseUrl : "";
    let selectedFile = null;

    mountEl.innerHTML = `
      <div class="ra-shell">
        <header class="ra-header">
          <h1 class="ra-title">📄 Resume Analyzer &amp; 7-Day Prep</h1>
          <p class="ra-subtitle">Upload your resume. Get instant score, interview questions &amp; 7-day study plan.</p>
        </header>

        <section class="ra-card ra-upload-card" data-ra-upload>
          <form class="ra-form" data-ra-form novalidate>
            <div
              class="ra-dropzone"
              data-ra-dropzone
              tabindex="0"
              role="button"
              aria-label="Drag and drop or click to upload a PDF, DOCX, or TXT (max 5 MB)"
            >
              <input
                type="file"
                class="ra-file-input"
                data-ra-file
                name="resume"
                accept=".pdf,.docx,.txt"
              />
              <div class="ra-drop-icon" aria-hidden="true">⬆️</div>
              <p class="ra-drop-title">Drop PDF, DOCX, or TXT here (max 5 MB)</p>
              <p class="ra-file-chip hidden" data-ra-file-chip></p>
            </div>

            <div class="ra-field">
              <label class="ra-label" for="ra-jd-input">📝 Job description (optional)</label>
              <textarea
                id="ra-jd-input"
                class="ra-textarea"
                data-ra-jd
                name="job_description"
                rows="4"
                maxlength="4000"
                placeholder="Paste job description (optional)"
              ></textarea>
            </div>

            <p class="ra-error hidden" data-ra-error role="alert" aria-live="polite"></p>

            <button type="submit" class="btn btn-primary ra-submit-btn" data-ra-submit>
              <span class="ra-spinner hidden" data-ra-spinner aria-hidden="true"></span>
              <span data-ra-btn-label>Analyze</span>
            </button>
          </form>
        </section>

        <section class="ra-results hidden" data-ra-results aria-live="polite">
          <div class="ra-card ra-score-card">
            <div class="ra-ring-wrap" data-ra-ring>
              <svg class="ra-ring-svg" viewBox="0 0 120 120" aria-hidden="true">
                <circle class="ra-ring-bg" cx="60" cy="60" r="52" />
                <circle class="ra-ring-fg" data-ra-ring-fg cx="60" cy="60" r="52" />
              </svg>
              <div class="ra-ring-center">
                <span class="ra-score-num" data-ra-score>0</span>
                <span class="ra-score-max">/ 100</span>
              </div>
            </div>
            <div class="ra-score-meta">
              <h2 class="ra-card-heading">🎯 Resume Score</h2>
              <p class="ra-score-label" data-ra-score-label>Ready</p>
            </div>
          </div>

          <div class="ra-results-grid">
            <article class="ra-card ra-tone-good">
              <h3 class="ra-card-heading">✅ Strengths</h3>
              <ul class="ra-list" data-ra-strengths></ul>
            </article>

            <article class="ra-card ra-tone-warn">
              <h3 class="ra-card-heading">⚠️ Weaknesses</h3>
              <ul class="ra-list" data-ra-weaknesses></ul>
            </article>
          </div>

          <article class="ra-card hidden" data-ra-keywords-card>
            <h3 class="ra-card-heading">🏷️ Missing keywords</h3>
            <div class="ra-tags" data-ra-keywords></div>
          </article>

          <article class="ra-card">
            <h3 class="ra-card-heading">🛠️ Top 3 fixes</h3>
            <ol class="ra-ordered-list" data-ra-fixes></ol>
          </article>

          <article class="ra-card hidden" data-ra-summary-card>
            <h3 class="ra-card-heading">🧭 AI Fit Summary</h3>
            <p class="ra-summary-text" data-ra-summary></p>
            <div class="hidden" data-ra-matched-wrap>
              <p class="ra-sublabel">Matched skills</p>
              <div class="ra-tags" data-ra-matched></div>
            </div>
          </article>

          <article class="ra-card hidden" data-ra-alignment-card>
            <h3 class="ra-card-heading">🎯 Job Alignment Advice</h3>
            <ul class="ra-list" data-ra-alignment></ul>
          </article>

          <article class="ra-card hidden" data-ra-questions-card>
            <h3 class="ra-card-heading">🎤 Likely Interview Questions</h3>
            <div class="ra-question-list" data-ra-questions></div>
          </article>

          <article class="ra-card hidden" data-ra-strategy-card>
            <h3 class="ra-card-heading">♟️ Answer Strategy</h3>
            <ul class="ra-list" data-ra-strategy></ul>
          </article>

          <article class="ra-card hidden" data-ra-study-card>
            <h3 class="ra-card-heading">📅 7-Day Study Plan</h3>
            <ol class="ra-study-list" data-ra-study></ol>
          </article>

          <article class="ra-card hidden" data-ra-pitch-card>
            <div class="section-head" style="margin-bottom: 10px;">
              <h3 class="ra-card-heading" style="margin: 0;">🗣️ Recruiter Pitch</h3>
              <button type="button" class="btn btn-ghost btn-sm" data-ra-copy-pitch>Copy Pitch</button>
            </div>
            <p class="ra-pitch-box" data-ra-pitch></p>
          </article>

          <div class="ra-actions">
            <button type="button" class="btn btn-secondary ra-reset-btn" data-ra-reset>
              🔁 Analyze Another
            </button>
          </div>
        </section>

        <p class="ra-footer-note">🔒 Resume &amp; job text go to AI only. Nothing is stored.</p>
      </div>
    `;

    const uploadCard = mountEl.querySelector("[data-ra-upload]");
    const formEl = mountEl.querySelector("[data-ra-form]");
    const dropzone = mountEl.querySelector("[data-ra-dropzone]");
    const fileInput = mountEl.querySelector("[data-ra-file]");
    const fileChip = mountEl.querySelector("[data-ra-file-chip]");
    const jdInput = mountEl.querySelector("[data-ra-jd]");
    const errorEl = mountEl.querySelector("[data-ra-error]");
    const submitBtn = mountEl.querySelector("[data-ra-submit]");
    const spinnerEl = mountEl.querySelector("[data-ra-spinner]");
    const btnLabelEl = mountEl.querySelector("[data-ra-btn-label]");

    const resultsWrap = mountEl.querySelector("[data-ra-results]");
    const ringFg = mountEl.querySelector("[data-ra-ring-fg]");
    const scoreEl = mountEl.querySelector("[data-ra-score]");
    const scoreLabelEl = mountEl.querySelector("[data-ra-score-label]");
    const strengthsEl = mountEl.querySelector("[data-ra-strengths]");
    const weaknessesEl = mountEl.querySelector("[data-ra-weaknesses]");
    const keywordsCard = mountEl.querySelector("[data-ra-keywords-card]");
    const keywordsEl = mountEl.querySelector("[data-ra-keywords]");
    const fixesEl = mountEl.querySelector("[data-ra-fixes]");
    const summaryCard = mountEl.querySelector("[data-ra-summary-card]");
    const summaryEl = mountEl.querySelector("[data-ra-summary]");
    const matchedWrap = mountEl.querySelector("[data-ra-matched-wrap]");
    const matchedEl = mountEl.querySelector("[data-ra-matched]");
    const alignmentCard = mountEl.querySelector("[data-ra-alignment-card]");
    const alignmentEl = mountEl.querySelector("[data-ra-alignment]");
    const questionsCard = mountEl.querySelector("[data-ra-questions-card]");
    const questionsEl = mountEl.querySelector("[data-ra-questions]");
    const strategyCard = mountEl.querySelector("[data-ra-strategy-card]");
    const strategyEl = mountEl.querySelector("[data-ra-strategy]");
    const studyCard = mountEl.querySelector("[data-ra-study-card]");
    const studyEl = mountEl.querySelector("[data-ra-study]");
    const pitchCard = mountEl.querySelector("[data-ra-pitch-card]");
    const pitchEl = mountEl.querySelector("[data-ra-pitch]");
    const copyPitchBtn = mountEl.querySelector("[data-ra-copy-pitch]");
    const resetBtn = mountEl.querySelector("[data-ra-reset]");

    function showError(message) {
      if (!message) {
        errorEl.textContent = "";
        errorEl.classList.add("hidden");
        return;
      }
      errorEl.textContent = message;
      errorEl.classList.remove("hidden");
    }

    function setLoading(isLoading) {
      submitBtn.disabled = isLoading;
      spinnerEl.classList.toggle("hidden", !isLoading);
      btnLabelEl.textContent = isLoading ? "Analyzing..." : "Analyze";
    }

    function pickFile(file) {
      showError("");
      if (!file) {
        selectedFile = null;
        fileChip.textContent = "";
        fileChip.classList.add("hidden");
        return;
      }
      if (!hasAllowedExtension(file.name)) {
        selectedFile = null;
        fileInput.value = "";
        fileChip.classList.add("hidden");
        showError("Could not read this file. Try another.");
        return;
      }
      if (file.size > MAX_BYTES || file.size === 0) {
        selectedFile = null;
        fileInput.value = "";
        fileChip.classList.add("hidden");
        showError(
          file.size > MAX_BYTES
            ? "File is too large. Max size is 5 MB."
            : "Could not read this file. Try another."
        );
        return;
      }
      selectedFile = file;
      fileChip.textContent = `📎 ${file.name} (${formatBytes(file.size)})`;
      fileChip.classList.remove("hidden");
    }

    function renderResults(data, hasJobDescription) {
      const score = Math.max(0, Math.min(100, Number(data.score) || 0));
      const theme = getScoreTheme(score);
      const radius = 52;
      const circumference = 2 * Math.PI * radius;
      const dashOffset = circumference * (1 - score / 100);

      ringFg.style.stroke = theme.color;
      ringFg.style.strokeDasharray = `${circumference}`;
      ringFg.style.strokeDashoffset = `${dashOffset}`;
      scoreEl.textContent = String(score);
      scoreLabelEl.textContent = theme.label;
      scoreLabelEl.style.color = theme.color;

      const strengths = (data.strengths || []).slice(0, 3);
      strengthsEl.innerHTML = strengths
        .map((item) => `<li>${escapeText(item)}</li>`)
        .join("");

      const weaknesses = (data.weaknesses || []).slice(0, 3);
      weaknessesEl.innerHTML = weaknesses
        .map((item) => `<li>${escapeText(item)}</li>`)
        .join("");

      const missingKeywords = Array.isArray(data.missing_keywords)
        ? data.missing_keywords
        : [];
      if (hasJobDescription) {
        keywordsCard.classList.remove("hidden");
        keywordsEl.innerHTML = missingKeywords.length
          ? missingKeywords
              .map((kw) => `<span class="ra-tag">${escapeText(kw)}</span>`)
              .join("")
          : `<span class="ra-empty-note">No missing keywords found.</span>`;
      } else {
        keywordsCard.classList.add("hidden");
        keywordsEl.innerHTML = "";
      }

      const fixes = (data.top_fixes || []).slice(0, 3);
      fixesEl.innerHTML = fixes
        .map((item) => `<li>${escapeText(item)}</li>`)
        .join("");

      const summary = String(data.ai_summary || "").trim();
      const matchedSkills = Array.isArray(data.matched_skills) ? data.matched_skills : [];
      if (summary || matchedSkills.length) {
        summaryCard.classList.remove("hidden");
        summaryEl.textContent = summary;
        summaryEl.classList.toggle("hidden", !summary);
        matchedWrap.classList.toggle("hidden", !matchedSkills.length);
        matchedEl.innerHTML = matchedSkills
          .map((kw) => `<span class="ra-tag ra-tag-match">${escapeText(kw)}</span>`)
          .join("");
      } else {
        summaryCard.classList.add("hidden");
      }

      const alignment = Array.isArray(data.job_alignment_advice) ? data.job_alignment_advice : [];
      alignmentCard.classList.toggle("hidden", !alignment.length);
      alignmentEl.innerHTML = alignment.map((item) => `<li>${escapeText(item)}</li>`).join("");

      const questions = Array.isArray(data.interview_questions) ? data.interview_questions : [];
      questionsCard.classList.toggle("hidden", !questions.length);
      questionsEl.innerHTML = questions
        .map(
          (q) => `
          <div class="ra-question-card">
            <strong>${escapeText(q.question)}</strong>
            ${q.why_it_matters ? `<p class="ra-why-text">${escapeText(q.why_it_matters)}</p>` : ""}
            ${
              Array.isArray(q.strong_answer_points) && q.strong_answer_points.length
                ? `<ul class="ra-list">${q.strong_answer_points.map((pt) => `<li>${escapeText(pt)}</li>`).join("")}</ul>`
                : ""
            }
          </div>`
        )
        .join("");

      const strategy = Array.isArray(data.answer_strategy) ? data.answer_strategy : [];
      strategyCard.classList.toggle("hidden", !strategy.length);
      strategyEl.innerHTML = strategy.map((item) => `<li>${escapeText(item)}</li>`).join("");

      const studyPlan = Array.isArray(data.study_plan) ? data.study_plan : [];
      studyCard.classList.toggle("hidden", !studyPlan.length);
      studyEl.innerHTML = studyPlan
        .map((item) => `<li>${escapeText(item)}</li>`)
        .join("");

      const pitch = String(data.recruiter_pitch || "").trim();
      pitchCard.classList.toggle("hidden", !pitch);
      pitchEl.textContent = pitch;
      if (copyPitchBtn) copyPitchBtn.textContent = "Copy Pitch";

      uploadCard.classList.add("hidden");
      resultsWrap.classList.remove("hidden");
    }

    copyPitchBtn?.addEventListener("click", async () => {
      const text = pitchEl?.textContent || "";
      if (!text) return;
      try {
        await navigator.clipboard.writeText(text);
        copyPitchBtn.textContent = "Copied!";
      } catch {
        copyPitchBtn.textContent = "Copy failed";
      }
    });

    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput.click();
      }
    });

    dropzone.addEventListener("dragover", (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    });

    dropzone.addEventListener("dragleave", () => {
      dropzone.classList.remove("is-dragover");
    });

    dropzone.addEventListener("drop", (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
      const dropped = event.dataTransfer?.files?.[0];
      if (dropped) {
        pickFile(dropped);
      }
    });

    fileInput.addEventListener("change", () => {
      pickFile(fileInput.files?.[0] || null);
    });

    resetBtn.addEventListener("click", () => {
      selectedFile = null;
      fileInput.value = "";
      fileChip.textContent = "";
      fileChip.classList.add("hidden");
      showError("");
      resultsWrap.classList.add("hidden");
      uploadCard.classList.remove("hidden");
    });

    formEl.addEventListener("submit", async (event) => {
      event.preventDefault();
      showError("");

      const activeFile = selectedFile || fileInput.files?.[0];
      if (!activeFile) {
        showError("Could not read this file. Try another.");
        return;
      }

      const jdText = jdInput.value.trim();
      const body = new FormData();
      body.append("resume", activeFile);
      if (jdText) {
        body.append("job_description", jdText);
      }

      setLoading(true);
      try {
        const response = await fetch(`${apiBaseUrl}/api/analyze`, {
          method: "POST",
          body,
        });
        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }
        if (!response.ok) {
          showError(payload.error || payload.detail || "Something went wrong");
          return;
        }
        renderResults(payload, Boolean(jdText));
      } catch {
        showError("Something went wrong");
      } finally {
        setLoading(false);
      }
    });

    return {
      focusInput: () => dropzone.focus(),
    };
  }

  global.initResumeAnalyzer = initResumeAnalyzer;
})(window);
