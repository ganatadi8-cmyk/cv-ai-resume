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

function formatApiError(payload, fallback) {
  const detail = payload?.detail ?? payload?.error ?? payload?.message;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item;
        const loc = Array.isArray(item?.loc) ? item.loc.slice(1).join(".") : "";
        const msg = item?.msg || JSON.stringify(item);
        return loc ? `${loc}: ${msg}` : msg;
      })
      .filter(Boolean);
    if (messages.length) return messages.join(" | ");
  }
  if (detail && typeof detail === "object") {
    return detail.msg || detail.message || JSON.stringify(detail);
  }
  return fallback;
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
    skill_categories: {},
    experience: [{ role: "", company: "", location: "", duration: "", bulletsText: "" }],
    projects: [{ name: "", tech: "", year: "", type: "", learning_outcomes: "", links: "", bulletsText: "" }],
    education: [{ degree: "", institution: "", year: "", details: "" }],
    certifications: [],
    hobbies: "",
    interests: "",
    additional_sections: [],
    section_order: [],
    job_description: "",
    tailoredResult: null,
    improveResult: null,
    acceptedChanges: {},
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
      skill_categories: parsed.skill_categories && typeof parsed.skill_categories === "object" ? parsed.skill_categories : {},
      experience: Array.isArray(parsed.experience) && parsed.experience.length ? parsed.experience : base.experience,
      projects: Array.isArray(parsed.projects) && parsed.projects.length ? parsed.projects : base.projects,
      education: Array.isArray(parsed.education) && parsed.education.length ? parsed.education : base.education,
      certifications: Array.isArray(parsed.certifications) ? parsed.certifications : [],
      additional_sections: Array.isArray(parsed.additional_sections) ? parsed.additional_sections : [],
      section_order: Array.isArray(parsed.section_order) ? parsed.section_order : [],
      acceptedChanges: parsed.acceptedChanges && typeof parsed.acceptedChanges === "object" ? parsed.acceptedChanges : {},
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
  pasteResumeText: document.querySelector("#paste-resume-text"),
  importTextBtn: document.querySelector("#import-text-btn"),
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
  skillCategoriesPreview: document.querySelector("#skill-categories-preview"),
  expList: document.querySelector("#experience-list"),
  projList: document.querySelector("#projects-list"),
  eduList: document.querySelector("#education-list"),
  certList: document.querySelector("#certifications-list"),
  additionalList: document.querySelector("#additional-list"),
  hobbies: document.querySelector("#hobbies"),
  interests: document.querySelector("#interests"),
  addExpBtn: document.querySelector("#add-experience-btn"),
  addProjBtn: document.querySelector("#add-project-btn"),
  addEduBtn: document.querySelector("#add-education-btn"),
  addCertBtn: document.querySelector("#add-certification-btn"),
  addAdditionalBtn: document.querySelector("#add-additional-btn"),
  step1Next: document.querySelector("#step-1-next"),
  builderJd: document.querySelector("#builder-jd"),
  builderJdCount: document.querySelector("#builder-jd-count"),
  builderJdError: document.querySelector("#builder-jd-error"),
  improveConflicts: document.querySelector("#improve-conflicts"),
  tailorInsights: document.querySelector("#tailor-insights"),
  diffReviewPanel: document.querySelector("#diff-review-panel"),
  diffBulkActions: document.querySelector("#diff-bulk-actions"),
  changesDiffList: document.querySelector("#changes-diff-list"),
  acceptAllBtn: document.querySelector("#accept-all-btn"),
  rejectAllBtn: document.querySelector("#reject-all-btn"),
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
  downloadDocxBtn: document.querySelector("#download-docx-btn"),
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
    .filter((item) => item.role.trim() || item.company.trim() || splitLines(item.bulletsText).length)
    .map((item) => ({
      role: item.role.trim() || "Experience",
      company: item.company.trim() || "Organization",
      location: (item.location || "").trim(),
      duration: item.duration.trim(),
      bullets: splitLines(item.bulletsText),
    }));

  const rawProjects = state.projects
    .filter((item) => item.name.trim())
    .map((item) => ({
      name: item.name.trim(),
      tech: item.tech.trim(),
      year: (item.year || "").trim(),
      type: (item.type || "").trim(),
      learning_outcomes: String(item.learning_outcomes || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      links: String(item.links || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      bullets: splitLines(item.bulletsText),
    }));

  const education = state.education
    .filter((item) => item.degree.trim() || item.institution.trim())
    .map((item) => ({
      degree: item.degree.trim(),
      institution: item.institution.trim(),
      year: item.year.trim(),
      details: item.details.trim(),
    }));

  const certifications = (state.certifications || [])
    .filter((item) => item.name && item.name.trim())
    .map((item) => ({
      name: item.name.trim(),
      issuer: (item.issuer || "").trim(),
      date: (item.date || "").trim(),
      credential_id: (item.credential_id || "").trim(),
    }));

  const additionalSections = (state.additional_sections || [])
    .filter((item) => item.heading && item.heading.trim() && splitLines(item.contentText).length)
    .map((item) => ({
      heading: item.heading.trim(),
      content: splitLines(item.contentText),
    }));

  const flatSkills = state.skills
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, 80);

  let effectiveSummary = state.summary.trim();
  const effectiveExp = rawExperience.map((item) => ({ ...item, bullets: [...item.bullets] }));
  const effectiveProj = rawProjects.map((item) => ({ ...item, bullets: [...item.bullets] }));

  if (useTailoredCopy && state.useTailored && state.improveResult?.changes?.length) {
    for (const ch of state.improveResult.changes) {
      if (state.acceptedChanges[ch.id] === false) continue;
      if (ch.section === "summary") {
        effectiveSummary = ch.improved;
      } else if (ch.section === "experience" && effectiveExp[ch.index]) {
        const match = /^bullet_(\d+)$/.exec(ch.field || "");
        if (match) {
          const bIdx = Number(match[1]);
          if (bIdx < effectiveExp[ch.index].bullets.length) {
            effectiveExp[ch.index].bullets[bIdx] = ch.improved;
          }
        }
      } else if (ch.section === "projects" && effectiveProj[ch.index]) {
        const match = /^bullet_(\d+)$/.exec(ch.field || "");
        if (match) {
          const bIdx = Number(match[1]);
          if (bIdx < effectiveProj[ch.index].bullets.length) {
            effectiveProj[ch.index].bullets[bIdx] = ch.improved;
          }
        }
      }
    }
  } else if (tailored) {
    effectiveSummary = tailored.tailored_summary || effectiveSummary;
  }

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
      .slice(0, 8),
    summary: effectiveSummary,
    skills: flatSkills,
    skill_categories: state.skill_categories || {},
    experience:
      tailored &&
      !state.improveResult &&
      Array.isArray(tailored.tailored_experience) &&
      tailored.tailored_experience.length === rawExperience.length
        ? tailored.tailored_experience
        : effectiveExp,
    projects:
      tailored &&
      !state.improveResult &&
      Array.isArray(tailored.tailored_projects) &&
      tailored.tailored_projects.length === rawProjects.length
        ? tailored.tailored_projects
        : effectiveProj,
    education,
    certifications,
    hobbies: String(state.hobbies || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean),
    interests: String(state.interests || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean),
    additional_sections: additionalSections,
    section_order: Array.isArray(state.section_order) ? state.section_order : [],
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
            <input id="exp-company-${idx}" type="text" data-group="experience" data-index="${idx}" data-field="company" value="${escapeHtml(item.company)}" maxlength="160" placeholder="Acme Tech" />
          </div>
          <div class="field">
            <label for="exp-location-${idx}">Location</label>
            <input id="exp-location-${idx}" type="text" data-group="experience" data-index="${idx}" data-field="location" value="${escapeHtml(item.location || "")}" maxlength="120" placeholder="Hyderabad, Telangana" />
          </div>
          <div class="field">
            <label for="exp-duration-${idx}">Dates / Duration</label>
            <input id="exp-duration-${idx}" type="text" data-group="experience" data-index="${idx}" data-field="duration" value="${escapeHtml(item.duration)}" maxlength="80" placeholder="Jun 2024 - Jul 2024" />
          </div>
        </div>
        <div class="field">
          <label for="exp-bullets-${idx}">Accomplishments (one bullet per line)</label>
          <textarea id="exp-bullets-${idx}" rows="3" data-group="experience" data-index="${idx}" data-field="bulletsText" placeholder="Built FastAPI REST endpoints serving 5k daily requests">${escapeHtml(item.bulletsText)}</textarea>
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
            <label for="proj-name-${idx}">Project Title</label>
            <input id="proj-name-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="name" value="${escapeHtml(item.name)}" maxlength="240" placeholder="Smart Study Hub" />
          </div>
          <div class="field">
            <label for="proj-year-${idx}">Year</label>
            <input id="proj-year-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="year" value="${escapeHtml(item.year || "")}" maxlength="40" placeholder="2025" />
          </div>
          <div class="field">
            <label for="proj-type-${idx}">Type</label>
            <input id="proj-type-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="type" value="${escapeHtml(item.type || "")}" maxlength="100" placeholder="Final Year / Academic Project" />
          </div>
          <div class="field">
            <label for="proj-tech-${idx}">Learning Outcomes / Tech Stack</label>
            <input id="proj-tech-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="learning_outcomes" value="${escapeHtml(item.learning_outcomes || item.tech || "")}" maxlength="300" placeholder="CATIA V5, Python, MATLAB" />
          </div>
        </div>
        <div class="field">
          <label for="proj-links-${idx}">Project / Journal Links (comma-separated)</label>
          <input id="proj-links-${idx}" type="text" data-group="projects" data-index="${idx}" data-field="links" value="${escapeHtml(item.links || "")}" maxlength="300" placeholder="https://..." />
        </div>
        <div class="field">
          <label for="proj-bullets-${idx}">Highlights (one bullet per line)</label>
          <textarea id="proj-bullets-${idx}" rows="3" data-group="projects" data-index="${idx}" data-field="bulletsText" placeholder="Implemented JWT auth and chunked uploads">${escapeHtml(item.bulletsText)}</textarea>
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
            <label for="edu-degree-${idx}">Degree / Course</label>
            <input id="edu-degree-${idx}" type="text" data-group="education" data-index="${idx}" data-field="degree" value="${escapeHtml(item.degree)}" maxlength="160" placeholder="B.Tech in Mechanical Engineering" />
          </div>
          <div class="field">
            <label for="edu-inst-${idx}">Institution</label>
            <input id="edu-inst-${idx}" type="text" data-group="education" data-index="${idx}" data-field="institution" value="${escapeHtml(item.institution)}" maxlength="160" placeholder="GMR Institute of Technology" />
          </div>
          <div class="field">
            <label for="edu-year-${idx}">Start – End Year</label>
            <input id="edu-year-${idx}" type="text" data-group="education" data-index="${idx}" data-field="year" value="${escapeHtml(item.year)}" maxlength="60" placeholder="2022 - 2026" />
          </div>
          <div class="field">
            <label for="edu-details-${idx}">CGPA / Percentage</label>
            <input id="edu-details-${idx}" type="text" data-group="education" data-index="${idx}" data-field="details" value="${escapeHtml(item.details)}" maxlength="200" placeholder="CGPA: 7.75 / 10" />
          </div>
        </div>
      </div>`
    )
    .join("");

  if (els.certList) {
    els.certList.innerHTML = (state.certifications || [])
      .map(
        (item, idx) => `
        <div class="entry-card">
          <div class="entry-head">
            <strong>Certification #${idx + 1}</strong>
            <button type="button" class="btn btn-danger btn-sm remove-cert" data-index="${idx}" aria-label="Remove certification ${idx + 1}">Remove</button>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="cert-name-${idx}">Certification Name</label>
              <input id="cert-name-${idx}" type="text" data-group="certifications" data-index="${idx}" data-field="name" value="${escapeHtml(item.name)}" maxlength="200" />
            </div>
            <div class="field">
              <label for="cert-issuer-${idx}">Issuer</label>
              <input id="cert-issuer-${idx}" type="text" data-group="certifications" data-index="${idx}" data-field="issuer" value="${escapeHtml(item.issuer)}" maxlength="160" />
            </div>
            <div class="field">
              <label for="cert-date-${idx}">Date</label>
              <input id="cert-date-${idx}" type="text" data-group="certifications" data-index="${idx}" data-field="date" value="${escapeHtml(item.date)}" maxlength="60" />
            </div>
            <div class="field">
              <label for="cert-id-${idx}">Credential ID</label>
              <input id="cert-id-${idx}" type="text" data-group="certifications" data-index="${idx}" data-field="credential_id" value="${escapeHtml(item.credential_id)}" maxlength="120" />
            </div>
          </div>
        </div>`
      )
      .join("");
  }

  if (els.additionalList) {
    els.additionalList.innerHTML = (state.additional_sections || [])
      .map(
        (item, idx) => `
        <div class="entry-card">
          <div class="entry-head">
            <strong>Section #${idx + 1}</strong>
            <button type="button" class="btn btn-danger btn-sm remove-add" data-index="${idx}" aria-label="Remove section ${idx + 1}">Remove</button>
          </div>
          <div class="field">
            <label for="add-head-${idx}">Section Heading</label>
            <input id="add-head-${idx}" type="text" data-group="additional_sections" data-index="${idx}" data-field="heading" value="${escapeHtml(item.heading)}" maxlength="80" placeholder="Achievements" />
          </div>
          <div class="field">
            <label for="add-body-${idx}">Items (one per line)</label>
            <textarea id="add-body-${idx}" rows="3" data-group="additional_sections" data-index="${idx}" data-field="contentText">${escapeHtml(item.contentText)}</textarea>
          </div>
        </div>`
      )
      .join("");
  }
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
  if (els.hobbies) els.hobbies.value = state.hobbies || "";
  if (els.interests) els.interests.value = state.interests || "";
  if (els.skillCategoriesPreview) {
    const entries = Object.entries(state.skill_categories || {}).filter(([, v]) => v?.length);
    els.skillCategoriesPreview.textContent = entries.length
      ? "Preserved skill categories: " + entries.map(([k, v]) => `${k} (${v.length})`).join(", ")
      : "";
  }
  els.builderJd.value = state.job_description;
  els.builderJdCount.textContent = `${state.job_description.length} / 12,000`;
  renderRepeaters();
  renderTailorInsights();
  updateTemplateButtons();
  renderPreview();
}

function renderTailorInsights() {
  const imp = state.improveResult;
  if (els.step2Skip) {
    els.step2Skip.textContent = imp ? "Continue to Preview →" : "Skip AI & Preview";
  }
  if (imp) {
    const conflicts = [...(imp.conflicts || [])];
    (imp.validation_warnings || []).forEach((w) =>
      conflicts.push({ type: "validation", message: w, verbs: [] })
    );
    if (conflicts.length) {
      els.improveConflicts.innerHTML = `
        <strong>Conflicts &amp; Fact-Check Warnings (${conflicts.length})</strong>
        <ul>${conflicts.map((c) => `<li>${escapeHtml(c.message || c)}</li>`).join("")}</ul>
      `;
      els.improveConflicts.classList.remove("hidden");
    } else {
      els.improveConflicts.classList.add("hidden");
    }

    const ats = imp.ats_score || {};
    const matchedChips = (ats.matched_keywords || [])
      .map((kw) => `<span class="chip chip-match">${escapeHtml(kw)}</span>`)
      .join("");
    const gapChips = (ats.missing_keywords || [])
      .map((kw) => `<span class="chip chip-gap">${escapeHtml(kw)}</span>`)
      .join("");
    const suggestions = (imp.suggestions || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");

    els.tailorInsights.innerHTML = `
      <div class="section-head" style="margin-bottom: 8px;">
        <strong>ATS Score: ${escapeHtml(ats.score ?? 0)}%</strong>
        <span class="field-hint">${escapeHtml(imp.ai_provider)}${imp.cache_hit ? " (cached)" : ""}${imp.fallback_used ? " (fallback)" : ""}</span>
      </div>
      <p class="field-hint">Matched JD keywords:</p>
      <div class="chip-row">${matchedChips || '<span class="field-hint">None detected</span>'}</div>
      ${gapChips ? `<p class="field-hint">Missing JD keywords (kept off resume):</p><div class="chip-row">${gapChips}</div>` : ""}
      ${suggestions ? `<p class="field-hint"><strong>Suggestions:</strong></p><ul class="clean-list">${suggestions}</ul>` : ""}
    `;
    els.tailorInsights.classList.remove("hidden");

    const changes = imp.changes || [];
    if (changes.length) {
      els.diffBulkActions?.classList.remove("hidden");
      els.changesDiffList.innerHTML = changes
        .map((ch) => {
          const accepted = state.acceptedChanges[ch.id] !== false;
          const verbBadge = ch.flagged_verbs?.length
            ? `<span class="verb-badge">Responsibility verb flagged: ${escapeHtml(ch.flagged_verbs.join(", "))}</span>`
            : "";
          return `
            <article class="diff-card">
              <div class="diff-card-head">
                <div>
                  <strong>${escapeHtml(String(ch.section || "").toUpperCase())}</strong>
                  <span class="field-hint"> &middot; ${escapeHtml(ch.reason)}</span>
                  ${verbBadge}
                </div>
                <div class="toolbar-actions">
                  <button type="button" class="btn btn-ghost btn-sm diff-choice ${accepted ? "is-chosen" : ""}" data-diff-action="accept" data-diff-id="${escapeHtml(ch.id)}" aria-pressed="${accepted}">Accept</button>
                  <button type="button" class="btn btn-ghost btn-sm diff-choice-reject ${!accepted ? "is-chosen" : ""}" data-diff-action="reject" data-diff-id="${escapeHtml(ch.id)}" aria-pressed="${!accepted}">Reject</button>
                </div>
              </div>
              <div class="diff-grid">
                <div class="diff-box">
                  <span class="diff-box-label">Original</span>
                  <div>${escapeHtml(ch.original)}</div>
                </div>
                <div class="diff-box is-improved">
                  <span class="diff-box-label">Improved</span>
                  <div>${escapeHtml(ch.improved)}</div>
                </div>
              </div>
            </article>
          `;
        })
        .join("");
      els.diffReviewPanel.classList.remove("hidden");
    } else {
      els.diffBulkActions?.classList.add("hidden");
      els.changesDiffList.innerHTML = `<p class="muted">No wording rewrites were needed — your bullets already match the criteria cleanly.</p>`;
      els.diffReviewPanel.classList.remove("hidden");
    }

    els.tailorToggleWrap.classList.remove("hidden");
    els.toggleTailoredBtn.textContent = state.useTailored
      ? "Showing Accepted AI Edits (Switch to Original)"
      : "Showing Original Copy (Switch to Accepted AI Edits)";
    return;
  }

  els.improveConflicts?.classList.add("hidden");
  els.diffReviewPanel?.classList.add("hidden");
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
  const contactTokens = [profile.email, profile.phone, profile.location]
    .filter(Boolean)
    .map(escapeHtml);
  (profile.links || []).forEach((url) => {
    const href = /^https?:\/\//i.test(url) ? url : `https://${url}`;
    contactTokens.push(
      `<a class="resume-link" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(url)}</a>`
    );
  });
  const contacts = contactTokens.join(" &middot; ");

  const renderSummary = () =>
    profile.summary
      ? `<section><h3>Summary</h3><p>${escapeHtml(profile.summary)}</p></section>`
      : "";

  const renderEducation = () =>
    profile.education.length
      ? `<section>
          <h3>Education</h3>
          ${profile.education
            .map(
              (edu) => `
            <div class="resume-entry">
              <div class="resume-entry-title">
                <span>${escapeHtml(edu.institution)}</span>
                <span>${escapeHtml(edu.year)}</span>
              </div>
              <div class="resume-entry-title" style="font-weight: 500;">
                <span>${escapeHtml(edu.degree)}</span>
                <span>${escapeHtml(edu.details)}</span>
              </div>
            </div>`
            )
            .join("")}
        </section>`
      : "";

  const renderExperience = () =>
    profile.experience.length
      ? `<section>
          <h3>Experience</h3>
          ${profile.experience
            .map(
              (exp) => `
            <div class="resume-entry">
              <div class="resume-entry-title">
                <span>${escapeHtml(exp.company)}</span>
                <span>${escapeHtml(exp.duration)}</span>
              </div>
              <div class="resume-entry-title" style="font-weight: 500;">
                <span>${escapeHtml(exp.role)}</span>
                <span class="muted">${escapeHtml(exp.location || "")}</span>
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

  const renderProjects = () =>
    profile.projects.length
      ? `<section>
          <h3>Projects</h3>
          ${profile.projects
            .map((proj) => {
              const outcomes = (proj.learning_outcomes || []).filter(Boolean);
              const links = (proj.links || []).filter(Boolean);
              const metaLine = [proj.type, proj.tech].filter(Boolean).join(" &middot; ");
              return `
            <div class="resume-entry">
              <div class="resume-entry-title">
                <span>${escapeHtml(proj.name)}</span>
                <span>${escapeHtml(proj.year || "")}</span>
              </div>
              ${metaLine ? `<p class="muted">${escapeHtml(metaLine)}</p>` : ""}
              ${
                proj.bullets?.length
                  ? `<ul>${proj.bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join("")}</ul>`
                  : ""
              }
              ${
                outcomes.length
                  ? `<p><strong>Learning Outcomes:</strong> ${escapeHtml(outcomes.join(", "))}</p>`
                  : ""
              }
              ${
                links.length
                  ? `<p><strong>Links:</strong> ${links
                      .map((u) => {
                        const href = /^https?:\/\//i.test(u) ? u : `https://${u}`;
                        return `<a class="resume-link" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(u)}</a>`;
                      })
                      .join(", ")}</p>`
                  : ""
              }
            </div>`;
            })
            .join("")}
        </section>`
      : "";

  const renderSkills = () => {
    const catEntries = Object.entries(profile.skill_categories || {}).filter(([, vals]) => vals?.length);
    if (catEntries.length) {
      return `<section>
        <h3>Skills</h3>
        <ul>
          ${catEntries
            .map(
              ([cat, vals]) =>
                `<li><strong>${escapeHtml(cat)}:</strong> ${escapeHtml(vals.join(", "))}</li>`
            )
            .join("")}
        </ul>
      </section>`;
    }
    return profile.skills.length
      ? `<section><h3>Skills</h3><p>${escapeHtml(profile.skills.join(", "))}</p></section>`
      : "";
  };

  const renderCertifications = () =>
    profile.certifications?.length
      ? `<section>
          <h3>Certifications</h3>
          ${profile.certifications
            .map(
              (cert) => `
            <div class="resume-entry">
              <div class="resume-entry-title">
                <span>${escapeHtml(cert.name)}</span>
                <span>${escapeHtml(cert.date)}</span>
              </div>
              ${
                cert.issuer || cert.credential_id
                  ? `<p class="muted">${escapeHtml(cert.issuer)}${
                      cert.issuer && cert.credential_id ? " &middot; " : ""
                    }${cert.credential_id ? `Credential ID: ${escapeHtml(cert.credential_id)}` : ""}</p>`
                  : ""
              }
            </div>`
            )
            .join("")}
        </section>`
      : "";

  const renderInterests = () =>
    profile.hobbies?.length || profile.interests?.length
      ? `<section>
          <h3>Hobbies &amp; Interests</h3>
          ${profile.hobbies?.length ? `<p><strong>Hobbies:</strong> ${escapeHtml(profile.hobbies.join(", "))}</p>` : ""}
          ${profile.interests?.length ? `<p><strong>Interests:</strong> ${escapeHtml(profile.interests.join(", "))}</p>` : ""}
        </section>`
      : "";

  const renderAdditional = () =>
    (profile.additional_sections || [])
      .filter((sec) => sec.content?.length)
      .map(
        (sec) => `
        <section>
          <h3>${escapeHtml(sec.heading)}</h3>
          <ul>${sec.content.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
        </section>`
      )
      .join("");

  const sectionMap = {
    summary: renderSummary,
    education: renderEducation,
    experience: renderExperience,
    projects: renderProjects,
    skills: renderSkills,
    certifications: renderCertifications,
    interests: renderInterests,
    additional_sections: renderAdditional,
  };

  const order = [];
  (profile.section_order || []).forEach((k) => {
    if (sectionMap[k] && !order.includes(k)) order.push(k);
  });
  Object.keys(sectionMap).forEach((k) => {
    if (!order.includes(k)) order.push(k);
  });

  return `
    <h2 class="resume-name">${escapeHtml(profile.full_name || "Your Name")}</h2>
    ${profile.headline ? `<p class="resume-headline">${escapeHtml(profile.headline)}</p>` : ""}
    ${contacts ? `<p class="resume-contact">${contacts}</p>` : ""}
    ${order.map((k) => sectionMap[k]()).join("")}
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
  [els.hobbies, "hobbies"],
  [els.interests, "interests"],
].filter(([el]) => Boolean(el)).forEach(([el, key]) => {
  el.addEventListener("input", () => {
    state[key] = el.value;
    if (key === "skills") {
      state.skill_categories = {};
      if (els.skillCategoriesPreview) els.skillCategoriesPreview.textContent = "";
    }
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
  } else if (btn.classList.contains("remove-cert")) {
    state.certifications.splice(idx, 1);
    renderRepeaters();
    persistDraft();
    renderPreview();
  } else if (btn.classList.contains("remove-add")) {
    state.additional_sections.splice(idx, 1);
    renderRepeaters();
    persistDraft();
    renderPreview();
  }
});

els.addExpBtn.addEventListener("click", () => {
  if (state.experience.length >= 15) return;
  state.experience.push({ role: "", company: "", location: "", duration: "", bulletsText: "" });
  renderRepeaters();
  persistDraft();
});

els.addProjBtn.addEventListener("click", () => {
  if (state.projects.length >= 15) return;
  state.projects.push({ name: "", tech: "", year: "", type: "", learning_outcomes: "", links: "", bulletsText: "" });
  renderRepeaters();
  persistDraft();
});

els.addEduBtn.addEventListener("click", () => {
  if (state.education.length >= 8) return;
  state.education.push({ degree: "", institution: "", year: "", details: "" });
  renderRepeaters();
  persistDraft();
});

els.addCertBtn?.addEventListener("click", () => {
  if (state.certifications.length >= 20) return;
  state.certifications.push({ name: "", issuer: "", date: "", credential_id: "" });
  renderRepeaters();
  persistDraft();
});

els.addAdditionalBtn?.addEventListener("click", () => {
  if (state.additional_sections.length >= 15) return;
  state.additional_sections.push({ heading: "", contentText: "" });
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

function applyImportedResume(payload) {
  const contact = payload.contact || {};
  const importedLinks = [
    contact.linkedin,
    contact.github,
    ...(Array.isArray(contact.links) ? contact.links : []),
  ]
    .filter(Boolean)
    .filter((v, idx, arr) => arr.indexOf(v) === idx);

  const eduList = Array.isArray(payload.education) && payload.education.length
    ? payload.education.map((edu) => ({
        degree: edu.degree || "",
        institution: edu.institution || "",
        year: [edu.start, edu.end].filter(Boolean).join(" - "),
        details: edu.score || "",
      }))
    : defaultState().education;

  const expList = Array.isArray(payload.experience) && payload.experience.length
    ? payload.experience.map((exp) => ({
        role: exp.role || "",
        company: exp.company || "",
        location: exp.location || "",
        duration: [exp.start, exp.end].filter(Boolean).join(" - "),
        bulletsText: Array.isArray(exp.bullets) ? exp.bullets.join("\n") : "",
      }))
    : defaultState().experience;

  const projList = Array.isArray(payload.projects) && payload.projects.length
    ? payload.projects.map((proj) => ({
        name: proj.title || "",
        tech: "",
        year: proj.year || "",
        type: proj.type || "",
        learning_outcomes: Array.isArray(proj.learning_outcomes) ? proj.learning_outcomes.join(", ") : "",
        links: Array.isArray(proj.links) ? proj.links.join(", ") : "",
        bulletsText: Array.isArray(proj.bullets) ? proj.bullets.join("\n") : "",
      }))
    : defaultState().projects;

  const skillsObj = payload.skills || {};
  const flatSkills = Array.isArray(skillsObj.all) ? skillsObj.all : [];
  const skillCats = skillsObj.categories && typeof skillsObj.categories === "object" ? skillsObj.categories : {};
  const interestsObj = payload.interests || {};

  state = {
    ...defaultState(),
    template: state.template,
    full_name: payload.name || "",
    email: contact.email || "",
    phone: contact.phone || "",
    location: contact.location || "",
    links: importedLinks.join(", "),
    summary: payload.summary || "",
    skills: flatSkills.join(", "),
    skill_categories: skillCats,
    experience: expList,
    projects: projList,
    education: eduList,
    certifications: Array.isArray(payload.certifications) ? payload.certifications : [],
    hobbies: Array.isArray(interestsObj.hobbies) ? interestsObj.hobbies.join(", ") : "",
    interests: Array.isArray(interestsObj.interests) ? interestsObj.interests.join(", ") : "",
    additional_sections: Array.isArray(payload.additional_sections)
      ? payload.additional_sections.map((sec) => ({
          heading: sec.heading || "",
          contentText: Array.isArray(sec.content) ? sec.content.join("\n") : "",
        }))
      : [],
    section_order: Array.isArray(payload.section_order) ? payload.section_order : [],
    tailoredResult: null,
    useTailored: false,
  };

  hydrateBuilderInputs();
  persistDraft();
}

els.importBtn.addEventListener("click", async () => {
  const file = els.importFile.files?.[0];
  if (!file) {
    els.importFeedback.textContent = "Select a .docx, .pdf, or .txt file first.";
    return;
  }
  els.importBtn.disabled = true;
  els.importFeedback.textContent = "Extracting all sections...";
  try {
    const formData = new FormData();
    formData.append("resume", file);
    const response = await fetch(`${API_BASE_URL}/api/parse`, {
      method: "POST",
      headers: { "X-Client-Id": CLIENT_ID },
      body: formData,
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      els.importFeedback.textContent = formatApiError(payload, "Could not import resume.");
      return;
    }
    applyImportedResume(payload);
    const metaNote = payload.cache_hit ? " (cached)" : payload.fallback_used ? " (deterministic fallback)" : ` (${payload.ai_provider || "AI"})`;
    els.importFeedback.textContent = `Imported all sections faithfully into Step 1 and the Live Preview${metaNote}.`;
  } catch {
    els.importFeedback.textContent = "Network error while reading file.";
  } finally {
    els.importBtn.disabled = false;
  }
});

els.importTextBtn?.addEventListener("click", async () => {
  const rawText = els.pasteResumeText?.value?.trim() || "";
  if (rawText.length < 20) {
    els.importFeedback.textContent = "Paste at least 20 characters of resume text.";
    return;
  }
  els.importTextBtn.disabled = true;
  els.importFeedback.textContent = "Parsing pasted resume...";
  try {
    const response = await fetch(`${API_BASE_URL}/api/parse`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Client-Id": CLIENT_ID,
      },
      body: JSON.stringify({ raw_text: rawText }),
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      els.importFeedback.textContent = formatApiError(payload, "Could not parse pasted text.");
      return;
    }
    applyImportedResume(payload);
    const metaNote = payload.cache_hit ? " (cached)" : payload.fallback_used ? " (deterministic fallback)" : ` (${payload.ai_provider || "AI"})`;
    els.importFeedback.textContent = `Imported all sections from pasted text into Step 1 and the Live Preview${metaNote}.`;
  } catch {
    els.importFeedback.textContent = "Network error while parsing text.";
  } finally {
    els.importTextBtn.disabled = false;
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
  if (!state.improveResult) {
    state.useTailored = false;
  }
  goToStep(3);
});
els.step3Prev.addEventListener("click", () => goToStep(2));
els.step3Next.addEventListener("click", () => goToStep(4));
els.step4Prev.addEventListener("click", () => goToStep(3));
els.step4Edit.addEventListener("click", () => goToStep(1));

function buildStructuredResumeRequest() {
  const payload = buildProfilePayload({ useTailoredCopy: false });
  return {
    name: payload.full_name,
    contact: {
      phone: payload.phone,
      email: payload.email,
      linkedin: payload.links.find((l) => l.toLowerCase().includes("linkedin.com")) || "",
      github: payload.links.find((l) => l.toLowerCase().includes("github.com")) || "",
      location: payload.location,
      portfolio: payload.links.find((l) => !l.toLowerCase().includes("linkedin.com") && !l.toLowerCase().includes("github.com")) || "",
      links: payload.links,
    },
    summary: payload.summary,
    education: payload.education.map((e) => {
      const parts = String(e.year || "").split(/\s*[-–—]\s*/);
      return {
        institution: e.institution,
        degree: e.degree,
        start: parts.length > 1 ? parts[0].trim() : "",
        end: parts.length > 1 ? parts[1].trim() : (e.year || "").trim(),
        score: e.details || "",
      };
    }),
    experience: payload.experience.map((exp) => {
      const parts = String(exp.duration || "").split(/\s*[-–—]\s*/);
      return {
        company: exp.company,
        role: exp.role,
        location: exp.location || "",
        start: parts[0]?.trim() || "",
        end: parts[1]?.trim() || "",
        bullets: exp.bullets || [],
      };
    }),
    projects: payload.projects.map((p) => ({
      title: p.name,
      year: p.year || "",
      type: p.type || "",
      bullets: p.bullets || [],
      learning_outcomes: p.learning_outcomes?.length ? p.learning_outcomes : (p.tech ? [p.tech] : []),
      links: p.links || [],
    })),
    skills: {
      categories: payload.skill_categories || {},
      all: payload.skills || [],
    },
    certifications: payload.certifications || [],
    interests: {
      hobbies: payload.hobbies || [],
      interests: payload.interests || [],
    },
    additional_sections: payload.additional_sections || [],
  };
}

els.tailorBtn.addEventListener("click", async () => {
  if (!validateDetailsStep()) {
    goToStep(1);
    return;
  }
  const jd = state.job_description.trim();
  els.builderJdError.textContent = "";
  showAlert("");
  els.tailorBtn.disabled = true;
  els.tailorBtn.textContent = "Improving with AI...";

  try {
    const response = await fetch(`${API_BASE_URL}/api/improve`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Client-Id": CLIENT_ID,
      },
      body: JSON.stringify({
        resume: buildStructuredResumeRequest(),
        job_description: jd,
      }),
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      showAlert(formatApiError(payload, "Unable to improve resume right now. Please try again."));
      return;
    }
    state.improveResult = payload;
    state.acceptedChanges = {};
    (payload.changes || []).forEach((ch) => {
      state.acceptedChanges[ch.id] = true;
    });
    state.useTailored = true;
    persistDraft();
    renderTailorInsights();
    renderPreview();
  } catch {
    showAlert("Network error while contacting AI service.");
  } finally {
    els.tailorBtn.disabled = false;
    els.tailorBtn.textContent = "Improve & Tailor with AI";
  }
});

els.changesDiffList?.addEventListener("click", (event) => {
  const btn = event.target.closest("button[data-diff-id]");
  if (!btn) return;
  const id = btn.dataset.diffId;
  state.acceptedChanges[id] = btn.dataset.diffAction === "accept";
  state.useTailored = true;
  persistDraft();
  renderTailorInsights();
  renderPreview();
});

els.acceptAllBtn?.addEventListener("click", () => {
  if (!state.improveResult?.changes) return;
  state.improveResult.changes.forEach((ch) => {
    state.acceptedChanges[ch.id] = true;
  });
  state.useTailored = true;
  persistDraft();
  renderTailorInsights();
  renderPreview();
});

els.rejectAllBtn?.addEventListener("click", () => {
  if (!state.improveResult?.changes) return;
  state.improveResult.changes.forEach((ch) => {
    state.acceptedChanges[ch.id] = false;
  });
  persistDraft();
  renderTailorInsights();
  renderPreview();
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

async function exportResumeFile(endpoint, extension, btnEl, defaultLabel) {
  if (!validateDetailsStep()) {
    goToStep(1);
    return;
  }
  btnEl.disabled = true;
  btnEl.textContent = `Generating ${extension.toUpperCase()}...`;
  els.downloadStatus.textContent = "";

  try {
    const response = await fetch(`${API_BASE_URL}${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildProfilePayload({ useTailoredCopy: true })),
    });
    if (!response.ok) {
      const err = await safeParseJson(response);
      els.downloadStatus.textContent = formatApiError(err, `Could not generate ${extension.toUpperCase()}.`);
      return;
    }
    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    const slug = (state.full_name || "resume").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "resume";
    link.href = url;
    link.download = `${slug}-resume.${extension}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
    els.downloadStatus.textContent = `ATS-ready ${extension.toUpperCase()} downloaded.`;
  } catch {
    els.downloadStatus.textContent = `Network error while exporting ${extension.toUpperCase()}.`;
  } finally {
    btnEl.disabled = false;
    btnEl.textContent = defaultLabel;
  }
}

els.downloadPdfBtn.addEventListener("click", () =>
  exportResumeFile("/api/export-pdf", "pdf", els.downloadPdfBtn, "Download ATS PDF")
);

els.downloadDocxBtn?.addEventListener("click", () =>
  exportResumeFile("/api/export-docx", "docx", els.downloadDocxBtn, "Download ATS DOCX")
);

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
      const msg = formatApiError(payload, "Analysis failed.");
      els.analyzerError.textContent = msg;
      els.result.innerHTML = `<p class="muted">${escapeHtml(msg)}</p>`;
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
