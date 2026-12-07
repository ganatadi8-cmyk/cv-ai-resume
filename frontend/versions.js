(function (global) {
  const VERSIONS_STORAGE_KEY = "cv_ai_builder_versions_v1";
  const LEGACY_DRAFT_KEY = "cv_ai_builder_draft_v1";

  function generateId() {
    return `v-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
  }

  function loadVersionsStore(defaultFactory) {
    try {
      const raw = window.localStorage.getItem(VERSIONS_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.versions) && parsed.versions.length) {
          const hasActive = parsed.versions.some((v) => v.id === parsed.activeId);
          return {
            activeId: hasActive ? parsed.activeId : parsed.versions[0].id,
            versions: parsed.versions,
          };
        }
      }

      const legacyRaw = window.localStorage.getItem(LEGACY_DRAFT_KEY);
      const initialData = legacyRaw ? JSON.parse(legacyRaw) : defaultFactory();
      const firstId = generateId();
      const store = {
        activeId: firstId,
        versions: [
          {
            id: firstId,
            name: "Main Resume",
            updatedAt: new Date().toISOString(),
            data: initialData,
          },
        ],
      };
      saveVersionsStore(store);
      return store;
    } catch {
      const fallbackId = "default-version";
      return {
        activeId: fallbackId,
        versions: [
          {
            id: fallbackId,
            name: "Main Resume",
            updatedAt: new Date().toISOString(),
            data: defaultFactory(),
          },
        ],
      };
    }
  }

  function saveVersionsStore(store) {
    try {
      window.localStorage.setItem(VERSIONS_STORAGE_KEY, JSON.stringify(store));
      const active = store.versions.find((v) => v.id === store.activeId) || store.versions[0];
      if (active) {
        window.localStorage.setItem(LEGACY_DRAFT_KEY, JSON.stringify(active.data));
      }
      return true;
    } catch {
      return false;
    }
  }

  function buildPlainTextResume(profile) {
    const lines = [profile.full_name || "Your Name"];
    if (profile.headline) lines.push(profile.headline);
    const contacts = [profile.email, profile.phone, profile.location, ...(profile.links || [])]
      .map((s) => String(s || "").trim())
      .filter(Boolean);
    if (contacts.length) lines.push(contacts.join(" | "));

    const addHeading = (title) => {
      lines.push("", title.toUpperCase(), "-".repeat(title.length));
    };

    const renderers = {
      summary: () => {
        if (!profile.summary) return;
        addHeading("Summary");
        lines.push(profile.summary);
      },
      experience: () => {
        if (!profile.experience?.length) return;
        addHeading("Experience");
        profile.experience.forEach((exp) => {
          const head = [exp.company, exp.role, exp.location, exp.duration].filter(Boolean).join(" | ");
          if (head) lines.push(head);
          (exp.bullets || []).forEach((b) => lines.push(`  * ${b}`));
        });
      },
      projects: () => {
        if (!profile.projects?.length) return;
        addHeading("Projects");
        profile.projects.forEach((proj) => {
          const head = [proj.name, proj.year, proj.type, proj.tech].filter(Boolean).join(" | ");
          if (head) lines.push(head);
          (proj.bullets || []).forEach((b) => lines.push(`  * ${b}`));
          if (proj.learning_outcomes?.length) {
            lines.push(`  * Learning Outcomes: ${proj.learning_outcomes.join(", ")}`);
          }
          if (proj.links?.length) {
            lines.push(`  * Links: ${proj.links.join(", ")}`);
          }
        });
      },
      education: () => {
        if (!profile.education?.length) return;
        addHeading("Education");
        profile.education.forEach((edu) => {
          const row = [edu.institution, edu.degree, edu.year, edu.details].filter(Boolean).join(" | ");
          if (row) lines.push(row);
        });
      },
      skills: () => {
        const catEntries = Object.entries(profile.skill_categories || {}).filter(([, v]) => v?.length);
        if (catEntries.length) {
          addHeading("Skills");
          catEntries.forEach(([cat, vals]) => lines.push(`  * ${cat}: ${vals.join(", ")}`));
        } else if (profile.skills?.length) {
          addHeading("Skills");
          lines.push(profile.skills.join(", "));
        }
      },
      certifications: () => {
        if (!profile.certifications?.length) return;
        addHeading("Certifications");
        profile.certifications.forEach((c) => {
          const row = [c.name, c.issuer, c.date, c.credential_id ? `Credential ID: ${c.credential_id}` : ""]
            .filter(Boolean)
            .join(" | ");
          if (row) lines.push(`  * ${row}`);
        });
      },
      interests: () => {
        if (!profile.hobbies?.length && !profile.interests?.length) return;
        addHeading("Hobbies & Interests");
        if (profile.hobbies?.length) lines.push(`Hobbies: ${profile.hobbies.join(", ")}`);
        if (profile.interests?.length) lines.push(`Interests: ${profile.interests.join(", ")}`);
      },
      additional_sections: () => {
        (profile.additional_sections || []).forEach((sec) => {
          if (!sec.content?.length) return;
          addHeading(sec.heading || "Additional");
          sec.content.forEach((item) => lines.push(`  * ${item}`));
        });
      },
    };

    const order = [];
    (profile.section_order || []).forEach((k) => {
      if (renderers[k] && !order.includes(k)) order.push(k);
    });
    ["summary", "skills", "experience", "projects", "education", "certifications", "interests", "additional_sections"].forEach((k) => {
      if (!order.includes(k)) order.push(k);
    });
    order.forEach((k) => renderers[k]());
    return `${lines.join("\n").trim()}\n`;
  }

  function estimateResumePages(profile) {
    const template = profile.template || "classic";
    const charsPerLine = template === "compact" ? 105 : 86;
    const linesPerPage = template === "compact" ? 56 : 48;

    let lines = 4; // name + headline + contacts
    const addWrapped = (text) => {
      const len = String(text || "").trim().length;
      if (!len) return;
      lines += Math.max(1, Math.ceil(len / charsPerLine));
    };

    if (profile.summary) {
      lines += 2;
      addWrapped(profile.summary);
    }
    if (profile.experience?.length) {
      lines += 2;
      profile.experience.forEach((exp) => {
        lines += 2.2;
        (exp.bullets || []).forEach(addWrapped);
      });
    }
    if (profile.projects?.length) {
      lines += 2;
      profile.projects.forEach((proj) => {
        lines += 2;
        (proj.bullets || []).forEach(addWrapped);
      });
    }
    if (profile.education?.length) {
      lines += 2 + profile.education.length * 2.4;
    }
    if (profile.skills?.length || Object.keys(profile.skill_categories || {}).length) {
      lines += 2;
      addWrapped((profile.skills || []).join(", "));
    }
    if (profile.certifications?.length) {
      lines += 2 + profile.certifications.length * 1.8;
    }
    if (profile.hobbies?.length || profile.interests?.length) {
      lines += 3;
    }
    (profile.additional_sections || []).forEach((sec) => {
      if (sec.content?.length) {
        lines += 2;
        sec.content.forEach(addWrapped);
      }
    });

    const pages = Math.max(0.1, Number((lines / linesPerPage).toFixed(1)));
    let level = "ok";
    let message = `Estimated length: ~1 page (${Math.round(lines)} lines)`;
    if (pages > 2.0) {
      level = "warn";
      message = `Warning: Estimated ~${pages} pages (over 2 pages). Trim bullets or use Compact Technical.`;
    } else if (pages > 1.05) {
      level = "info";
      message = `Note: Estimated ~${pages} pages (exceeds 1 page).`;
    }
    return { pages, lineCount: Math.round(lines), level, message };
  }

  function evaluateAtsChecklist(profile, pageEstimate, duplicateReport) {
    const hasContact = Boolean(profile.full_name?.trim() && (profile.email?.trim() || profile.phone?.trim()));
    const hasHeadings = Boolean(
      profile.summary?.trim() ||
        profile.experience?.length ||
        profile.education?.length ||
        profile.skills?.length
    );
    const noDupes = !duplicateReport || duplicateReport.totalCount === 0;
    const reasonableLength = pageEstimate.pages <= 2.0;

    return [
      { id: "headings", label: "Standard ATS section headings", passed: hasHeadings },
      { id: "column", label: "Single-column reading order", passed: true },
      { id: "no_media", label: "No tables, text boxes, or embedded images", passed: true },
      { id: "contact", label: "Contact info present (Name + Email/Phone)", passed: hasContact },
      { id: "length", label: `Reasonable length (~${pageEstimate.pages} page${pageEstimate.pages === 1 ? "" : "s"})`, passed: reasonableLength },
      { id: "dupes", label: noDupes ? "No duplicates found" : `${duplicateReport.totalCount} duplicate(s) need review`, passed: noDupes },
    ];
  }

  global.ResumeVersions = {
    generateId,
    loadVersionsStore,
    saveVersionsStore,
    buildPlainTextResume,
    estimateResumePages,
    evaluateAtsChecklist,
  };
})(window);
