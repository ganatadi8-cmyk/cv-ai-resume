import re
from dataclasses import dataclass


SKILL_ALIASES = {
    "Python": ["python", "py"],
    "SQL": ["sql", "mysql"],
    "PostgreSQL": ["postgresql", "postgres", "pgvector"],
    "FastAPI": ["fastapi", "fast api"],
    "REST API": ["rest api", "restful", "rest apis"],
    "Docker": ["docker", "containers"],
    "AWS": ["aws", "amazon web services"],
    "Git": ["git", "github"],
    "NLP": ["nlp", "natural language processing"],
    "CI/CD": ["ci/cd", "continuous integration", "github actions"],
    "JavaScript": ["javascript", "js", "es6"],
    "TypeScript": ["typescript", "ts"],
    "React": ["react", "reactjs", "react.js"],
    "Next.js": ["next.js", "nextjs"],
    "Node.js": ["node.js", "nodejs", "node", "express"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "Tailwind CSS": ["tailwind", "tailwind css"],
    "Java": ["java"],
    "C++": ["c++"],
    "Go": ["golang"],
    "Django": ["django"],
    "Flask": ["flask"],
    "GraphQL": ["graphql"],
    "MongoDB": ["mongodb", "mongo"],
    "Redis": ["redis"],
    "Linux": ["linux", "bash", "shell"],
    "Kubernetes": ["kubernetes", "k8s"],
    "GCP": ["gcp", "google cloud"],
    "Azure": ["azure"],
    "Machine Learning": ["machine learning", "ml"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "Pandas": ["pandas", "numpy"],
    "Unit Testing": ["pytest", "jest", "unit testing", "unit tests"],
    "Agile": ["agile", "scrum", "kanban"],
    "Figma": ["figma"],
    "Data Structures": ["data structures", "algorithms"],
}


@dataclass(frozen=True)
class SkillComparison:
    matched_skills: list[str]
    missing_skills: list[str]
    jd_skills: list[str]


class SkillExtractor:
    def extract(self, text: str) -> list[str]:
        normalized = text.lower()
        found: set[str] = set()
        for skill, aliases in SKILL_ALIASES.items():
            for alias in aliases:
                pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
                if re.search(pattern, normalized):
                    found.add(skill)
                    break
        return sorted(found)

    def compare(self, resume_text: str, job_description: str) -> SkillComparison:
        resume_skills = set(self.extract(resume_text))
        jd_skills = set(self.extract(job_description))
        return SkillComparison(
            matched_skills=sorted(resume_skills.intersection(jd_skills)),
            missing_skills=sorted(jd_skills.difference(resume_skills)),
            jd_skills=sorted(jd_skills),
        )

