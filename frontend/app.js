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

const ATS_SECTION_ORDER = [
  "summary",
  "skills",
  "experience",
  "projects",
  "education",
  "certifications",
  "interests",
  "additional_sections",
];

function repairLeakedHeaderSection(st) {
  if ((st.full_name || "").trim() || !Array.isArray(st.additional_sections) || !st.additional_sections.length) {
    return st;
  }
  const idx = st.additional_sections.findIndex((sec) => {
    const body = String(sec.contentText || "");
    return /@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/.test(body) || /(?:linkedin\.com|github\.com)/i.test(body);
  });
  if (idx === -1) return st;

  const leaked = st.additional_sections[idx];
  const heading = (leaked.heading || "").trim();
  const lines = String(leaked.contentText || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  let nextName = heading && heading.toLowerCase() !== "additional details" ? heading : "";
  let nextHeadline = st.headline || "";
  let nextEmail = st.email || "";
  let nextPhone = st.phone || "";
  const locParts = [];
  const linkParts = (st.links || "").split(",").map((s) => s.trim()).filter(Boolean);

  lines.forEach((line) => {
    line.split("|").map((s) => s.trim()).filter(Boolean).forEach((seg) => {
      const emailMatch = seg.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/);
      if (emailMatch) {
        if (!nextEmail) nextEmail = emailMatch[0];
        return;
      }
      if (/^(?:https?:\/\/|www\.)|(?:linkedin\.com|github\.com|\.vercel\.app|\.netlify\.app|\.github\.io)/i.test(seg)) {
        if (!linkParts.includes(seg)) linkParts.push(seg);
        return;
      }
      const digits = seg.replace(/\D/g, "");
      if (digits.length >= 8 && digits.length <= 15 && (seg.match(/[A-Za-z]/g) || []).length <= 3) {
        if (!nextPhone) nextPhone = seg;
        return;
      }
      if (!nextName && seg.split(/\s+/).length <= 5 && !/\d/.test(seg)) {
        nextName = seg;
      } else if (/(?:developer|engineer|undergraduate|student|intern|analyst|architect|designer)/i.test(seg)) {
        nextHeadline = nextHeadline ? `${nextHeadline} | ${seg}` : seg;
      } else {
        locParts.push(seg);
      }
    });
  });

  if (!nextName && !nextEmail) return st;
  const remaining = st.additional_sections.filter((_, i) => i !== idx);
  return {
    ...st,
    full_name: nextName,
    headline: nextHeadline,
    email: nextEmail,
    phone: nextPhone,
    location: st.location || locParts.join(", "),
    links: linkParts.join(", "),
    additional_sections: remaining,
  };
}

function normalizeLoadedState(raw) {
  const base = defaultState();
  const parsed = raw && typeof raw === "object" ? raw : {};
  return repairLeakedHeaderSection({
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
  });
}

let versionsStore = window.ResumeVersions
  ? window.ResumeVersions.loadVersionsStore(defaultState)
  : { activeId: "default", versions: [{ id: "default", name: "Main Resume", updatedAt: "", data: defaultState() }] };

function getActiveVersionRecord() {
  return versionsStore.versions.find((v) => v.id === versionsStore.activeId) || versionsStore.versions[0];
}

let state = normalizeLoadedState(getActiveVersionRecord()?.data);
let isApiOnline = null;
let dupUndoSnapshot = null;
let lastDupReport = { totalCount: 0, exactCount: 0, nearCount: 0, summaryText: "No duplicates found." };

const els = {
  autosaveStatus: document.querySelector("#autosave-status"),
  apiStatus: document.querySelector("#status"),
  apiRetryBtn: document.querySelector("#api-retry-btn"),
  themeToggle: document.querySelector("#theme-toggle"),
  menuToggle: document.querySelector("#menu-toggle"),
  mobileMenu: document.querySelector("#mobile-menu"),
  navBuilder: document.querySelector("#nav-builder"),
  navAnalyzer: document.querySelector("#nav-analyzer"),
  navLinks: document.querySelectorAll("[data-nav-mode]"),
  ctaStartBuilder: document.querySelector("#cta-start-builder"),
  hideHeroBtn: document.querySelector("#hide-hero-btn"),
  showHeroBtn: document.querySelector("#show-hero-btn"),
  heroRestoreBar: document.querySelector("#hero-restore-bar"),
  heroThumbs: document.querySelectorAll("[data-hero-template]"),
  stagePills: document.querySelectorAll("[data-stage-template]"),
  builderHero: document.querySelector("#builder-hero"),
  builderPanel: document.querySelector("#builder-panel"),
  analyzerPanel: document.querySelector("#analyzer-panel"),
  siteFooter: document.querySelector("#site-footer"),
  builderAlert: document.querySelector("#builder-alert"),
  progressFill: document.querySelector("#progress-fill"),
  studioLayout: document.querySelector("#studio-layout"),
  sidePreviewCard: document.querySelector("#side-preview-card"),
  sideResumePreview: document.querySelector("#side-resume-preview"),
  mobilePreviewToggle: document.querySelector("#mobile-preview-toggle"),
  mobilePagePill: document.querySelector("#mobile-page-pill"),
  quickPreviewBtn: document.querySelector("#quick-preview-btn"),
  stepButtons: document.querySelectorAll(".step-btn"),
  stepPanes: {
    1: document.querySelector("#step-1"),
    2: document.querySelector("#step-2"),
    3: document.querySelector("#step-3"),
    4: document.querySelector("#step-4"),
  },
  versionSelect: document.querySelector("#version-select"),
  versionNewBtn: document.querySelector("#version-new-btn"),
  versionRenameBtn: document.querySelector("#version-rename-btn"),
  versionDupBtn: document.querySelector("#version-dup-btn"),
  versionDelBtn: document.querySelector("#version-del-btn"),
  loadSampleBtn: document.querySelector("#load-sample-btn"),
  resetDraftBtn: document.querySelector("#reset-draft-btn"),
  focusManualBtn: document.querySelector("#focus-manual-btn"),
  sectionProgressBadge: document.querySelector("#section-progress-badge"),
  pageEstimateBadge: document.querySelector("#page-estimate-badge"),
  step3PageBadge: document.querySelector("#step3-page-badge"),
  applyAtsBtn: document.querySelector("#apply-ats-btn"),
  scanDuplicatesBtn: document.querySelector("#scan-duplicates-btn"),
  undoDuplicatesBtn: document.querySelector("#undo-duplicates-btn"),
  duplicateNotice: document.querySelector("#duplicate-notice"),
  toggleDupReviewBtn: document.querySelector("#toggle-dup-review-btn"),
  duplicateReviewPanel: document.querySelector("#duplicate-review-panel"),
  step1Warnings: document.querySelector("#step1-warnings"),
  step4Warnings: document.querySelector("#step4-warnings"),
  atsChecklistStep3: document.querySelector("#ats-checklist-step3"),
  atsChecklistStep4: document.querySelector("#ats-checklist-step4"),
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
  phoneError: document.querySelector("#phone-error"),
  location: document.querySelector("#location"),
  links: document.querySelector("#links"),
  summary: document.querySelector("#summary"),
  summaryCount: document.querySelector("#summary-count"),
  summaryWarning: document.querySelector("#summary-warning"),
  skills: document.querySelector("#skills"),
  skillCategoriesPreview: document.querySelector("#skill-categories-preview"),
  reorderableSections: document.querySelector("#reorderable-sections"),
  countExperience: document.querySelector("#count-experience"),
  countProjects: document.querySelector("#count-projects"),
  countEducation: document.querySelector("#count-education"),
  countCertifications: document.querySelector("#count-certifications"),
  countAdditional: document.querySelector("#count-additional"),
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
  clCompany: document.querySelector("#cl-company"),
  clRole: document.querySelector("#cl-role"),
  clTone: document.querySelector("#cl-tone"),
  generateClBtn: document.querySelector("#generate-cl-btn"),
  copyClBtn: document.querySelector("#copy-cl-btn"),
  downloadClBtn: document.querySelector("#download-cl-btn"),
  clStatus: document.querySelector("#cl-status"),
  clOutputWrap: document.querySelector("#cl-output-wrap"),
  clOutput: document.querySelector("#cl-output"),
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
  downloadTxtBtn: document.querySelector("#download-txt-btn"),
  printPdfBtn: document.querySelector("#print-pdf-btn"),
  downloadStatus: document.querySelector("#download-status"),
  step4Prev: document.querySelector("#step-4-prev"),
  step4Edit: document.querySelector("#step-4-edit"),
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
  const active = getActiveVersionRecord();
  if (active) {
    active.data = state;
    active.updatedAt = new Date().toISOString();
  }
  const ok = window.ResumeVersions
    ? window.ResumeVersions.saveVersionsStore(versionsStore)
    : false;
  if (els.autosaveStatus) {
    els.autosaveStatus.textContent = ok ? "Draft saved" : "Storage unavailable";
  }
}

function renderVersionSelect() {
  if (!els.versionSelect) return;
  els.versionSelect.innerHTML = versionsStore.versions
    .map(
      (v) =>
        `<option value="${escapeHtml(v.id)}" ${v.id === versionsStore.activeId ? "selected" : ""}>${escapeHtml(v.name)}</option>`
    )
    .join("");
  if (els.versionDelBtn) {
    els.versionDelBtn.disabled = versionsStore.versions.length <= 1;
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

function setHeroCollapsed(collapsed) {
  els.builderHero?.classList.toggle("hidden", collapsed);
  els.heroRestoreBar?.classList.toggle("hidden", !collapsed);
  try {
    window.localStorage.setItem("gd_hero_hidden", collapsed ? "1" : "0");
  } catch {
    // ignore storage errors
  }
}

function switchMode(mode) {
  const isBuilder = mode === "builder";
  const heroHidden = window.localStorage?.getItem("gd_hero_hidden") === "1";
  els.builderHero?.classList.toggle("hidden", !isBuilder || heroHidden);
  els.heroRestoreBar?.classList.toggle("hidden", !isBuilder || !heroHidden);
  els.builderPanel.classList.toggle("hidden", !isBuilder);
  els.analyzerPanel.classList.toggle("hidden", isBuilder);
  els.siteFooter?.classList.toggle("hidden", !isBuilder);
  els.navBuilder?.classList.toggle("is-active", isBuilder);
  els.navAnalyzer?.classList.toggle("is-active", !isBuilder);
  els.navBuilder?.setAttribute("aria-pressed", String(isBuilder));
  els.navAnalyzer?.setAttribute("aria-pressed", String(!isBuilder));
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

function collectValidationWarnings() {
  const warnings = [];
  const email = state.email.trim();
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    warnings.push("Email format looks invalid.");
  }
  const phone = state.phone.trim();
  const phoneDigits = phone.replace(/\D/g, "");
  if (phone && (phoneDigits.length < 7 || phoneDigits.length > 15)) {
    warnings.push("Phone number should contain 7–15 digits.");
  }
  if (state.summary.trim().length > 500) {
    warnings.push("Summary is over 500 characters; consider shortening to 2–3 lines.");
  }
  const missingBullets = (state.experience || []).filter(
    (e) => (e.role.trim() || e.company.trim()) && !splitLines(e.bulletsText).length
  );
  if (missingBullets.length) {
    warnings.push(`${missingBullets.length} experience entr${missingBullets.length > 1 ? "ies lack" : "y lacks"} bullet descriptions.`);
  }
  return warnings;
}

function updateValidationAndMetrics(profile) {
  const email = state.email.trim();
  const emailInvalid = Boolean(email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email));
  if (els.emailError) {
    els.emailError.textContent = emailInvalid ? "Enter a valid email address." : "";
  }

  const phone = state.phone.trim();
  const phoneDigits = phone.replace(/\D/g, "");
  const phoneInvalid = Boolean(phone && (phoneDigits.length < 7 || phoneDigits.length > 15));
  if (els.phoneError) {
    els.phoneError.textContent = phoneInvalid ? "Enter 7–15 phone digits." : "";
  }

  const sumLen = state.summary.trim().length;
  if (els.summaryCount) {
    els.summaryCount.textContent = `${sumLen} / 500 recommended`;
  }
  if (els.summaryWarning) {
    els.summaryWarning.textContent = sumLen > 500 ? "Summary is long; keep under 500 characters for best scannability." : "";
  }

  const completed = [
    Boolean(state.full_name.trim() && (state.email.trim() || state.phone.trim())),
    Boolean(state.summary.trim()),
    Boolean(state.skills.trim() || Object.keys(state.skill_categories || {}).length),
    Boolean((state.experience || []).some((e) => e.role.trim() || e.company.trim() || splitLines(e.bulletsText).length)),
    Boolean((state.projects || []).some((p) => p.name.trim())),
    Boolean((state.education || []).some((ed) => ed.degree.trim() || ed.institution.trim())),
    Boolean((state.certifications || []).some((c) => c.name.trim())),
  ].filter(Boolean).length;
  if (els.sectionProgressBadge) {
    els.sectionProgressBadge.textContent = `${completed} of 7 sections complete`;
  }

  const pageEst = window.ResumeVersions
    ? window.ResumeVersions.estimateResumePages(profile)
    : { pages: 1, level: "ok", message: "~1 page" };

  [els.pageEstimateBadge, els.step3PageBadge, els.mobilePagePill].forEach((badge) => {
    if (!badge) return;
    badge.textContent = pageEst.pages > 1.05 ? `~${pageEst.pages} pages` : "~1 page";
    badge.title = pageEst.message;
  });

  const warnings = collectValidationWarnings();
  if (pageEst.level !== "ok") {
    warnings.push(pageEst.message);
  }
  [els.step1Warnings, els.step4Warnings].forEach((banner) => {
    if (!banner) return;
    if (!warnings.length) {
      banner.innerHTML = "";
      banner.classList.add("hidden");
      return;
    }
    banner.innerHTML = `<strong>Warnings (won't block download):</strong><ul>${warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul>`;
    banner.classList.remove("hidden");
  });

  if (window.ResumeDuplicates) {
    lastDupReport = window.ResumeDuplicates.findResumeDuplicates(state);
    if (els.duplicateNotice) {
      els.duplicateNotice.textContent = lastDupReport.summaryText;
    }
    if (els.toggleDupReviewBtn) {
      els.toggleDupReviewBtn.classList.toggle("hidden", lastDupReport.totalCount === 0);
    }
    if (lastDupReport.totalCount === 0 && els.duplicateReviewPanel) {
      els.duplicateReviewPanel.classList.add("hidden");
    }
  }

  if (window.ResumeVersions) {
    const checks = window.ResumeVersions.evaluateAtsChecklist(profile, pageEst, lastDupReport);
    const checklistHtml = `
      <strong>ATS Readiness Checklist</strong>
      <ul class="ats-checklist-items">
        ${checks
          .map(
            (item) =>
              `<li><span aria-hidden="true">${item.passed ? "✅" : "⚠️"}</span><span>${escapeHtml(item.label)}</span></li>`
          )
          .join("")}
      </ul>
    `;
    if (els.atsChecklistStep3) els.atsChecklistStep3.innerHTML = checklistHtml;
    if (els.atsChecklistStep4) els.atsChecklistStep4.innerHTML = checklistHtml;
  }
}

function validateDetailsStep() {
  let valid = true;
  els.fullNameError.textContent = "";

  if (!state.full_name.trim()) {
    els.fullNameError.textContent = "Please enter your full name.";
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

  updateValidationAndMetrics(profile);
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

function renderBulletReorderList(group, entryIndex, bulletsText) {
  const bullets = splitLines(bulletsText);
  if (bullets.length < 2) return "";
  return `
    <div class="bullet-reorder-list" aria-label="Reorder bullet points">
      ${bullets
        .map(
          (b, bIdx) => `
          <div class="bullet-reorder-item" draggable="true" data-bullet-group="${group}" data-entry-index="${entryIndex}" data-bullet-index="${bIdx}">
            <span class="drag-handle" aria-hidden="true">⋮⋮</span>
            <span class="bullet-reorder-text" title="${escapeHtml(b)}">${escapeHtml(b)}</span>
            <button type="button" class="btn btn-ghost btn-sm move-bullet-up" data-bullet-group="${group}" data-entry-index="${entryIndex}" data-bullet-index="${bIdx}" aria-label="Move bullet ${bIdx + 1} up" ${bIdx === 0 ? "disabled" : ""}>↑</button>
            <button type="button" class="btn btn-ghost btn-sm move-bullet-down" data-bullet-group="${group}" data-entry-index="${entryIndex}" data-bullet-index="${bIdx}" aria-label="Move bullet ${bIdx + 1} down" ${bIdx === bullets.length - 1 ? "disabled" : ""}>↓</button>
          </div>`
        )
        .join("")}
    </div>
  `;
}

function renderRepeaters() {
  if (els.countExperience) els.countExperience.textContent = String((state.experience || []).filter((e) => e.role.trim() || e.company.trim() || splitLines(e.bulletsText).length).length);
  if (els.countProjects) els.countProjects.textContent = String((state.projects || []).filter((p) => p.name.trim()).length);
  if (els.countEducation) els.countEducation.textContent = String((state.education || []).filter((ed) => ed.degree.trim() || ed.institution.trim()).length);
  if (els.countCertifications) els.countCertifications.textContent = String((state.certifications || []).filter((c) => c.name.trim()).length);
  if (els.countAdditional) els.countAdditional.textContent = String((state.additional_sections || []).filter((a) => a.heading.trim() || splitLines(a.contentText).length).length);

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
          <textarea id="exp-bullets-${idx}" rows="3" data-group="experience" data-index="${idx}" data-field="bulletsText" placeholder="Built 6 FastAPI endpoints for search, cutting query latency by 38%">${escapeHtml(item.bulletsText)}</textarea>
          ${renderBulletReorderList("experience", idx, item.bulletsText)}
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
          <textarea id="proj-bullets-${idx}" rows="3" data-group="projects" data-index="${idx}" data-field="bulletsText" placeholder="Implemented JWT auth and chunked PDF uploads up to 100 MB">${escapeHtml(item.bulletsText)}</textarea>
          ${renderBulletReorderList("projects", idx, item.bulletsText)}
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
  renderVersionSelect();
  applySectionOrderToDom();
  renderRepeaters();
  renderTailorInsights();
  updateTemplateButtons();
  renderPreview();
}

function renderTailorInsights() {
  const imp = state.improveResult;
  if (els.step2Skip) {
    els.step2Skip.textContent = imp ? "Continue →" : "Skip AI";
  }
  if (imp) {
    const conflicts = [...(imp.conflicts || [])];
    (imp.validation_warnings || []).forEach((w) =>
      conflicts.push({ type: "validation", message: w, verbs: [] })
    );
    if (conflicts.length) {
      els.improveConflicts.innerHTML = `
        <strong>Fact-Check Warnings (${conflicts.length})</strong>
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
        <strong>Job Match: ${escapeHtml(ats.score ?? 0)}%</strong>
        <span class="field-hint">${escapeHtml(imp.ai_provider)}${imp.cache_hit ? " (cached)" : ""}${imp.fallback_used ? " (fallback)" : ""}</span>
      </div>
      <p class="field-hint">Matched keywords:</p>
      <div class="chip-row">${matchedChips || '<span class="field-hint">None</span>'}</div>
      ${
        gapChips
          ? `<p class="field-hint">Missing keywords (only add if you truly have that skill):</p><div class="chip-row">${gapChips}</div>`
          : ""
      }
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
      els.changesDiffList.innerHTML = `<p class="muted">No rewrites needed.</p>`;
      els.diffReviewPanel.classList.remove("hidden");
    }

    els.tailorToggleWrap.classList.remove("hidden");
    els.toggleTailoredBtn.textContent = state.useTailored
      ? "Use Original"
      : "Use Tailored";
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
      <strong>Estimated Fit: ${escapeHtml(data.match_score)}%</strong>
      <span class="field-hint">${escapeHtml(data.ai_provider)}</span>
    </div>
    <p class="field-hint">Matched keywords:</p>
    <div class="chip-row">${matchedChips || '<span class="field-hint">None</span>'}</div>
    <p class="field-hint">Missing keywords (not added):</p>
    <div class="chip-row">${gapChips || '<span class="field-hint">None</span>'}</div>
    ${notes ? `<ul class="clean-list">${notes}</ul>` : ""}
  `;
  els.tailorInsights.classList.remove("hidden");
  els.tailorToggleWrap.classList.remove("hidden");
  els.toggleTailoredBtn.textContent = state.useTailored
    ? "Use Original"
    : "Use Tailored";
}

function updateTemplateButtons() {
  els.templateCards.forEach((btn) => {
    const active = btn.dataset.template === state.template;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  els.heroThumbs?.forEach((btn) => {
    const active = btn.dataset.heroTemplate === state.template;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  els.stagePills?.forEach((btn) => {
    const active = btn.dataset.stageTemplate === state.template;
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
  const contacts = contactTokens.join(" | ");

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
                <span>${escapeHtml(exp.role)}${exp.company ? ` — ${escapeHtml(exp.company)}` : ""}</span>
                <span>${escapeHtml(exp.duration)}</span>
              </div>
              ${
                exp.location
                  ? `<p class="muted" style="margin: 0 0 4px;">${escapeHtml(exp.location)}</p>`
                  : ""
              }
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
        ${catEntries
          .map(
            ([cat, vals]) =>
              `<p class="resume-skill-line"><strong>${escapeHtml(cat)}:</strong> ${escapeHtml(vals.join(", "))}</p>`
          )
          .join("")}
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
  ATS_SECTION_ORDER.forEach((k) => {
    if (sectionMap[k] && !order.includes(k)) order.push(k);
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
  updateValidationAndMetrics(profile);
}

// Theme & Navigation listeners
initTheme();
els.themeToggle?.addEventListener("click", toggleTheme);
els.menuToggle?.addEventListener("click", () => {
  const expanded = els.menuToggle.getAttribute("aria-expanded") === "true";
  els.menuToggle.setAttribute("aria-expanded", String(!expanded));
  els.mobileMenu?.classList.toggle("hidden", expanded);
});
els.navLinks.forEach((btn) => {
  btn.addEventListener("click", () => switchMode(btn.dataset.navMode));
});

function applySectionOrderToDom() {
  if (!els.reorderableSections) return;
  const children = Array.from(els.reorderableSections.querySelectorAll("details[data-sec-key]"));
  const defaultOrder = children.map((el) => el.dataset.secKey);
  const effective = [];
  (state.section_order || []).forEach((k) => {
    if (defaultOrder.includes(k) && !effective.includes(k)) effective.push(k);
  });
  defaultOrder.forEach((k) => {
    if (!effective.includes(k)) effective.push(k);
  });
  effective.forEach((key) => {
    const node = children.find((el) => el.dataset.secKey === key);
    if (node) els.reorderableSections.appendChild(node);
  });
}

function moveSectionOrder(key, direction) {
  const container = els.reorderableSections;
  if (!container) return;
  const order = Array.from(container.querySelectorAll("details[data-sec-key]")).map((el) => el.dataset.secKey);
  const idx = order.indexOf(key);
  if (idx === -1) return;
  const targetIdx = idx + direction;
  if (targetIdx < 0 || targetIdx >= order.length) return;
  [order[idx], order[targetIdx]] = [order[targetIdx], order[idx]];
  state.section_order = ["summary", ...order];
  applySectionOrderToDom();
  persistDraft();
  renderPreview();
}

function moveBulletItem(group, entryIndex, bulletIndex, targetIndex) {
  const entry = state[group]?.[entryIndex];
  if (!entry) return;
  const bullets = splitLines(entry.bulletsText);
  if (bulletIndex < 0 || bulletIndex >= bullets.length || targetIndex < 0 || targetIndex >= bullets.length) return;
  const [moved] = bullets.splice(bulletIndex, 1);
  bullets.splice(targetIndex, 0, moved);
  entry.bulletsText = bullets.join("\n");
  renderRepeaters();
  persistDraft();
  renderPreview();
}

let draggedSectionKey = null;
els.reorderableSections?.addEventListener("dragstart", (event) => {
  const secEl = event.target.closest("details[data-sec-key]");
  if (!secEl || event.target.closest(".bullet-reorder-item")) return;
  draggedSectionKey = secEl.dataset.secKey;
  secEl.classList.add("is-dragging");
});
els.reorderableSections?.addEventListener("dragend", (event) => {
  const secEl = event.target.closest("details[data-sec-key]");
  secEl?.classList.remove("is-dragging");
  draggedSectionKey = null;
});
els.reorderableSections?.addEventListener("dragover", (event) => {
  if (!draggedSectionKey) return;
  event.preventDefault();
});
els.reorderableSections?.addEventListener("drop", (event) => {
  if (!draggedSectionKey) return;
  const targetEl = event.target.closest("details[data-sec-key]");
  if (!targetEl || targetEl.dataset.secKey === draggedSectionKey) return;
  event.preventDefault();
  const order = Array.from(els.reorderableSections.querySelectorAll("details[data-sec-key]")).map((el) => el.dataset.secKey);
  const fromIdx = order.indexOf(draggedSectionKey);
  const toIdx = order.indexOf(targetEl.dataset.secKey);
  if (fromIdx === -1 || toIdx === -1) return;
  const [moved] = order.splice(fromIdx, 1);
  order.splice(toIdx, 0, moved);
  state.section_order = ["summary", ...order];
  applySectionOrderToDom();
  persistDraft();
  renderPreview();
});

let draggedBullet = null;
document.addEventListener("dragstart", (event) => {
  const itemEl = event.target.closest(".bullet-reorder-item");
  if (!itemEl) return;
  event.stopPropagation();
  draggedBullet = {
    group: itemEl.dataset.bulletGroup,
    entryIndex: Number(itemEl.dataset.entryIndex),
    bulletIndex: Number(itemEl.dataset.bulletIndex),
  };
});
document.addEventListener("dragover", (event) => {
  if (!draggedBullet) return;
  if (event.target.closest(".bullet-reorder-item")) event.preventDefault();
});
document.addEventListener("drop", (event) => {
  if (!draggedBullet) return;
  const targetEl = event.target.closest(".bullet-reorder-item");
  if (!targetEl) return;
  event.preventDefault();
  const tGroup = targetEl.dataset.bulletGroup;
  const tEntry = Number(targetEl.dataset.entryIndex);
  const tBullet = Number(targetEl.dataset.bulletIndex);
  if (tGroup === draggedBullet.group && tEntry === draggedBullet.entryIndex) {
    moveBulletItem(tGroup, tEntry, draggedBullet.bulletIndex, tBullet);
  }
  draggedBullet = null;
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
    if (field === "bulletsText") {
      const card = target.closest(".entry-card");
      const existingList = card?.querySelector(".bullet-reorder-list");
      const newHtml = renderBulletReorderList(group, index, target.value);
      if (existingList && newHtml) {
        existingList.outerHTML = newHtml;
      } else if (existingList && !newHtml) {
        existingList.remove();
      } else if (!existingList && newHtml) {
        target.insertAdjacentHTML("afterend", newHtml);
      }
    }
  }
});

document.addEventListener("click", (event) => {
  const btn = event.target.closest("button");
  if (!btn) return;
  if (btn.classList.contains("move-sec-up")) {
    event.preventDefault();
    moveSectionOrder(btn.dataset.sec, -1);
    return;
  }
  if (btn.classList.contains("move-sec-down")) {
    event.preventDefault();
    moveSectionOrder(btn.dataset.sec, 1);
    return;
  }
  if (btn.classList.contains("move-bullet-up")) {
    const bIdx = Number(btn.dataset.bulletIndex);
    moveBulletItem(btn.dataset.bulletGroup, Number(btn.dataset.entryIndex), bIdx, bIdx - 1);
    return;
  }
  if (btn.classList.contains("move-bullet-down")) {
    const bIdx = Number(btn.dataset.bulletIndex);
    moveBulletItem(btn.dataset.bulletGroup, Number(btn.dataset.entryIndex), bIdx, bIdx + 1);
    return;
  }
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

function renderDuplicatePanel(openPanel = false) {
  if (!window.ResumeDuplicates || !els.duplicateReviewPanel) return;
  const report = window.ResumeDuplicates.findResumeDuplicates(state);
  lastDupReport = report;
  if (els.duplicateNotice) {
    els.duplicateNotice.textContent = report.summaryText;
  }
  els.toggleDupReviewBtn?.classList.toggle("hidden", report.totalCount === 0);

  if (report.totalCount === 0) {
    els.duplicateReviewPanel.innerHTML = `<p class="muted" style="margin:0;">No duplicates or repeated import lines found.</p>`;
    if (!openPanel) els.duplicateReviewPanel.classList.add("hidden");
    return;
  }

  const exactSkillText = report.skillDupes.map((d) => `${d.duplicate} (matches ${d.kept})`).join(", ");
  const exactOtherCount =
    (report.hobbyDupes?.length || 0) +
    (report.interestDupes?.length || 0) +
    (report.certDupes?.length || 0);
  const nearBulletCards = report.similarBullets
    .map(
      (pair) => `
      <div class="dup-pair-card" data-dup-id="${escapeHtml(pair.id)}">
        <div class="section-head" style="margin-bottom:4px;">
          <strong>Similar Bullet (${Math.round(pair.similarity * 100)}% match)</strong>
          <div class="toolbar-actions">
            <button type="button" class="btn btn-ghost btn-sm dup-keep-both" data-dup-id="${escapeHtml(pair.id)}">Keep both</button>
            <button type="button" class="btn btn-secondary btn-sm dup-remove-b" data-dup-id="${escapeHtml(pair.id)}">Remove second</button>
            <button type="button" class="btn btn-secondary btn-sm dup-remove-a" data-dup-id="${escapeHtml(pair.id)}">Remove first</button>
          </div>
        </div>
        <div class="dup-side-grid">
          <div class="diff-box"><span class="diff-box-label">${escapeHtml(pair.a.sourceLabel)}</span>${escapeHtml(pair.a.text)}</div>
          <div class="diff-box"><span class="diff-box-label">${escapeHtml(pair.b.sourceLabel)}</span>${escapeHtml(pair.b.text)}</div>
        </div>
      </div>`
    )
    .join("");

  const entryCards = report.entryDupes
    .map(
      (pair) => `
      <div class="dup-pair-card">
        <div class="section-head" style="margin-bottom:0;">
          <span><strong>Possible duplicate ${escapeHtml(pair.group)}:</strong> ${escapeHtml(pair.title)}</span>
          <div class="toolbar-actions">
            <button type="button" class="btn btn-ghost btn-sm dup-keep-entry" data-dup-id="${escapeHtml(pair.id)}">Keep both</button>
            <button type="button" class="btn btn-primary btn-sm dup-merge-entry" data-dup-id="${escapeHtml(pair.id)}">Merge entries</button>
          </div>
        </div>
      </div>`
    )
    .join("");

  els.duplicateReviewPanel.innerHTML = `
    <div class="section-head" style="margin-bottom:6px;">
      <strong>Review Duplicates (${escapeHtml(report.summaryText)})</strong>
      ${
        report.exactCount > 0
          ? `<button type="button" id="remove-all-exact-btn" class="btn btn-primary btn-sm">Remove all exact duplicates (${report.exactCount})</button>`
          : ""
      }
    </div>
    ${exactSkillText ? `<p class="field-hint" style="margin:0;">Exact/variant skill repeats: ${escapeHtml(exactSkillText)}</p>` : ""}
    ${exactOtherCount ? `<p class="field-hint" style="margin:0;">${exactOtherCount} exact repeated item(s) across hobbies, interests, or certifications.</p>` : ""}
    ${report.exactBullets.length ? `<p class="field-hint" style="margin:0;">${report.exactBullets.length} exact repeated bullet(s) found.</p>` : ""}
    ${report.importNoise.length ? `<p class="field-hint" style="margin:0;">${report.importNoise.length} repeated header/footer line(s) from import found.</p>` : ""}
    ${nearBulletCards}
    ${entryCards}
  `;

  if (openPanel) {
    els.duplicateReviewPanel.classList.remove("hidden");
  }
}

els.scanDuplicatesBtn?.addEventListener("click", () => {
  renderDuplicatePanel(true);
});

els.toggleDupReviewBtn?.addEventListener("click", () => {
  const isHidden = els.duplicateReviewPanel?.classList.contains("hidden");
  renderDuplicatePanel(isHidden);
  if (!isHidden) {
    els.duplicateReviewPanel?.classList.add("hidden");
  }
});

els.undoDuplicatesBtn?.addEventListener("click", () => {
  if (!dupUndoSnapshot) return;
  state = normalizeLoadedState(dupUndoSnapshot);
  dupUndoSnapshot = null;
  els.undoDuplicatesBtn.classList.add("hidden");
  hydrateBuilderInputs();
  persistDraft();
  renderDuplicatePanel(false);
  showAlert("Previous state restored (undo complete).", true);
});

els.duplicateReviewPanel?.addEventListener("click", (event) => {
  if (!window.ResumeDuplicates) return;
  const btn = event.target.closest("button");
  if (!btn) return;

  if (btn.id === "remove-all-exact-btn") {
    dupUndoSnapshot = JSON.parse(JSON.stringify(state));
    const { nextState, removedCount } = window.ResumeDuplicates.removeAllExactDuplicates(state);
    state = normalizeLoadedState(nextState);
    els.undoDuplicatesBtn?.classList.remove("hidden");
    hydrateBuilderInputs();
    persistDraft();
    renderDuplicatePanel(lastDupReport.nearCount > 0);
    showAlert(`Removed ${removedCount} exact duplicate item(s).`, true);
    return;
  }

  const dupId = btn.dataset.dupId;
  const report = window.ResumeDuplicates.findResumeDuplicates(state);
  if (btn.classList.contains("dup-keep-both") || btn.classList.contains("dup-keep-entry")) {
    btn.closest(".dup-pair-card")?.remove();
    return;
  }
  if (btn.classList.contains("dup-remove-a") || btn.classList.contains("dup-remove-b")) {
    const pair = report.similarBullets.find((p) => p.id === dupId);
    if (!pair) return;
    dupUndoSnapshot = JSON.parse(JSON.stringify(state));
    const target = btn.classList.contains("dup-remove-a") ? pair.a : pair.b;
    state = normalizeLoadedState(window.ResumeDuplicates.removeBulletAt(state, target));
    els.undoDuplicatesBtn?.classList.remove("hidden");
    hydrateBuilderInputs();
    persistDraft();
    renderDuplicatePanel(true);
    return;
  }
  if (btn.classList.contains("dup-merge-entry")) {
    const pair = report.entryDupes.find((p) => p.id === dupId);
    if (!pair) return;
    dupUndoSnapshot = JSON.parse(JSON.stringify(state));
    state = normalizeLoadedState(window.ResumeDuplicates.mergeEntryPair(state, pair));
    els.undoDuplicatesBtn?.classList.remove("hidden");
    hydrateBuilderInputs();
    persistDraft();
    renderDuplicatePanel(true);
  }
});

// Version selector CRUD
els.versionSelect?.addEventListener("change", () => {
  const chosenId = els.versionSelect.value;
  if (!chosenId) return;
  versionsStore.activeId = chosenId;
  const rec = getActiveVersionRecord();
  state = normalizeLoadedState(rec?.data);
  window.ResumeVersions?.saveVersionsStore(versionsStore);
  hydrateBuilderInputs();
});

els.versionNewBtn?.addEventListener("click", () => {
  const label = window.prompt("New version name:", `Resume ${versionsStore.versions.length + 1}`);
  if (!label || !label.trim()) return;
  const id = window.ResumeVersions.generateId();
  state = defaultState();
  versionsStore.versions.push({
    id,
    name: label.trim().slice(0, 60),
    updatedAt: new Date().toISOString(),
    data: state,
  });
  versionsStore.activeId = id;
  persistDraft();
  hydrateBuilderInputs();
  showAlert(`Created version "${label.trim()}".`, true);
});

els.versionRenameBtn?.addEventListener("click", () => {
  const active = getActiveVersionRecord();
  if (!active) return;
  const nextName = window.prompt("Rename resume version:", active.name);
  if (!nextName || !nextName.trim()) return;
  active.name = nextName.trim().slice(0, 60);
  persistDraft();
  renderVersionSelect();
});

els.versionDupBtn?.addEventListener("click", () => {
  const active = getActiveVersionRecord();
  if (!active) return;
  const id = window.ResumeVersions.generateId();
  const copyState = normalizeLoadedState(JSON.parse(JSON.stringify(state)));
  versionsStore.versions.push({
    id,
    name: `${active.name} (Copy)`.slice(0, 60),
    updatedAt: new Date().toISOString(),
    data: copyState,
  });
  versionsStore.activeId = id;
  state = copyState;
  persistDraft();
  hydrateBuilderInputs();
  showAlert("Duplicated resume version.", true);
});

els.versionDelBtn?.addEventListener("click", () => {
  if (versionsStore.versions.length <= 1) return;
  const active = getActiveVersionRecord();
  if (!active || !window.confirm(`Delete version "${active.name}"?`)) return;
  versionsStore.versions = versionsStore.versions.filter((v) => v.id !== active.id);
  versionsStore.activeId = versionsStore.versions[0].id;
  state = normalizeLoadedState(versionsStore.versions[0].data);
  persistDraft();
  hydrateBuilderInputs();
  showAlert("Version deleted.", true);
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

  state = normalizeLoadedState({
    ...defaultState(),
    template: state.template,
    full_name: payload.name || "",
    headline: contact.headline || "",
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
  });

  hydrateBuilderInputs();
  persistDraft();
  renderDuplicatePanel(true);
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
    els.importFeedback.textContent = `Resume imported into Step 1.`;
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
    els.importFeedback.textContent = `Text imported into Step 1.`;
  } catch {
    els.importFeedback.textContent = "Network error while parsing text.";
  } finally {
    els.importTextBtn.disabled = false;
  }
});

els.ctaStartBuilder.addEventListener("click", () => {
  switchMode("builder");
  goToStep(1);
  els.importFile?.focus();
});

els.focusManualBtn?.addEventListener("click", () => {
  els.fullName?.focus();
  els.fullName?.scrollIntoView({ behavior: "smooth", block: "center" });
});

els.heroThumbs?.forEach((btn) => {
  btn.addEventListener("click", () => {
    state.template = btn.dataset.heroTemplate;
    persistDraft();
    updateTemplateButtons();
    renderPreview();
  });
});

els.mobilePreviewToggle?.addEventListener("click", () => {
  const open = els.sidePreviewCard?.classList.toggle("is-mobile-open");
  els.mobilePreviewToggle.setAttribute("aria-expanded", String(Boolean(open)));
  els.mobilePreviewToggle.textContent = open ? "Hide Live Preview" : "Show Live Preview";
});

els.stepButtons.forEach((btn, idx) => {
  btn.addEventListener("click", () => goToStep(btn.dataset.step));
  btn.addEventListener("keydown", (event) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      els.stepButtons[Math.min(els.stepButtons.length - 1, idx + 1)]?.focus();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      els.stepButtons[Math.max(0, idx - 1)]?.focus();
    }
  });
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
  els.tailorBtn.textContent = "Tailoring...";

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
    const filteredPayload = window.ResumeDuplicates
      ? window.ResumeDuplicates.filterAiDiffsAndKeywords(payload, state)
      : payload;
    state.improveResult = filteredPayload;
    state.acceptedChanges = {};
    (filteredPayload.changes || []).forEach((ch) => {
      state.acceptedChanges[ch.id] = true;
    });
    state.useTailored = true;
    persistDraft();
    renderTailorInsights();
    renderPreview();
  } catch {
    showAlert("Unable to reach AI service right now. Try Retry or check your connection.");
  } finally {
    els.tailorBtn.disabled = isApiOnline === false;
    els.tailorBtn.textContent = "Tailor with AI";
  }
});

// Optional Cover Letter generator
els.generateClBtn?.addEventListener("click", async () => {
  if (!validateDetailsStep()) {
    goToStep(1);
    return;
  }
  const jd = state.job_description.trim();
  if (jd.length < 20) {
    els.clStatus.textContent = "Paste a job description (at least 20 characters) above first.";
    return;
  }
  els.generateClBtn.disabled = true;
  els.generateClBtn.textContent = "Generating...";
  els.clStatus.textContent = "Writing truth-first cover letter...";
  try {
    const response = await fetch(`${API_BASE_URL}/api/cover-letter`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Client-Id": CLIENT_ID,
      },
      body: JSON.stringify({
        profile: buildProfilePayload({ useTailoredCopy: true }),
        job_description: jd,
        company_name: els.clCompany?.value?.trim() || "",
        role_title: els.clRole?.value?.trim() || "",
        tone: els.clTone?.value || "professional",
      }),
    });
    const payload = await safeParseJson(response);
    if (!response.ok) {
      els.clStatus.textContent = formatApiError(payload, "Could not generate cover letter.");
      return;
    }
    if (els.clOutput) els.clOutput.value = payload.cover_letter || "";
    els.clOutputWrap?.classList.remove("hidden");
    els.copyClBtn?.classList.remove("hidden");
    els.downloadClBtn?.classList.remove("hidden");
    const warns = payload.validation_warnings?.length
      ? ` Note: ${payload.validation_warnings.join(" ")}`
      : "";
    els.clStatus.textContent = `Cover letter ready (${payload.ai_provider || "AI"}).${warns}`;
  } catch {
    els.clStatus.textContent = "Network error while generating cover letter.";
  } finally {
    els.generateClBtn.disabled = isApiOnline === false;
    els.generateClBtn.textContent = "Generate Cover Letter";
  }
});

els.copyClBtn?.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(els.clOutput?.value || "");
    els.clStatus.textContent = "Cover letter copied.";
  } catch {
    els.clStatus.textContent = "Copy failed — select and copy manually.";
  }
});

els.downloadClBtn?.addEventListener("click", () => {
  const text = els.clOutput?.value || "";
  if (!text) return;
  const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  const slug = (state.full_name || "resume").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "candidate";
  link.href = url;
  link.download = `${slug}-cover-letter.txt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => window.URL.revokeObjectURL(url), 10000);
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

els.stagePills?.forEach((btn) => {
  btn.addEventListener("click", () => {
    state.template = btn.dataset.stageTemplate;
    persistDraft();
    updateTemplateButtons();
    renderPreview();
  });
});

els.hideHeroBtn?.addEventListener("click", () => setHeroCollapsed(true));
els.showHeroBtn?.addEventListener("click", () => setHeroCollapsed(false));

els.applyAtsBtn?.addEventListener("click", () => {
  state = repairLeakedHeaderSection(state);
  state.template = "classic";
  state.section_order = [...ATS_SECTION_ORDER];
  persistDraft();
  hydrateBuilderInputs();
  showAlert("Applied standard ATS section order and Classic ATS layout.", true);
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
  const labelTarget = btnEl.querySelector("[data-export-label]") || btnEl;
  btnEl.disabled = true;
  labelTarget.textContent = `Generating ${extension.toUpperCase()}...`;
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
    setTimeout(() => window.URL.revokeObjectURL(url), 10000);
    const hasUnicodeFallback = response.headers.get("X-Pdf-Unicode-Fallback") === "true";
    els.downloadStatus.textContent = hasUnicodeFallback
      ? `${extension.toUpperCase()} downloaded. Tip: Non-Latin scripts detected — use Print PDF or Download DOCX for full Unicode glyphs.`
      : `${extension.toUpperCase()} downloaded.`;
  } catch {
    els.downloadStatus.textContent = `Could not download ${extension.toUpperCase()}.`;
  } finally {
    btnEl.disabled = false;
    labelTarget.textContent = defaultLabel;
  }
}

els.downloadPdfBtn.addEventListener("click", () =>
  exportResumeFile("/api/export-pdf", "pdf", els.downloadPdfBtn, "Download PDF")
);

els.downloadDocxBtn?.addEventListener("click", () =>
  exportResumeFile("/api/export-docx", "docx", els.downloadDocxBtn, "Download DOCX")
);

els.downloadTxtBtn?.addEventListener("click", () => {
  if (!validateDetailsStep()) {
    goToStep(1);
    return;
  }
  const profile = buildProfilePayload({ useTailoredCopy: true });
  const text = window.ResumeVersions
    ? window.ResumeVersions.buildPlainTextResume(profile)
    : profile.summary;
  const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  const slug = (state.full_name || "resume").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "resume";
  link.href = url;
  link.download = `${slug}-resume.txt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => window.URL.revokeObjectURL(url), 10000);
  els.downloadStatus.textContent = "TXT downloaded.";
});

els.printPdfBtn.addEventListener("click", () => {
  renderPreview();
  window.print();
});

// Clean Resume Analyzer flow
const analyzerWidget = window.initResumeAnalyzer
  ? window.initResumeAnalyzer(els.analyzerPanel, { apiBaseUrl: API_BASE_URL })
  : null;

function setApiState(nextState) {
  isApiOnline = nextState === "ready";
  if (nextState === "checking") {
    els.apiStatus.textContent = "Checking...";
    els.apiStatus.className = "status-badge";
    els.apiStatus.title = "Checking API connection";
    els.apiRetryBtn?.classList.add("hidden");
  } else if (nextState === "ready") {
    els.apiStatus.textContent = "Ready";
    els.apiStatus.className = "status-badge is-online";
    els.apiStatus.title = "API connected";
    els.apiRetryBtn?.classList.add("hidden");
  } else {
    els.apiStatus.textContent = "Offline";
    els.apiStatus.className = "status-badge is-offline";
    els.apiStatus.title = "API offline: AI features disabled, builder & TXT export still work";
    els.apiRetryBtn?.classList.remove("hidden");
  }
  const aiDisabled = nextState === "offline";
  if (els.tailorBtn) {
    els.tailorBtn.disabled = aiDisabled;
    els.tailorBtn.title = aiDisabled ? "API Offline — click Retry to enable AI features" : "";
  }
  if (els.generateClBtn) {
    els.generateClBtn.disabled = aiDisabled;
    els.generateClBtn.title = aiDisabled ? "API Offline — click Retry to enable AI features" : "";
  }
}

async function checkApi() {
  setApiState("checking");
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch(`${API_BASE_URL}/api/health`, {
      signal: controller.signal,
    });
    if (!response.ok) throw new Error("offline");
    setApiState("ready");
  } catch {
    setApiState("offline");
  } finally {
    clearTimeout(timer);
  }
}

els.apiRetryBtn?.addEventListener("click", () => checkApi());

setHeroCollapsed((() => { try { return window.localStorage.getItem("gd_hero_hidden") === "1"; } catch { return false; } })());
hydrateBuilderInputs();
goToStep(state.step || 1);
checkApi();
