(function (global) {
  const SKILL_ALIASES = {
    js: "javascript",
    javascript: "javascript",
    es6: "javascript",
    ts: "typescript",
    typescript: "typescript",
    node: "nodejs",
    nodejs: "nodejs",
    "node.js": "nodejs",
    react: "react",
    reactjs: "react",
    "react.js": "react",
    next: "nextjs",
    nextjs: "nextjs",
    "next.js": "nextjs",
    py: "python",
    python: "python",
    postgres: "postgresql",
    postgresql: "postgresql",
    pgvector: "postgresql",
    mongo: "mongodb",
    mongodb: "mongodb",
    fastapi: "fastapi",
    "fast api": "fastapi",
    k8s: "kubernetes",
    kubernetes: "kubernetes",
    aws: "aws",
    "amazon web services": "aws",
    gcp: "gcp",
    "google cloud": "gcp",
    "c++": "cpp",
    cpp: "cpp",
    "c#": "csharp",
    csharp: "csharp",
    rest: "restapi",
    "rest api": "restapi",
    "rest apis": "restapi",
    restful: "restapi",
    "ci/cd": "cicd",
    cicd: "cicd",
    html5: "html",
    html: "html",
    css3: "css",
    css: "css",
    tailwind: "tailwindcss",
    "tailwind css": "tailwindcss",
    postgresdb: "postgresql",
    ml: "machinelearning",
    "machine learning": "machinelearning",
    sql: "sql",
    mysql: "sql",
  };

  function normalizeText(value) {
    return String(value || "")
      .toLowerCase()
      .replace(/[^\p{L}\p{N}+#./\s-]/gu, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function normalizeSkillKey(raw) {
    const cleaned = String(raw || "").replace(/\s+/g, " ").trim().toLowerCase();
    return SKILL_ALIASES[cleaned] || cleaned;
  }

  function parseCsvItems(raw) {
    return String(raw || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function splitBullets(raw) {
    return String(raw || "")
      .split(/\r?\n/)
      .map((line) => line.replace(/^[-•*▪◦●►➤✓]\s*/, "").trim())
      .filter(Boolean);
  }

  function bigrams(str) {
    const s = ` ${str} `;
    const map = new Map();
    for (let i = 0; i < s.length - 1; i++) {
      const bg = s.slice(i, i + 2);
      map.set(bg, (map.get(bg) || 0) + 1);
    }
    return map;
  }

  function diceSimilarity(a, b) {
    if (!a || !b) return 0;
    if (a === b) return 1;
    const mapA = bigrams(a);
    const mapB = bigrams(b);
    let intersection = 0;
    let totalA = 0;
    let totalB = 0;
    mapA.forEach((v) => (totalA += v));
    mapB.forEach((v) => (totalB += v));
    mapA.forEach((countA, bg) => {
      const countB = mapB.get(bg) || 0;
      intersection += Math.min(countA, countB);
    });
    return (2 * intersection) / (totalA + totalB || 1);
  }

  function bulletSimilarity(a, b) {
    const na = normalizeText(a);
    const nb = normalizeText(b);
    if (!na || !nb) return 0;
    if (na === nb) return 1;
    const wordsA = new Set(na.split(" ").filter(Boolean));
    const wordsB = new Set(nb.split(" ").filter(Boolean));
    let overlap = 0;
    wordsA.forEach((w) => {
      if (wordsB.has(w)) overlap++;
    });
    const union = new Set([...wordsA, ...wordsB]).size || 1;
    const jaccard = overlap / union;
    const dice = diceSimilarity(na, nb);
    return Math.max(dice, jaccard * 0.65 + dice * 0.35);
  }

  function extractYearRange(text) {
    const str = String(text || "");
    const matches = str.match(/\b(?:19|20)\d{2}\b/g) || [];
    const hasPresent = /\b(?:present|current|ongoing|now)\b/i.test(str);
    if (!matches.length) return null;
    const start = Number(matches[0]);
    const end = hasPresent ? 2027 : Number(matches[matches.length - 1]);
    return { start: Math.min(start, end), end: Math.max(start, end) };
  }

  function datesOverlapOrMatch(d1, d2) {
    const n1 = normalizeText(d1);
    const n2 = normalizeText(d2);
    if (!n1 || !n2) return true;
    if (n1 === n2) return true;
    const r1 = extractYearRange(n1);
    const r2 = extractYearRange(n2);
    if (!r1 || !r2) return false;
    return r1.start <= r2.end && r2.start <= r1.end;
  }

  function isImportNoiseLine(line, state) {
    const trimmed = String(line || "").trim();
    if (!trimmed) return false;
    if (/^(?:page\s*\d+(?:\s*(?:of|\/)\s*\d+)?|\d+\s*(?:of|\/)\s*\d+)$/i.test(trimmed)) {
      return true;
    }
    const normLine = normalizeText(trimmed);
    const nameNorm = normalizeText(state.full_name);
    const emailNorm = normalizeText(state.email);
    const phoneDigits = String(state.phone || "").replace(/\D/g, "");
    const lineDigits = trimmed.replace(/\D/g, "");
    if (nameNorm && nameNorm.length >= 4 && normLine === nameNorm) return true;
    if (emailNorm && emailNorm.includes("@") && normLine === emailNorm) return true;
    if (phoneDigits.length >= 7 && lineDigits === phoneDigits && trimmed.length < 30) return true;
    return false;
  }

  function findListDuplicates(items, normalizer) {
    const seen = new Map();
    const dupes = [];
    items.forEach((raw, idx) => {
      const key = normalizer(raw);
      if (!key) return;
      if (seen.has(key)) {
        dupes.push({
          key,
          kept: seen.get(key).value,
          keptIndex: seen.get(key).index,
          duplicate: raw,
          duplicateIndex: idx,
        });
      } else {
        seen.set(key, { value: raw, index: idx });
      }
    });
    return dupes;
  }

  function findResumeDuplicates(state) {
    const skillItems = parseCsvItems(state.skills);
    const skillDupes = findListDuplicates(skillItems, normalizeSkillKey);
    const hobbyDupes = findListDuplicates(parseCsvItems(state.hobbies), normalizeText);
    const interestDupes = findListDuplicates(parseCsvItems(state.interests), normalizeText);

    const certList = Array.isArray(state.certifications) ? state.certifications : [];
    const certDupes = [];
    const seenCerts = new Map();
    certList.forEach((c, idx) => {
      const key = normalizeText(`${c.name || ""} ${c.issuer || ""}`);
      if (!key) return;
      if (seenCerts.has(key)) {
        certDupes.push({
          indexA: seenCerts.get(key),
          indexB: idx,
          label: c.name || "Certification",
        });
      } else {
        seenCerts.set(key, idx);
      }
    });

    const entryDupes = [];
    const checkEntries = (list, group, getOrg, getTitle, getDate) => {
      for (let i = 0; i < list.length; i++) {
        for (let j = i + 1; j < list.length; j++) {
          const orgA = normalizeText(getOrg(list[i]));
          const orgB = normalizeText(getOrg(list[j]));
          const titleA = normalizeText(getTitle(list[i]));
          const titleB = normalizeText(getTitle(list[j]));
          if (!titleA && !orgA) continue;
          if (
            orgA === orgB &&
            titleA === titleB &&
            datesOverlapOrMatch(getDate(list[i]), getDate(list[j]))
          ) {
            entryDupes.push({
              id: `${group}-${i}-${j}`,
              group,
              indexA: i,
              indexB: j,
              title: `${getTitle(list[i]) || getOrg(list[i])} (${getDate(list[i]) || "no date"} vs ${getDate(list[j]) || "no date"})`,
            });
          }
        }
      }
    };
    checkEntries(state.experience || [], "experience", (e) => e.company, (e) => e.role, (e) => e.duration);
    checkEntries(state.projects || [], "projects", (p) => p.type || p.tech, (p) => p.name, (p) => p.year);
    checkEntries(state.education || [], "education", (ed) => ed.institution, (ed) => ed.degree, (ed) => ed.year);

    const allBullets = [];
    const importNoise = [];
    (state.experience || []).forEach((exp, eIdx) => {
      splitBullets(exp.bulletsText).forEach((text, bIdx) => {
        if (isImportNoiseLine(text, state)) {
          importNoise.push({ group: "experience", index: eIdx, bulletIndex: bIdx, text });
        }
        allBullets.push({
          group: "experience",
          entryIndex: eIdx,
          bulletIndex: bIdx,
          sourceLabel: `${exp.company || `Experience #${eIdx + 1}`}`,
          text,
        });
      });
    });
    (state.projects || []).forEach((proj, pIdx) => {
      splitBullets(proj.bulletsText).forEach((text, bIdx) => {
        if (isImportNoiseLine(text, state)) {
          importNoise.push({ group: "projects", index: pIdx, bulletIndex: bIdx, text });
        }
        allBullets.push({
          group: "projects",
          entryIndex: pIdx,
          bulletIndex: bIdx,
          sourceLabel: `${proj.name || `Project #${pIdx + 1}`}`,
          text,
        });
      });
    });

    (state.additional_sections || []).forEach((sec, sIdx) => {
      splitBullets(sec.contentText).forEach((text, bIdx) => {
        if (isImportNoiseLine(text, state)) {
          importNoise.push({ group: "additional_sections", index: sIdx, bulletIndex: bIdx, text });
        }
      });
    });

    const exactBullets = [];
    const similarBullets = [];
    for (let i = 0; i < allBullets.length; i++) {
      for (let j = i + 1; j < allBullets.length; j++) {
        const a = allBullets[i];
        const b = allBullets[j];
        const sim = bulletSimilarity(a.text, b.text);
        if (sim === 1) {
          exactBullets.push({ id: `ex-${i}-${j}`, a, b, similarity: 1 });
        } else if (sim >= 0.85) {
          similarBullets.push({ id: `sim-${i}-${j}`, a, b, similarity: sim });
        }
      }
    }

    const exactCount =
      skillDupes.length +
      hobbyDupes.length +
      interestDupes.length +
      certDupes.length +
      exactBullets.length +
      importNoise.length;
    const nearCount = similarBullets.length + entryDupes.length;
    const totalCount = exactCount + nearCount;

    const parts = [];
    if (skillDupes.length) parts.push(`${skillDupes.length} duplicate skill${skillDupes.length > 1 ? "s" : ""}`);
    const otherExact = hobbyDupes.length + interestDupes.length + certDupes.length + importNoise.length;
    if (otherExact) parts.push(`${otherExact} repeated item${otherExact > 1 ? "s" : ""}`);
    if (exactBullets.length + similarBullets.length) {
      const bCount = exactBullets.length + similarBullets.length;
      parts.push(`${bCount} similar bullet${bCount > 1 ? "s" : ""}`);
    }
    if (entryDupes.length) {
      parts.push(`${entryDupes.length} duplicate entr${entryDupes.length > 1 ? "ies" : "y"}`);
    }

    return {
      totalCount,
      exactCount,
      nearCount,
      summaryText: totalCount ? `${parts.join(", ")} found.` : "No duplicates found.",
      skillDupes,
      hobbyDupes,
      interestDupes,
      certDupes,
      entryDupes,
      exactBullets,
      similarBullets,
      importNoise,
    };
  }

  function cloneState(state) {
    return JSON.parse(JSON.stringify(state));
  }

  function dedupeCsv(raw, normalizer) {
    const items = parseCsvItems(raw);
    const seen = new Set();
    const out = [];
    let removed = 0;
    items.forEach((item) => {
      const key = normalizer(item);
      if (!key) return;
      if (seen.has(key)) {
        removed++;
      } else {
        seen.add(key);
        out.push(item);
      }
    });
    return { text: out.join(", "), removed };
  }

  function removeAllExactDuplicates(state) {
    const next = cloneState(state);
    let removedCount = 0;

    const sRes = dedupeCsv(next.skills, normalizeSkillKey);
    next.skills = sRes.text;
    removedCount += sRes.removed;

    if (next.skill_categories && typeof next.skill_categories === "object") {
      const seenCatSkills = new Set();
      Object.keys(next.skill_categories).forEach((cat) => {
        const list = Array.isArray(next.skill_categories[cat]) ? next.skill_categories[cat] : [];
        const cleanList = [];
        list.forEach((item) => {
          const key = normalizeSkillKey(item);
          if (key && !seenCatSkills.has(key)) {
            seenCatSkills.add(key);
            cleanList.push(item.trim());
          }
        });
        next.skill_categories[cat] = cleanList;
      });
    }

    const hRes = dedupeCsv(next.hobbies, normalizeText);
    next.hobbies = hRes.text;
    removedCount += hRes.removed;

    const iRes = dedupeCsv(next.interests, normalizeText);
    next.interests = iRes.text;
    removedCount += iRes.removed;

    if (Array.isArray(next.certifications)) {
      const seenC = new Set();
      const keptCerts = [];
      next.certifications.forEach((cert) => {
        const key = normalizeText(`${cert.name || ""} ${cert.issuer || ""}`);
        if (key && seenC.has(key)) {
          removedCount++;
        } else {
          if (key) seenC.add(key);
          keptCerts.push(cert);
        }
      });
      next.certifications = keptCerts;
    }

    const seenBullets = new Set();
    const cleanBulletList = (entries) => {
      (entries || []).forEach((entry) => {
        const kept = [];
        splitBullets(entry.bulletsText).forEach((b) => {
          if (isImportNoiseLine(b, next)) {
            removedCount++;
            return;
          }
          const key = normalizeText(b);
          if (key && seenBullets.has(key)) {
            removedCount++;
            return;
          }
          if (key) seenBullets.add(key);
          kept.push(b);
        });
        entry.bulletsText = kept.join("\n");
      });
    };
    cleanBulletList(next.experience);
    cleanBulletList(next.projects);

    if (Array.isArray(next.additional_sections)) {
      next.additional_sections.forEach((sec) => {
        const kept = [];
        const seenSec = new Set();
        splitBullets(sec.contentText).forEach((line) => {
          if (isImportNoiseLine(line, next)) {
            removedCount++;
            return;
          }
          const key = normalizeText(line);
          if (key && seenSec.has(key)) {
            removedCount++;
            return;
          }
          if (key) seenSec.add(key);
          kept.push(line);
        });
        sec.contentText = kept.join("\n");
      });
    }

    return { nextState: next, removedCount };
  }

  function removeBulletAt(state, target) {
    const next = cloneState(state);
    const entry = (next[target.group] || [])[target.entryIndex];
    if (!entry) return next;
    const bullets = splitBullets(entry.bulletsText);
    if (target.bulletIndex >= 0 && target.bulletIndex < bullets.length) {
      bullets.splice(target.bulletIndex, 1);
      entry.bulletsText = bullets.join("\n");
    }
    return next;
  }

  function mergeEntryPair(state, pair) {
    const next = cloneState(state);
    const list = next[pair.group];
    if (!Array.isArray(list) || !list[pair.indexA] || !list[pair.indexB]) return next;
    const primary = list[pair.indexA];
    const secondary = list[pair.indexB];

    if (pair.group === "experience" || pair.group === "projects") {
      const seen = new Set(splitBullets(primary.bulletsText).map(normalizeText));
      const merged = [...splitBullets(primary.bulletsText)];
      splitBullets(secondary.bulletsText).forEach((b) => {
        const k = normalizeText(b);
        if (k && !seen.has(k)) {
          seen.add(k);
          merged.push(b);
        }
      });
      primary.bulletsText = merged.join("\n");
    } else if (pair.group === "education") {
      if (!primary.details && secondary.details) primary.details = secondary.details;
      if (!primary.year && secondary.year) primary.year = secondary.year;
    }

    list.splice(pair.indexB, 1);
    return next;
  }

  function filterAiDiffsAndKeywords(improveResult, state) {
    if (!improveResult || typeof improveResult !== "object") return improveResult;
    const resumeSkillKeys = new Set(parseCsvItems(state.skills).map(normalizeSkillKey));
    const existingBullets = new Set();
    (state.experience || []).forEach((e) => splitBullets(e.bulletsText).forEach((b) => existingBullets.add(normalizeText(b))));
    (state.projects || []).forEach((p) => splitBullets(p.bulletsText).forEach((b) => existingBullets.add(normalizeText(b))));

    const filteredChanges = (improveResult.changes || []).filter((ch) => {
      const impKey = normalizeText(ch.improved);
      const origKey = normalizeText(ch.original);
      if (!impKey || impKey === origKey) return false;
      return !existingBullets.has(impKey);
    });

    const filteredMissing = (improveResult.ats_score?.missing_keywords || []).filter(
      (kw) => !resumeSkillKeys.has(normalizeSkillKey(kw))
    );

    return {
      ...improveResult,
      changes: filteredChanges,
      ats_score: improveResult.ats_score
        ? { ...improveResult.ats_score, missing_keywords: filteredMissing }
        : improveResult.ats_score,
    };
  }

  global.ResumeDuplicates = {
    normalizeSkillKey,
    normalizeText,
    bulletSimilarity,
    findResumeDuplicates,
    removeAllExactDuplicates,
    removeBulletAt,
    mergeEntryPair,
    filterAiDiffsAndKeywords,
  };
})(window);
