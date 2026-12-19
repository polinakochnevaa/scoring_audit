"""Точка входа приложения."""
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from plotly.offline import get_plotlyjs
from .api import router
from .db import Base, engine

ROOT = Path(__file__).parent
APP_JS_VERSION = sha256(b''.join(
    (ROOT / 'static' / name).read_bytes() for name in ('app.js', 'analysis-ui.js', 'detail-ui.js')
)).hexdigest()
STYLE_CSS_VERSION = sha256((ROOT / 'static' / 'style.css').read_bytes()).hexdigest()


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title='Scoring Audit', version='1.1.1', lifespan=lifespan)
app.include_router(router)
app.mount('/static', StaticFiles(directory=ROOT/'static'), name='static')
templates = Jinja2Templates(directory=ROOT/'templates')


@app.get('/', response_class=HTMLResponse, include_in_schema=False)
def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name='index.html',
        context={'app_js_version': APP_JS_VERSION, 'style_css_version': STYLE_CSS_VERSION},
        headers={'Cache-Control': 'no-cache'},
    )


@app.get('/plotly.js', include_in_schema=False)
def plotly():
    return Response(get_plotlyjs(), media_type='application/javascript', headers={'Cache-Control':'public, max-age=86400'})
