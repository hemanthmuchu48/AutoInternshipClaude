import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

TMP = Path(tempfile.mkdtemp(prefix='autointernship-test-'))
os.environ.update({'DATABASE_URL': f"sqlite:///{(TMP / 'test.db').as_posix()}", 'DISCOVERY_ENABLED': 'false',
                   'UPLOAD_DIR': str(TMP / 'uploads'), 'SECRET_KEY': 'test-secret-key-that-is-long-enough-for-hs256', 'ANTHROPIC_API_KEY': '',
                   'AI_ENABLED': '', 'APP_ENV': 'test'})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.routers.internships import clear_cache  # noqa: E402
from app.security import limiter  # noqa: E402
from app.services import ai  # noqa: E402

PASSWORD = 'Sup3rSecret!'


class Client(TestClient):
    """Sends the CSRF header the frontend sends."""

    def request(self, method, url, **kw):  # noqa: ANN001, ANN201
        headers = dict(kw.pop('headers', None) or {})
        headers.setdefault('X-Requested-With', 'fetch')
        return super().request(method, url, headers=headers, **kw)


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    limiter.reset()
    clear_cache()
    yield


@pytest.fixture
def client():
    with Client(app) as c:
        yield c


@pytest.fixture
def user_client(client):
    r = client.post('/api/auth/register', json={'email': 'ada@example.edu', 'password': PASSWORD, 'name': 'Ada Lovelace'})
    assert r.status_code == 201, r.text
    return client


class FakeMessages:
    """Stands in for client.beta.messages: returns a valid instance of the requested schema."""

    def __init__(self, builders):
        self.builders = builders
        self.calls = []

    def parse(self, **kw):  # noqa: ANN201
        self.calls.append(kw)
        schema = kw['output_format']
        return SimpleNamespace(stop_reason='end_turn', parsed_output=self.builders[schema.__name__](kw))


@pytest.fixture
def fake_ai(monkeypatch):
    builders = {
        'ParsedResume': lambda kw: ai.ParsedResume(first_name='Ada', last_name='Lovelace', email='ada@example.edu',
                                                   skills=['Python', 'SQL', 'PyTorch'], suggested_role_types=['data'],
                                                   education=[ai.EducationItem(school='State U', degree='B.S. Computer Science')],
                                                   summary='CS student focused on ML.'),
        'PostingAnalysis': lambda kw: ai.PostingAnalysis(summary='ML intern role.', required_skills=['Python', 'PyTorch', 'Kubernetes'],
                                                         responsibilities=['Train models']),
        'MatchAssessment': lambda kw: ai.MatchAssessment(score=81, verdict='good', summary='Solid fit.',
                                                         strengths=['Python'], gaps=['Kubernetes']),
        'ApplicationDraft': lambda kw: ai.ApplicationDraft(
            cover_letter='I built ML pipelines in Python at State U.',
            answers=[ai.DraftAnswer(question=q, answer='Because of my ML coursework.')
                     for q in __import__('re').findall(r'<question>(.*?)</question>', kw['messages'][0]['content'])]),
    }
    fake = SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(builders)))
    monkeypatch.setattr(type(settings), 'ai_enabled', property(lambda self: True))
    ai.set_client(fake)
    yield fake.beta.messages
    ai.set_client(None)
