from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..config import REPO_DIR, settings
from ..db import get_db
from ..models import Profile, User, utcnow
from ..security import current_user, limiter
from ..services import resume as resume_svc
from ..services.ai import AIError

router = APIRouter(prefix='/api', tags=['profile'])

TEMPLATE = json.loads((REPO_DIR / 'internship-application' / 'references' / 'profile-template.json').read_text('utf-8'))
LIST_FIELDS = {k for k, v in TEMPLATE.items() if isinstance(v, list)}
TEXT_FIELDS = {k for k, v in TEMPLATE.items() if isinstance(v, str)}
ROLE_TYPES = ('software', 'data', 'hardware', 'product', 'quant')


def get_profile(user: User, db: Session) -> Profile:
    if user.profile is None:
        user.profile = Profile(data={'email': user.email})
        db.commit()
    return user.profile


def _clean_list(values: list[str], max_items: int, max_len: int) -> list[str]:
    out = []
    for v in values:
        v = ' '.join(str(v).split())
        if v and len(v) <= max_len and v.lower() not in {x.lower() for x in out}:
            out.append(v)
    return out[:max_items]


class ProfileIn(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)
    skills: list[str] = Field(default_factory=list, max_length=150)
    interests: list[str] = Field(default_factory=list, max_length=50)
    role_types: list[Literal['software', 'data', 'hardware', 'product', 'quant']] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list, max_length=30)
    remote_preference: Literal['any', 'remote', 'hybrid', 'onsite'] = 'any'
    target_term: str = Field('', max_length=40, pattern=r'^((Summer|Fall|Winter|Spring) 20\d\d)?$')

    @field_validator('data')
    @classmethod
    def check_data(cls, v: dict[str, Any]) -> dict[str, Any]:
        unknown = set(v) - set(TEMPLATE)
        if unknown:
            raise ValueError('Unknown profile fields: ' + ', '.join(sorted(unknown)))
        for k, val in v.items():
            if k in TEXT_FIELDS and not isinstance(val, str):
                raise ValueError(f'{k} must be text')
            if k in TEXT_FIELDS and len(val) > 5000:
                raise ValueError(f'{k} is too long')
            if k in LIST_FIELDS and not isinstance(val, list):
                raise ValueError(f'{k} must be a list')
            if k in LIST_FIELDS and len(json.dumps(val)) > 50000:
                raise ValueError(f'{k} is too long')
        return v


def completeness(p: Profile) -> dict[str, Any]:
    d = p.data or {}
    checks = {
        'Name': bool(d.get('firstName') and d.get('lastName')),
        'Contact email': bool(d.get('email')),
        'Education': bool(d.get('education')),
        'Skills': len(p.skills or []) >= 3,
        'Role types': bool(p.role_types),
        'Locations or remote preference': bool(p.preferred_locations) or p.remote_preference == 'remote',
        'Target term': bool(p.target_term),
        'Resume': bool(p.resume_text),
    }
    done = sum(checks.values())
    return {'percent': round(100 * done / len(checks)), 'missing': [k for k, ok in checks.items() if not ok]}


def profile_out(p: Profile) -> dict[str, Any]:
    return {
        'data': {**{k: ('' if isinstance(v, str) else []) for k, v in TEMPLATE.items()}, **(p.data or {})},
        'skills': p.skills or [], 'interests': p.interests or [], 'role_types': p.role_types or [],
        'preferred_locations': p.preferred_locations or [], 'remote_preference': p.remote_preference,
        'target_term': p.target_term, 'resume': {
            'filename': p.resume_filename, 'uploaded_at': p.resume_uploaded_at.isoformat() if p.resume_uploaded_at else None,
            'parsed_by': p.resume_parsed_by, 'has_text': bool(p.resume_text), 'chars': len(p.resume_text or ''),
        },
        'completeness': completeness(p), 'updated_at': p.updated_at.isoformat() if p.updated_at else None,
    }


@router.get('/profile')
def read_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return profile_out(get_profile(user, db))


@router.put('/profile')
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(user, db)
    data = {**(p.data or {}), **body.data}
    p.skills = _clean_list(body.skills, 150, 60)
    p.interests = _clean_list(body.interests, 50, 80)
    p.role_types = list(dict.fromkeys(body.role_types))
    p.preferred_locations = _clean_list(body.preferred_locations, 30, 80)
    p.remote_preference = body.remote_preference
    p.target_term = body.target_term
    # Keep the extension-compatible fields in step with the structured ones
    data['skills'] = ', '.join(p.skills)
    data['roleTypes'] = ', '.join(p.role_types)
    data['internshipTerm'] = p.target_term
    data['workPreference'] = {'any': '', 'remote': 'Remote', 'hybrid': 'Hybrid', 'onsite': 'On-site'}[p.remote_preference]
    p.data = data
    p.updated_at = utcnow()
    db.commit()
    return profile_out(p)


@router.post('/profile/resume')
async def upload_resume(file: UploadFile = File(...), overwrite: bool = False, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    limiter.check(f'resume:{user.id}', 20, 3600)
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        ext = resume_svc.validate(file.filename or '', data)
        text = resume_svc.extract_text(ext, data)
    except resume_svc.ResumeError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    p = get_profile(user, db)
    path = resume_svc.store(user.id, ext, data)
    p.resume_path, p.resume_filename = str(path), Path(file.filename or 'resume').name[:255]
    p.resume_text, p.resume_uploaded_at = text, utcnow()
    warning = None
    try:
        parsed, by = resume_svc.parse(text)
    except AIError as e:
        parsed, by = resume_svc.heuristic_parse(text), 'heuristic'
        warning = f'AI parsing failed ({e}); used basic parsing instead.'
    changed = resume_svc.apply_to_profile(p, parsed, overwrite=overwrite)
    p.resume_parsed_by = by
    p.updated_at = utcnow()
    db.commit()
    return {'profile': profile_out(p), 'parsed_by': by, 'changed': changed, 'warning': warning}


@router.get('/profile/resume')
def download_resume(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(user, db)
    path = Path(p.resume_path) if p.resume_path else None
    if not path or not path.exists() or settings.upload_dir.resolve() not in path.resolve().parents:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'No resume uploaded yet.')
    return FileResponse(path, filename=p.resume_filename or path.name)


@router.delete('/profile/resume')
def delete_resume(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(user, db)
    if p.resume_path:
        Path(p.resume_path).unlink(missing_ok=True)
    p.resume_path = p.resume_filename = p.resume_text = p.resume_parsed_by = ''
    p.resume_uploaded_at = None
    db.commit()
    return profile_out(p)


@router.get('/profile/export')
def export_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """profile.json in the AutoInternship extension's format (its profile page can restore it)."""
    p = get_profile(user, db)
    data = {**TEMPLATE, **{k: v for k, v in (p.data or {}).items() if k in TEMPLATE}}
    return JSONResponse(data, headers={'Content-Disposition': 'attachment; filename="profile.json"'})


class SettingsIn(BaseModel):
    name: str = Field('', max_length=120)
    notify_in_app: bool = True
    notify_email: bool = False
    notify_min_score: int = Field(70, ge=0, le=100)


def settings_out(user: User) -> dict[str, Any]:
    return {'name': user.name, 'email': user.email, 'notify_in_app': user.notify_in_app,
            'notify_email': user.notify_email, 'notify_min_score': user.notify_min_score,
            'email_available': settings.email_enabled, 'ai_enabled': settings.ai_enabled,
            'ai_model': settings.anthropic_model if settings.ai_enabled else None}


@router.get('/settings')
def read_settings(user: User = Depends(current_user)):
    return settings_out(user)


@router.put('/settings')
def update_settings(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.name = body.name.strip()
    user.notify_in_app, user.notify_email, user.notify_min_score = body.notify_in_app, body.notify_email, body.notify_min_score
    db.commit()
    return settings_out(user)
