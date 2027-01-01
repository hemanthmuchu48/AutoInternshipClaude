"""Resume upload: validate the file, extract its text, and turn it into profile fields (Claude when configured,
a transparent rule-based reading otherwise)."""
from __future__ import annotations

import io
import re
import secrets
from pathlib import Path
from typing import Any

from ..config import settings
from . import ai
from .matching import canonical_skill, extract_skills

ALLOWED = {'.pdf': 'application/pdf', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
           '.txt': 'text/plain'}


class ResumeError(Exception):
    pass


def validate(filename: str, data: bytes) -> str:
    ext = Path(filename or '').suffix.lower()
    if ext not in ALLOWED:
        raise ResumeError('Upload a PDF, Word (.docx) or plain-text resume.')
    if not data:
        raise ResumeError('The file is empty.')
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ResumeError(f'The file is larger than {settings.max_upload_mb} MB.')
    if ext == '.pdf' and not data.startswith(b'%PDF'):
        raise ResumeError('This file is not a valid PDF.')
    if ext == '.docx' and not data.startswith(b'PK'):
        raise ResumeError('This file is not a valid Word document.')
    return ext


def extract_text(ext: str, data: bytes) -> str:
    try:
        if ext == '.pdf':
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ResumeError('This PDF is password-protected. Upload an unprotected copy.')
            text = '\n'.join((page.extract_text() or '') for page in reader.pages)
        elif ext == '.docx':
            import docx
            d = docx.Document(io.BytesIO(data))
            parts = [p.text for p in d.paragraphs]
            for table in d.tables:
                for row in table.rows:
                    parts.append(' | '.join(c.text for c in row.cells))
            text = '\n'.join(parts)
        else:
            text = data.decode('utf-8', 'replace')
    except ResumeError:
        raise
    except Exception:
        raise ResumeError('Could not read this file. Try saving it again as PDF or .docx.')
    text = re.sub(r'[ \t]+', ' ', text).strip()
    text = re.sub(r'\n{3,}', '\n\n', text)
    if len(text) < 40:
        raise ResumeError('No readable text was found. If the resume is a scanned image, upload a text-based PDF or .docx.')
    return text


def store(user_id: int, ext: str, data: bytes) -> Path:
    folder = settings.upload_dir / str(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob('resume-*'):
        old.unlink(missing_ok=True)
    path = folder / f'resume-{secrets.token_hex(8)}{ext}'  # never the user's filename on disk
    path.write_bytes(data)
    return path


EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
PHONE = re.compile(r'(\+?\d[\d\s().-]{8,}\d)')
LINKEDIN = re.compile(r'(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+/?', re.I)
GITHUB = re.compile(r'(?:https?://)?(?:www\.)?github\.com/[\w-]+/?', re.I)


def heuristic_parse(text: str) -> dict[str, Any]:
    """Rule-based reading: contact details, links and skills from the vocabulary. Clearly weaker than Claude."""
    first_line = next((l.strip() for l in text.splitlines() if l.strip()), '')
    name_parts = first_line.split() if len(first_line.split()) <= 4 and not EMAIL.search(first_line) else []
    out: dict[str, Any] = {
        'first_name': name_parts[0] if name_parts else '',
        'last_name': ' '.join(name_parts[1:]) if len(name_parts) > 1 else '',
        'email': (EMAIL.search(text) or [''])[0] if EMAIL.search(text) else '',
        'phone': PHONE.search(text).group(1).strip() if PHONE.search(text) else '',
        'linkedin': LINKEDIN.search(text).group(0) if LINKEDIN.search(text) else '',
        'github': GITHUB.search(text).group(0) if GITHUB.search(text) else '',
        'skills': extract_skills(text),
    }
    m = re.search(r'(?:expected|anticipated)?\s*graduation[:\s]+([A-Za-z]+\.?\s+\d{4}|\d{4})', text, re.I)
    if m:
        out['expected_graduation'] = m.group(1)
    return out


def parse(text: str) -> tuple[dict[str, Any], str]:
    """(parsed fields, 'ai' or 'heuristic')."""
    if settings.ai_enabled:
        return ai.parse_resume(text).model_dump(), 'ai'
    return heuristic_parse(text), 'heuristic'


FIELD_MAP = {'first_name': 'firstName', 'last_name': 'lastName', 'email': 'email', 'phone': 'phone', 'city': 'city',
             'state': 'state', 'country': 'country', 'linkedin': 'linkedin', 'github': 'github', 'portfolio': 'portfolio',
             'summary': 'summary', 'expected_graduation': 'expectedGraduation'}


def apply_to_profile(profile, parsed: dict[str, Any], overwrite: bool = False) -> list[str]:  # noqa: ANN001
    """Merge parsed fields into the profile, filling blanks (or everything with overwrite). Returns changed fields."""
    data = dict(profile.data or {})
    changed: list[str] = []
    # A name is one unit: never mix a typed first name with a parsed last name
    first, last = (parsed.get('first_name') or '').strip(), (parsed.get('last_name') or '').strip()
    has_name = str(data.get('firstName', '')).strip() or str(data.get('lastName', '')).strip()
    if first and (overwrite or not has_name):
        for key, val in (('firstName', first), ('lastName', last)):
            if data.get(key) != val:
                data[key] = val
                changed.append(key)
    for src, dst in FIELD_MAP.items():
        if dst in ('firstName', 'lastName'):
            continue
        val = (parsed.get(src) or '').strip() if isinstance(parsed.get(src), str) else ''
        if val and (overwrite or not str(data.get(dst, '')).strip()):
            if data.get(dst) != val:
                data[dst] = val
                changed.append(dst)
    for key in ('education', 'work', 'projects'):
        items = parsed.get(key) or []
        if items and (overwrite or not data.get(key)):
            data[key] = items
            changed.append(key)
    if parsed.get('relevant_coursework') and (overwrite or not data.get('relevantCoursework')):
        data['relevantCoursework'] = ', '.join(parsed['relevant_coursework'])
        changed.append('relevantCoursework')
    skills = list(dict.fromkeys([*(profile.skills or []), *(canonical_skill(s) for s in parsed.get('skills') or [])]))
    if skills != (profile.skills or []):
        profile.skills = skills
        changed.append('skills')
    if parsed.get('interests') and (overwrite or not profile.interests):
        profile.interests = list(dict.fromkeys(parsed['interests']))
        changed.append('interests')
    if parsed.get('suggested_role_types') and not profile.role_types:
        profile.role_types = list(dict.fromkeys(parsed['suggested_role_types']))
        changed.append('role_types')
    data['skills'] = ', '.join(profile.skills or [])
    profile.data = data
    return changed
