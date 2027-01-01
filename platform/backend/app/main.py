from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import scheduler
from .config import settings
from .db import init_db
from .routers import applications, auth, internships, notifications, profile

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('autointernship')


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    scheduler.start()
    log.info('AutoInternship platform started (env=%s, ai=%s, discovery=%s)', settings.env, settings.ai_enabled,
             settings.discovery_enabled)
    yield
    scheduler.stop()


app = FastAPI(title='AutoInternship', version='2.0.0', lifespan=lifespan,
              docs_url=None if settings.is_production else '/api/docs', redoc_url=None, openapi_url=None
              if settings.is_production else '/api/openapi.json')

if not settings.is_production:
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=True,
                       allow_methods=['*'], allow_headers=['*'])

UNSAFE = {'POST', 'PUT', 'PATCH', 'DELETE'}


@app.middleware('http')
async def security(request: Request, call_next):
    # CSRF defense in depth (the session cookie is also SameSite=Lax): browsers won't send this custom header
    # cross-site without a CORS preflight that we don't allow in production.
    if request.method in UNSAFE and request.url.path.startswith('/api/') and \
            request.headers.get('x-requested-with') != 'fetch':
        return JSONResponse({'detail': 'Missing X-Requested-With header.'}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    if not request.url.path.startswith('/api/docs'):
        response.headers.setdefault(
            'Content-Security-Policy',
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if settings.cookie_secure:
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    return response


FIELD_NAMES = {'email': 'Email', 'password': 'Password', 'new_password': 'New password', 'name': 'Name'}


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = []
    for e in exc.errors():
        loc = [str(x) for x in e.get('loc', []) if x not in ('body', 'query', 'path')]
        field = loc[-1] if loc else ''
        msg = str(e.get('msg', 'Invalid value')).removeprefix('Value error, ')
        if 'valid email' in msg:
            msg = 'Enter a valid email address.'
        errors.append({'field': field, 'message': msg})
    first = errors[0] if errors else {'field': '', 'message': 'Invalid request.'}
    label = FIELD_NAMES.get(first['field'], first['field'].replace('_', ' ').capitalize())
    detail = f"{label}: {first['message']}" if label else first['message']
    return JSONResponse({'detail': detail, 'errors': errors}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception('unhandled error', exc_info=exc)
    return JSONResponse({'detail': 'Something went wrong on our side. Please try again.'}, status_code=500)


@app.get('/api/health')
def health():
    return {'ok': True, 'ai_enabled': settings.ai_enabled, 'discovery_enabled': settings.discovery_enabled}


for r in (auth.router, profile.router, internships.router, applications.router, notifications.router):
    app.include_router(r)

# The built frontend (platform/frontend/dist), with client-side routes falling back to index.html
dist = settings.frontend_dist
if (dist / 'index.html').exists():
    if (dist / 'assets').exists():
        app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

    @app.get('/{path:path}', include_in_schema=False)
    def spa(path: str):
        if path.startswith('api/'):
            return JSONResponse({'detail': 'Not found.'}, status_code=404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(dist / 'index.html')
