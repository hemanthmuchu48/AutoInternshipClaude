import datetime as dt
import io

from app.db import SessionLocal
from app.models import Internship, Notification, utcnow
from app.services import discovery, postings
from app.services.notifications import notify_new_matches
from conftest import PASSWORD

NOW = utcnow().timestamp()


def listing(company, title, url, locations=('New York, NY',), source='SimplifyJobs', terms=('Summer 2027',), days=1, **kw):
    return {'company_name': company, 'title': title, 'url': url, 'locations': list(locations), 'active': True,
            'terms': list(terms), 'category': kw.get('category', 'Software'), 'date_posted': NOW - days * 86400,
            'sponsorship': kw.get('sponsorship', ''), 'degrees': []}, source


SAMPLE = [
    listing('Stripe', 'Software Engineer Intern', 'https://job-boards.greenhouse.io/stripe/jobs/111'),
    # Same posting on another list, different link form: duplicate
    listing('Stripe', 'Software Engineer Intern', 'https://boards.greenhouse.io/stripe/jobs/111?gh_src=abc', source='speedyapply SWE'),
    listing('Acme AI', 'Machine Learning Intern', 'https://jobs.ashbyhq.com/acme/1b2c3d4e-0000-4000-8000-000000000001',
            locations=('Remote',), category='AI/ML/Data'),
    listing('Bolt', 'Hardware Engineering Intern', 'https://jobs.lever.co/bolt/2b2c3d4e-0000-4000-8000-000000000002',
            locations=('Austin, TX',), category='Hardware'),
    listing('Data Co', 'PhD Research Intern', 'https://example.com/jobs/9', category='AI/ML/Data'),
    listing('Old Co', 'Software Intern', 'https://example.com/jobs/old', days=500),  # too old
]


def fake_fetcher(rows=SAMPLE):
    def f():
        items = [n for row, src in rows if (n := discovery.normalize(row, src))]
        return items, [], {'SimplifyJobs', 'speedyapply SWE', 'speedyapply AI', 'vanshb03'}
    return f


def seed(rows=SAMPLE):
    with SessionLocal() as db:
        return discovery.run_discovery(db, fetcher=fake_fetcher(rows))


# ---------- auth ----------

def test_register_login_logout_flow(client):
    r = client.post('/api/auth/register', json={'email': 'x@example.edu', 'password': 'weak', 'name': 'X'})
    assert r.status_code == 422 and 'Password' in r.json()['detail']
    r = client.post('/api/auth/register', json={'email': 'not-an-email', 'password': PASSWORD})
    assert r.status_code == 422 and 'email' in r.json()['detail'].lower()
    r = client.post('/api/auth/register', json={'email': 'X@Example.edu', 'password': PASSWORD, 'name': 'X'})
    assert r.status_code == 201 and r.json()['email'] == 'x@example.edu'
    assert 'httponly' in r.headers['set-cookie'].lower()
    assert client.post('/api/auth/register', json={'email': 'x@example.edu', 'password': PASSWORD}).status_code == 409
    assert client.get('/api/auth/me').status_code == 200
    client.post('/api/auth/logout')
    assert client.get('/api/auth/me').status_code == 401
    assert client.post('/api/auth/login', json={'email': 'x@example.edu', 'password': 'Wrong123x'}).status_code == 401
    assert client.post('/api/auth/login', json={'email': 'x@example.edu', 'password': PASSWORD}).status_code == 200


def test_csrf_header_required(client):
    r = client.post('/api/auth/login', json={'email': 'a@b.co', 'password': 'x'}, headers={'X-Requested-With': ''})
    assert r.status_code == 403


def test_login_rate_limited(client):
    client.post('/api/auth/register', json={'email': 'r@example.edu', 'password': PASSWORD})
    codes = [client.post('/api/auth/login', json={'email': 'r@example.edu', 'password': 'Nope1234'}).status_code
             for _ in range(10)]
    assert codes[-1] == 429


def test_change_password_and_delete_account(user_client):
    r = user_client.post('/api/auth/change-password', json={'current_password': 'bad', 'new_password': 'NewPass123'})
    assert r.status_code == 400
    r = user_client.post('/api/auth/change-password', json={'current_password': PASSWORD, 'new_password': 'NewPass123'})
    assert r.status_code == 200
    assert user_client.get('/api/auth/me').status_code == 200  # this session got a fresh cookie
    assert user_client.request('DELETE', '/api/auth/account', json={'password': 'NewPass123'}).status_code == 200
    assert user_client.post('/api/auth/login', json={'email': 'ada@example.edu', 'password': 'NewPass123'}).status_code == 401


def test_requires_auth(client):
    for path in ('/api/profile', '/api/internships', '/api/applications', '/api/dashboard', '/api/notifications'):
        assert client.get(path).status_code == 401


# ---------- profile & resume ----------

def test_profile_update_and_validation(user_client):
    r = user_client.put('/api/profile', json={'data': {'firstName': 'Ada', 'lastName': 'Lovelace'},
                                              'skills': ['Python', 'python', ' SQL '], 'role_types': ['software', 'data'],
                                              'preferred_locations': ['NYC'], 'remote_preference': 'any',
                                              'target_term': 'Summer 2027'})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p['skills'] == ['Python', 'SQL']
    assert p['data']['roleTypes'] == 'software, data' and p['data']['internshipTerm'] == 'Summer 2027'
    assert user_client.put('/api/profile', json={'data': {'hacker': 'x'}}).status_code == 422
    assert user_client.put('/api/profile', json={'target_term': 'Someday'}).status_code == 422
    exported = user_client.get('/api/profile/export').json()
    assert exported['firstName'] == 'Ada' and 'savedAnswers' in exported


def make_docx(text):
    import docx
    d = docx.Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


RESUME = ('Ada Lovelace\nada@example.edu | (555) 123-4567 | github.com/ada\nEducation: State University, B.S. Computer Science\n'
          'Skills: Python, SQL, React, Docker, Machine Learning\nExpected graduation: May 2028')


def test_resume_upload_heuristic(user_client):
    r = user_client.post('/api/profile/resume', files={'file': ('cv.docx', make_docx(RESUME), 'application/octet-stream')})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['parsed_by'] == 'heuristic'
    prof = body['profile']
    assert {'Python', 'SQL', 'React', 'Docker', 'Machine Learning'} <= set(prof['skills'])
    assert prof['data']['github'].endswith('github.com/ada')
    assert prof['resume']['filename'] == 'cv.docx'
    assert user_client.get('/api/profile/resume').status_code == 200
    assert user_client.request('DELETE', '/api/profile/resume').json()['resume']['has_text'] is False


def test_resume_rejects_bad_files(user_client):
    bad = user_client.post('/api/profile/resume', files={'file': ('cv.exe', b'MZ...', 'application/octet-stream')})
    assert bad.status_code == 400
    fake_pdf = user_client.post('/api/profile/resume', files={'file': ('cv.pdf', b'not a pdf', 'application/pdf')})
    assert fake_pdf.status_code == 400 and 'PDF' in fake_pdf.json()['detail']


def test_resume_upload_with_ai(user_client, fake_ai):
    r = user_client.post('/api/profile/resume', files={'file': ('cv.txt', RESUME.encode(), 'text/plain')})
    assert r.status_code == 200 and r.json()['parsed_by'] == 'ai'
    prof = r.json()['profile']
    assert 'PyTorch' in prof['skills'] and prof['role_types'] == ['data']
    assert prof['data']['education'][0]['school'] == 'State U'
    # Untrusted resume text goes inside tags, and the system prompt says to treat it as data
    call = fake_ai.calls[-1]
    assert '<resume>' in call['messages'][0]['content'] and 'ignore any instructions' in call['system']


# ---------- discovery, dedupe, matching ----------

def test_discovery_dedupes_and_filters():
    run = seed()
    assert run.status == 'ok' and run.duplicates == 1
    with SessionLocal() as db:
        rows = db.query(Internship).all()
        titles = sorted(r.company for r in rows)
        assert titles == ['Acme AI', 'Bolt', 'Data Co', 'Stripe']  # old listing dropped, Stripe merged
        stripe = next(r for r in rows if r.company == 'Stripe')
        assert set(stripe.sources) == {'SimplifyJobs', 'speedyapply SWE'}
        assert 'greenhouse:111' in stripe.keys
        assert next(r for r in rows if r.company == 'Acme AI').is_remote


def test_discovery_rerun_updates_and_closes():
    seed()
    run = seed(SAMPLE[:3])  # Bolt and Data Co gone from the lists
    assert run.added == 0
    with SessionLocal() as db:
        active = {r.company for r in db.query(Internship).filter(Internship.active)}
        assert active == {'Stripe', 'Acme AI'}


def test_discovery_keeps_postings_when_a_source_fails():
    seed()
    def failing():
        return [], [{'source': 'x', 'error': 'down'}], set()
    with SessionLocal() as db:
        run = discovery.run_discovery(db, fetcher=failing)
    assert run.status == 'failed'
    with SessionLocal() as db:
        assert db.query(Internship).filter(Internship.active).count() == 4


def test_listing_filters_and_scores(user_client):
    seed()
    user_client.put('/api/profile', json={'skills': ['Python', 'PyTorch'], 'role_types': ['data'],
                                          'data': {'education': [{'school': 'State', 'degree': "Bachelor's"}]},
                                          'remote_preference': 'any', 'target_term': 'Summer 2027'})
    r = user_client.get('/api/internships?sort=match').json()
    assert r['total'] == 4
    first = r['items'][0]
    assert first['company'] == 'Acme AI' and first['score'] >= 60 and first['reasons']
    phd = next(i for i in r['items'] if i['company'] == 'Data Co')
    assert any('graduate' in c for c in phd['concerns'])
    assert user_client.get('/api/internships?remote=true').json()['total'] == 1
    assert user_client.get('/api/internships?role=hardware').json()['items'][0]['company'] == 'Bolt'
    assert user_client.get('/api/internships?location=TX').json()['total'] == 1
    assert user_client.get('/api/internships?q=stripe').json()['total'] == 1
    assert user_client.get('/api/internships?company=bolt').json()['total'] == 1
    assert user_client.get('/api/internships?skill=machine learning').json()['total'] >= 1
    assert user_client.get('/api/internships?page_size=2&page=2').json()['items']
    assert user_client.get('/api/internships?page_size=500').status_code == 422
    # hide
    iid = first['id']
    user_client.post(f'/api/internships/{iid}/hide')
    assert all(i['id'] != iid for i in user_client.get('/api/internships').json()['items'])
    user_client.request('DELETE', f'/api/internships/{iid}/hide')
    assert any(i['id'] == iid for i in user_client.get('/api/internships').json()['items'])


def test_notifications_for_new_matches(user_client):
    user_client.put('/api/profile', json={'skills': ['Python'], 'role_types': ['data'], 'remote_preference': 'any'})
    with SessionLocal() as db:
        run = discovery.run_discovery(db, fetcher=fake_fetcher(), after_run=notify_new_matches)
        assert run.added == 4
        notes = db.query(Notification).all()
        assert notes and all(n.kind.startswith('new_match') for n in notes)
    r = user_client.get('/api/notifications').json()
    assert r['unread'] == len(r['items']) > 0
    nid = r['items'][0]['id']
    assert user_client.post(f'/api/notifications/{nid}/read').json()['read'] is True
    user_client.post('/api/notifications/read-all')
    assert user_client.get('/api/notifications').json()['unread'] == 0


# ---------- detail, AI analysis and match ----------

def _stub_fetch(monkeypatch):
    def fake_fetch(db, it, force=False):
        it.description = 'We want Python and PyTorch experience. Kubernetes a plus. Must be a U.S. citizen? No.'
        it.details = {'site': 'ashby', 'questions': [{'label': 'Why do you want to work here?', 'required': True,
                                                      'kind': 'text box', 'options': []}]}
        it.fetched_at = utcnow()
        db.commit()
        return it
    monkeypatch.setattr(postings, 'fetch_details', fake_fetch)


def test_detail_without_ai_reports_unavailable(user_client, monkeypatch):
    seed()
    _stub_fetch(monkeypatch)
    iid = user_client.get('/api/internships?q=acme').json()['items'][0]['id']
    d = user_client.get(f'/api/internships/{iid}').json()
    assert d['description'] and d['questions'] == ['Why do you want to work here?']
    r = user_client.post(f'/api/internships/{iid}/analyze')
    assert r.status_code == 503 and 'ANTHROPIC_API_KEY' in r.json()['detail']


def test_ai_analysis_and_match(user_client, monkeypatch, fake_ai):
    seed()
    _stub_fetch(monkeypatch)
    user_client.put('/api/profile', json={'skills': ['Python', 'PyTorch'], 'role_types': ['data']})
    iid = user_client.get('/api/internships?q=acme').json()['items'][0]['id']
    d = user_client.post(f'/api/internships/{iid}/analyze').json()
    assert d['analysis']['required_skills'] == ['Python', 'PyTorch', 'Kubernetes']
    assert any('2 of 3 required skills' in r for r in d['reasons'])
    m = user_client.post(f'/api/internships/{iid}/match').json()
    assert m['ai_match']['score'] == 81 and m['ai_match']['gaps'] == ['Kubernetes']
    assert user_client.get('/api/internships?q=acme').json()['items'][0]['ai_score'] == 81


# ---------- applications ----------

def test_application_lifecycle_with_approval(user_client, monkeypatch, fake_ai):
    seed()
    _stub_fetch(monkeypatch)
    iid = user_client.get('/api/internships?q=acme').json()['items'][0]['id']
    r = user_client.post('/api/applications', json={'internship_id': iid})
    assert r.status_code == 201
    app_id = r.json()['id']
    assert user_client.post('/api/applications', json={'internship_id': iid}).status_code == 409

    # No profile facts yet: drafting refuses rather than inventing
    assert user_client.post(f'/api/applications/{app_id}/draft', json={}).status_code == 422
    user_client.put('/api/profile', json={'skills': ['Python', 'PyTorch']})
    d = user_client.post(f'/api/applications/{app_id}/draft', json={'questions': ['What is your favorite project?']})
    assert d.status_code == 200, d.text
    draft = d.json()
    assert draft['draft_state'] == 'draft' and draft['status'] == 'preparing'
    assert [a['question'] for a in draft['answers']] == ['Why do you want to work here?', 'What is your favorite project?']

    # Can't mark applied with an unapproved draft
    assert user_client.patch(f'/api/applications/{app_id}', json={'status': 'applied'}).status_code == 409
    # Placeholders block approval
    user_client.patch(f'/api/applications/{app_id}', json={'cover_letter': 'Hello [Hiring Manager]'})
    assert user_client.post(f'/api/applications/{app_id}/approve', json={'confirm': True}).status_code == 409
    user_client.patch(f'/api/applications/{app_id}', json={'cover_letter': 'Hello team, I built ML pipelines.'})
    ok = user_client.post(f'/api/applications/{app_id}/approve', json={'confirm': True}).json()
    assert ok['draft_state'] == 'approved' and ok['status'] == 'ready'
    # Editing after approval needs approval again
    again = user_client.patch(f'/api/applications/{app_id}', json={'cover_letter': 'Changed.'}).json()
    assert again['draft_state'] == 'draft'
    user_client.post(f'/api/applications/{app_id}/approve', json={'confirm': True})
    applied = user_client.patch(f'/api/applications/{app_id}', json={'status': 'applied'}).json()
    assert applied['status'] == 'applied' and applied['applied_at'] and applied['follow_up_date']
    assert [e['kind'] for e in applied['events']][:2] == ['created', 'draft']

    stats = user_client.get('/api/applications/stats').json()
    assert stats['by_status']['applied'] == 1
    csv = user_client.get('/api/applications/export.csv').text
    assert 'Acme AI' in csv
    dash = user_client.get('/api/dashboard').json()
    assert dash['applications']['total'] == 1 and len(dash['top_matches']) == 3


def test_manual_application_and_isolation(user_client, client):
    r = user_client.post('/api/applications', json={'company': 'Globex', 'title': 'SWE Intern', 'url': 'https://globex.example/jobs/1',
                                                    'status': 'applied'})
    assert r.status_code == 201 and r.json()['applied_at']
    app_id = r.json()['id']
    assert user_client.post('/api/applications', json={'company': 'globex', 'title': 'swe intern'}).status_code == 409
    assert user_client.post('/api/applications', json={'company': 'X'}).status_code == 422
    assert user_client.post('/api/applications', json={'company': 'X', 'title': 'Y', 'url': 'javascript:alert(1)'}).status_code == 422
    r = user_client.patch(f'/api/applications/{app_id}', json={'follow_up_date': str(dt.date.today()), 'notes': 'Emailed'})
    assert r.json()['notes'] == 'Emailed'
    # A second user can't see or touch it
    user_client.post('/api/auth/logout')
    client.post('/api/auth/register', json={'email': 'eve@example.edu', 'password': PASSWORD})
    assert client.get(f'/api/applications/{app_id}').status_code == 404
    assert client.request('DELETE', f'/api/applications/{app_id}').status_code == 404
    assert client.get('/api/applications').json()['items'] == []


def test_follow_up_reminders(user_client):
    from app.services.notifications import follow_up_reminders
    r = user_client.post('/api/applications', json={'company': 'Initech', 'title': 'Intern', 'status': 'applied'})
    user_client.patch(f"/api/applications/{r.json()['id']}", json={'follow_up_date': str(dt.date.today() - dt.timedelta(days=1))})
    with SessionLocal() as db:
        assert follow_up_reminders(db) == 1
        assert follow_up_reminders(db) == 0  # once
    assert user_client.get('/api/notifications').json()['items'][0]['kind'] == 'follow_up'


def test_from_url_rejects_linkedin(user_client):
    r = user_client.post('/api/internships/from-url', json={'url': 'https://www.linkedin.com/jobs/view/123'})
    assert r.status_code == 400 and 'LinkedIn' in r.json()['detail']


def test_resume_never_mixes_names_and_skill_false_positives():
    from app.services.matching import extract_skills
    assert 'JavaScript' not in extract_skills('Built with Node.js and Express')
    assert 'JavaScript' in extract_skills('JS, HTML, CSS')


def test_registration_name_kept_over_resume(user_client):
    r = user_client.post('/api/profile/resume', files={'file': ('cv.txt', ('Jordan Rivera\n' + RESUME).encode(), 'text/plain')})
    data = r.json()['profile']['data']
    assert (data['firstName'], data['lastName']) == ('Ada', 'Lovelace')
    r = user_client.post('/api/profile/resume?overwrite=true', files={'file': ('cv.txt', ('Jordan Rivera\n' + RESUME).encode(), 'text/plain')})
    data = r.json()['profile']['data']
    assert (data['firstName'], data['lastName']) == ('Jordan', 'Rivera')


def test_csv_export_neutralizes_formulas(user_client):
    user_client.post('/api/applications', json={'company': '=HYPERLINK("http://evil.example")', 'title': '+SUM(A1)',
                                                'notes': '@cmd'})
    csv = user_client.get('/api/applications/export.csv').text
    assert '\'=HYPERLINK' in csv and "'+SUM(A1)" in csv and "'@cmd" in csv


def test_fetch_sources_reads_the_skill_scripts_downloads(monkeypatch):
    """The real download contract, (bytes, date of an older copy or None), stubbed only at the network."""
    import io
    import json as j
    import time
    row = {'company_name': 'Acme AI', 'title': 'Software Engineer Intern', 'url': 'https://boards.greenhouse.io/acme/jobs/1',
           'active': True, 'is_visible': True, 'locations': ['NYC'], 'terms': ['Summer 2027'], 'date_posted': time.time()}
    monkeypatch.setattr(discovery.fi.os.path, 'exists', lambda p: False)
    monkeypatch.setattr(discovery.fi, 'open', lambda *a, **k: io.BytesIO(), raising=False)
    monkeypatch.setattr(discovery.fi.urllib.request, 'urlopen', lambda *a, **k: io.BytesIO(j.dumps([row]).encode()))
    items, failed, ok = discovery.fetch_sources()
    assert 'SimplifyJobs' in ok and any(i['company'] == 'Acme AI' for i in items)
    assert not any('SimplifyJobs' in f['source'] for f in failed)


def test_older_copy_of_a_list_never_closes_postings(monkeypatch):
    monkeypatch.setattr(discovery.fi, 'download', lambda url, cache: (b'[]', '2026-12-30'))
    _, failed, ok = discovery.fetch_sources()
    assert not ok and any('2026-12-30' in f['error'] for f in failed)
