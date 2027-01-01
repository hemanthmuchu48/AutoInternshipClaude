#!/usr/bin/env python3
"""Find internships from the SimplifyJobs, speedyapply, zshah101, resumax and vanshb03 lists and queue them in jobs.txt.

Sources (updated daily): the data file behind https://github.com/SimplifyJobs/Summer2027-Internships, the U.S.
internship tables of https://github.com/speedyapply/2027-SWE-College-Jobs and .../2027-AI-College-Jobs, the data files
behind zshah101's list (ZSHAH) and https://github.com/vanshb03/Summer2027-Internships, and the table of resumax's
(RESUMAX). A job on more than one list is taken from SimplifyJobs (it has the term, degree and sponsorship fields), then
in the order above. speedyapply has none of those: a title naming another term or a graduate degree is dropped, and
sponsorship is left to fetch_posting.py --profile. vanshb03 has a season without a year and short links: see VANSH. A
listing whose term is unknown ("N/A", or only terms that are over) is kept when another list confirms it or it's recent
with a fitting title (NA_DAYS); an older one with a fitting title is read first (READ_FIRST).

Usage:
  python find_internships.py --folder "JOB_SEARCH_FOLDER" [filters] [--append]
  python find_internships.py --folder "JOB_SEARCH_FOLDER" --tidy
      Moves links in jobs.txt that are already in tracker.xlsx (same link, job ID, or company and role, or another
      requisition of a role applied to), listed twice, or (for a U.S. profile) outside the U.S. by their note's
      location, below "# done", then re-sorts the
      queue from the fame levels in the notes. Nothing is downloaded and nothing is deleted.
  python find_internships.py --folder "JOB_SEARCH_FOLDER" --sort
      Sets every queued line's fame level ("| fame 1" to "| fame 4" in its note) and sorts the queue.

Queue order (--append, --sort and --tidy all sort it): best-known companies first (fame 1: big tech, AI labs,
top trading firms and household names; 2: 30+ U.S. listings on SimplifyJobs; 3: 8 to 29; 4: the rest), one
line per company per round, newest first, and a company only as high as the batch's two-per-company limit
(tracker rows from today) leaves room for. Links added by hand without a note stay on top.

Filters (all optional; without them, sensible defaults come from profile.json in the folder):
  --term "Summer 2027"        internship term (default: profile's internship term, else Summer 2027)
  --category software|data|hardware|product|quant   (repeatable; default: all)
  --location CA --location Seattle --location Remote  (repeatable; state codes, cities, SF, NYC, Remote)
  --keyword data --keyword analyst                  (repeatable; any must appear in the title)
  --exclude-keyword phd --exclude-keyword senior    (repeatable)
  --degree "Bachelor's"       keep listings open to this degree level (default: from profile.json)
  --needs-sponsorship         drop listings marked "Does Not Offer Sponsorship" or "U.S. Citizenship is Required".
                              Default from profile.json: if the user needs sponsorship, citizenship-only listings are
                              dropped; "Does Not Offer Sponsorship" listings are dropped only for seniors, since
                              underclassmen apply for the experience.
  --no-citizenship            drop "U.S. Citizenship is Required" listings
  --days 30                   only listings posted in the last N days
  --limit 25                  at most N results, newest first (default: every match)
  --append                    add the results to jobs.txt (above any "# done" line), one link per line with a note
  --include-abroad            keep listings outside the U.S. (a U.S. profile drops them: the user's call, 2026-11-08)

SimplifyJobs is the only list that says a job is closed, for graduate students only or for another term, so without it
--append adds nothing (see COPY_DAYS). After adding, --append reads the new postings (read_new) and moves the ones that are
closed or rule the user out below "# done", with the reason. With the profile's applyDespiteDates, a job whose dates don't
fit stays, marked "dates don't match", and waits behind every job whose dates do.

Some listings are read before they're added, and added only when the posting is open and fits (READ_FIRST): an unknown
term, a job that had closed and is listed again (marked "open again" in its note), and everything from resumax.

Skips LinkedIn links (LinkedIn prohibits automated tools) and listings that are closed, already in tracker.xlsx (same
link or job ID) or already in jobs.txt, and other links to a role already applied to, skipped or queued (same company,
title and city). The same title in another city is another job.
Prints one JSON object with the counts and the newest SHOW results (`listings`); --append queues all of them. Exit codes: 0 ok, 1 bad input, 6 couldn't download any list (network), or SimplifyJobs' for
--append and --sort. When another list fails, the rest still give results and `sources_failed` names the missing ones.
"""
import argparse
import collections
import concurrent.futures
import datetime as dt
import hashlib
import html
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SOURCE = 'https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json'
REPO = 'https://github.com/SimplifyJobs/Summer2027-Internships'
SIMPLIFY_CACHE = 'simplify-summer2027-listings.json'  # in the temp folder (download())
# speedyapply's README is its U.S. internship list (INTERN_INTL.md holds the rest), in three tables: FAANG+, Quant
# and Other. Each is software (SWE) or AI/ML (AI) only.
SPEEDY = [
    {'name': 'speedyapply SWE', 'repo': 'https://github.com/speedyapply/2027-SWE-College-Jobs', 'category': 'Software',
     'url': 'https://raw.githubusercontent.com/speedyapply/2027-SWE-College-Jobs/main/README.md', 'cache': 'speedyapply-2027-swe.md'},
    {'name': 'speedyapply AI', 'repo': 'https://github.com/speedyapply/2027-AI-College-Jobs', 'category': 'AI/ML/Data',
     'url': 'https://raw.githubusercontent.com/speedyapply/2027-AI-College-Jobs/main/README.md', 'cache': 'speedyapply-2027-ai.md'},
]
# vanshb03's list: SimplifyJobs' older format ("season" without a year, no category or degree fields), still holding
# open entries posted as far back as 2015, so only ones posted since August of the year before count. Every url is a
# go.vansh.nyc short link whose real address only that service knows (its golinks.py): a job is looked up there only
# when it passes every filter and no other list has it, in date order until the run's limit or VANSH_LOOKUPS, and the
# answer is kept in the temp folder. On 2026-11-20 it had 2,504 open entries; after the user's filters about 640 weren't on the other
# lists by title, and of 40 looked up, 24 were really new (the rest were there under another title).
VANSH = {'name': 'vanshb03', 'repo': 'https://github.com/vanshb03/Summer2027-Internships', 'year': 2027,
         'url': 'https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json',
         'cache': 'vanshb03-summer2027-listings.json', 'links': 'vanshb03-golinks.json'}
# zshah101's list reads about 4,300 companies' own job boards. Its data file holds every job it has seen, by id, with the term
# the posting states ("Not stated" or a guess otherwise) and whether it asks for citizenship.
ZSHAH = {'name': 'zshah101', 'repo': 'https://github.com/zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships',
         'url': 'https://raw.githubusercontent.com/zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/main/data/jobs.json',
         'cache': 'zshah101-jobs.json'}
# resumax's list is a table in its README that links straight to the employers. It cuts long titles, takes some company names
# from the board's address, covers every country and names a term only in the title, so its jobs are read first and take
# their company, title and place from the posting.
RESUMAX = {'name': 'resumax', 'repo': 'https://github.com/resumax/tech-internships',
           'url': 'https://raw.githubusercontent.com/resumax/tech-internships/main/README.md', 'cache': 'resumax-tech-internships.md'}
GO_LINK = re.compile(r'^https?://go\.vansh\.nyc/[0-9A-Za-z]{1,8}/?$')
# A search queues every match unless the user names a number (the user, 2026-12-02: a new chat's "fetch new jobs"
# should bring the queue up to date; 25 newest of ~1,100 matches left older postings out). Two costs stay capped:
# lookups go one at a time to one service, so a run makes at most VANSH_LOOKUPS new ones (answers are kept, so the
# next run goes further down the list); and the JSON lists only the newest SHOW results, since every listing printed
# lands in the chat (about 300 characters each) and the rest are in jobs.txt anyway.
VANSH_LOOKUPS = 100
# ...and stops after VANSH_SECONDS of lookups, so a slow link can't push the run past a shell's 2-minute timeout: the
# cache and jobs.txt are written only at the end, so a killed run would save nothing.
VANSH_SECONDS = 45
SHOW = 15
# SimplifyJobs leaves a listing's term "N/A" when it couldn't tell: 1,308 open on 2026-11-20, posted mostly in October
# and November, and none of them on its own Summer 2027 page. One that speedyapply (2027 internships only) or
# vanshb03 (for the user's season) also lists is taken; one no other list confirms only when it's under NA_DAYS old
# and its title clearly fits the user's roleTypes (the user's call). Of 40 unconfirmed ones read that day, 1 said
# Summer 2027, 5 were part-time or year-round during school, 9 didn't say, 23 needed the browser; older ones were
# rarely confirmed (24% past 50 days, against 50-66% younger), so they're mostly off-season or stale. Since 2027-01-01 the older
# ones with a fitting title are read, instead of left out.
NA_DAYS = 50
# READ_FIRST: listings that say too little to queue as they are. They're read, and added only when the posting is open, fits, and
# names no other term. On 2027-01-01 SimplifyJobs had 664 open jobs only under terms that were over ("Summer 2026" on a posting
# for 2027); of 194 read, 96 were open and ruled nobody out. Jobs skipped as closed do reopen: 5 of 18 listed again that day.
# One that can't be read, or is still closed, is tried again after RECHECK_DAYS (kept in the temp folder).
RECHECK_DAYS = 7
CHECKED = 'internship-checked-postings.json'
CATEGORIES = {
    'software': {'Software', 'Software Engineering'},
    'data': {'AI/ML/Data', 'Data Science, AI & Machine Learning'},
    'hardware': {'Hardware', 'Hardware Engineering'},
    'product': {'Product', 'Product Management'},
    'quant': {'Quant', 'Quantitative Finance'},
}
for alias, target in (('ai', 'data'), ('ml', 'data'), ('swe', 'software'), ('pm', 'product')):
    CATEGORIES[alias] = CATEGORIES[target]
CITY_ALIASES = {
    'san francisco': ['sf', 'san francisco'], 'sf': ['sf', 'san francisco'],
    'new york': ['nyc', 'new york'], 'nyc': ['nyc', 'new york'],
    'bay area': ['sf', 'san francisco', 'san jose', 'santa clara', 'mountain view', 'palo alto', 'sunnyvale',
                 'menlo park', 'redwood city', 'cupertino', 'oakland', 'fremont', 'milpitas', 'san mateo', 'foster city'],
    'la': ['los angeles', 'la,'], 'los angeles': ['los angeles'],
}


def out(obj, code=0):
    print(json.dumps(obj, indent=1, default=str))
    sys.exit(code)


def norm(s):
    return re.sub(r'[^a-z0-9]+', ' ', str(s or '').lower()).strip()


def degree_level(text):
    t = norm(text)
    if re.search(r'\bph ?d\b|doctor', t):
        return 'PhD'
    if re.search(r'\bmba\b', t):
        return 'MBA'
    if re.search(r'master|\bm ?s\b|\bm ?sc\b|\bm ?eng\b|\bm ?a\b', t):
        return "Master's"
    if re.search(r'associate', t):
        return "Associate's"
    if re.search(r'bachelor|\bb ?s\b|\bb ?a\b|\bb ?sc\b|\bb ?eng\b|undergrad', t):
        return "Bachelor's"
    return None


def title_term_ok(title, term):
    """For a listing with no term field: False when its title names another term ("Spring 2027 Co-op", "Fall
    2026"). A graduation term in the title ("(Grad Year: Spring 2028)") isn't the internship's."""
    t = re.sub(r'\(?\b(grad(uation)?|graduat\w*|class of)\b[^)]*\)?', ' ', str(title or '').lower())
    season, year = term.lower().split()
    named = set(re.findall(r'\b(summer|fall|autumn|winter|spring)\b', t))
    if named and season not in named and not (season == 'fall' and 'autumn' in named):
        return False
    years = set(re.findall(r'\b(20\d{2})\b', t))
    return not years or year in years


SEASON_ENDS = {'winter': (3, 31), 'spring': (5, 31), 'summer': (8, 31), 'fall': (12, 31), 'autumn': (12, 31)}


def term_over(name):
    """True for a term that has ended ("Summer 2026" since September 2026)."""
    m = re.fullmatch(r'\s*(winter|spring|summer|fall|autumn)\s+(20\d\d)\s*', str(name or ''), re.I)
    return bool(m) and dt.date(int(m.group(2)), *SEASON_ENDS[m.group(1).lower()]) < dt.date.today()


def term_unknown(x, term):
    """True for an open listing whose term the list doesn't know: "N/A", or only terms that are over, which a job still open
    can't be for. None at all (speedyapply) is for the title to say."""
    terms = x.get('terms') or []
    return bool(terms) and term not in terms and all(t == 'N/A' or term_over(t) for t in terms)


SEASONS = r'(?:winter|spring|summer|fall|autumn)'
TERM_NAMED = re.compile(rf'\b({SEASONS}(?:\s*(?:/|,|&|-|and|or)\s*{SEASONS})*)(?:\s+(?:semester|term|session|internships?|co-?ops?|program))?'
                        rf'(?:\s+of)?,?\s+(20\d\d)\b|\b(20\d\d)\s+({SEASONS})\b')
NOT_THE_JOBS_TERM = re.compile(r'\b(graduat\w*|degree|class of|enrol\w*|gpa|return\w*|semester hours)\b')  # "graduating in Spring 2028"


def terms_named(text):
    """The terms a posting's title or text names, as {'summer 2027'}, without the ones about the student's own studies."""
    found = set()
    for s in re.split(r'[.\n;!?]+', str(text or '').lower()):
        if not NOT_THE_JOBS_TERM.search(s):
            for m in TERM_NAMED.finditer(s):
                found |= {f'{x} {m.group(2) or m.group(3)}'.replace('autumn', 'fall') for x in re.findall(SEASONS, m.group(1) or m.group(4))}
    return found


def posting_other_term(p, term):
    """True when a posting names a term in its title, or else in its text, and never the user's."""
    named = terms_named(p.get('role')) or terms_named(p.get('description'))
    return bool(term and named) and term.lower() not in named


def link_title(url):
    """The title part of a Workday link (".../job/City/Spring-2027-Co-op--Embedded-Software-Engineer_R26-3473"), which
    keeps words the lists' shortened titles drop ("Embedded Software Engineer Co-op"); '' for other sites."""
    u = urllib.parse.urlparse(str(url or ''))
    if 'myworkday' not in u.netloc.lower():
        return ''
    last = urllib.parse.unquote(u.path.rstrip('/').split('/')[-1])
    return re.sub(r'[-_]+', ' ', re.sub(r'_[A-Za-z0-9-]*\d[A-Za-z0-9-]*$', '', last)).strip()


def other_term(title, url, term):
    """True when the title names another term, or names none while its Workday link names another season. Only the
    season counts in a link: reposted requisitions keep old years ("Software-Engineer-Intern-Summer-2026" for a
    Summer 2027 posting, the user's queue 2026-11-19)."""
    if not term:
        return False
    if not title_term_ok(title, term):
        return True
    if re.search(r'\b(summer|fall|autumn|winter|spring|20\d{2})\b', str(title or '').lower()):
        return False
    season = term.split()[0].lower()
    named = set(re.findall(r'\b(summer|fall|autumn|winter|spring)\b', link_title(url).lower()))
    return bool(named) and season not in named and not (season == 'fall' and 'autumn' in named)


# Full-time jobs that reach the internship lists: "Engineer 1 New Grad - Software" (Shield AI), "Data Scientist New
# Grad" (Micron), and "Returning New Grad Software Engineer I (For Current/Previous HNTB Interns ONLY)" (HNTB,
# 2026-11-20). A title that also names an internship ("Aerospace Intern New Grad",
# "Entry-Level / Intern") is kept; "interns" inside a "for current or previous interns only" clause doesn't count.
NEW_GRAD = re.compile(r'\b(new[- ]?grad(uate)?s?|(recent|university|college) grad(uate)?s?|entry[- ]level)\b')
PAST_INTERNS = re.compile(r'\b(returning|current|previous|former|past)\b[^()]{0,40}\binterns?\b[^()]{0,12}\bonly\b|\breturning interns?\b'
                          r'|\bintern conversion\b')  # "Intern Conversion - Software Engineer": a full-time job for the company's own interns


def not_internship(title, term):
    """True for a title that isn't an internship the user can apply to: a new-grad job, or one only for the
    company's own past interns. Only for a profile with an internship term, like other_term()."""
    if not term:
        return False
    t = str(title or '').lower()
    if PAST_INTERNS.search(t):
        return True
    return bool(NEW_GRAD.search(t)) and not re.search(r'\b(interns?|internships?|co-?ops?)\b', t)


# "Postdoctoral Researcher" too. Not "MS" alone: Marvell's "AI-Native Development Platform Engineer Intern, MS" asks
# for "a Bachelor's or Master's Degree" (the user applied, 2026-11-07); the posting's own lines decide (fetch_posting).
GRAD_TITLE = re.compile(r'\b(ph\.?\s?d|doctoral|doctorate|master\'?s|masters|mba|postdoc\w*|post-doctoral)\b')
UNDERGRAD_TITLE = re.compile(r'\b(bachelor\w*|undergrad\w*|under-graduate\w*|bs|ba)\b')
# "Graduate Intern", "Graduate Co-op", "Graduate Research Assistant", "Internship - Data Science - Graduate": roles for
# graduate students (all 159 such titles on the four lists on 2026-11-21; a few more are full-time graduate jobs,
# "Graduate Engineer", also not for an undergraduate). "Grad Intern" the same (The Aerospace Corporation, Amgen).
# Not "new/recent/college graduate" (not_internship's), a graduation year or date ("Grad Year: Spring 2028",
# "graduating 2027"), "must graduate by ...", or "Data Scientist Intern - Grad Conversion" (an internship that turns
# into a new-grad job). A year before it still counts: CVS lists "... Summer 2027 Undergrad" and "... Summer 2027
# Graduate" as two postings.
NOT_GRAD_ROLE = re.compile(r'\b(new|recent|college|university)\s+grad(uate)?s?\b|\bgrad(uate)?\s+(year|date|by|in|between|before|after|from)\b'
                           r'|\bgrad(uate)?\W+conversion\b|\b(will|to|must|expected to)\s+graduate\b')


def graduate_title(title):
    t = NOT_GRAD_ROLE.sub(' ', str(title or '').lower())
    return bool(re.search(r'\bgrad(uate)?\b', t))


# "Research Scientist Intern" is a PhD student's role: of the user's tracker rows with the title by 2026-12-15, 9 were
# skipped (Meta x5 PhD-only, among others) and the one sent was an "Applied Research Scientist Intern".
RESEARCH_SCIENTIST = re.compile(r'(?<!applied )\bresearch scientists?\b')


def title_rules_out(title, degree):
    """True when the title asks for a graduate degree or a graduate student, which an undergraduate isn't
    ("Master's", "PhD", "Graduate Intern", "Research Scientist Intern")."""
    t = str(title or '').lower()
    return (degree in ("Bachelor's", "Associate's") and bool(GRAD_TITLE.search(t) or graduate_title(t) or RESEARCH_SCIENTIST.search(t))
            and not UNDERGRAD_TITLE.search(t))


MONTH_WORD = r'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?'


def link_words(url):
    """The words a link spells out, for postings the fetch can't read ("jobs.bombardier.com/job/Wichita-Software-
    Engineering-Intern-%28Year-round%29-KS-67209/1459029933" says Year-round; the list's title didn't). The longest
    part of the path with three or more words; Workday links as link_title(). '' when there are none."""
    if link_title(url):
        return link_title(url)
    u = urllib.parse.urlparse(str(url or ''))
    best = ''
    for seg in u.path.split('/'):
        words = re.sub(r'[-_+]+|%20', ' ', urllib.parse.unquote(seg)).strip()
        # Words of letters only, so IDs ("9cc07826-a8bc-4ad4-...") don't count.
        if len(re.findall(r'(?<![A-Za-z0-9])[A-Za-z]{2,}(?![A-Za-z0-9])', words)) >= 3 and len(words) > len(best):
            best = words
    # "May-August" lost its dash with the others; put it back between two month names for title_early().
    best = re.sub(rf'\b({MONTH_WORD})\s+(?=({MONTH_WORD})\b)', r'\1 - ', re.sub(r'\s+', ' ', best), flags=re.I)
    return best


# ---- the user's own limits on the queue: profile.json's roleTypes ("software, data") and skipCompanies ----

# What kind of role a job title names. SimplifyJobs' categories put "Industrial Engineering Intern" under AI/ML/Data and
# "Embedded Software Engineer" under Hardware (the user's queue, 2026-11-19), so the title decides. Strong words
# ("software", "machine learning") name a kind outright, even beside another ("Hardware/Software Integration"). Weak
# words ("cloud", "AI", "technology") count unless a hardware, trading or product word is there too: checked against
# the 389 titles a batch moved by hand as not software (2026-11-17), counting them anyway had kept "Cloud Hardware
# Development Engineer", "AI Product Manager" and "... St. Cloud". A title that names no kind ("Systems Engineer
# Intern") is kept: it can't tell.
STRONG = {
    'software': re.compile(r'\b(software|sw|swe|sde|sdet|developers?|software development|programm(er|ing)|full[- ]?stack|devops|'
                           r'site reliability|sre|application development|app development|cyber ?security|security engineer\w*|'
                           r'test automation|quality assurance|qa|forward deployed|computer science|database|linux|windows engineer|'
                           r'gameplay|coding|graphics engineer\w*|tools engineer\w*|compilers?|python|java|javascript|typescript|c\+\+|'
                           r'quant\w* develop\w*|engineering summer analyst)(?![\w+])'),
    'data': re.compile(r'\b(machine learning|ml|aiml|deep learning|computer vision|nlp|natural language|llms?|genai|data scien\w*|'
                       r'data engineer\w*|data analy\w*|analytics|statistic\w*|biostatistic\w*)\b'),
    'hardware': re.compile(r'\b(hardware|electrical|electronics|firmware|fpga|asic|rtl|vlsi|analog|rf|rfid|circuits?|pcb|mechanical|'
                           r'industrial engineer\w*|process engineer\w*|civil|structural|bridge design|water infrastructure|roadway|highway|transportation (engineer\w*|planning)|aerospace|failure analysis|layout|optical|'
                           r'photonics?|lasers?|plasma|mixed signal|voltage|power electronics|device engineer\w*|test engineer\w*|'
                           # chip, RF and electronics work whose titles name no "hardware" word (the user's skips, 2026-12)
                           r'ic|rfic|radio frequency|power amplifiers?|antennas?|microwave|physical design|design verification|'
                           r'dv engineer\w*|functional validation|static timing|sta|dft|design for test|emulation|'
                           r'signal integrity|power integrity|digital design|'
                           r'electronic (design|systems?)(?! automation)|'  # EDA tools are software
                           r'cpu architecture|ssd|component engineer\w*|integration (&|and) test|test bench|power systems|plc)\b'),
    'product': re.compile(r'\b(product manag\w*|product owner|program manag\w*|project manag\w*|product design\w*|ux|'
                          r'product planning|product line|(?<!data )product (intern|internship)s?)\b'),  # not "Data Product Internship"
    'quant': re.compile(r'\b(trading|traders?|quants?|quantitative (research\w*|trad\w*|analyst|analysis|strateg\w*|finance|modell?ing))\b'),
    # Departments and fields: a weak software or data word beside one still fits ("Financial AI Engineering Intern",
    # "Manufacturing AI Intern"); alone ("Marketing Analyst Intern") it doesn't.
    'other': re.compile(r'\b(finance|financial|accounting|accountant|audit\w*|tax|marketing|sales|human resources|hr|recruit\w*|'
                        r'talent acquisition|talent management|legal|business development|supply chain|logistics|procurement|'
                        r'consult\w*|account manag\w*|actuar\w*|underwrit\w*|investment|banking|graphic design\w*|clinical|nurs\w*|'
                        r'pharm\w*|biolog\w*|chemist\w*|chemical|manufacturing|industrial|semiconductor\w*|silicon|chips?|materials?|'
                        r'packaging|battery|thermal|assembly|'
                        r'e-?commerce|customer experience|cx|econom\w*|compliance|claims|change management|merchandis\w*|'
                        r'store (executive|manager|operations|leadership)|revenue operations|business insights|business research|'
                        r'oversight|regulatory|real estate|construction|estimating|advertising|brand|designers?|product support|'
                        r'service engineering|'
                        # "Quantum Physicist Intern", "Physics Intern": lab science (all 4 such tracker rows skipped, 2026-12-15);
                        # "Software Engineer - Math/Physics" still fits through "Software"
                        r'physicists?|physics)\b'),
}
WEAK = {
    'software': re.compile(r'\b(web|mobile|ios|android|cloud|aws|azure|platform (engineer\w*|reliability)|infrastructure|front[- ]?end|back[- ]?end|ui|'
                           r'development engineer\w*|applications? engineer\w*|automation engineer\w*|information technology|'
                           # "Risk Tech Internship", "Tech Art Intern"; not "Global Frontier Tech Recruitment Program"
                           r'technology|tech (art )?(intern|internship)s?|games?)\b'),
    'data': re.compile(r'\b(data|ai|artificial intelligence|generative|business intelligence|power bi|scientists?|research engineer\w*|'
                       r'robot\w*|autonomy|autonomous|perception|predictive|model(l)?er|model(l)?ing)\b'),
    # Words that name another kind of work loosely: beside a weak software or data word ("IT Operations Engineer",
    # "Data-Driven Sustainability") the title still fits; alone ("Summer Analyst Intern") it doesn't.
    'other': re.compile(r'\b(people|business analyst|business operations|business strategy|strategy|operations|communications|'
                        r'sustainability|environmental|safety|policy|customer|summer analyst|'
                        # hardware work alone ("Reliability Intern", "Design Engineer Intern - HBM", "Characterization
                        # Engineer Co-op"), software beside a software word ("Cloud Reliability Engineer", "Frontend
                        # Design Engineer")
                        r'reliability|design engineer\w*|characterization)\b'),
}
PRODUCT_JOB = re.compile(r'\b(product manag\w*|product owner|program manag\w*|project manag\w*)\b')  # a PM role whatever else it says
# A writing role whatever else it says: "Technical Writer Intern, Developer Experience" counted as software through
# "Developer" (Together AI, 2026-11-20).
WRITER_JOB = re.compile(r'\b(technical writ\w*|writers?|copywrit\w*|tech(nical)? publications)\b')


def role_kinds(text):
    """(kinds named by strong words, kinds named only by weak words) in a job title."""
    raw = str(text or '')
    low = raw.lower().replace('/', ' / ')
    strong = {k for k, rx in STRONG.items() if rx.search(low)}
    weak = {k for k, rx in WEAK.items() if rx.search(low)}
    if re.search(r'\bIT\b', raw):  # "IT Intern"; lowercase "it" is a word
        weak.add('software')
    if re.search(r'\bBI\b', raw):  # "BI Analyst Intern"
        weak.add('data')
    return strong, weak - strong


def role_types(text):
    """Every kind of role a job title (or a roleTypes entry like "AI/ML") names: software, data, hardware, product,
    quant, other."""
    strong, weak = role_kinds(text)
    return strong | weak


def wanted_roles(profile):
    """The kinds of role profile.json's roleTypes asks for ("software, AI/ML, data"); empty means every kind."""
    out = set()
    for x in profile_list(profile.get('roleTypes')):
        k = norm(x)
        out |= role_types(x) | ({{'pm': 'product'}.get(k, k)} & set(STRONG))  # "product" alone names no title words
    return out - {'other'}


def role_fits(title, wanted):
    """True when the title names a wanted kind of role (or nothing is asked), False when it names other kinds, None
    when it names none."""
    if not wanted:
        return True
    if 'product' not in wanted and PRODUCT_JOB.search(str(title or '').lower()):
        return False
    if WRITER_JOB.search(str(title or '').lower()):
        return False
    strong, weak = role_kinds(title)
    if strong & wanted:
        return True
    if weak & wanted and not (strong - wanted - {'other'}):  # a department beside it is fine; hardware, trading or PM aren't
        return True
    return False if strong or weak else None


# SimplifyJobs' own category, only for a title that names no kind of role: its Product and Quant listings with such
# titles are product and business roles and trading risk ("Product Analyst Intern", "Quantitative Risk Intern": 77 of
# the open listings on 2026-12-08). Not Hardware: 7 of the user's applications from 2026-11-17 on (software and data
# only) were such titles filed under Hardware ("Camera Host Tools Intern", "Intern, ADAS Systems"); the picker's
# hardware check (fetch_posting.py, reads_hardware) reads those postings instead.
CATEGORY_KINDS = {'Product': 'product', 'Product Management': 'product', 'Quant': 'quant'}


def listing_fits(title, url, wanted, category=None):
    """role_fits() for a listing or queue line: when the title names no kind of role, the words of its Workday link
    (which the lists shorten, "RF-Module-Design-Summer-Intern") decide, then the list's category."""
    fit = role_fits(title, wanted)
    if fit is not None or not wanted:
        return fit
    words = link_title(url)
    if words and role_fits(words, wanted) is not None:
        return role_fits(words, wanted)
    kind = CATEGORY_KINDS.get(category or '')
    return False if kind and kind not in wanted else None


def cached_categories():
    """{posting key: SimplifyJobs category} from the list's last download in the temp folder, whatever its age, so
    --tidy stays offline; {} when there is none. Categories rarely change, and listing_fits() uses them only for
    titles that name no kind of role."""
    try:
        with open(os.path.join(tempfile.gettempdir(), SIMPLIFY_CACHE), encoding='utf-8') as f:
            listings = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for x in listings if isinstance(listings, list) else []:
        if x.get('category'):
            for k in posting_keys(x.get('url'), x.get('company_name')):
                out[k] = x['category']
    return out


def degree_rules_out(title, url, degree):
    """title_rules_out() on the title or on its Workday link's words ("...-Data-Engineering-Grad-Intern_R017436",
    listed as "Computer Science/Data Engineering Intern")."""
    return title_rules_out(title, degree) or title_rules_out(link_title(url), degree)


def role_words(wanted):
    """'software or data', for notes and reports."""
    return ' or '.join(k for k in ('software', 'data', 'hardware', 'product', 'quant') if k in wanted)


def profile_list(value):
    """Items of a profile field written as a list in one string ("Northwind Labs, Fabrikam")."""
    return [x.strip() for x in re.split(r'[,;\n]+', str(value or '')) if x.strip()]


def skip_names(profile):
    return {bare_name(x) for x in profile_list(profile.get('skipCompanies'))} - {''}


def skip_listed(company, names):
    """True when the company is one profile.json's skipCompanies names ("Contoso" covers "Contoso Energy")."""
    b = bare_name(company)
    return bool(b) and any(b == s or b.startswith(s + ' ') for s in names)


def skip_sites(profile):
    """profile.json's skipSites as bare host names: "https://www.UltiPro.com/" is "ultipro.com", "UKG" is "ukg"."""
    out = set()
    for x in profile_list(profile.get('skipSites')):
        host = re.sub(r'^[a-z]+://', '', x.lower()).split('/')[0]
        out.add(re.sub(r'^www\.', '', host))
    return out - {''}


def site_listed(url, sites):
    """True when the link is on a site profile.json's skipSites names: application sites the user can't sign in
    to (UKG's UltiPro, 2026-11-21). "ultipro.com" covers recruiting2.ultipro.com; a name without a dot ("ukg")
    matches any part of the host (northwind.rec.pro.ukg.net)."""
    host = urllib.parse.urlparse(str(url or '')).netloc.lower().split(':')[0]
    if not host or not sites:
        return False
    return any((host == s or host.endswith('.' + s)) if '.' in s else s in host.split('.') for s in sites)


def profile_term(profile):
    m = re.search(r'(summer|fall|winter|spring)\s+(20\d{2})', str(profile.get('internshipTerm', '')), re.I)
    return f'{m.group(1).title()} {m.group(2)}' if m else None


def load_profile(folder):
    p = os.path.join(folder, 'profile.json')
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def below_senior(profile, term):
    """True for freshmen, sophomores and juniors; False for seniors and graduate students; None if unknown."""
    st = str(profile.get('classStanding') or '').lower()
    if st:
        if re.search(r'senior|fourth|4th|final|grad', st):
            return False
        if re.search(r'fresh|first|1st|soph|second|2nd|junior|third|3rd', st):
            return True
    grad = str(profile.get('expectedGraduation') or ((profile.get('education') or [{}])[0] or {}).get('end', ''))
    gy, ty = re.search(r'(20\d{2})', grad), re.search(r'(20\d{2})', term)
    if gy and ty:
        return int(gy.group(1)) > int(ty.group(1))
    return None


def location_match(locations, prefs):
    if not prefs:
        return True
    locs = [l.lower() for l in locations]
    for p in prefs:
        q = p.strip()
        if re.fullmatch(r'[A-Za-z]{2}', q) and q.upper() == q:  # state code like CA
            if any(re.search(rf',\s*{q.lower()}\b', l) for l in locs):
                return True
            continue
        ql = q.lower()
        if ql == 'remote':
            if any('remote' in l for l in locs):
                return True
            continue
        for alias in CITY_ALIASES.get(ql, [ql]):
            if any(alias == l or alias in l for l in locs):
                return True
    return False


STATE_CODES = {'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'FL', 'GA', 'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME',
               'MD', 'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ', 'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA',
               'RI', 'SC', 'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY', 'DC', 'PR'}
US_PLACE = re.compile(r'\b(united states|usa|u\.s\.a?|nyc|new york|san francisco|sf|bay area|silicon valley|seattle|boston|chicago|'
                      r'austin|los angeles|washington,? d\.?c\.?|alabama|alaska|arizona|arkansas|california|colorado|connecticut|'
                      r'delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|'
                      r'massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|'
                      r'new mexico|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|'
                      r'south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming)\b|\bLA\b', re.I)
ABROAD = re.compile(r'\b(canada|united kingdom|uk|england|scotland|wales|ireland|germany|france|india|china|singapore|japan|korea|'
                    r'taiwan|hong kong|israel|netherlands|spain|portugal|poland|mexico|brazil|argentina|chile|colombia|australia|'
                    r'new zealand|switzerland|sweden|norway|denmark|finland|italy|austria|belgium|czechia|czech republic|romania|'
                    r'hungary|greece|turkey|vietnam|philippines|malaysia|indonesia|thailand|uae|united arab emirates|saudi arabia|'
                    r'egypt|nigeria|kenya|south africa|luxembourg|estonia|lithuania|ukraine|serbia|bulgaria|croatia|pakistan|qatar|'
                    r'costa rica|peru|london|toronto|vancouver|montreal|montréal|ottawa|waterloo|markham|calgary|burnaby|mississauga|'
                    r'dublin|berlin|munich|paris|amsterdam|zurich|zürich|geneva|tokyo|seoul|bangalore|bengaluru|hyderabad|pune|'
                    r'mumbai|chennai|gurgaon|gurugram|noida|tel aviv|sydney|melbourne|shanghai|beijing|shenzhen|taipei|warsaw|'
                    r'krakow|kraków|prague|madrid|barcelona|lisbon|stockholm|copenhagen|oslo|helsinki|milan|vienna|brussels|'
                    r'edinburgh|manchester|mexico city|são paulo|sao paulo|manila|kuala lumpur|bangkok|dubai)\b', re.I)
PROVINCE = re.compile(r',\s*(ON|BC|QC|AB|MB|SK|NS|NB|NL|PE)\b')


def home_is_us(profile):
    return norm(profile.get('authCountry') or profile.get('country')) in ('united states', 'usa', 'us', 'united states of america')


def outside_us(places):
    """True when the locations name only places outside the U.S. ("London, UK, Edinburgh, UK"), False when one is in
    the U.S., None when they don't say ("Remote"). SimplifyJobs writes U.S. places as "City, ST", "NYC" or "SF"."""
    text = ', '.join(places) if isinstance(places, (list, tuple)) else str(places or '')
    canada = re.search(r'\bcanada\b', text, re.I) or PROVINCE.search(text)
    codes = {c for c in re.findall(r',\s*([A-Z]{2})\b', text) if c in STATE_CODES and not (c == 'CA' and canada)}
    if codes or US_PLACE.search(text) or re.search(r'\bUS\b', text):
        return False
    if ABROAD.search(text) or canada:
        return True
    return None


def posting_abroad(place):
    """outside_us() for a posting's own location, its places separated by ";". A country at a place's end decides over a region's
    code before it: "Madrid, MD, Spain" isn't in Maryland."""
    places = [re.sub(r'\([^)]*\)', '', x).strip() for x in str(place or '').split(';')]
    return all(ABROAD.fullmatch(x.rsplit(',', 1)[-1].strip()) or outside_us(x) for x in places)


def tracker_index(folder):
    """Each tracker row under every key that can recognize its posting: the link, its job ID, and company + role.
    By name alone, 54 tracker rows didn't match the same jobs on speedyapply, whose titles differ ("Software
    Engineering Intern - iOS - Summer 2027" for "Software Engineering Intern - iOS"). When rows share a key, one applied to
    wins, then one skipped for a reason that stands, then one skipped as closed."""
    path = os.path.join(folder, 'tracker.xlsx')
    tracked = {}
    if not os.path.exists(path):
        return tracked
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import tracker  # prints its own error and exits when openpyxl is missing
    tracker.lock_tracker(path)  # never read the workbook halfway through another call's save
    _, ws, _ = tracker.open_book(path)
    found = [tracker.read_links(ws, row) for row in tracker.rows(ws)]
    os.close(tracker._lock_fd)  # only read here, and a search goes on for a minute or more: let other calls save
    tracker._lock_fd = None
    for row in found:
        for k in posting_keys(row['posting_url'], row['company']) | {name_key(row['company'], row['role'])}:
            if k and (k not in tracked or standing(row) < standing(tracked[k])):
                tracked[k] = row
    return tracked


def read_lines(path):
    with open(path, encoding='utf-8-sig') as f:
        return f.read().splitlines()


def jobs_keys(path):
    """posting_keys of every link in jobs.txt, queued or done, and its lines."""
    if not os.path.exists(path):
        return set(), []
    lines = read_lines(path)
    keys = set()
    for l in lines:
        m = re.search(r'https?://\S+', l)
        if m:
            rest = l[m.end():]
            company = rest.split('#', 1)[1].split('|')[0].strip() if '#' in rest else None
            keys |= posting_keys(m.group(0), company)
    return keys, lines


UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
# Query parameters that say where a click came from or how the page is shown, not which job it is
TRACKING = re.compile(r'(utm_[a-z]+|gh_src|source|src|ref|referrer|lever-source|lever-origin|embed|in_iframe|mode|iis|iisn|'
                      r'ats|icims|lang|locale|mobile|needsredirect)$')  # SimplifyJobs adds ?ats=successfactors, ?icims=1&lang=en-us


# A Phenom careers page (careers.example.com/us/en/job/R1234/Data-Intern) works with and without the title at its end, and
# lists carry both.
PHENOM_JOB = r'/(?:global|[a-z]{2})/[a-z]{2}(?:[-_][a-z]+)?/job/([^/]*\d[^/]*)(?:/|$)'


def posting_keys(url, company=None):
    """Every way to recognize one posting behind different links.

    The same job turns up as boards.greenhouse.io/x/jobs/1 and job-boards.greenhouse.io/x/jobs/1?gh_src=...,
    as a company page with ?gh_jid=1, as an Ashby link with and without /application?embed=true, or as a Workday
    link whose location part differs. Comparing whole links missed those, so each link also yields its job ID.
    Lists disagree on links and titles too: speedyapply has amazon.jobs/jobs/10587999/apply where SimplifyJobs has
    amazon.jobs/en/jobs/10587999/<slug>, and us-careers-rivian.icims.com/jobs/33801/job where SimplifyJobs has
    careers.rivian.com/jobs/33801?icims=1, under a shorter title. iCIMS numbers its jobs per company, so its key
    holds the site (or, given `company`, the company name).
    """
    m = re.match(r'https?://(?:www\.)?([^/?#\s]+)([^?#\s]*)(?:\?([^#\s]*))?', str(url or '').strip().lower())
    if not m:
        return set()
    host, query = m.group(1), m.group(3) or ''
    path = re.sub(r'/(application|apply(/[a-z]+)?)$', '', m.group(2).rstrip('/'))  # form pages of the same posting
    # Keep the query except tracking: company pages put the job in it (open-positions/?gh_jid=1, jobs?id=2)
    params = sorted(p for p in query.split('&') if p and not TRACKING.match(p.split('=')[0]))
    keys = {host + path + ('?' + '&'.join(params) if params else '')}
    gh = re.search(r'(?:^|&)gh_jid=(\d+)', query)
    if host.endswith('greenhouse.io'):  # its embed form takes the ID as token=; elsewhere token= is something else
        gh = re.search(r'/jobs/(\d+)', path) or re.search(r'(?:^|&)token=(\d+)', query) or gh
    if gh:  # Greenhouse job IDs are unique across all boards, so a company page's gh_jid matches the board link
        keys.add('greenhouse:' + gh.group(1))
    # Dover posts one job as app.dover.io/apply/job/<id>/ and jobs.dover.com/<company>/<id> (SemiAnalysis, 2026-12-11).
    if host.endswith(('ashbyhq.com', 'lever.co', 'dover.io', 'dover.com')):
        u = re.search(UUID, path)
        if u:
            keys.add('uuid:' + u.group(0))
    if 'myworkday' in host:  # myworkdayjobs.com and myworkdaysite.com
        req = re.search(r'_([a-z0-9-]*\d[a-z0-9-]*)$', path)  # the link ends with the requisition: ..._R12345, ..._JR-004521
        parts = path.split('/')  # myworkdaysite.com links read /[en-US/]recruiting/<tenant>/<site>/job/...
        after = parts[parts.index('recruiting') + 1] if 'recruiting' in parts[:-1] else host
        tenant = host.split('.')[0] if 'myworkdayjobs' in host else after
        if req:  # requisition numbers repeat across companies, so the tenant is part of the key
            keys.add(f'workday:{tenant}:{req.group(1)}')
            # A company that posts one requisition on two of its career sites adds -1, -2... to the copy: Marvell's
            # MarvellCareers2 link ended _2605582 and its MarvellCareers copy _2605582-1, which went to a batch as a
            # new posting (2026-12-11). Only a one- or two-digit suffix: "JR-004521" and "R26-3473" are the numbers
            # themselves.
            base = re.sub(r'-\d{1,2}$', '', req.group(1))
            if base != req.group(1) and re.search(r'\d{4,}', base):
                keys.add(f'workday:{tenant}:{base}')
    if host.endswith('amazon.jobs'):
        a = re.search(r'/jobs/(\d+)', path)
        if a:
            keys.add('amazon:' + a.group(1))
    if host.endswith('smartrecruiters.com'):
        s = re.search(r'^/[^/]+/(\d{6,})', path)  # /<Company>/<posting id>[-slug]
        if s:
            keys.add('smartrecruiters:' + s.group(1))
    if host == 'apply.workable.com':  # /j/<code> and /<company>/j/<code>[/apply]
        w = re.search(r'/j/([0-9a-f]{10})(?:/|$)', path)
        if w:
            keys.add('workable:' + w.group(1))
    p = re.match(PHENOM_JOB, path)
    if p:
        keys.add(f'phenom:{host}:{p.group(1)}')
    if host == 'recruitingbypaycor.com':  # the posting and its form are two pages with the same ids
        p = re.search(r'(?:^|&)id=([0-9a-f]{32})(?:&|$)', query)
        if p:
            keys.add('paycor:' + p.group(1))
    if host.endswith('.csod.com'):  # Cornerstone: /careersite/<n>/home/requisition/<id> and .../requisition/<id>/application
        c = re.search(r'/requisition/(\d+)', path)
        if c:
            keys.add(f"cornerstone:{host.split('.')[0]}:{c.group(1)}")
    icims = host.endswith('icims.com') or host.endswith('jibeapply.com') or re.search(r'(?:^|&)icims=1', query)
    j = re.search(r'/jobs/(\d+)', path) if icims else None
    if j:
        if host.endswith('icims.com'):
            keys.add(f'icims:{host}:{j.group(1)}')
        if norm(company):
            keys.add(f'icims:{norm(company)}:{j.group(1)}')
    return keys


def name_key(company, role):
    return f'name:{norm(company)}|{norm(role)}' if norm(company) and norm(role) else None


# ---- one role posted under several links ----

# Companies post one role under several requisitions: DraftKings had "Analyst Intern (Summer 2027)" as JR14926,
# JR14927, JR15147, JR15148 and a referral-only JR15187, all Boston (SimplifyJobs, 2026-11-20); McDonald's had three
# links for one Software Development Engineer Intern in Chicago. Links and job IDs differ, so only the title, the
# company and the place tell them apart. The lists also rename titles ("Analytics Intern" for Workday's "Analyst
# Intern"), so a Workday link's own title words count as a second title, and the site can name another company
# (DraftKings' Workday says "Crown Holdings"), so one Workday site counts as one company.
GRAD_PART = re.compile(r'\b(?:grad(?:uation)?(?: year| date)?|class of|graduating(?: in)?)\s+((?:spring|summer|fall|autumn|winter)\s+)?(20\d\d)\b')
REQ_NUMBER = re.compile(r'\b(?:(?:jr|req|r)\s)?[a-z]*\d{4,}[a-z\d]*\b')  # "(JR0286834)", "JR-2604031", "_R12345", and years
ROLE_NOISE = {'summer', 'fall', 'autumn', 'winter', 'spring', 'referral'}


def role_key(title):
    """A title as a role, without what differs between postings of one role: the term ("- Summer 2027"), a
    requisition number and "Referral" (a referral-only copy). A graduation year stays: Twitch posts one role per
    graduating class ("(Grad Year: Winter 2027)", "(Grad Year: Spring 2028)"), each a separate application."""
    t = norm(title)
    grads = [' '.join(['grad'] + s.split() + [y]) for s, y in GRAD_PART.findall(t)]
    words = [{'internship': 'intern', 'internships': 'intern', 'interns': 'intern'}.get(w, w)
             for w in REQ_NUMBER.sub(' ', GRAD_PART.sub(' ', t)).split() if w not in ROLE_NOISE]
    return ' '.join(words + grads)


CITY_SAME = {'nyc': 'new york', 'new york city': 'new york', 'sf': 'san francisco', 'remote in usa': 'remote', 'remote in us': 'remote',
             'remote usa': 'remote', 'remote us': 'remote'}
STATE_NAMES = {'alabama', 'alaska', 'arizona', 'arkansas', 'california', 'colorado', 'connecticut', 'delaware', 'florida',
               'georgia', 'hawaii', 'idaho', 'illinois', 'indiana', 'iowa', 'kansas', 'kentucky', 'louisiana', 'maine',
               'maryland', 'massachusetts', 'michigan', 'minnesota', 'mississippi', 'missouri', 'montana', 'nebraska',
               'nevada', 'new hampshire', 'new jersey', 'new mexico', 'north carolina', 'north dakota', 'ohio', 'oklahoma',
               'oregon', 'pennsylvania', 'rhode island', 'south carolina', 'south dakota', 'tennessee', 'texas', 'utah',
               'vermont', 'virginia', 'washington', 'west virginia', 'wisconsin', 'wyoming'}
NOT_PLACE = {'us', 'usa', 'united states', 'united states of america', 'headquarters', 'hq', 'hybrid', 'onsite', 'on site',
             'in office', 'multiple locations', 'various locations', 'nationwide'}


def place_set(text):
    """The cities in a location, however it's written: "Seattle, WA, Menlo Park, CA" (a queue note: places joined by
    commas), "Hillsboro OR; Folsom/Santa Clara CA" (a tracker row), "Boston, MA (Full time)" or "USA - Massachusetts
    - Cambridge (320 Bent Street)" (fetched postings). States, countries and work modes aren't cities."""
    found = set()
    text = re.sub(r'\([^)]*\)', ' ', str(text or ''))  # "(Full time)", "(Hybrid)", a street address
    for part in re.split(r'[;,/|]|\s+-\s+|-(?=[A-Z])|\s+(?:or|and)\s+', text):
        part = re.sub(r'\s+[A-Z]{2}$', '', part.strip())  # "Hillsboro OR"
        n = norm(part)
        if not n or part.upper() in STATE_CODES or n in STATE_NAMES or n in NOT_PLACE or n.isdigit():
            continue
        found.add(CITY_SAME.get(n, n))
    return found


def same_place(a, b):
    """Two place_set()s that name one city, or one that names none. Whole words count too: a tracker row's "SSC Irving TX" or
    "Denver-18 Street" is the lists' "Irving" or "Denver"."""
    return not a or not b or any(f' {x} ' in f' {y} ' or f' {y} ' in f' {x} ' for x in a for y in b)


def named_here(names, x):
    """True when `names` ({name_key: [place_set]}) has the listing's company and title in its city. One title is often posted
    once per city, each its own job, so the name alone isn't enough."""
    here, key = place_set(', '.join(x.get('locations') or [])), name_key(x.get('company_name'), x.get('title'))
    return bool(key) and any(same_place(here, p) for p in names.get(key, []))


def add_name(names, x):
    names.setdefault(name_key(x.get('company_name'), x.get('title')), []).append(place_set(', '.join(x.get('locations') or [])))


def same_company(a, b):
    """One company under two spellings, by whole leading words: "Veeam" and "Veeam Software", not "HP" and "HPE". Spaces alone
    don't tell two apart ("JPMorganChase")."""
    a, b = bare_name(a), bare_name(b)
    return bool(a and b) and (a.replace(' ', '') == b.replace(' ', '') or a.startswith(b + ' ') or b.startswith(a + ' '))


def workday_site(url):
    return next((k.split(':')[1] for k in posting_keys(url) if k.startswith('workday:')), None)


def role_posting(companies, titles, place, url, row=None):
    """What same_role() compares. `companies` and `titles` may hold several spellings (a queue note's and the
    fetched posting's). A Workday link's own title is added, except for a tracker row (`row`): T-Mobile posted two
    teams as "Summer-2027-Software-Engineering-Internship" (REQ380734, REQ380739), and a tracker row's role, written
    from the posting, can name the team where the link can't."""
    names = [c for c in ([companies] if isinstance(companies, str) else companies) if c]
    keys = {role_key(t) for t in list(titles) + ([] if row else [link_title(url)]) if t} - {''}
    return {'companies': names, 'keys': keys, 'places': place_set(place), 'site': workday_site(url), 'row': row}


def same_role(a, b):
    """Two postings are one role: a title in common (role_key), the same company (or Workday site) and a city in
    common. A place left blank counts as the same; different cities don't (one title per city is a real choice)."""
    if not a['keys'] & b['keys']:
        return False
    if not (a['site'] and a['site'] == b['site']) and not any(same_company(x, y) for x in a['companies'] for y in b['companies']):
        return False
    return same_place(a['places'], b['places'])


def role_index(postings):
    index = {}
    for p in postings:
        for k in p['keys']:
            index.setdefault(k, []).append(p)
    return index


def find_same_role(p, index):
    """The first posting in `index` that is the same role as `p`, else None."""
    return next((q for k in p['keys'] for q in index.get(k, []) if q is not p and same_role(p, q)), None)


def applied_roles(rows):
    """role_index of the tracker rows the user applied to or is applying to. Skipped rows don't count: a closed
    posting's twin is worth a try."""
    return role_index(role_posting(r.get('company'), [r.get('role')], r.get('location'), r.get('posting_url'), r)
                      for r in rows if not was_skipped(r))


def was_skipped(row):
    return str(row.get('status') or '').strip().lower() == 'skipped'


# A skip reason that says only that the posting had closed. Any other reason beside it ("Posting closed; also no F-1") stands.
CLOSED_WORDS = re.compile(r'\b(closed|no longer|not found|unposted|expired|been filled|taken down)\b', re.I)
OTHER_WORDS = re.compile(r"\b(submitted|applied|citizen\w*|clearance|visas?|f-?1|cpt|opt|sponsor\w*|permanent|u\.?s\.? persons?|itar|graduates?|ph\.?d|"
                         r"master\w*|mba|part-?time|school year|year-round|before|not (a |an )?(software|wanted|data)|hardware|duplicate|same role|limit|work)\b", re.I)


def only_closed(reason):
    return bool(CLOSED_WORDS.search(reason)) and not OTHER_WORDS.search(reason)


def standing(row):
    """0 for a tracker row applied to (or on its way), 1 for one skipped for a reason that stands, 2 for one skipped as closed."""
    return 0 if not was_skipped(row) else 2 if only_closed(f"{row.get('next_step') or ''} {row.get('notes') or ''}") else 1


def skipped_names(rows):
    """{name_key: [(row, its place_set)]} of the tracker's Skipped rows."""
    names = {}
    for r in rows:
        if was_skipped(r):
            names.setdefault(name_key(r.get('company'), r.get('role')), []).append((r, place_set(r.get('location'))))
    return names


def done_kind(line):
    """What a line below '# done' says: 'closed', 'see tracker' (no reason of its own), or 'stands' (any other)."""
    rest = re.sub(r'^\s*https?://\S+\s*#?', '', line).replace(' # ', ' | ')
    parts = [x.strip() for x in rest.split('|')]
    said = [x for x in (parts[3:] if len(parts) > 3 else parts if len(parts) == 1 else parts[2:])
            if x and not re.match(rf"(posted|fame|picked|held: (2 per company|one per)|{DATES_OFF}|{REOPENED})\b", x)]
    text = ' '.join(said)
    return 'see tracker' if not text or re.fullmatch(r'(skipped: )?already in the tracker', text) else 'closed' if only_closed(text) else 'stands'


class Handled:
    """What was already done about a job: the tracker's rows, and the lines of jobs.txt."""

    def __init__(self, tracked, lines):
        rows = list({id(r): r for r in tracked.values()}.values())
        self.tracked, self.applied, self.skipped, self.lines = tracked, applied_roles(rows), skipped_names(rows), {}
        done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
        rank = ['closed', 'see tracker', 'stands']
        for i, line in enumerate(lines):
            m = re.search(r'https?://\S+', line)
            if m:
                kind, q = 'stands' if i < done_at else done_kind(line), note_parts(line)
                for k in posting_keys(m.group(0), q[1] if q else None):
                    self.lines[k] = max(kind, self.lines.get(k, 'closed'), key=rank.index)
        self.waiting = role_index(role_posting(q[1], [q[2]], q[3], q[0]) for q in map(note_parts, lines[:done_at]) if q and q[2])

    def check(self, x, url):
        """(why the listing is left out, or None; whether the job had closed, so that it may be open again)."""
        keys = posting_keys(url, x.get('company_name'))
        here = role_posting(x.get('company_name'), [x.get('title')], ', '.join(x.get('locations') or []), url)
        rows = [self.tracked[k] for k in keys if k in self.tracked]
        rows += [r for r, place in self.skipped.get(name_key(x.get('company_name'), x.get('title')), []) if same_place(here['places'], place)]
        if any(standing(r) < 2 for r in rows):
            return 'already_tracked', False
        said = {self.lines[k] for k in keys if k in self.lines}
        if 'stands' in said or ('see tracker' in said and not rows):
            return 'already_in_jobs_txt', False
        if find_same_role(here, self.applied):
            return 'same_role_applied', False
        if find_same_role(here, self.waiting):
            return 'same_role_queued', False
        return None, bool(rows or said)


def note_parts(line):
    """(link, company, title, place) of a jobs.txt line with a note ("<link>  # Company | Title | Place | ..."), else None."""
    m = re.search(r'https?://\S+', line)
    rest = line[m.end():] if m else ''
    if not m or '#' not in rest:
        return None
    parts = [p.strip() for p in rest.split('#', 1)[1].split('|')] + ['', '']
    return m.group(0), parts[0], parts[1], parts[2] if not re.match(r'(posted|fame|picked|held|skipped)\b', parts[2]) else ''


# ---- queue order: best-known companies first ----

# Level 1: big tech, AI labs, top trading firms and household names. Seeded with every company SimplifyJobs (its
# "FAANG+" mark) or speedyapply (its FAANG+ and Quant tables) marked on 2026-11-11, plus the ones those marks
# miss (SimplifyJobs marks only companies with a row open that day, so Jane Street and Apple weren't marked).
# speedyapply's tables add to it on every run. A name matches a company name that starts with it ("Citadel"
# covers "Citadel Securities"; "The Walt Disney Company" is checked without "The").
FAME_NAMES = [
    'Adobe', 'Airbnb', 'Amazon', 'AMD', 'American Express', 'Anthropic', 'Apple', 'Atlassian', 'Belvedere Trading', 'Block',
    'Bloomberg', 'ByteDance', 'Capital One', 'Cisco', 'Citadel', 'Cloudflare', 'Coinbase', 'CrowdStrike', 'D. E. Shaw',
    'Databricks', 'Datadog', 'Dell Technologies', 'Discord', 'Disney', 'DoorDash', 'Dropbox', 'Duolingo', 'Epic Games', 'Figma',
    'Five Rings', 'Goldman Sachs', 'Google', 'HP', 'Hudson River Trading', 'IBM', 'IMC', 'Instacart', 'Intel', 'Jane Street',
    'JPMorgan', 'JPMorganChase', 'Jump Trading', 'LinkedIn', 'Lyft', 'Mastercard', 'Meta', 'Microsoft', 'Morgan Stanley', 'Netflix', 'Notion',
    'NVIDIA', 'OpenAI', 'Optiver', 'Oracle', 'Palantir', 'PayPal', 'Pinterest', 'Plaid', 'Qualcomm', 'Ramp', 'Reddit',
    'Riot Games', 'Rippling', 'Rivian', 'Robinhood', 'Roblox', 'Salesforce', 'Scale AI', 'Schonfeld', 'ServiceNow', 'Shopify',
    'Snap', 'Snowflake', 'SpaceX', 'Spotify', 'Square', 'Stripe', 'Susquehanna', 'Tesla', 'TikTok', 'Tinder', 'Twitch',
    'Two Sigma', 'Uber', 'Visa', 'Walmart', 'Walt Disney', 'Waymo', 'Zoom',
]
# Companies whose names start with a level-1 name but aren't that company
FAME_NOT = {'apple bank'}
FAME_TAG = re.compile(r'\s*\|\s*fame [1-4]\b')


def bare_name(company):
    words = norm(company).split()
    return ' '.join(words[1:] if words[:1] == ['the'] else words)


def fame_table(simplify, speedy):
    """What fame_level() needs: the level-1 names, and each company's count of open-or-closed U.S. listings on
    SimplifyJobs since its list started (a measure of how big an employer it is)."""
    names = {bare_name(n) for n in FAME_NAMES} | {bare_name(x['company_name']) for x in speedy if x.get('faang') or x.get('quant')}
    counts = {}
    for x in simplify:
        if outside_us(x.get('locations') or []) is not True:
            c = norm(x.get('company_name'))
            counts[c] = counts.get(c, 0) + 1
    return names - {''}, counts


def fame_level(company, table):
    """1 best known (FAME_NAMES), 2 for 30+ U.S. listings, 3 for 8 to 29, 4 for the rest."""
    names, counts = table
    b = bare_name(company)
    if not b:
        return None
    if not any(b == x or b.startswith(x + ' ') for x in FAME_NOT) and any(b == n or b.startswith(n + ' ') for n in names):
        return 1
    n = counts.get(norm(company), 0)
    return 2 if n >= 30 else 3 if n >= 8 else 4


def queue_line(line):
    """(company, posted 'YYYY-MM-DD' or '', fame level or None) for a queued line with a note, else None."""
    m = re.search(r'https?://\S+', line)
    rest = line[m.end():] if m else ''
    if not m or '#' not in rest:
        return None
    note = rest.split('#', 1)[1]
    parts = [p.strip() for p in note.split('|')]
    posted = next((re.search(r'\d{4}-\d{2}-\d{2}', p).group(0) for p in parts if re.match(r'posted \d{4}-\d{2}-\d{2}', p)), '')
    tag = re.search(r'\|\s*fame ([1-4])\b', note)
    return parts[0], posted, int(tag.group(1)) if tag else None


DATES_OFF = "dates don't match"  # a queue note's mark for a job whose dates don't fit the user's (applyDespiteDates)


REOPENED = 'open again'  # a queue note's mark for a job that was skipped as closed and was read open since


def skip_forgiven(line):
    """True for a line whose job the tracker may hold as Skipped for a reason that no longer counts: its dates, or a closed posting."""
    return dates_off(line) or REOPENED in [x.strip().lower() for x in line.split('|')[1:]]


def dates_off(line):
    return DATES_OFF in [x.strip().lower() for x in line.split('|')[1:]]


def mark_dates(line):
    """The line marked so that it waits behind the jobs whose dates fit. A line without a note is left as it is."""
    return f'{line.rstrip()} | {DATES_OFF}' if queue_line(line) and not dates_off(line) else line


def with_fame(line, level):
    """The line with its note's fame tag set to `level`."""
    return FAME_TAG.sub('', line).rstrip() + f' | fame {level}' if level and queue_line(line) else line


def retag(line, table):
    """The line with its fame level worked out again. Without SimplifyJobs' counts (its download failed), levels
    2 to 4 can't be told apart, so a line keeps the tag it has unless it's level 1."""
    q = queue_line(line)
    if not q:
        return line
    level = fame_level(q[0], table)
    if not table[1] and level != 1 and q[2]:
        return line
    return with_fame(line, level)


def recent_counts(tracked):
    """Tracker rows per company added today, Skipped ones left out (batch.md's two-per-company limit). Only today:
    the user asked for one day (2026-11-24; it had been today and yesterday). Tracker dates have no time, so a batch
    just after midnight no longer counts the evening's rows."""
    today = dt.date.today()
    counts = {}
    for row in {id(r): r for r in tracked.values()}.values():
        m = re.search(r'(\d{4})-(\d{2})-(\d{2})', str(row.get('date_added') or ''))
        if not m or str(row.get('status') or '').strip().lower() == 'skipped':
            continue
        if dt.date(*map(int, m.groups())) == today:
            c = norm(row.get('company'))
            counts[c] = counts.get(c, 0) + 1
    return counts


def sort_queue(lines, recent):
    """jobs.txt's lines with the queue (above '# done') in the order batches should take it.

    Lines without a note (links the user added by hand) and lines without a link stay on top as they were. The
    rest go by fame level, one line per company per round within a level, newest first within a company. A batch
    takes at most two postings per company, counting the company's tracker rows from today, so a
    company only keeps as many places at the top as that limit leaves; its other lines follow every company's
    first ones. Without that, a batch fetching the top of the queue got lines it then had to hold (simulated:
    a third batch of six picked nothing). Ties go by link, so sorting twice changes nothing.

    Jobs marked DATES_OFF come after all of that, in the same order among themselves (the user's call, 2026-12-27).
    """
    done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
    top, items = [], []
    for line in lines[:done_at]:
        q = queue_line(line)
        if q:
            items.append({'line': line, 'company': norm(q[0]), 'posted': q[1], 'level': q[2] or 4,
                          'url': re.search(r'https?://\S+', line).group(0)})
        elif line.strip():
            top.append(line)
    seen, queue = {}, top
    for off in (False, True):
        part, ranked = [i for i in items if dates_off(i['line']) == off], []
        for level in sorted({i['level'] for i in part}):
            groups = {}
            for i in sorted((i for i in part if i['level'] == level), key=lambda i: i['url']):
                groups.setdefault(i['company'] or i['url'], []).append(i)
            for g in groups.values():
                g.sort(key=lambda i: i['posted'], reverse=True)  # stable: equal dates keep link order
            order = sorted(sorted(groups), key=lambda k: groups[k][0]['posted'], reverse=True)
            for r in range(max((len(g) for g in groups.values()), default=0)):
                ranked += [groups[k][r] for k in order if len(groups[k]) > r]
        first, rest = [], []
        for i in ranked:
            k = i['company'] or i['url']
            (first if seen.get(k, 0) < max(0, 2 - recent.get(i['company'], 0)) else rest).append(i)
            seen[k] = seen.get(k, 0) + 1
        queue = queue + [i['line'] for i in first + rest]
    return queue + (['', '# done'] + lines[done_at + 1:] if done_at < len(lines) else [])


QUEUE_WAIT = 45  # seconds; a pick of ten takes about a minute, and a call that waits longer than this can be cut off
_queue_fd = None  # closing it releases the lock


def lock_queue(path):
    """Wait until no other call is choosing from or rewriting this jobs.txt, then hold it until unlock_queue() or this process
    exits. False when another one still has it after QUEUE_WAIT seconds.

    The user sometimes runs two batches at once. On 2026-12-26 both read the queue before either had marked its picks, and both
    took the same two postings: a pick reads jobs.txt, spends a minute on the sites, and only then writes its marks. An OS lock
    in the temp folder, like tracker.py's (lock_tracker), so nothing is left behind after a crash.
    """
    global _queue_fd
    if _queue_fd is not None:
        return True
    key = hashlib.sha1(os.path.normcase(os.path.realpath(path)).encode('utf-8')).hexdigest()[:16]
    fd = os.open(os.path.join(tempfile.gettempdir(), f'internship-queue-{key}.lock'), os.O_RDWR | os.O_CREAT, 0o666)
    deadline = time.monotonic() + QUEUE_WAIT
    while True:
        try:
            if os.name == 'nt':
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _queue_fd = fd
            return True
        except OSError:
            if time.monotonic() > deadline:
                os.close(fd)
                return False
            time.sleep(0.2)


def unlock_queue():
    global _queue_fd
    if _queue_fd is not None:
        os.close(_queue_fd)
        _queue_fd = None


BUSY = {'ok': False, 'busy': True, 'error': 'Another batch is choosing from this jobs.txt right now. Nothing was changed: run the same command again.'}


def write_lines(path, lines):
    with open(path, 'w', encoding='utf-8') as f:  # rewrites jobs.txt in place; nothing is deleted
        f.write('\n'.join(lines) + '\n')


def sort_summary(lines):
    done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
    queued = [queue_line(l) for l in lines[:done_at]]
    levels = {}
    for q in queued:
        if q:
            levels[f'fame {q[2]}' if q[2] else 'no tag'] = levels.get(f'fame {q[2]}' if q[2] else 'no tag', 0) + 1
    top = [re.sub(r'\s+', ' ', l.split('#', 1)[1])[:90] for l in lines[:done_at] if queue_line(l)][:8]
    last = sum(map(dates_off, lines[:done_at]))
    return {'queued_by_fame': dict(sorted(levels.items())), **({'dates_dont_match': last} if last else {}), 'top_of_queue': top}


def tidy(folder):
    """Move links already in the tracker, or listed twice, below jobs.txt's '# done' line.

    The top of the queue goes stale when a run forgets to move what it processed, and each batch then re-checked
    every pick against tracker.xlsx with one-off scripts. Matching uses the link, its job ID, and the company and
    role from the line's note when the city is the same too (any status counts, Skipped included, except for a line
    skip_forgiven() covers), then same_role() against the rows not Skipped
    (another requisition of a role already applied to). Lines whose title isn't a kind of role
    profile.json's roleTypes asks for (listing_fits, with the categories of SimplifyJobs' last download), or names
    another term ("Spring 2027 Co-op"), go too; batches had done that
    by hand over several rounds. Lines are moved, never deleted. Then the queue is sorted (sort_queue) from the
    fame tags already in the notes.
    """
    jobs_path = os.path.join(folder, 'jobs.txt')
    if not os.path.exists(jobs_path):
        out({'ok': False, 'error': f'no jobs.txt in {folder}'}, 1)
    if not lock_queue(jobs_path):  # before the tracker's lock, which a pick also needs
        out(BUSY, 1)
    tracked = tracker_index(folder)

    lines = read_lines(jobs_path)
    done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
    keep, moved, seen = [], [], set()
    profile = load_profile(folder)
    us_only = home_is_us(profile)  # the user's call (2026-11-08): batches skip jobs outside the U.S.
    wanted, term = wanted_roles(profile), profile_term(profile)
    degree = degree_level(((profile.get('education') or [{}])[0] or {}).get('degree', ''))
    rows = list({id(r): r for r in tracked.values()}.values())
    applied, skipped = applied_roles(rows), skipped_names(rows)
    categories = cached_categories() if wanted else {}
    for line in lines[:done_at]:
        m = re.search(r'https?://\S+', line)
        if not m:
            keep.append(line)
            continue
        rest = line[m.end():]
        note = rest.split('#', 1)[1].strip() if '#' in rest else ''
        parts = [p.strip() for p in note.split('|')]
        links = posting_keys(m.group(0), parts[0] if note else None)
        # The same title at the same company in the same city counts as handled (the tracker row), but two queued lines
        # count as duplicates only by link or job ID: one title is often posted separately per city (Chicago, London), and
        # when one of two same-city copies closes the other is still worth having (the picker takes one at a time).
        q = note_parts(line)
        named = [r for r, place in skipped.get(name_key(q[1], q[2]), []) if same_place(place_set(q[3]), place)] if q and q[2] else []
        hit = next((r for r in [tracked[k] for k in links if k in tracked] + named if not (skip_forgiven(line) and was_skipped(r))), None)
        twin = find_same_role(role_posting(q[1], [q[2]], q[3], q[0]), applied) if q and q[2] else None
        if hit:
            moved.append((line, note or m.group(0), f"in tracker: {hit['id']} {hit['status']}".strip()))
        elif twin:
            r = twin['row']
            moved.append((line.rstrip() + f" | skipped: same role as tracker {r['id']} ({r['status']})", note,
                          f"in tracker: same role as {r['id']} {r['status']}"))
        elif links & seen:
            moved.append((line, note or m.group(0), 'listed twice'))
        elif us_only and len(parts) > 2 and outside_us(parts[2]):
            moved.append((line.rstrip() + ' | not in the U.S.', note, 'not in the U.S.'))
        elif len(parts) > 1 and listing_fits(parts[1], m.group(0), wanted, next((categories[k] for k in links if k in categories), None)) is False:
            moved.append((line.rstrip() + f' | skipped: not a {role_words(wanted)} role', note, 'not a wanted role'))
        elif len(parts) > 1 and other_term(parts[1], m.group(0), term):
            moved.append((line.rstrip() + ' | skipped: the title names another term', note, 'another term'))
        elif len(parts) > 1 and not_internship(parts[1], term):
            moved.append((line.rstrip() + ' | skipped: not an internship', note, 'not an internship'))
        elif len(parts) > 1 and degree_rules_out(parts[1], m.group(0), degree):
            moved.append((line.rstrip() + ' | skipped: graduate-only role', note, 'graduate-only role'))
        else:
            keep.append(line)
        seen |= links

    merged = lines
    if moved:
        while keep and not keep[-1].strip():
            keep.pop()
        merged = keep + ['', '# done'] + [l for l, _, _ in moved] + lines[done_at + 1:]
    # Re-sort from the fame tags the notes already carry, so this needs no download; untagged lines count as 4.
    merged = sort_queue(merged, recent_counts(tracked))
    if merged != lines:
        write_lines(jobs_path, merged)
    shown = [f'{n[:80]} ({why})' for _, n, why in moved[:10]]
    return {'ok': True, **sort_summary(merged), 'moved_below_done': len(moved),
            'in_tracker': sum(1 for *_, why in moved if why.startswith('in tracker')),
            'same_role_in_tracker': sum(1 for *_, why in moved if why.startswith('in tracker: same role')),
            'listed_twice': sum(1 for *_, why in moved if why == 'listed twice'),
            'not_in_us': sum(1 for *_, why in moved if why == 'not in the U.S.'),
            'not_a_wanted_role': sum(1 for *_, why in moved if why == 'not a wanted role'),
            'another_term': sum(1 for *_, why in moved if why == 'another term'),
            'not_an_internship': sum(1 for *_, why in moved if why == 'not an internship'),
            'graduate_only': sum(1 for *_, why in moved if why == 'graduate-only role'),
            'left_in_queue': sum(1 for l in keep if re.search(r'https?://', l)),
            'moved': shown + ([f'... {len(moved) - 10} more'] if len(moved) > 10 else [])}


# GitHub's file server answers 503 ("Backend.max_conn reached") now and then, for seconds or for minutes. On 2026-12-24 and
# twice on 2026-12-27 SimplifyJobs' list failed that way and the others didn't, and --append queued what they had without it:
# 207, 141 and 223 jobs, against 65 for the last one with the list. 52 of the 223 were closed and 14 for graduate students
# only, and by that evening 163 of the queue's 188 waiting jobs came from two such runs. So: four tries, then the last copy
# if it's under COPY_DAYS old, and without either nothing is added.
RETRY_AFTER = (3, 8, 15)  # seconds before each further try; the lists are downloaded side by side
COPY_DAYS = 7


def download(url, cache_name):
    """(the file's bytes, None), or (an older copy's bytes, its date) when the site doesn't answer. A copy in the temp folder
    under 3 hours old saves the download."""
    cache = os.path.join(tempfile.gettempdir(), cache_name)
    age = time.time() - os.path.getmtime(cache) if os.path.exists(cache) else None

    def saved():
        with open(cache, 'rb') as f:
            return f.read()
    if age is not None and age < 3 * 3600:
        return saved(), None
    req = urllib.request.Request(url, headers={'User-Agent': 'internship-application-skill'})
    for wait in RETRY_AFTER + (None,):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            with open(cache, 'wb') as f:  # temp folder only
                f.write(data)
            return data, None
        except (OSError, http.client.HTTPException) as e:  # URLError and HTTPError are OSErrors
            error = e
            # not found, or a network that doesn't allow the site: another try gets the same answer
            if wait is None or getattr(e, 'code', 0) in (403, 404, 410) or 'tunnel connection failed' in str(e).lower():
                break
            time.sleep(wait)
    if age is not None and age < COPY_DAYS * 86400:
        return saved(), dt.date.fromtimestamp(os.path.getmtime(cache)).isoformat()
    raise error


def fetch():
    """({'simplify', 'speedy', 'zshah', 'resumax', 'vansh': each list's rows}, the lists that failed, the lists read from an older
    copy). Exits only when every list failed."""
    jobs = [('simplify', REPO, SOURCE, SIMPLIFY_CACHE, json.loads)]
    jobs += [('speedy', s['repo'], s['url'], s['cache'], lambda data, s=s: speedy_rows(data.decode('utf-8', 'replace'), s)) for s in SPEEDY]
    jobs += [('vansh', VANSH['repo'], VANSH['url'], VANSH['cache'], lambda data: vansh_rows(json.loads(data))),
             ('zshah', ZSHAH['repo'], ZSHAH['url'], ZSHAH['cache'], lambda data: zshah_rows(json.loads(data))),
             ('resumax', RESUMAX['repo'], RESUMAX['url'], RESUMAX['cache'], lambda data: resumax_rows(data.decode('utf-8', 'replace')))]

    def load(job):
        _, _, url, cache, read = job
        try:
            data, copy = download(url, cache)
            return read(data) or None, copy, 'no jobs found in it (its layout may have changed)'
        except Exception as e:
            return None, None, str(e)

    got, failed, old = {kind: [] for kind, *_ in jobs}, [], []
    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        for (kind, repo, *_), (rows, copy, error) in zip(jobs, pool.map(load, jobs)):
            if rows is None:
                failed.append({'source': repo, 'error': error})
                continue
            got[kind] += rows
            if copy:
                old.append({'source': repo, 'copy_from': copy})
    if not any(got.values()):
        out({'ok': False, 'code': 'NETWORK', 'error': 'Could not download any job list: ' + '; '.join(f"{f['source']}: {f['error']}" for f in failed),
             'hint': f'Allow raw.githubusercontent.com in network settings, or open {REPO} in the browser and read the table there.'}, 6)
    return got, failed, old


def need_simplify(simplify, failed):
    """Stop before a change to jobs.txt that would go wrong without SimplifyJobs' list (its fame levels count its listings)."""
    if not simplify:
        out({'ok': False, 'code': 'SIMPLIFYJOBS_DOWN', 'sources_failed': failed,
             'error': "SimplifyJobs' list didn't download. It's the only one that says which jobs are closed, for graduate students "
                      'only or for another term, so nothing was added or changed.',
             'hint': 'Run the same command again in a few minutes.'}, 6)


READERS = 12  # sites read side by side; each still gets at most one request a second (fetch_posting.py's get)
READ_BY = 105  # seconds after the start: a shell call is often cut off at 2 minutes


def us_cities(simplify):
    """The cities SimplifyJobs writes with a state ("Springfield, IL"), to tell a U.S. city named alone from any other."""
    return {c for x in simplify for p in x.get('locations') or [] if re.search(r', [A-Z]{2}$', p) and p[-2:] in STATE_CODES for c in place_set(p)}


def read_new(listings, profile, tracked, term, wanted, until, cities=frozenset()):
    """Read the postings of new listings, best-known companies first as given, until the time `until`: {link: (read or not, why
    it goes below '# done' or None, whether its dates don't fit, the posting's data or None)}. The lists know little about a posting: with every list working, 13 of 65 new jobs on
    2026-12-27 still ruled the user out, most by asking for citizenship. The rest wait for the pick, which reads them too."""
    sys.modules.setdefault('find_internships', sys.modules[__name__])  # run as a script: fetch_posting must share this queue lock
    import fetch_posting
    status, us_only = fetch_posting.user_status(profile), home_is_us(profile)
    rows = list({id(r): r for r in tracked.values()}.values())
    sites = {}
    for l in listings:
        sites.setdefault(urllib.parse.urlparse(l['url']).netloc.lower(), []).append(l)
    waiting, done = collections.deque(sites.values()), {}

    def work():
        while waiting:
            try:
                same_site = waiting.popleft()
            except IndexError:  # another reader took the last one
                return
            for l in same_site:
                if time.monotonic() > until:
                    return
                try:
                    known = [r for r in rows if not was_skipped(r)] if l.get('open_again') else rows
                    item, p = fetch_posting.fetch_item(0, l['url'], None, status, known, set(), l['company'])
                    why = fetch_posting.ruled_out(item, p, l['url'], l['role'], status, term, wanted)
                    if p and not why and l.get('term_unknown'):
                        if posting_other_term(p, term):
                            why = 'the posting names another term'
                        elif l.get('read_first') and any(w.startswith('part-time or year-round') for w in item.get('screen_why') or []):
                            why = 'part-time or year-round'
                    # The list's own place, when it names one in the U.S., is the surer one ("Dublin" can be Ohio's).
                    if p and not why and l.get('read_first') and us_only and outside_us(l['locations']) is not False and posting_abroad(p['location']):
                        why = 'not in the U.S.'
                    # resumax covers every country, and a city named alone ("Reykjavik") says nothing to outside_us()
                    if p and not why and l.get('source') == RESUMAX['name'] and us_only and outside_us(p['location']) is None and not place_set(p['location']) & cities:
                        why = 'not in the U.S.'
                    done[l['url']] = bool(item.get('ok') or item.get('closed')), why, bool(item.get('dates_dont_match')), p
                except Exception:  # an odd page must not stop the others; the pick reads it again
                    done[l['url']] = False, None, False, None

    readers = [threading.Thread(target=work, daemon=True) for _ in range(min(READERS, len(sites)))]
    for t in readers:
        t.start()
    for t in readers:
        t.join(max(0, until - time.monotonic()))
    return dict(done)


def note_line(l, company=None, role=None, places=None):
    return (f"{l['url']}  # {company or l['company']} | {role or l['role']} | {places if places is not None else ', '.join(l['locations'][:3])} | posted {l['posted']}"
            + (f' | {REOPENED}' if l.get('open_again') else ''))


def load_checked():
    """{link: day} of the READ_FIRST postings read in the last RECHECK_DAYS that couldn't be read or were still closed."""
    try:
        with open(os.path.join(tempfile.gettempdir(), CHECKED), encoding='utf-8') as f:
            since = (dt.date.today() - dt.timedelta(days=RECHECK_DAYS)).isoformat()
            return {u: d for u, d in json.load(f).items() if d > since}
    except (OSError, ValueError, AttributeError):
        return {}


def save_checked(checked):
    try:
        with open(os.path.join(tempfile.gettempdir(), CHECKED), 'w', encoding='utf-8') as f:  # temp folder only
            json.dump(checked, f)
    except OSError:
        pass


def read_first_lines(listings, seen, checked, table):
    """READ_FIRST listings after reading: (lines for the queue, lines for below '# done', counts). One that couldn't be read, or had
    closed before and still is, gets no line and goes into `checked`."""
    above, below, why_not, unread = [], [], collections.Counter(), []
    for l in listings:
        if l['url'] not in seen:
            continue  # no time left: the next run reads it
        was_read, why, dates, p = seen[l['url']]
        if not was_read and not why:
            checked[l['url']] = dt.date.today().isoformat()
            unread.append(f"{l['company']}: {l['role']}")
        elif why:
            why_not[why] += 1
            if l.get('open_again') and why == 'posting closed':
                checked[l['url']] = dt.date.today().isoformat()
            else:
                below.append(note_line(l) + f' | skipped: {why}')
        else:
            named = l['source'] == RESUMAX['name'] and p and not p.get('company_from_url')
            clean = lambda s: re.sub(r'\s*[|#]\s*', ' - ', ' '.join(str(s or '').split()))
            line = note_line(l, clean(p['company']), clean(p['role']), clean(p['location'])) if named else note_line(l)
            q = note_parts(line)
            line = with_fame(line, fame_level(q[1], table))
            above.append(mark_dates(line) if dates else line)
    return above, below, {'read': sum(1 for l in listings if seen.get(l['url'], (False,))[0]), 'ruled_out': dict(why_not.most_common()),
                          'could_not_read': len(unread), 'best_known_not_read': unread[:5], 'left_for_the_next_run': sum(1 for l in listings if l['url'] not in seen)}


KIND_CATEGORY = {'software': 'Software', 'data': 'AI/ML/Data', 'hardware': 'Hardware', 'product': 'Product', 'quant': 'Quant'}


def vansh_rows(data):
    """vanshb03's open entries posted since August of the year before its term, shaped like SimplifyJobs' (a term with
    the list's year, a category from the title's words for --category)."""
    since = dt.datetime(VANSH['year'] - 1, 8, 1).timestamp()
    rows = []
    for x in data:
        if not x.get('active') or not x.get('is_visible', True) or (x.get('date_posted') or 0) < since:
            continue
        strong, weak = role_kinds(x.get('title'))
        kind = next((k for k in KIND_CATEGORY if k in strong), None) or next((k for k in KIND_CATEGORY if k in weak), None)
        rows.append(dict(x, terms=[f"{x['season']} {VANSH['year']}"] if x.get('season') else None,
                         category=KIND_CATEGORY.get(kind), degrees=[], source=VANSH['name']))
    return rows


ZSHAH_CATEGORY = {'Data & ML/AI': 'AI/ML/Data', 'Security': 'Software'}
ZSHAH_SPONSORSHIP = {'citizens-only': 'U.S. Citizenship is Required', 'no-sponsorship': 'Does Not Offer Sponsorship', 'offers': 'Offers Sponsorship'}


def zshah_rows(data):
    """zshah101's open jobs, shaped like SimplifyJobs'. A term it guessed counts as unknown."""
    rows = []
    for x in data.values():
        if not x.get('is_open') or not x.get('url'):
            continue
        season = str(x.get('season') or '')
        known = re.fullmatch(rf'{SEASONS} 20\d\d', season, re.I) and not x.get('season_inferred')
        posted = re.match(r'(\d{4})-(\d\d)-(\d\d)', str(x.get('posted_at') or x.get('first_seen_at') or ''))
        rows.append({'company_name': x.get('company'), 'title': x.get('title'), 'locations': [x['location']] if x.get('location') else [],
                     'url': x['url'], 'active': True, 'terms': [season] if known else ['N/A'],
                     'category': ZSHAH_CATEGORY.get(x.get('category'), x.get('category')), 'degrees': [],
                     'sponsorship': ZSHAH_SPONSORSHIP.get(x.get('sponsorship'), ''), 'source': ZSHAH['name'],
                     'date_posted': dt.datetime(*map(int, posted.groups())).timestamp() if posted else None})
    return rows


# resumax writes some places with the country's code in small letters ("Springfield, us", "Porto, pt")
COUNTRY_CODES = {'us': 'United States', 'ca': 'Canada', 'gb': 'United Kingdom', 'uk': 'United Kingdom', 'ie': 'Ireland', 'de': 'Germany', 'fr': 'France',
                 'in': 'India', 'cn': 'China', 'sg': 'Singapore', 'jp': 'Japan', 'kr': 'Korea', 'tw': 'Taiwan', 'hk': 'Hong Kong', 'il': 'Israel',
                 'nl': 'Netherlands', 'es': 'Spain', 'pt': 'Portugal', 'pl': 'Poland', 'mx': 'Mexico', 'br': 'Brazil', 'au': 'Australia',
                 'ch': 'Switzerland', 'se': 'Sweden', 'no': 'Norway', 'dk': 'Denmark', 'fi': 'Finland', 'it': 'Italy', 'at': 'Austria', 'be': 'Belgium',
                 'cz': 'Czech Republic', 'ro': 'Romania', 'hu': 'Hungary', 'gr': 'Greece', 'tr': 'Turkey', 'vn': 'Vietnam', 'ph': 'Philippines',
                 'my': 'Malaysia', 'id': 'Indonesia', 'th': 'Thailand', 'rs': 'Serbia', 'bg': 'Bulgaria', 'ee': 'Estonia', 'lt': 'Lithuania',
                 'ua': 'Ukraine', 'eg': 'Egypt', 'za': 'South Africa', 'cr': 'Costa Rica', 'co': 'Colombia', 'ar': 'Argentina', 'cl': 'Chile'}
AGE_DAYS = {'h': 0, 'd': 1, 'w': 7, 'mo': 30}


def resumax_rows(md):
    """resumax's table as listings shaped like SimplifyJobs', each to be read before it's queued (RESUMAX)."""
    now, rows, header = dt.datetime.now().timestamp(), [], None
    for line in md.splitlines():
        if not line.startswith('|') or re.match(r'\|\s*:?-{3}', line):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split(' | ')]
        if [norm(c) for c in cells][:3] == ['company', 'role', 'location']:
            header = [norm(c) for c in cells]
            continue
        if not header or len(cells) != len(header):
            continue
        c = dict(zip(header, cells))
        company = re.search(r'\[([^\]]+)\]\(', c['company'])
        link = re.search(r'\]\((https?://[^)\s]+)\)', c.get('apply', ''))
        if not company or not link:
            continue
        title = cell_text(c['role'])
        place = re.sub(r', ([a-z]{2})$', lambda m: ', ' + COUNTRY_CODES.get(m.group(1), m.group(1)), cell_text(c['location']))
        age = re.match(r'(\d+)\s*(h|d|w|mo)', c.get('age', ''))
        rows.append({'company_name': html.unescape(company.group(1)).strip(), 'title': title.rstrip('\u2026').rstrip(' ,'), 'locations': [place] if place else [],
                     'url': html.unescape(link.group(1)), 'active': True, 'terms': None if re.search(rf'\b{SEASONS}\b', title, re.I) else ['N/A'],
                     'category': None, 'degrees': [], 'sponsorship': '', 'source': RESUMAX['name'], 'read_first': True,
                     'date_posted': now - int(age.group(1)) * AGE_DAYS[age.group(2)] * 86400 if age else None})
    return rows


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def go_target(url, links, stats):
    """The address a go.vansh.nyc link sends to, from `links` (the cache) or one request to that service, else None."""
    if url in links:
        return links[url]
    opener, at = urllib.request.build_opener(NoRedirect), url
    try:
        for _ in range(3):  # a link may point at another go link
            time.sleep(0.5)  # one service, so lookups go one at a time
            try:
                opener.open(urllib.request.Request(at, headers={'User-Agent': 'internship-application-skill'}), timeout=10)
                break  # no redirect: not a link we can follow
            except urllib.error.HTTPError as e:
                nxt = e.headers.get('Location') if 300 <= e.code < 400 else None
                if not nxt:
                    break
                at = urllib.parse.urljoin(at, nxt)
                if not GO_LINK.match(at):
                    links[url] = at
                    stats['looked_up'] += 1
                    return at
    except Exception:
        pass
    stats['lookup_failed'] += 1
    return None


TABLE = re.compile(r'<!-- TABLE_(?:(FAANG|QUANT)_)?START -->(.*?)<!-- TABLE_(?:FAANG_|QUANT_)?END -->', re.S)


def cell_text(c):
    return html.unescape(re.sub(r'<[^>]+>', '', c)).strip()


def speedy_rows(md, src):
    """speedyapply's tables as listings shaped like SimplifyJobs' (fields it lacks stay empty). Columns come from each
    table's header row: FAANG+ and Quant tables have a Salary column, Other doesn't. "Age" is days since posting."""
    now = dt.datetime.now().timestamp()
    rows = []
    for table, body in TABLE.findall(md):
        header = None
        for line in body.splitlines():
            if not line.startswith('|') or re.match(r'\|\s*-{3}', line):
                continue
            cells = [c.strip() for c in line.strip().strip('|').split(' | ')]
            if header is None:
                header = [norm(c) for c in cells]
                continue
            if len(cells) != len(header):
                continue
            c = dict(zip(header, cells))
            link = re.search(r'href="([^"]+)"', c.get('posting', ''))
            age = re.match(r'(\d+)\s*d', c.get('age', ''))
            if not link or not cell_text(c.get('company', '')):
                continue
            place = re.sub(r'\s*\+\d+$', '', cell_text(c.get('location', '')))  # "Palo Alto, CA +1": one more city not shown
            rows.append({'company_name': cell_text(c['company']), 'title': cell_text(c.get('position', '')),
                         'locations': [place] if place else [], 'url': html.unescape(link.group(1)), 'active': True,
                         'terms': None, 'category': src['category'], 'quant': table == 'QUANT', 'faang': table == 'FAANG',
                         'degrees': [], 'sponsorship': '', 'source': src['name'],
                         'date_posted': now - int(age.group(1)) * 86400 if age else None})
    return rows


def main():
    started = time.monotonic()
    ap = argparse.ArgumentParser()
    ap.add_argument('--folder', default='.')
    ap.add_argument('--term')
    ap.add_argument('--category', action='append', default=[])
    ap.add_argument('--location', action='append', default=[])
    ap.add_argument('--keyword', action='append', default=[])
    ap.add_argument('--exclude-keyword', action='append', default=[])
    ap.add_argument('--degree')
    ap.add_argument('--needs-sponsorship', action='store_true', default=None)
    ap.add_argument('--no-citizenship', action='store_true')
    ap.add_argument('--days', type=int)
    ap.add_argument('--limit', type=int)  # none: every match
    ap.add_argument('--append', action='store_true')
    ap.add_argument('--include-abroad', action='store_true', help='keep listings outside the U.S. (dropped by default for a U.S. profile)')
    ap.add_argument('--tidy', action='store_true', help='only move queued links already in the tracker below "# done", and re-sort the queue')
    ap.add_argument('--sort', action='store_true', help='only set every queued line\'s fame level and sort the queue')
    a = ap.parse_args()

    folder = os.path.abspath(a.folder)
    if a.tidy:
        out(tidy(folder))
    if a.sort:
        jobs_path = os.path.join(folder, 'jobs.txt')
        if not os.path.exists(jobs_path):
            out({'ok': False, 'error': f'no jobs.txt in {folder}'}, 1)
        got, failed, _ = fetch()
        need_simplify(got['simplify'], failed)
        table = fame_table(got['simplify'], got['speedy'])
        if not lock_queue(jobs_path):
            out(BUSY, 1)
        tracked = tracker_index(folder)
        lines = read_lines(jobs_path)
        done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
        tagged = [retag(l, table) for l in lines[:done_at]] + lines[done_at:]
        merged = sort_queue(tagged, recent_counts(tracked))
        if merged != lines:
            write_lines(jobs_path, merged)
        out({'ok': True, **sort_summary(merged), 'sources_failed': failed})
    profile = load_profile(folder)
    defaults_used = {}

    term = a.term
    if not term:
        m = re.search(r'(summer|fall|winter|spring)\s+(20\d{2})', str(profile.get('internshipTerm', '')), re.I)
        term = f'{m.group(1).title()} {m.group(2)}' if m else 'Summer 2027'
        defaults_used['term'] = term

    degree = a.degree
    if not degree:
        edu = (profile.get('education') or [{}])[0]
        degree = degree_level(edu.get('degree', ''))
        if degree:
            defaults_used['degree'] = degree
    forced = a.needs_sponsorship is True
    needs_sponsorship = forced or profile.get('needsSponsorship') == 'yes'
    below = below_senior(profile, term)
    # Before senior year the user applies for experience, so no-sponsorship postings stay in.
    drop_no_sponsor = needs_sponsorship and (forced or below is False)
    drop_citizenship = needs_sponsorship or a.no_citizenship  # needing sponsorship means not a citizen
    if not forced and needs_sponsorship:
        defaults_used['sponsorship'] = ('keeping postings that do not sponsor (below senior)' if not drop_no_sponsor
                                        else 'dropping postings that do not sponsor (senior)')

    cats = set()
    for c in a.category:
        key = c.strip().lower()
        if key not in CATEGORIES:
            out({'ok': False, 'error': f'unknown category: {c}', 'categories': ['software', 'data', 'hardware', 'product', 'quant']}, 1)
        cats |= CATEGORIES[key]

    got, failed, old = fetch()
    simplify, speedy, vansh = got['simplify'], got['speedy'], got['vansh']
    if a.append:
        need_simplify(simplify, failed)
    wanted, skips, sites = wanted_roles(profile), skip_names(profile), skip_sites(profile)
    # A job on several lists is taken from SimplifyJobs, then from the first list that has it. A closed SimplifyJobs entry
    # matches only by link or job ID: by company and title, an old closed posting would hide this year's open one.
    all_links, open_links, open_names = set(), set(), {}
    for x in simplify:
        keys = posting_keys(x.get('url'), x.get('company_name'))
        all_links |= keys
        if x.get('active') and x.get('is_visible', True):
            open_links |= keys
            add_name(open_names, x)
    extra, seen_links, seen_names, counted = [], set(), {}, {}
    for name, rows in (('speedyapply', speedy), (ZSHAH['name'], got['zshah']), (RESUMAX['name'], got['resumax'])):
        n = counted[name] = {'rows': len(rows), 'on_simplifyjobs': 0, 'closed_on_simplifyjobs': 0, 'on_another_list': 0, 'new': 0}
        for x in rows:
            keys = posting_keys(x['url'], x['company_name'])
            if keys & open_links or named_here(open_names, x):
                n['on_simplifyjobs'] += 1
            elif keys & all_links:
                n['closed_on_simplifyjobs'] += 1
            elif keys & seen_links or named_here(seen_names, x):
                n['on_another_list'] += 1
            else:
                extra.append(x)
                n['new'] += 1
            seen_links |= keys
            add_name(seen_names, x)

    # vanshb03's links say nothing (short links), so a row the other lists have is found by company, title and city or as
    # the same role; those rows only confirm a SimplifyJobs term below. The rest are looked up after filtering.
    as_role = lambda x: role_posting(x.get('company_name'), [x.get('title')], ', '.join(x.get('locations') or []), x.get('url'))
    listed = role_index(as_role(x) for x in simplify + speedy + got['zshah'] if x.get('active', True) and x.get('is_visible', True))
    vansh_extra, vansh_count = [], {'rows': len(vansh), 'on_other_lists': 0}
    for x in vansh:
        if named_here(open_names, x) or named_here(seen_names, x) or find_same_role(as_role(x), listed):
            vansh_count['on_other_lists'] += 1
        else:
            vansh_extra.append(x)
    # Unknown terms (term_unknown): confirmed by another list, or recent with a title that clearly fits; an older one with such a
    # title is read first. Not one vanshb03 lists for another season.
    dated = speedy + [x for x in got['zshah'] + vansh if term in (x.get('terms') or [])]
    confirm, confirm_links = role_index(map(as_role, dated)), {k for x in dated for k in posting_keys(x['url'], x['company_name'])}
    elsewhen = role_index(as_role(x) for x in vansh if x.get('terms') and term not in x['terms'])
    unknown = {'confirmed_by_another_list': 0, 'recent_and_fitting': 0, 'to_read_first': 0, 'other_season_on_vanshb03': 0, 'left_out': 0}
    recent = (dt.datetime.now() - dt.timedelta(days=NA_DAYS)).timestamp()
    for x in simplify + extra:
        if not x.get('active') or not x.get('is_visible', True) or not term_unknown(x, term):
            continue
        if posting_keys(x.get('url'), x.get('company_name')) & confirm_links or find_same_role(as_role(x), confirm):
            x['terms'] = None  # the title decides, as for speedyapply's rows
            unknown['confirmed_by_another_list'] += 1
        elif find_same_role(as_role(x), elsewhen):
            unknown['other_season_on_vanshb03'] += 1
        elif role_fits(x.get('title'), wanted) is True:
            old_or_over = x['terms'] != ['N/A'] or (x.get('date_posted') or 0) < recent
            x.update(terms=None, term_unknown=True, read_first=x.get('read_first') or old_or_over)
            unknown['to_read_first' if x['read_first'] else 'recent_and_fitting'] += 1
        else:
            unknown['left_out'] += 1

    cutoff = (dt.datetime.now() - dt.timedelta(days=a.days)).timestamp() if a.days else None
    tracked = tracker_index(folder)
    jobs_path = os.path.join(folder, 'jobs.txt')
    queued, lines = jobs_keys(jobs_path)
    handled = Handled(tracked, lines)
    kw = [norm(k) for k in a.keyword]
    ex = [norm(k) for k in a.exclude_keyword]

    skipped = {'linkedin_link': 0, 'closed': 0, 'term': 0, 'not_internship': 0, 'category': 0, 'role': 0, 'skip_list': 0, 'skip_site': 0, 'location': 0, 'outside_us': 0,
               'keyword': 0, 'degree': 0, 'sponsorship': 0, 'too_old': 0, 'already_tracked': 0, 'already_in_jobs_txt': 0,
               'same_role_applied': 0, 'same_role_queued': 0}
    if wanted:
        defaults_used['roles'] = role_words(wanted)
    if skips:
        defaults_used['skip_companies'] = sorted(skips)
    if sites:
        defaults_used['skip_sites'] = sorted(sites)
    us_only = home_is_us(profile) and not a.include_abroad
    results = []
    for x in simplify + extra + vansh_extra:
        if 'linkedin.com' in (x.get('url') or '').lower():  # never queue LinkedIn; apply on the company's site
            skipped['linkedin_link'] += 1; continue
        if not x.get('active') or not x.get('is_visible', True):
            skipped['closed'] += 1; continue
        if not (term in x['terms'] if x.get('terms') is not None else title_term_ok(x.get('title'), term)):
            skipped['term'] += 1; continue
        if not_internship(x.get('title'), term):
            skipped['not_internship'] += 1; continue
        if cats and not ({x.get('category')} | ({'Quant'} if x.get('quant') else set())) & cats:
            skipped['category'] += 1; continue
        if listing_fits(x.get('title'), x.get('url'), wanted, x.get('category')) is False:
            skipped['role'] += 1; continue
        if skip_listed(x.get('company_name'), skips):
            skipped['skip_list'] += 1; continue
        if site_listed(x.get('url'), sites):
            skipped['skip_site'] += 1; continue
        if not location_match(x.get('locations') or [], a.location):
            skipped['location'] += 1; continue
        if us_only and outside_us(x.get('locations') or []):
            skipped['outside_us'] += 1; continue
        title = norm(x.get('title'))
        if (kw and not any(k in title for k in kw)) or any(k in title for k in ex):
            skipped['keyword'] += 1; continue
        degrees = x.get('degrees') or []
        # The title counts even when the list names degrees: SimplifyJobs listed Highmark's "Evaluation Analytics
        # Graduate Intern" for undergraduates too.
        if (degree and degrees and degree not in degrees) or degree_rules_out(x.get('title'), x.get('url'), degree):
            skipped['degree'] += 1; continue
        sp = x.get('sponsorship', '')
        if (drop_no_sponsor and sp == 'Does Not Offer Sponsorship') or \
                (drop_citizenship and sp == 'U.S. Citizenship is Required'):
            skipped['sponsorship'] += 1; continue
        if cutoff and (x.get('date_posted') or 0) < cutoff:
            skipped['too_old'] += 1; continue
        why, had_closed = handled.check(x, x.get('url'))
        if why:
            skipped[why] += 1; continue
        if had_closed:
            x.update(open_again=True, read_first=True)
        results.append(x)

    results.sort(key=lambda x: -(x.get('date_posted') or 0))
    seen, unique = {}, []
    for x in sorted(results, key=lambda x: bool(x.get('read_first'))):  # the same role is sometimes listed twice under different links
        if not named_here(seen, x):
            unique.append(x)
        add_name(seen, x)
    skipped['duplicate_listing'] = len(results) - len(unique)
    # vanshb03's rows get their real link here, newest first, only until the limit is reached; one whose real link a
    # list, the tracker or the queue already has is dropped, and so is one that leads to LinkedIn.
    links_path = os.path.join(tempfile.gettempdir(), VANSH['links'])
    try:
        go_links = json.load(open(links_path, encoding='utf-8'))
    except (OSError, ValueError):
        go_links = {}
    vansh_count.update(looked_up=0, lookup_failed=0, known_after_lookup=0, not_looked_up=0)
    results, on_lists = [], all_links | seen_links
    failed_in_a_row = 0  # a blocked or hanging service: stop after three, so the run neither stalls nor fails quietly
    lookups_from = time.time()
    for x in unique:
        if not GO_LINK.match(str(x.get('url') or '')):
            results.append(x)
            continue
        new_lookup = x['url'] not in go_links  # a cached answer costs no request, so the caps don't apply to it
        if (a.limit is not None and len(results) >= a.limit) or (new_lookup and (
                failed_in_a_row >= 3 or vansh_count['looked_up'] + vansh_count['lookup_failed'] >= VANSH_LOOKUPS
                or time.time() - lookups_from > VANSH_SECONDS)):
            vansh_count['not_looked_up'] += 1
            continue
        before = vansh_count['lookup_failed']
        real = go_target(x['url'], go_links, vansh_count)
        failed_in_a_row = failed_in_a_row + 1 if vansh_count['lookup_failed'] > before else 0
        if failed_in_a_row >= 3:
            vansh_count['hint'] = ("Couldn't reach go.vansh.nyc, which vanshb03's links go through, so its jobs were left out. "
                                   "To add them, allow go.vansh.nyc in the Claude app's settings for code execution (network access), "
                                   "or turn on network access for the agent in ChatGPT.")
        why, had_closed = handled.check(x, real) if real else (None, False)
        if real and ('linkedin.com' in real.lower() or posting_keys(real, x['company_name']) & on_lists or why):
            vansh_count['known_after_lookup'] += 1
        elif real and site_listed(real, sites):  # its short link hid the site until now
            skipped['skip_site'] += 1
        elif real:
            results.append(dict(x, url=real, **({'open_again': True, 'read_first': True} if had_closed else {})))
    if go_links:
        try:
            json.dump(go_links, open(links_path, 'w', encoding='utf-8'))  # temp folder only
        except OSError:
            pass
    vansh_count['added'] = sum(1 for x in results if x.get('source') == VANSH['name'])
    first = [x for x in results if x.get('read_first')]  # read before they're added (READ_FIRST)
    results = [x for x in results if not x.get('read_first')]
    # Rows not looked up are counted as matches: most are new (24 of 40 were, 2026-11-20).
    total_matches = len(results) + vansh_count['not_looked_up']
    if a.limit is not None:
        results = results[:a.limit]
    source = lambda x: x['source'] if str(x.get('source') or '').startswith(('speedyapply', ZSHAH['name'], RESUMAX['name'], VANSH['name'])) else 'SimplifyJobs'
    listing = lambda x: {
        'company': x['company_name'], 'role': x['title'], 'locations': x.get('locations', []),
        'posted': dt.date.fromtimestamp(x['date_posted']).isoformat() if x.get('date_posted') else '',
        'category': x.get('category'), 'degrees': x.get('degrees', []), 'sponsorship': x.get('sponsorship'),
        'url': x.get('url'), 'source': source(x), **{k: True for k in ('term_unknown', 'read_first', 'open_again') if x.get(k)}}
    listings, first = list(map(listing, results)), list(map(listing, first))

    added, order, ruled = 0, {}, {}
    checked = load_checked()
    tried = sum(l['url'] in checked for l in first)
    first = [l for l in first if l['url'] not in checked]
    read_first = {'to_read': len(first), 'tried_in_the_last_week': tried}
    if a.append and (listings or first):
        if not lock_queue(jobs_path):
            out(BUSY, 1)
        # jobs.txt as it is now: looking up the links above takes a while, and a batch may have marked its picks since.
        now_queued, lines = jobs_keys(jobs_path)
        listings = [l for l in listings if not posting_keys(l['url'], l['company']) & (now_queued - queued)]
        new_lines = [note_line(l) for l in listings]
        done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
        pending, rest = lines[:done_at], lines[done_at:]
        while pending and not pending[-1].strip():
            pending.pop()
        # Every queued line gets its fame level again (the lists change daily), then the whole queue is sorted.
        table = fame_table(simplify, speedy)
        pending = [retag(l, table) for l in pending + new_lines]
        merged = sort_queue(pending + ([''] if rest else []) + rest, recent_counts(tracked))
        write_lines(jobs_path, merged)
        unlock_queue()  # a batch may pick while the new postings are read
        place = {line.split()[0]: i for i, line in enumerate(merged) if line.strip()}
        first.sort(key=lambda l: l['posted'], reverse=True)
        first.sort(key=lambda l: fame_level(l['company'], table) or 4)
        room = len(first) if a.limit is None else max(0, a.limit - len(listings))
        seen_now = read_new(sorted(listings, key=lambda l: place.get(l['url'], len(merged))) + first[:room], profile, tracked, term, wanted,
                            max(started + READ_BY, time.monotonic() + 15), us_cities(simplify))
        mine = {l['url'] for l in listings}
        ruled = {url: why for url, (_, why, *_) in seen_now.items() if why and url in mine}
        off = {url for url, (_, why, dates, _) in seen_now.items() if dates and not why and url in mine}
        order = {'read': sum(1 for url, (was_read, *_) in seen_now.items() if was_read and url in mine)}
        order['not_read'] = len(new_lines) - order['read']
        import fetch_posting
        above, below, tally = read_first_lines(first[:room], seen_now, checked, table)
        save_checked(checked)
        if (ruled or off or above or below) and not lock_queue(jobs_path):
            ruled, above, below, order['queue_note'] = {}, [], [], 'Another batch was using jobs.txt, so new jobs that rule the user out are still in the queue.'
        elif ruled or off or above or below:
            fetch_posting.move_skips(jobs_path, ruled)
            fetch_posting.write_marks(jobs_path, {}, off)
            lines = read_lines(jobs_path)
            done_at = next((i for i, l in enumerate(lines) if l.strip().lower() == '# done'), len(lines))
            # Another search may have added one of these meanwhile, and two requisitions of one role count once.
            kept, queue_now = [], Handled({}, lines[:done_at])
            for line in above:
                q = note_parts(line)
                here = role_posting(q[1], [q[2]], q[3], q[0])
                if not any(k in queue_now.lines for k in posting_keys(q[0], q[1])) and not find_same_role(here, queue_now.waiting):
                    kept.append(line)
                    for k in here['keys']:
                        queue_now.waiting.setdefault(k, []).append(here)
            above = kept
            tail = ['# done'] + below + lines[done_at + 1:] if below or done_at < len(lines) else []
            write_lines(jobs_path, sort_queue(lines[:done_at] + above + tail, recent_counts(tracked)))
        order['ruled_out'] = dict(collections.Counter(ruled.values()).most_common())
        read_first.update(tally, added=len(above))
        listings = [l for l in listings if l['url'] not in ruled]
        added = len(listings) + len(above)
        order.update(sort_summary(read_lines(jobs_path)))

    down = {f['source'] for f in failed}
    out({'ok': True, 'sources': [r for r in [REPO] + [s['repo'] for s in SPEEDY] + [ZSHAH['repo'], RESUMAX['repo'], VANSH['repo']] if r not in down],
         'sources_failed': failed,
         **({'sources_from_older_copy': old} if old else {}),
         **counted, 'vanshb03': vansh_count, 'unknown_terms': unknown, 'read_first': read_first, 'term': term, 'filters': {
        'categories': a.category, 'locations': a.location, 'keywords': a.keyword, 'exclude_keywords': a.exclude_keyword,
        'degree': degree, 'drop_no_sponsorship_postings': drop_no_sponsor,
        'drop_citizenship_required': drop_citizenship, 'below_senior': below, 'days': a.days}, 'defaults_from_profile': defaults_used,
        'matches': total_matches, 'results': len(listings), 'shown': min(len(listings), SHOW), 'added_to_jobs_txt': added,
        **order, 'skipped': skipped, 'listings': listings[:SHOW]})


if __name__ == '__main__':
    main()
