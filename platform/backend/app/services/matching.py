"""Fast, explainable compatibility scoring between a profile and a posting.

This runs over every listing on each discovery page load, so it's deterministic and cheap. Claude's deeper
assessment (services/ai.py) is on demand for one posting and is stored separately in match_results.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

from ..legacy import fi
from ..models import Internship, Profile, utcnow

# Skill vocabulary for heuristic resume parsing and title/description matching. Canonical name -> patterns.
SKILLS: dict[str, str] = {
    'Python': r'python', 'Java': r'java(?!\s*script)', 'JavaScript': r'javascript|(?<![.\w])js\b', 'TypeScript': r'typescript',
    'C++': r'c\+\+|cpp', 'C': r'\bc\b(?![+#])', 'C#': r'c#|\.net', 'Go': r'\bgolang\b|\bgo\b(?= |,|/)', 'Rust': r'\brust\b',
    'Kotlin': r'kotlin', 'Swift': r'\bswift\b', 'Ruby': r'\bruby\b', 'PHP': r'\bphp\b', 'Scala': r'\bscala\b',
    'R': r'\br\b(?= programming|,| language|/)', 'MATLAB': r'matlab', 'SQL': r'\bsql\b|postgres|mysql|sqlite',
    'HTML': r'\bhtml', 'CSS': r'\bcss\b|tailwind|sass', 'React': r'\breact(\.js|js)?\b', 'Angular': r'angular',
    'Vue': r'\bvue', 'Node.js': r'node\.?js|\bexpress\b', 'Django': r'django', 'Flask': r'flask', 'FastAPI': r'fastapi',
    'Spring': r'\bspring( boot)?\b', 'GraphQL': r'graphql', 'REST APIs': r'\brest(ful)?\b|\bapis?\b',
    'AWS': r'\baws\b|amazon web services', 'Azure': r'\bazure\b', 'GCP': r'\bgcp\b|google cloud',
    'Docker': r'docker|container', 'Kubernetes': r'kubernetes|\bk8s\b', 'Linux': r'linux|unix', 'Git': r'\bgit\b|github',
    'CI/CD': r'ci/cd|continuous integration|github actions|jenkins', 'Terraform': r'terraform',
    'Machine Learning': r'machine learning|\bml\b', 'Deep Learning': r'deep learning|neural network',
    'NLP': r'\bnlp\b|natural language', 'Computer Vision': r'computer vision|\bcv\b(?= |,)', 'LLMs': r'\bllms?\b|large language model|genai|generative ai',
    'PyTorch': r'pytorch', 'TensorFlow': r'tensorflow|keras', 'scikit-learn': r'scikit|sklearn', 'Pandas': r'pandas',
    'NumPy': r'numpy', 'Spark': r'\bspark\b|pyspark', 'Data Analysis': r'data analy', 'Statistics': r'statistic',
    'Tableau': r'tableau', 'Power BI': r'power ?bi', 'Excel': r'\bexcel\b', 'Data Visualization': r'visuali[sz]ation',
    'ETL': r'\betl\b|data pipeline', 'Airflow': r'airflow', 'Hadoop': r'hadoop', 'Snowflake': r'snowflake',
    'MongoDB': r'mongo', 'Redis': r'redis', 'Kafka': r'kafka', 'Distributed Systems': r'distributed system',
    'Algorithms': r'algorithm', 'Data Structures': r'data structure', 'Operating Systems': r'operating system',
    'Networking': r'networking|tcp/ip', 'Cybersecurity': r'cyber ?security|security engineer|penetration',
    'Embedded Systems': r'embedded', 'FPGA': r'fpga|verilog|vhdl', 'Circuit Design': r'circuit', 'CAD': r'\bcad\b|solidworks|autocad',
    'iOS': r'\bios\b', 'Android': r'android', 'Figma': r'figma', 'UX Design': r'\bux\b|user experience',
    'Product Management': r'product manag', 'Agile': r'agile|scrum', 'Financial Modeling': r'financial model',
    'Quantitative Analysis': r'quantitative', 'Robotics': r'robot', 'ROS': r'\bros\b', 'Unity': r'\bunity\b',
}
_SKILL_RX = {name: re.compile(pat, re.I) for name, pat in SKILLS.items()}

# Skills that point at a kind of role, for postings whose text names no skill
SKILL_KINDS: dict[str, set[str]] = {
    'software': {'Python', 'Java', 'JavaScript', 'TypeScript', 'C++', 'C#', 'Go', 'Rust', 'React', 'Node.js', 'SQL',
                 'AWS', 'Docker', 'Kubernetes', 'Linux', 'Git', 'Algorithms', 'Data Structures', 'Django', 'Spring'},
    'data': {'Python', 'SQL', 'Machine Learning', 'Deep Learning', 'PyTorch', 'TensorFlow', 'Pandas', 'NumPy',
             'Statistics', 'Data Analysis', 'Spark', 'Tableau', 'Power BI', 'NLP', 'LLMs', 'R', 'scikit-learn'},
    'hardware': {'C', 'Embedded Systems', 'FPGA', 'Circuit Design', 'CAD', 'MATLAB', 'Robotics'},
    'product': {'Product Management', 'Figma', 'UX Design', 'Agile', 'Data Analysis'},
    'quant': {'Python', 'C++', 'Statistics', 'Quantitative Analysis', 'Financial Modeling', 'R', 'MATLAB'},
}


def extract_skills(text: str) -> list[str]:
    """Canonical skill names that appear in free text."""
    t = str(text or '')
    return [name for name, rx in _SKILL_RX.items() if rx.search(t)]


def canonical_skill(name: str) -> str:
    for canon, rx in _SKILL_RX.items():
        if canon.lower() == name.strip().lower() or rx.fullmatch(name.strip()):
            return canon
    return name.strip()


@dataclass
class ProfileContext:
    skills: set[str] = field(default_factory=set)
    skills_lower: set[str] = field(default_factory=set)
    wanted: set[str] = field(default_factory=set)
    locations: list[str] = field(default_factory=list)
    remote_pref: str = 'any'
    term: str = ''
    degree: str | None = None
    needs_sponsorship: bool = False
    interests: list[str] = field(default_factory=list)


def profile_context(profile: Profile | None) -> ProfileContext:
    if profile is None:
        return ProfileContext()
    data = profile.data or {}
    skills = {canonical_skill(s) for s in (profile.skills or []) if s and s.strip()}
    edu = (data.get('education') or [{}])
    edu0 = edu[0] if edu and isinstance(edu[0], dict) else {}
    wanted = fi.wanted_roles({'roleTypes': ', '.join(profile.role_types or [])})
    return ProfileContext(
        skills=skills, skills_lower={s.lower() for s in skills}, wanted=wanted,
        locations=[l for l in (profile.preferred_locations or []) if l.strip()],
        remote_pref=profile.remote_preference or 'any', term=(profile.target_term or '').strip(),
        degree=fi.degree_level(edu0.get('degree', '')),
        needs_sponsorship=str(data.get('needsSponsorship', '')).lower() == 'yes',
        interests=[i for i in (profile.interests or []) if i.strip()],
    )


def score_internship(ctx: ProfileContext, it: Internship) -> tuple[int, list[str], list[str]]:
    """(score 0-100, reasons it fits, concerns)."""
    reasons: list[str] = []
    concerns: list[str] = []
    text = f'{it.title}\n{it.description or ""}'
    kinds = set(it.role_kinds or [])

    # Role type (35)
    if not ctx.wanted:
        role = 22
    else:
        fit = fi.listing_fits(it.title, it.url, ctx.wanted, it.category)
        if fit is True:
            role = 35
            reasons.append('Matches the role types you want')
        elif fit is None:
            role = 15
        else:
            role = 0
            concerns.append('A different kind of role than you selected')

    # Skills (30)
    analysis = it.analysis or {}
    required = [canonical_skill(s) for s in (analysis.get('required_skills') or []) if s]
    if required:
        have = [s for s in required if s.lower() in ctx.skills_lower]
        skills = round(30 * len(have) / len(required))
        if have:
            reasons.append(f'You have {len(have)} of {len(required)} required skills ({", ".join(have[:4])})')
        missing = [s for s in required if s.lower() not in ctx.skills_lower]
        if missing:
            concerns.append('Missing: ' + ', '.join(missing[:4]))
    else:
        named = extract_skills(text)
        have = [s for s in named if s.lower() in ctx.skills_lower]
        if have:
            skills = min(30, 14 + 6 * len(have))
            reasons.append('Mentions your skills: ' + ', '.join(have[:4]))
        elif ctx.skills and any(ctx.skills & SKILL_KINDS.get(k, set()) for k in kinds):
            skills = 14
            reasons.append('Your skills suit this kind of role')
        else:
            skills = 6 if ctx.skills else 10

    # Interests (bonus within skills, up to the cap)
    low = text.lower() + ' ' + it.company.lower()
    hit = [i for i in ctx.interests if i.lower() in low]
    if hit:
        skills = min(30, skills + 5)
        reasons.append('Related to your interests: ' + ', '.join(hit[:3]))

    # Location and remote (15)
    if ctx.remote_pref == 'remote':
        location = 15 if it.is_remote else 0
        (reasons if it.is_remote else concerns).append('Remote' if it.is_remote else 'Not remote')
    elif ctx.locations:
        if fi.location_match(it.locations or [], ctx.locations) or (it.is_remote and ctx.remote_pref != 'onsite'):
            location = 15
            reasons.append('In a location you prefer' if not it.is_remote else 'Remote-friendly')
        else:
            location = 3
            concerns.append('Outside your preferred locations')
    else:
        location = 10

    # Term (10)
    if not ctx.term or not it.terms:
        term = 6
    elif any(ctx.term.lower() == t.lower() for t in it.terms):
        term = 10
        reasons.append(f'Runs in {ctx.term}')
    else:
        term = 0
        concerns.append('Term: ' + ', '.join(it.terms[:2]))

    # Freshness (10)
    if it.date_posted:
        days = (utcnow() - it.date_posted).days
        fresh = 10 if days <= 7 else 7 if days <= 21 else 4 if days <= 60 else 1
        if days <= 7:
            reasons.append('Posted this week')
    else:
        fresh = 4

    total = role + skills + location + term + fresh

    if ctx.degree and fi.title_rules_out(it.title, ctx.degree):
        total -= 30
        concerns.append('Asks for a graduate student')
    if ctx.needs_sponsorship and 'does not offer' in (it.sponsorship or '').lower():
        total -= 20
        concerns.append('Does not offer visa sponsorship')
    return max(0, min(100, total)), reasons, concerns


def matches(text: str, needle: str) -> bool:
    return needle.lower() in (text or '').lower()


def posted_within(it: Internship, days: int) -> bool:
    return bool(it.date_posted and it.date_posted >= utcnow() - dt.timedelta(days=days))


def internship_dict(it: Internship, score: int | None = None, reasons: list[str] | None = None,
                    concerns: list[str] | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    d = {
        'id': it.id, 'company': it.company, 'title': it.title, 'url': it.url, 'locations': it.locations or [],
        'is_remote': it.is_remote, 'category': it.category, 'role_kinds': it.role_kinds or [], 'terms': it.terms or [],
        'degrees': it.degrees or [], 'sponsorship': it.sponsorship, 'sources': it.sources or [],
        'date_posted': it.date_posted.isoformat() if it.date_posted else None, 'active': it.active,
        'first_seen': it.first_seen.isoformat() if it.first_seen else None,
        'has_description': bool(it.description), 'analyzed': bool(it.analysis),
    }
    if score is not None:
        d.update(score=score, reasons=reasons or [], concerns=concerns or [])
    if extra:
        d.update(extra)
    return d
