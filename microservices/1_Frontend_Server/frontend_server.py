"""TIER 1 — Frontend Web Server (Stateless UI + Reverse Proxy ke Server 2 Backend Core API).

Menyajikan file statis UI (Portal User, Admin CMS, API Docs) dari folder ./public/
dan meneruskan seluruh request /api/* ke BACKEND_API_URL (Server 2).
Untuk produksi skala besar, Anda juga bisa memakai nginx.conf atau Caddyfile di folder ini.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import os
from http.cookiejar import CookiePolicy
from pathlib import Path
from typing import Dict, Optional

import requests
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
BACKEND_API_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8010").rstrip("/")
INTERNAL_OCR_TOKEN = os.getenv("INTERNAL_OCR_TOKEN", "ocr-internal-3tier-secret-2026").strip()

# Auto-load saved 3-tier topology from Control Plane if present and env not overridden
_TOPO_FILE = BASE_DIR.parent.parent / "loadbalancer" / "cluster_topology.json"
if _TOPO_FILE.is_file():
    try:
        _topo = json.loads(_TOPO_FILE.read_text(encoding="utf-8"))
        if not os.getenv("BACKEND_API_URL"):
            _be_url = str((_topo.get("backend") or {}).get("url") or "").strip().rstrip("/")
            if _be_url.startswith(("http://", "https://")):
                BACKEND_API_URL = _be_url
        if not os.getenv("INTERNAL_OCR_TOKEN"):
            _tok = str(_topo.get("internal_token") or "").strip()
            if _tok:
                INTERNAL_OCR_TOKEN = _tok
    except Exception:
        pass

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
    "content-encoding", "date",
}


class _NoCookiePolicy(CookiePolicy):
    netscape = True
    rfc2965 = False
    hide_cookie2 = True
    def set_ok(self, cookie, request): return False
    def return_ok(self, cookie, request): return False
    def domain_return_ok(self, domain, request): return False
    def path_return_ok(self, path, request): return False


_session = requests.Session()
_session.cookies.set_policy(_NoCookiePolicy())

app = FastAPI(title="OCR Tier 1 — Frontend Server", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(PUBLIC_DIR)), name="static")


class FrontendConfigUpdate(BaseModel):
    backend_api_url: str
    internal_token: Optional[str] = None


@app.get("/frontend/health")
def frontend_health():
    return {"service": "1_Frontend_Server", "status": "ok", "backend_target": BACKEND_API_URL}


@app.post("/frontend/config")
def frontend_update_config(
    payload: FrontendConfigUpdate,
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
) -> Dict[str, str]:
    global BACKEND_API_URL, INTERNAL_OCR_TOKEN
    if INTERNAL_OCR_TOKEN and (not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), INTERNAL_OCR_TOKEN)):
        raise HTTPException(status_code=403, detail="X-Internal-Token tidak valid.")
    new_url = payload.backend_api_url.strip().rstrip("/")
    if not new_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL Backend harus diawali http:// atau https://")
    BACKEND_API_URL = new_url
    if payload.internal_token is not None and payload.internal_token.strip():
        INTERNAL_OCR_TOKEN = payload.internal_token.strip()
    return {"status": "updated", "backend_target": BACKEND_API_URL}


@app.get("/")
@app.get("/login")
def serve_login():
    return FileResponse(str(PUBLIC_DIR / "login.html"))


@app.get("/user")
@app.get("/user/{subpath:path}")
def serve_user(subpath: str = ""):
    return FileResponse(str(PUBLIC_DIR / "index.html"))


@app.get("/admin")
@app.get("/admin/{subpath:path}")
def serve_admin(subpath: str = ""):
    return FileResponse(str(PUBLIC_DIR / "admin.html"))


@app.get("/docs")
def serve_docs():
    return FileResponse(str(PUBLIC_DIR / "docs.html"))


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@app.api_route("/openapi.json", methods=["GET"])
async def proxy_to_backend(request: Request, path: str = ""):
    target_path = f"/api/{path}" if request.url.path.startswith("/api/") else request.url.path
    qs = f"?{request.url.query}" if request.url.query else ""
    url = f"{BACKEND_API_URL}{target_path}{qs}"

    req_headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
    if request.client:
        req_headers["X-Forwarded-For"] = request.client.host

    body = await request.body()
    req_timeout = 1800 if target_path.startswith("/api/ocr/batch") else 300
    try:
        upstream = _session.request(
            method=request.method,
            url=url,
            headers=req_headers,
            data=body if body else None,
            timeout=(10, req_timeout),
            allow_redirects=False,
        )
    except Exception as exc:
        return Response(
            content=f'{{"detail":"Backend Core API ({BACKEND_API_URL}) tidak terjangkau: {exc}"}}',
            status_code=502,
            media_type="application/json",
        )

    resp_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP}
    return Response(content=upstream.content, status_code=upstream.status_code, headers=resp_headers)
