const isLocalDev =
  (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost") &&
  window.location.port === "5516";
const API_BASE_URL = isLocalDev ? "http://127.0.0.1:8016" : "";
const CLIENT_ID_STORAGE_KEY = "cv_ai_client_id";

function getClientId() {
  try {
    let clientId = window.localStorage.getItem(CLIENT_ID_STORAGE_KEY);
    if (!clientId) {
      clientId =
        typeof window.crypto?.randomUUID === "function"
          ? window.crypto.randomUUID()
          : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      window.localStorage.setItem(CLIENT_ID_STORAGE_KEY, clientId);
    }
    return clientId;
  } catch {
    return "session-fallback";
  }
}

const CLIENT_ID = getClientId();
const form = document.querySelector("#form");
const statusText = document.querySelector("#status");
const result = document.querySelector("#result");
const history = document.querySelector("#history");

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function listItems(values) {
  return (values || []).map((value) => `<li>${escapeHtml(value)}</li>`).join("");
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
    const analyses = await response.json();
    if (!analyses.length) {
      history.innerHTML = `<p class="history-empty">No analyses saved in this browser yet.</p>`;
      return;
    }
    history.innerHTML = analyses
      .map(
        (analysis) => `
          <div class="history-row">
            <span>${escapeHtml(analysis.resume_filename)}</span>
            <div class="history-actions">
              <strong>${escapeHtml(analysis.match_score)}%</strong>
              <button type="button" class="delete-btn" data-id="${escapeHtml(analysis.id)}">Delete</button>
            </div>
          </div>
        `
      )
      .join("");
    history.querySelectorAll(".delete-btn").forEach((button) => {
      button.addEventListener("click", () => deleteHistoryItem(button.dataset.id));
    });
  } catch {
    history.innerHTML = "";
  }
}

async function checkApi() {
  try {
    const response = await fetch(`${API_BASE_URL}/api/health`);
    if (!response.ok) throw new Error("offline");
    statusText.textContent = "API Online";
  } catch {
    statusText.textContent = "API Offline - start backend or deploy API";
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  result.textContent = "Analyzing...";
  const response = await fetch(`${API_BASE_URL}/api/analyze`, {
    method: "POST",
    headers: { "X-Client-Id": CLIENT_ID },
    body: new FormData(form),
  });
  const payload = await response.json();
  if (!response.ok) {
    result.textContent = payload.detail || "Analysis failed";
    return;
  }
  result.innerHTML = `
    <h2>${escapeHtml(payload.match_score)}% match</h2>
    <p><strong>AI source:</strong> ${escapeHtml(payload.ai_provider)}</p>
    <span class="metric">Semantic ${escapeHtml(payload.semantic_similarity)}</span>
    <span class="metric">Skill ${escapeHtml(payload.score_breakdown.skill_match)}</span>
    <span class="metric">Experience ${escapeHtml(payload.score_breakdown.experience_relevance)}</span>
    <h3>AI Fit Summary</h3>
    <p>${escapeHtml(payload.ai_summary)}</p>
    <h3>Matched Skills</h3>
    <ul>${listItems(payload.matched_skills)}</ul>
    <h3>Missing Skills</h3>
    <ul>${listItems(payload.missing_skills)}</ul>
    <h3>AI Resume Recommendations</h3>
    <ul>${listItems(payload.suggestions)}</ul>
    <h3>Job Alignment Advice</h3>
    <ul>${listItems(payload.job_alignment_advice)}</ul>
    <h3>Likely Interview Questions</h3>
    <div class="question-list">
      ${payload.interview_questions
        .map(
          (item) => `
            <article class="question-card">
              <strong>${escapeHtml(item.question)}</strong>
              <p>${escapeHtml(item.why_it_matters)}</p>
              <ul>${listItems(item.strong_answer_points)}</ul>
            </article>
          `
        )
        .join("")}
    </div>
    <h3>Answer Strategy</h3>
    <ul>${listItems(payload.answer_strategy)}</ul>
    <h3>Study Plan</h3>
    <ul>${listItems(payload.study_plan)}</ul>
    <h3>Recruiter Pitch</h3>
    <p>${escapeHtml(payload.recruiter_pitch)}</p>
  `;
  await loadHistory();
});

checkApi();
loadHistory();
