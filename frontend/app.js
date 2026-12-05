const isLocalDev =
  (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost") &&
  window.location.port === "5516";
const API_BASE_URL = isLocalDev ? "http://127.0.0.1:8016" : "";
const CLIENT_ID_STORAGE_KEY = "cv_ai_client_id";
const DRAFT_STORAGE_KEY = "cv_ai_builder_draft_v1";
const THEME_STORAGE_KEY = "gd_theme";

function getClientId() {
  try {
    let clientId = window.localStorage.getItem(CLIENT_ID_STORAGE_KEY);
    if (!clientId || !/^[A-Za-z0-9_-]{8,64}$/.test(clientId)) {
      clientId =
        typeof window.crypto?.randomUUID === "function"
          ? window.crypto.randomUUID()
          : `user-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      window.localStorage.setItem(CLIENT_ID_STORAGE_KEY, clientId);
    }
    return clientId;
  } catch {
    return "session-fallback-id";
  }
}

const CLIENT_ID = getClientId();

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function safeParseJson(response) {
  const text = await response.text();
  if (!text) return {};
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text.slice(0, 180) };
  }
}

function defaultState() {
  return {
    step: 1,
    template: "classic",
    useTailored: true,
    full_name: "",
    headline: "",
    email: "",
    phone: "",
    location: "",
    links: "",
    summary: "",
    skills: "",
    experience: [{ role: "", company: "", duration: "", bulletsText: "" }],
    projects: [{ name: "", tech: "", bulletsText: "" }],
    education: [{ degree: "", institution: "", year: "", details: "" }],
    job_description: "",
    tailoredResult: null,
  };
}

function loadDraft() {
  const base = defaultState();
  try {
    const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return base;
    const parsed = JSON.parse(raw);
    return {
      ...base,
      ...parsed,
      experience: Array.isArray(parsed.experience) && parsed.experience.length ? parsed.experience : base.experience,
      projects: Array.isArray(parsed.projects) && parsed.projects.length ? parsed.projects : base.projects,
      education: Array.isArray(parsed.education) && parsed.education.length ? parsed.education : base.education,
    };
  } catch {
    return base;
  }
}

let state = loadDraft();

const els = {
  autosaveStatus: document.querySelector("#autosave-status"),
  mobileAutosave: document.querySelector("#mobile-autosave"),
  apiStatus: document.querySelector("#status"),
  mobileStatus: document.querySelector("#mobile-status"),
  themeToggle: document.querySelector("#theme-toggle"),
  mobileThemeToggle: document.querySelector("#mobile-theme-toggle"),
  menuToggle: document.querySelector("#menu-toggle"),
  mobileMenu: document.querySelector("#mobile-menu"),
  navLinks: document.querySelectorAll("[data-nav-mode]"),
  ctaStartBuilder: document.querySelector("#cta-start-builder"),
  ctaSwitchAnalyzer: document.querySelector("#cta-switch-analyzer"),
  tabBuilder: document.querySelector("#tab-builder"),
  tabAnalyzer: document.querySelector("#tab-analyzer"),
  builderPanel: document.querySelector("#builder-panel"),
  analyzerPanel: document.querySelector("#analyzer-panel"),
  builderAlert: document.querySelector("#builder-alert"),
  progressFill: document.querySelector("#progress-fill"),
  studioLayout: document.querySelector("#studio-layout"),
  sidePreviewCard: document.querySelector("#side-preview-card"),
  sideResumePreview: document.querySelector("#side-resume-preview"),
  quickPreviewBtn: document.querySelector("#quick-preview-btn"),
  stepButtons: document.querySelectorAll(".step-btn"),
  stepPanes: {
    1: document.querySelector("#step-1"),
    2: document.querySelector("#step-2"),
    3: document.querySelector("#step-3"),
    4: document.querySelector("#step-4"),
  },
  loadSampleBtn: document.querySelector("#load-sample-btn"),
  resetDraftBtn: document.querySelector("#reset-draft-btn"),
  importFile: document.querySelector("#import-resume-file"),
  importBtn: document.querySelector("#import-resume-btn"),
  importFeedback: document.querySelector("#import-feedback"),
  fullName: document.querySelector("#full-name"),
  fullNameError: document.querySelector("#full-name-error"),
  headline: document.querySelector("#headline"),
  email: document.querySelector("#email"),
  emailError: document.querySelector("#email-error"),
  phone: document.querySelector("#phone"),
  location: document.querySelector("#location"),
  links: document.querySelector("#links"),
  summary: document.querySelector("#summary"),
  skills: document.querySelector("#skills"),
  expList: document.querySelector("#experience-list"),
  projList: document.querySelector("#projects-list"),
  eduList: document.querySelector("#education-list"),
  addExpBtn: document.querySelector("#add-experience-btn"),
  addProjBtn: document.querySelector("#add-project-btn"),
  addEduBtn: document.querySelector("#add-education-btn"),
  step1Next: document.querySelector("#step-1-next"),
  builderJd: document.querySelector("#builder-jd"),
  builderJdCount: document.querySelector("#builder-jd-count"),
  builderJdError: document.querySelector("#builder-jd-error"),
  tailorInsights: document.querySelector("#tailor-insights"),
  step2Prev: document.querySelector("#step-2-prev"),
  step2Skip: document.querySelector("#step-2-skip"),
  tailorBtn: document.querySelector("#tailor-btn"),
  tailorToggleWrap: document.querySelector("#tailor-toggle-wrap"),
  toggleTailoredBtn: document.querySelector("#toggle-tailored-btn"),
  templateCards: document.querySelectorAll(".template-card"),
  resumePreview: document.querySelector("#resume-preview"),
  step3Prev: document.querySelector("#step-3-prev"),
  step3Next: document.querySelector("#step-3-next"),
  downloadPdfBtn: document.querySelector("#download-pdf-btn"),
  printPdfBtn: document.querySelector("#print-pdf-btn"),
  downloadStatus: document.querySelector("#download-status"),
  step4Prev: document.querySelector("#step-4-prev"),
  step4Edit: document.querySelector("#step-4-edit"),
  analyzerForm: document.querySelector("#form"),
  analyzerFile: document.querySelector("#analyzer-file"),
  analyzerJd: document.querySelector("#analyzer-jd"),
  analyzerError: document.querySelector("#analyzer-error"),
  analyzerSubmitBtn: document.querySelector("#analyzer-submit-btn"),
  result: document.querySelector("#result"),
  history: document.querySelector("#history"),
};

function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
  const moon = document.querySelector(".theme-icon-moon");
  const sun = document.querySelector(".theme-icon-sun");
  if (moon && sun) {
    moon.classList.toggle("hidden", isDark);
    sun.classList.toggle("hidden", !isDark);
  }
  els.themeToggle?.setAttribute("aria-pressed", String(isDark));
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, isDark ? "dark" : "light");
  } catch {
    // ignore storage errors
  }
}

function initTheme() {
  let saved = null;
  try {
    saved = window.localStorage.getItem(THEME_STORAGE_KEY);
  } catch {
    saved = null;
  }
  const prefersDark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  applyTheme(saved || (prefersDark ? "dark" : "light"));
}

function toggleTheme() {
  const current = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  applyTheme(current === "dark" ? "light" : "dark");
}

function closeMobileMenu() {
  els.mobileMenu?.classList.add("hidden");
  els.menuToggle?.setAttribute("aria-expanded", "false");
}

function persistDraft() {
  const label = "Draft saved locally";
  try {
    window.localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(state));
    els.autosaveStatus.textContent = label;
    if (els.mobileAutosave) els.mobileAutosave.textContent = label;
  } catch {
    els.autosaveStatus.textContent = "Local storage unavailable";
    if (els.mobileAutosave) els.mobileAutosave.textContent = "Local storage unavailable";
  }
}

function showAlert(message, isSuccess = false) {
  if (!message) {
    els.builderAlert.textContent = "";
    els.builderAlert.className = "alert hidden";
    return;
  }
  els.builderAlert.textContent = message;
  els.builderAlert.className = isSuccess ? "alert is-success" : "alert";
}

function switchMode(mode) {
  const isBuilder = mode === "builder";
  els.builderPanel.classList.toggle("hidden", !isBuilder);
  els.analyzerPanel.classList.toggle("hidden", isBuilder);
  els.tabBuilder.classList.toggle("is-active", isBuilder);
  els.tabAnalyzer.classList.toggle("is-active", !isBuilder);
  els.tabBuilder.setAttribute("aria-pressed", String(isBuilder));
  els.tabAnalyzer.setAttribute("aria-pressed", String(!isBuilder));
  document.querySelectorAll(".nav-link").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.navMode === mode);
  });
  closeMobileMenu();
}

function splitLines(text) {
  return String(text || "")
    .split(/\r?\n/)
    .map((line) => line.replace(/^[-•*]\s*/, "").trim())
    .filter(Boolean);
}

function buildProfilePayload({ useTailoredCopy = false } = {}) {
  const tailored = useTailoredCopy && state.useTailored ? state.tailoredResult : null;
  const rawExperience = state.experience
    .filter((item) => item.role.trim() && item.company.trim())
    .map((item) => ({
      role: item.role.trim(),
      company: item.company.trim(),
      duration: item.duration.trim(),
      bullets: splitLines(item.bulletsText),
    }));

  const rawProjects = state.projects
    .filter((item) => item.name.trim())
    .map((item) => ({
      name: item.name.trim(),
      tech: item.tech.trim(),
      bullets: splitLines(item.bulletsText),
    }));

  const education = state.education
    .filter((item) => item.degree.trim() && item.institution.trim())
    .map((item) => ({
      degree: item.degree.trim(),
      institution: item.institution.trim(),
      year: item.year.trim(),
      details: item.details.trim(),
    }));

  return {
    full_name: state.full_name.trim(),
    headline: state.headline.trim(),
    email: state.email.trim(),
    phone: state.phone.trim(),
    location: state.location.trim(),
    links: state.links
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 5),
    summary: tailored ? tailored.tailored_summary : state.summary.trim(),
    skills: state.skills
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 40),
    experience:
      tailored &&
      Array.isArray(tailored.tailored_experience) &&
      tailored.tailored_experience.length === rawExperience.length
        ? tailored.tailored_experience
        : rawExperience,
    projects:
      tailored &&
      Array.isArray(tailored.tailored_projects) &&
      tailored.tailored_projects.length === rawProjects.length
        ? tailored.tailored_projects
        : rawProjects,
    education,
    template: state.template || "classic",
  };
}

function validateDetailsStep() {
  let valid = true;
  els.fullNameError.textContent = "";
  els.emailError.textContent = "";

  if (!state.full_name.trim()) {
    els.fullNameError.textContent = "Please enter your full name.";
    valid = false;
  }

  const email = state.email.trim();
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    els.emailError.textContent = "Please enter a valid email address.";
    valid = false;
  }

  const profile = buildProfilePayload();
  const hasContent =
    profile.summary ||
    profile.skills.length > 0 ||
    profile.experience.length > 0 ||
    profile.projects.length > 0;
  if (!hasContent) {
    showAlert("Add at least a summary, skills, an experience role, or a project before continuing.");
    valid = false;
  } else if (valid) {
    showAlert("");
  }

  return valid;
}

function goToStep(targetStep) {
  const stepNum = Math.min(4, Math.max(1, Number(targetStep) || 1));
  if (stepNum > 1 && !validateDetailsStep()) {
    return;
  }
  state.step = stepNum;
  persistDraft();

  if (els.progressFill) {
    els.progressFill.style.width = `${stepNum * 25}%`;
  }

  const showAside = stepNum === 1 || stepNum === 2;
  els.studioLayout?.classList.toggle("has-sidebar", showAside);
  els.sidePreviewCard?.classList.toggle("is-visible", showAside);

  Object.entries(els.stepPanes).forEach(([key, pane]) => {
    pane.classList.toggle("hidden", Number(key) !== stepNum);
  });
  els.stepButtons.forEach((btn) => {
    const active = Number(btn.dataset.step) === stepNum;
    btn.classList.toggle("is-active", active);
    if (active) {
      btn.setAttribute("aria-current", "step");
    } else {
      btn.removeAttribute("aria-current");
    }
  });

  renderPreview();
}

function renderRepeaters() {
  els.expList.innerHTML = state.experience
    .map(
      (item, idx) => `
      <div class="entry-card">
        <div class="entry-head">
          <strong>Experience #${idx + 1}</strong>
          <button type="button" class="btn btn-danger btn-sm remove-exp" data-index="${idx}" aria-label="Remove experience ${idx + 1}">Remove</button>
        </div>
        <div class="form-grid">
          <div class="field">
            <label for="exp-role-${idx}">Role / Title</label>
            <input id="exp-role-${idx}" type="text" data-group="experience" data-index="${idx}" data-field="role" value="${escapeHtml(item.role)}" maxlength="120" placeholder="Software Engineering Intern" />
          </div>
          <div class="field">
            <label for="exp-company-${idx}">Company</label>
            <input id="exp-company-${idx}" type="text" data-group="experience" data-index="${idx}" data-field="company" value="${escapeHtml(item.company)}" maxlength="120" placeholder="Acme Tech" />
          </div>
          <div class="field">
            <label for="exp-duration-${idx}">Dates / Duration</label>
            <input id="exp-duration-${idx}" type="text" data-group="experience" data-index="${idx}" data-field="duration" value="${escapeHtml(item.duration)}" maxlength="80" placeholder="May 2025 - Aug 2025" />
          </div>
        </div>
        <div class="field">
          <label for="exp-bullets-${idx}">Accomplishments (one bullet per line)</label>
          <textarea id="exp-bullets-${idx}" rows="3" data-group="experience" data-index="${idx}" data-field="bulletsText" placeholder="Built FastAPI REST endpoints serving 5k daily requests&#10;Reduced query latency by 35% using PostgreSQL indexes">${escapeHtml(item.bulletsText)}</textarea>
        </div>
      </div>`
    )
    .join("");

  els.projList.innerHTML = state.projects
    .map(
      (item, idx) => `
      <div class="entry-card">
        <div class="entry-head">
          <strong>Project #${idx + 1}</strong>
          <button type="button" class="btn btn-danger btn-sm remove-proj" data-index="${idx}" aria-label="Remove project ${idx + 1}">Remove</button>
        </div>
        <div class="form-grid">
          <div class="field">
            <label for="proj-name-${idx}">Project Name</label>
            <input id="proj-name-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="name" value="${escapeHtml(item.name)}" maxlength="120" placeholder="Smart Study Hub" />
          </div>
          <div class="field">
            <label for="proj-tech-${idx}">Tech Stack</label>
            <input id="proj-tech-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="tech" value="${escapeHtml(item.tech)}" maxlength="160" placeholder="React, Node.js, PostgreSQL" />
          </div>
        </div>
        <div class="field">
          <label for="proj-bullets-${idx}">Highlights (one bullet per line)</label>
          <textarea id="proj-bullets-${idx}" rows="3" data-group="projects" data-index="${idx}" data-field="bulletsText" placeholder="Implemented JWT auth and chunked uploads up to 100 MB">${escapeHtml(item.bulletsText)}</textarea>
        </div>
      </div>`
    )
    .join("");

  els.eduList.innerHTML = state.education
    .map(
      (item, idx) => `
      <div class="entry-card">
        <div class="entry-head">
          <strong>Education #${idx + 1}</strong>
          <button type="button" class="btn btn-danger btn-sm remove-edu" data-index="${idx}" aria-label="Remove education ${idx + 1}">Remove</button>
        </div>
        <div class="form-grid">
          <div class="field">
            <label for="edu-degree-${idx}">Degree / Program</label>
            <input id="edu-degree-${idx}" type="text" data-group="education" data-index="${idx}" data-field="degree" value="${escapeHtml(item.degree)}" maxlength="140" placeholder="B.Tech in Computer Science" />
          </div>
          <div class="field">
            <label for="edu-inst-${idx}">Institution</label>
            <input id="edu-inst-${idx}" type="text" data-group="education" data-index="${idx}" data-field="institution" value="${escapeHtml(item.institution)}" maxlength="140" placeholder="ABC Institute of Technology" />
          </div>
          <div class="field">
            <label for="edu-year-${idx}">Graduation Year</label>
            <input id="edu-year-${idx}" type="text" data-group="education" data-index="${idx}" data-field="year" value="${escapeHtml(item.year)}" maxlength="40" placeholder="2026" />
          </div>
          <div class="field">
            <label for="edu-details-${idx}">GPA / Honors (optional)</label>
            <input id="edu-details-${idx}" type="text" data-group="education" data-index="${idx}" data-field="details" value="${escapeHtml(item.details)}" maxlength="200" placeholder="CGPA: 8.7/10" />
          </div>
        </div>
      </div>`
    )
    .join("");
}

function hydrateBuilderInputs() {
  els.fullName.value = state.full_name;
  els.headline.value = state.headline;
  els.email.value = state.email;
  els.phone.value = state.phone;
  els.location.value = state.location;
  els.links.value = state.links;
  els.summary.value = state.summary;
  els.skills.value = state.skills;
  els.builderJd.value = state.job_description;
  els.builderJdCount.textContent = `${state.job_description.length} / 12,000`;
  renderRepeaters();
  renderTailorInsights();
  updateTemplateButtons();
  renderPreview();
}

function renderTailorInsights() {
  const data = state.tailoredResult;
  if (!data) {
    els.tailorInsights.classList.add("hidden");
    els.tailorToggleWrap.classList.add("hidden");
    return;
  }
  const matchedChips = (data.matched_keywords || [])
    .map((kw) => `<span class="chip chip-match">${escapeHtml(kw)}</span>`)
    .join("");
  const gapChips = (data.missing_keywords || [])
    .map((kw) => `<span class="chip chip-gap">${escapeHtml(kw)}</span>`)
    .join("");
  const notes = (data.tailoring_notes || [])
    .map((note) => `<li>${escapeHtml(note)}</li>`)
    .join("");

  els.tailorInsights.innerHTML = `
    <div class="section-head" style="margin-bottom: 8px;">
      <strong>Tailoring Complete — Estimated Fit: ${escapeHtml(data.match_score)}%</strong>
      <span class="field-hint">${escapeHtml(data.ai_provider)}</span>
    </div>
    <p class="field-hint">Matched JD keywords emphasized:</p>
    <div class="chip-row">${matchedChips || '<span class="field-hint">No overlap detected yet.</span>'}</div>
    <p class="field-hint">Unmatched JD keywords (left off your resume to prevent fabrication):</p>
    <div class="chip-row">${gapChips || '<span class="field-hint">None</span>'}</div>
    ${notes ? `<ul class="clean-list">${notes}</ul>` : ""}
  `;
  els.tailorInsights.classList.remove("hidden");
  els.tailorToggleWrap.classList.remove("hidden");
  els.toggleTailoredBtn.textContent = state.useTailored
    ? "Showing Tailored Copy (Switch to Original)"
    : "Showing Original Copy (Switch to Tailored)";
}

function updateTemplateButtons() {
  els.templateCards.forEach((btn) => {
    const active = btn.dataset.template === state.template;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

function buildResumeMarkup(profile) {
  const contacts = [profile.email, profile.phone, profile.location, ...profile.links]
    .filter(Boolean)
    .map(escapeHtml)
    .join(" &middot; ");

  const experienceHtml = profile.experience.length
    ? `<section>
        <h3>Experience</h3>
        ${profile.experience
          .map(
            (exp) => `
          <div class="resume-entry">
            <div class="resume-entry-title">
              <span>${escapeHtml(exp.role)} &ndash; ${escapeHtml(exp.company)}</span>
              <span>${escapeHtml(exp.duration)}</span>
            </div>
            ${
              exp.bullets?.length
                ? `<ul>${exp.bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join("")}</ul>`
                : ""
            }
          </div>`
          )
          .join("")}
      </section>`
    : "";

  const projectsHtml = profile.projects.length
    ? `<section>
        <h3>Projects</h3>
        ${profile.projects
          .map(
            (proj) => `
          <div class="resume-entry">
            <div class="resume-entry-title">
              <span>${escapeHtml(proj.name)}${proj.tech ? ` (${escapeHtml(proj.tech)})` : ""}</span>
            </div>
            ${
              proj.bullets?.length
                ? `<ul>${proj.bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join("")}</ul>`
                : ""
            }
          </div>`
          )
          .join("")}
      </section>`
    : "";

  const educationHtml = profile.education.length
    ? `<section>
        <h3>Education</h3>
        ${profile.education
          .map(
            (edu) => `
          <div class="resume-entry">
            <div class="resume-entry-title">
              <span>${escapeHtml(edu.degree)} &ndash; ${escapeHtml(edu.institution)}</span>
              <span>${escapeHtml(edu.year)}</span>
            </div>
            ${edu.details ? `<p class="muted">${escapeHtml(edu.details)}</p>` : ""}
          </div>`
          )
          .join("")}
      </section>`
    : "";

  return `
    <h2 class="resume-name">${escapeHtml(profile.full_name || "Your Name")}</h2>
    ${profile.headline ? `<p class="resume-headline">${escapeHtml(profile.headline)}</p>` : ""}
    ${contacts ? `<p class="resume-contact">${contacts}</p>` : ""}
    ${profile.summary ? `<section><h3>Professional Summary</h3><p>${escapeHtml(profile.summary)}</p></section>` : ""}
    ${profile.skills.length ? `<section><h3>Skills</h3><p>${escapeHtml(profile.skills.join(", "))}</p></section>` : ""}
    ${experienceHtml}
    ${projectsHtml}
    ${educationHtml}
  `;
}

function renderPreview() {
  const profile = buildProfilePayload({ useTailoredCopy: true });
  const markup = buildResumeMarkup(profile);
  els.resumePreview.className = `resume-sheet template-${profile.template}`;
  els.resumePreview.innerHTML = markup;
  if (els.sideResumePreview) {
    els.sideResumePreview.className = `resume-sheet resume-mini template-${profile.template}`;
    els.sideResumePreview.innerHTML = markup;
  }
}

// Theme & Navigation listeners
initTheme();
els.themeToggle?.addEventListener("click", toggleTheme);
els.mobileThemeToggle?.addEventListener("click", () => {
  toggleTheme();
  closeMobileMenu();
});
els.menuToggle?.addEventListener("click", () => {
  const expanded = els.menuToggle.getAttribute("aria-expanded") === "true";
  els.menuToggle.setAttribute("aria-expanded", String(!expanded));
  els.mobileMenu?.classList.toggle("hidden", expanded);
});
els.navLinks.forEach((btn) => {
  btn.addEventListener("click", () => switchMode(btn.dataset.navMode));
});

// Builder input listeners
[
  [els.fullName, "full_name"],
  [els.headline, "headline"],
  [els.email, "email"],
  [els.phone, "phone"],
  [els.location, "location"],
  [els.links, "links"],
  [els.summary, "summary"],
  [els.skills, "skills"],
].forEach(([el, key]) => {
  el.addEventListener("input", () => {
    state[key] = el.value;
    persistDraft();
    renderPreview();
  });
});

els.builderJd.addEventListener("input", () => {
  state.job_description = els.builderJd.value;
  els.builderJdCount.textContent = `${state.job_description.length} / 12,000`;
  els.builderJdError.textContent = "";
  persistDraft();
});

document.addEventListener("input", (event) => {
  const target = event.target;
  const group = target.dataset?.group;
  if (!group || !state[group]) return;
  const index = Number(target.dataset.index);
  const field = target.dataset.field;
  if (state[group][index]) {
    state[group][index][field] = target.value;
    persistDraft();
    renderPreview();
  }
});

document.addEventListener("click", (event) => {
  const btn = event.target.closest("button");
  if (!btn) return;
  const idx = Number(btn.dataset.index);
  if (btn.classList.contains("remove-exp") && state.experience.length > 1) {
    state.experience.splice(idx, 1);
    renderRepeaters();
    persistDraft();
    renderPreview();
  } else if (btn.classList.contains("remove-proj") && state.projects.length > 1) {
    state.projects.splice(idx, 1);
    renderRepeaters();
    persistDraft();
    renderPreview();
  } else if (btn.classList.contains("remove-edu") && state.education.length > 1) {
    state.education.splice(idx, 1);
    renderRepeaters();
    persistDraft();
    renderPreview();
  }
});

els.addExpBtn.addEventListener("click", () => {
  if (state.experience.length >= 10) return;
  state.experience.push({ role: "", company: "", duration: "", bulletsText: "" });
  renderRepeaters();
  persistDraft();
});

els.addProjBtn.addEventListener("click", () => {
  if (state.projects.length >= 10) return;
  state.projects.push({ name: "", tech: "", bulletsText: "" });
  renderRepeaters();
  persistDraft();
});

els.addEduBtn.addEventListener("click", () => {
  if (state.education.length >= 6) return;
  state.education.push({ degree: "", institution: "", year: "", details: "" });
  renderRepeaters();
  persistDraft();
});

els.loadSampleBtn.addEventListener("click", () => {
  state = {
    ...defaultState(),
    full_name: "Alex Student",
    headline: "Final-Year CS Student | Python & Backend Engineering",
    email: "alex.student@example.com",
    phone: "+91 98765 43210",
    location: "Hyderabad, India",
    links: "github.com/alexstudent, linkedin.com/in/alexstudent",
    summary:
      "Computer Science undergraduate experienced in building REST APIs with FastAPI, Python, and PostgreSQL databases.",
    skills: "Python, FastAPI, PostgreSQL, SQL, Git, Docker, REST API, Unit Testing",
    experience: [
      {
        role: "Backend Engineering Intern",
        company: "CampusLabs",
        duration: "May 2025 - Jul 2025",
        bulletsText:
          "Built 6 FastAPI endpoints for student resource search and submissions\nAdded PostgreSQL indexes reducing query time by 38% on local benchmarks",
      },
    ],
    projects: [
      {
        name: "Smart Study Hub",
        tech: "React, Express, Neon PostgreSQL",
        bulletsText:
          "Implemented role-based study material uploads and chunked PDF downloads up to 100 MB",
      },
    ],
    education: [
      {
        degree: "B.Tech in Computer Science",
        institution: "National Institute of Technology",
        year: "2026",
        details: "CGPA: 8.6 / 10",
      },
    ],
    job_description:
      "Seeking a Backend Engineering Intern proficient in Python, FastAPI, REST APIs, SQL, PostgreSQL, Docker, Git, and automated unit testing to build reliable web services.",
  };
  hydrateBuilderInputs();
  persistDraft();
  showAlert("Sample student profile loaded.", true);
});

els.resetDraftBtn.addEventListener("click", () => {
  state = defaultState();
  hydrateBuilderInputs();
  persistDraft();
  showAlert("Draft cleared.", true);
});

els.importBtn.addEventListener("click", async () => {
  const file = els.importFile.files?.[0];
  if (!file) {
    els.importFeedback.textContent = "Select a .pdf or .txt file first.";
    return;
  }
  els.importBtn.disabled = true;
  els.importFeedback.textContent = "Reading file...";
  try {
    const formData = new FormData();
    formData.append("resume", file);
    const response = await fetch(`${API_BASE_URL}/api/parse-resume`, {
      method: "POST",
      body: formData,
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      els.importFeedback.textContent = payload.detail || "Could not import resume text.";
      return;
    }
    if (payload.full_name && !state.full_name) state.full_name = payload.full_name;
    if (payload.email && !state.email) state.email = payload.email;
    if (payload.phone && !state.phone) state.phone = payload.phone;
    if (Array.isArray(payload.skills) && payload.skills.length) {
      const merged = new Set([
        ...state.skills.split(",").map((s) => s.trim()).filter(Boolean),
        ...payload.skills,
      ]);
      state.skills = [...merged].join(", ");
    }
    if (!state.summary && payload.raw_text) {
      state.summary = payload.raw_text.slice(0, 600);
    }
    hydrateBuilderInputs();
    persistDraft();
    els.importFeedback.textContent = "Imported contact info, detected skills, and summary snippet into Step 1.";
  } catch {
    els.importFeedback.textContent = "Network error while reading file.";
  } finally {
    els.importBtn.disabled = false;
  }
});

els.ctaStartBuilder.addEventListener("click", () => {
  switchMode("builder");
  goToStep(1);
  els.fullName.focus();
});

els.ctaSwitchAnalyzer.addEventListener("click", () => {
  switchMode("analyzer");
  els.analyzerFile.focus();
});

els.tabBuilder.addEventListener("click", () => switchMode("builder"));
els.tabAnalyzer.addEventListener("click", () => switchMode("analyzer"));

els.stepButtons.forEach((btn) => {
  btn.addEventListener("click", () => goToStep(btn.dataset.step));
});

els.quickPreviewBtn?.addEventListener("click", () => goToStep(3));
els.step1Next.addEventListener("click", () => goToStep(2));
els.step2Prev.addEventListener("click", () => goToStep(1));
els.step2Skip.addEventListener("click", () => {
  state.useTailored = false;
  goToStep(3);
});
els.step3Prev.addEventListener("click", () => goToStep(2));
els.step3Next.addEventListener("click", () => goToStep(4));
els.step4Prev.addEventListener("click", () => goToStep(3));
els.step4Edit.addEventListener("click", () => goToStep(1));

els.tailorBtn.addEventListener("click", async () => {
  if (!validateDetailsStep()) {
    goToStep(1);
    return;
  }
  const jd = state.job_description.trim();
  if (jd.length < 20) {
    els.builderJdError.textContent = "Please paste a job description (at least 20 characters).";
    els.builderJd.focus();
    return;
  }

  els.builderJdError.textContent = "";
  showAlert("");
  els.tailorBtn.disabled = true;
  els.tailorBtn.textContent = "Tailoring with AI...";

  try {
    const response = await fetch(`${API_BASE_URL}/api/tailor`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Client-Id": CLIENT_ID,
      },
      body: JSON.stringify({
        profile: buildProfilePayload({ useTailoredCopy: false }),
        job_description: jd,
      }),
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      showAlert(payload.detail || "Unable to tailor resume right now. Please try again.");
      return;
    }
    state.tailoredResult = payload;
    state.useTailored = true;
    persistDraft();
    renderTailorInsights();
    goToStep(3);
  } catch {
    showAlert("Network error while contacting AI service.");
  } finally {
    els.tailorBtn.disabled = false;
    els.tailorBtn.textContent = "Tailor to Job Description";
  }
});

els.toggleTailoredBtn.addEventListener("click", () => {
  state.useTailored = !state.useTailored;
  persistDraft();
  renderTailorInsights();
  renderPreview();
});

els.templateCards.forEach((btn) => {
  btn.addEventListener("click", () => {
    state.template = btn.dataset.template;
    persistDraft();
    updateTemplateButtons();
    renderPreview();
  });
});

els.downloadPdfBtn.addEventListener("click", async () => {
  if (!validateDetailsStep()) {
    goToStep(1);
    return;
  }
  els.downloadPdfBtn.disabled = true;
  els.downloadPdfBtn.textContent = "Generating PDF...";
  els.downloadStatus.textContent = "";

  try {
    const response = await fetch(`${API_BASE_URL}/api/export-pdf`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildProfilePayload({ useTailoredCopy: true })),
    });
    if (!response.ok) {
      const err = await safeParseJson(response);
      els.downloadStatus.textContent = err.detail || "Could not generate PDF.";
      return;
    }
    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    const slug = (state.full_name || "resume").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "resume";
    link.href = url;
    link.download = `${slug}-resume.pdf`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
    els.downloadStatus.textContent = "ATS-ready PDF downloaded.";
  } catch {
    els.downloadStatus.textContent = "Network error while exporting PDF.";
  } finally {
    els.downloadPdfBtn.disabled = false;
    els.downloadPdfBtn.textContent = "Download ATS PDF";
  }
});

els.printPdfBtn.addEventListener("click", () => {
  renderPreview();
  window.print();
});

// Existing Analyzer & Interview Coach flow
function renderCleanList(values) {
  return (values || []).map((value) => `<li>${escapeHtml(value)}</li>`).join("");
}

function renderChipList(values) {
  if (!values?.length) return `<span class="field-hint">None</span>`;
  return values.map((value) => `<span class="chip">${escapeHtml(value)}</span>`).join("");
}

function renderAnalysisResult(payload) {
  const score = Math.max(0, Math.min(100, Number(payload.match_score) || 0));
  els.result.innerHTML = `
    <div class="score-summary">
      <div class="score-ring" style="--score: ${score};" aria-hidden="true">
        <span>${escapeHtml(score)}%</span>
      </div>
      <div>
        <h2>${escapeHtml(score)}% Match</h2>
        <p class="field-hint"><strong>AI source:</strong> ${escapeHtml(payload.ai_provider)} &middot; File: ${escapeHtml(payload.resume_filename)}</p>
        <div class="chip-row" style="margin-bottom: 0;">
          <span class="chip">Semantic ${escapeHtml(payload.semantic_similarity)}</span>
          <span class="chip">Skill ${escapeHtml(payload.score_breakdown?.skill_match)}</span>
          <span class="chip">Experience ${escapeHtml(payload.score_breakdown?.experience_relevance)}</span>
        </div>
      </div>
    </div>
    <h3>AI Fit Summary</h3>
    <p>${escapeHtml(payload.ai_summary)}</p>
    <h3>Matched Skills</h3>
    <div class="chip-row">${renderChipList(payload.matched_skills)}</div>
    <h3>Missing Skills</h3>
    <div class="chip-row">${renderChipList(payload.missing_skills)}</div>
    <h3>AI Resume Recommendations</h3>
    <ul class="clean-list">${renderCleanList(payload.suggestions)}</ul>
    <h3>Job Alignment Advice</h3>
    <ul class="clean-list">${renderCleanList(payload.job_alignment_advice)}</ul>
    <h3>Likely Interview Questions</h3>
    <div class="question-list">
      ${(payload.interview_questions || [])
        .map(
          (item) => `
            <article class="question-card">
              <strong>${escapeHtml(item.question)}</strong>
              <p>${escapeHtml(item.why_it_matters)}</p>
              <ul class="clean-list">${renderCleanList(item.strong_answer_points)}</ul>
            </article>
          `
        )
        .join("")}
    </div>
    <h3>Answer Strategy</h3>
    <ul class="clean-list">${renderCleanList(payload.answer_strategy)}</ul>
    <h3>7-Day Study Plan</h3>
    <ul class="clean-list">${renderCleanList(payload.study_plan)}</ul>
    <h3>Recruiter Pitch</h3>
    <p>${escapeHtml(payload.recruiter_pitch)}</p>
  `;
}

async function openHistoryItem(id) {
  els.result.textContent = "Loading saved analysis...";
  try {
    const response = await fetch(`${API_BASE_URL}/api/analyses/${id}`, {
      headers: { "X-Client-Id": CLIENT_ID },
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      els.result.textContent = payload.detail || "Could not load analysis.";
      return;
    }
    renderAnalysisResult(payload);
  } catch {
    els.result.textContent = "Network error while loading saved analysis.";
  }
}

async function deleteHistoryItem(id) {
  const response = await fetch(`${API_BASE_URL}/api/analyses/${id}`, {
    method: "DELETE",
    headers: { "X-Client-Id": CLIENT_ID },
  });
  if (response.ok) {
    await loadHistory();
  }
}

async function loadHistory() {
  try {
    const response = await fetch(`${API_BASE_URL}/api/analyses`, {
      headers: { "X-Client-Id": CLIENT_ID },
    });
    if (!response.ok) return;
    const analyses = await safeParseJson(response);
    if (!Array.isArray(analyses) || !analyses.length) {
      els.history.innerHTML = `<p class="muted">No analyses saved in this browser yet.</p>`;
      return;
    }
    els.history.innerHTML = analyses
      .map(
        (analysis) => `
          <div class="history-row">
            <button type="button" class="history-select" data-id="${escapeHtml(analysis.id)}">
              ${escapeHtml(analysis.resume_filename)}
            </button>
            <div class="history-actions">
              <strong>${escapeHtml(analysis.match_score)}%</strong>
              <button type="button" class="btn btn-danger btn-sm delete-history-btn" data-id="${escapeHtml(analysis.id)}" aria-label="Delete ${escapeHtml(analysis.resume_filename)}">Delete</button>
            </div>
          </div>
        `
      )
      .join("");

    els.history.querySelectorAll(".history-select").forEach((button) => {
      button.addEventListener("click", () => openHistoryItem(button.dataset.id));
    });
    els.history.querySelectorAll(".delete-history-btn").forEach((button) => {
      button.addEventListener("click", () => deleteHistoryItem(button.dataset.id));
    });
  } catch {
    els.history.innerHTML = "";
  }
}

async function checkApi() {
  try {
    const response = await fetch(`${API_BASE_URL}/api/health`);
    if (!response.ok) throw new Error("offline");
    els.apiStatus.textContent = "API Online";
    els.apiStatus.className = "status-badge is-online";
    if (els.mobileStatus) {
      els.mobileStatus.textContent = "API Online";
      els.mobileStatus.className = "status-badge is-online";
    }
  } catch {
    els.apiStatus.textContent = "API Offline";
    els.apiStatus.className = "status-badge is-offline";
    if (els.mobileStatus) {
      els.mobileStatus.textContent = "API Offline";
      els.mobileStatus.className = "status-badge is-offline";
    }
  }
}

els.analyzerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  els.analyzerError.textContent = "";

  const file = els.analyzerFile.files?.[0];
  const jd = els.analyzerJd.value.trim();
  if (!file) {
    els.analyzerError.textContent = "Please select a .pdf or .txt resume file.";
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    els.analyzerError.textContent = "Resume file exceeds the 5 MB limit.";
    return;
  }
  if (jd.length < 10) {
    els.analyzerError.textContent = "Please enter at least 10 characters for the job description.";
    return;
  }

  els.analyzerSubmitBtn.disabled = true;
  els.analyzerSubmitBtn.textContent = "Analyzing...";
  els.result.textContent = "Analyzing resume with AI...";

  try {
    const response = await fetch(`${API_BASE_URL}/api/analyze`, {
      method: "POST",
      headers: { "X-Client-Id": CLIENT_ID },
      body: new FormData(els.analyzerForm),
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      els.analyzerError.textContent = payload.detail || "Analysis failed.";
      els.result.innerHTML = `<p class="muted">${escapeHtml(payload.detail || "Analysis failed.")}</p>`;
      return;
    }
    renderAnalysisResult(payload);
    await loadHistory();
  } catch {
    els.analyzerError.textContent = "Network error while analyzing resume.";
    els.result.innerHTML = `<p class="muted">Network error while analyzing resume.</p>`;
  } finally {
    els.analyzerSubmitBtn.disabled = false;
    els.analyzerSubmitBtn.textContent = "Analyze With AI";
  }
});

hydrateBuilderInputs();
goToStep(state.step || 1);
checkApi();
loadHistory();
