"""100% Offline Least-Connections Reverse Proxy Load Balancer for OCR On-Premise.

Run without modifying ANY file in the master OCR app:
    uvicorn loadbalancer.lb_server:app --host 0.0.0.0 --port 8000

Features:
- Least-Connections load balancing (ideal for variable-duration CPU OCR jobs)
- Automatic 5-second health checks (/api/health) + instant failover if a laptop drops
- Sticky job_id routing for /api/ocr/progress/{job_id}
- X-Served-By response header for performance test attribution
- Built-in 100% offline Cluster Dashboard at /lb/dashboard and JSON telemetry at /lb/status
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.cookiejar import DefaultCookiePolicy
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from requests.adapters import HTTPAdapter

LB_DIR = Path(__file__).resolve().parent
load_dotenv(LB_DIR.parent / ".env")
CONFIG_PATH = LB_DIR / "workers.json"
TOPOLOGY_PATH = LB_DIR / "cluster_topology.json"
DASHBOARD_HTML_PATH = LB_DIR / "dashboard.html"

def _build_default_topology() -> Dict[str, Any]:
    fe_url = os.getenv("FRONTEND_SERVICE_URL", "http://127.0.0.1:3000").strip().rstrip("/")
    be_url = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8010").strip().rstrip("/")
    raw_ocr = os.getenv("OCR_ENGINE_URLS", "").strip()
    if raw_ocr:
        ocr_nodes = [
            {"name": f"ocr-engine-{i}", "url": u.strip().rstrip("/"), "enabled": True}
            for i, u in enumerate(raw_ocr.split(","), start=1)
            if u.strip().startswith(("http://", "https://"))
        ]
    else:
        ocr_nodes = [
            {"name": "ocr-engine-1", "url": "http://127.0.0.1:8012", "enabled": True},
            {"name": "ocr-engine-2", "url": "http://127.0.0.1:8013", "enabled": True},
            {"name": "ocr-engine-3", "url": "http://127.0.0.1:8014", "enabled": True},
        ]
    return {
        "frontend": {"name": "frontend-server-1", "url": fe_url, "enabled": True},
        "backend": {"name": "backend-core-1", "url": be_url, "enabled": True},
        "internal_token": os.getenv("INTERNAL_OCR_TOKEN", "ocr-internal-3tier-secret-2026"),
        "ocr_engines": ocr_nodes,
    }


DEFAULT_TOPOLOGY: Dict[str, Any] = _build_default_topology()


def _load_topology() -> Dict[str, Any]:
    if os.getenv("LB_USE_ENV_TOPOLOGY", "").strip().lower() in ("1", "true", "yes") or not TOPOLOGY_PATH.is_file():
        return json.loads(json.dumps(_build_default_topology()))
    try:
        raw = json.loads(TOPOLOGY_PATH.read_text(encoding="utf-8"))
        return {
            "frontend": raw.get("frontend") or DEFAULT_TOPOLOGY["frontend"],
            "backend": raw.get("backend") or DEFAULT_TOPOLOGY["backend"],
            "internal_token": str(raw.get("internal_token") or DEFAULT_TOPOLOGY["internal_token"]),
            "ocr_engines": list(raw.get("ocr_engines") or []),
        }
    except Exception:
        return json.loads(json.dumps(DEFAULT_TOPOLOGY))


def _save_topology(data: Dict[str, Any]) -> Dict[str, Any]:
    fe_url = str((data.get("frontend") or {}).get("url") or "http://127.0.0.1:3000").strip().rstrip("/")
    be_url = str((data.get("backend") or {}).get("url") or "http://127.0.0.1:8010").strip().rstrip("/")
    if not fe_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL Frontend Server harus diawali http:// atau https://")
    if not be_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL Backend Core API harus diawali http:// atau https://")

    clean = {
        "frontend": {
            "name": str((data.get("frontend") or {}).get("name") or "frontend-server-1").strip(),
            "url": fe_url,
            "enabled": bool((data.get("frontend") or {}).get("enabled", True)),
        },
        "backend": {
            "name": str((data.get("backend") or {}).get("name") or "backend-core-1").strip(),
            "url": be_url,
            "enabled": bool((data.get("backend") or {}).get("enabled", True)),
        },
        "internal_token": str(data.get("internal_token") or "ocr-internal-3tier-secret-2026").strip(),
        "ocr_engines": [],
    }
    seen_urls: set[str] = set()
    for i, item in enumerate(data.get("ocr_engines") or [], start=1):
        if not isinstance(item, dict):
            continue
        u = str(item.get("url") or "").strip().rstrip("/")
        if not u:
            continue
        if not u.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail=f"URL OCR Engine #{i} ({u}) harus diawali http:// atau https://")
        if u.lower() in seen_urls:
            continue
        seen_urls.add(u.lower())
        clean["ocr_engines"].append(
            {
                "name": str(item.get("name") or f"ocr-engine-{i}").strip(),
                "url": u,
                "enabled": bool(item.get("enabled", True)),
            }
        )
    TOPOLOGY_PATH.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    return clean


def _probe_tier_node(tier: str, url: str, token: str = "") -> Dict[str, Any]:
    base = str(url or "").strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        return {"online": False, "latency_ms": 0, "detail": "URL harus diawali http:// atau https://"}
    path = "/frontend/health" if tier == "frontend" else ("/api/health" if tier == "backend" else "/internal/health")
    hdrs = {"X-Internal-Token": token} if (tier == "ocr_engine" and token) else {}
    t0 = time.perf_counter()
    try:
        r = STATE.session.get(f"{base}{path}", headers=hdrs, timeout=2.5)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        if r.status_code == 200:
            info = {}
            try:
                info = r.json()
            except Exception:
                pass
            return {"online": True, "latency_ms": ms, "info": info, "detail": "ONLINE"}
        return {"online": False, "latency_ms": ms, "detail": f"HTTP {r.status_code}"}
    except Exception as exc:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"online": False, "latency_ms": ms, "detail": str(exc)[:140]}

LB_ADMIN_USER = os.getenv("LB_ADMIN_USER") or os.getenv("OCR_ADMIN_USERNAME", "admin")
LB_ADMIN_PASS = os.getenv("LB_ADMIN_PASS") or os.getenv("OCR_ADMIN_PASSWORD", "Admin@1234")
_BASIC_AUTH = HTTPBasic()


def require_lb_admin(creds: HTTPBasicCredentials = Depends(_BASIC_AUTH)) -> str:
    ok_u = secrets.compare_digest(creds.username.encode("utf-8"), LB_ADMIN_USER.encode("utf-8"))
    ok_p = secrets.compare_digest(creds.password.encode("utf-8"), LB_ADMIN_PASS.encode("utf-8"))
    if not (ok_u and ok_p):
        raise HTTPException(
            status_code=401,
            detail="Autentikasi Admin diperlukan untuk mengakses Dashboard Load Balancer.",
            headers={"WWW-Authenticate": 'Basic realm="OCR Load Balancer Admin"'},
        )
    return creds.username

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "content-encoding",
    "date",
    "server",
}


class _NoCookiePolicy(DefaultCookiePolicy):
    """Prevent requests.Session from storing/leaking HttpOnly cookies across clients."""

    def set_ok(self, cookie, request):
        return False

    def return_ok(self, cookie, request):
        return False


@dataclass
class WorkerNode:
    name: str
    url: str
    enabled: bool = True
    healthy: bool = False
    active_requests: int = 0
    total_requests: int = 0
    error_count: int = 0
    total_latency_ms: float = 0.0
    last_checked_at: Optional[str] = None
    last_error: str = ""

    @property
    def avg_latency_ms(self) -> float:
        ok_cnt = max(0, self.total_requests - self.error_count)
        return round(self.total_latency_ms / ok_cnt, 1) if ok_cnt > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "enabled": self.enabled,
            "healthy": self.healthy,
            "active_requests": self.active_requests,
            "total_requests": self.total_requests,
            "error_count": self.error_count,
            "avg_latency_ms": self.avg_latency_ms,
            "last_checked_at": self.last_checked_at,
            "last_error": self.last_error,
        }


class ClusterState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.workers: List[WorkerNode] = []
        self.strategy: str = "least_connections"
        self.health_interval: int = 5
        self.request_timeout: int = 300
        self._rr_idx: int = 0
        self._job_sticky: Dict[str, tuple[str, float]] = {}
        self.started_at: str = datetime.now(timezone.utc).isoformat()
        self.session = requests.Session()
        self.session.cookies.set_policy(_NoCookiePolicy())
        adapter = HTTPAdapter(pool_connections=32, pool_maxsize=64)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self.load_config()

    def load_config(self) -> None:
        if not CONFIG_PATH.is_file():
            raw = {"workers": [{"name": "laptop-1-primary", "url": "http://127.0.0.1:8001", "enabled": True}]}
        else:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        with self.lock:
            old_map = {w.url: w for w in self.workers}
            self.strategy = str(raw.get("strategy") or "least_connections")
            self.health_interval = max(2, int(raw.get("health_check_interval_seconds", 5)))
            self.request_timeout = max(30, int(raw.get("request_timeout_seconds", 300)))
            new_list: List[WorkerNode] = []
            for item in raw.get("workers", []):
                url = str(item.get("url") or "").rstrip("/")
                if not url:
                    continue
                prev = old_map.get(url)
                if prev:
                    prev.name = str(item.get("name") or prev.name)
                    prev.enabled = bool(item.get("enabled", True))
                    new_list.append(prev)
                else:
                    new_list.append(
                        WorkerNode(
                            name=str(item.get("name") or url),
                            url=url,
                            enabled=bool(item.get("enabled", True)),
                        )
                    )
            self.workers = new_list

    def check_worker_health(self, w: WorkerNode) -> None:
        if not w.enabled:
            w.healthy = False
            w.last_error = "Disabled in workers.json"
            w.last_checked_at = datetime.now(timezone.utc).isoformat()
            return
        try:
            r = self.session.get(f"{w.url}/api/health", timeout=2.5)
            w.healthy = r.status_code == 200
            w.last_error = "" if w.healthy else f"HTTP {r.status_code}"
        except Exception as exc:
            w.healthy = False
            w.last_error = str(exc)[:120]
        w.last_checked_at = datetime.now(timezone.utc).isoformat()

    def check_all_health(self) -> None:
        with self.lock:
            nodes = list(self.workers)
        for w in nodes:
            self.check_worker_health(w)
        # Prune old sticky job entries (> 15 min)
        cutoff = time.time() - 900.0
        with self.lock:
            self._job_sticky = {k: v for k, v in self._job_sticky.items() if v[1] >= cutoff}

    def bind_job(self, job_id: str, worker_name: str) -> None:
        if not job_id:
            return
        with self.lock:
            self._job_sticky[job_id] = (worker_name, time.time())

    def get_sticky_worker(self, job_id: str) -> Optional[WorkerNode]:
        with self.lock:
            entry = self._job_sticky.get(job_id)
            if not entry:
                return None
            wname = entry[0]
            for w in self.workers:
                if w.name == wname and w.enabled and w.healthy:
                    return w
        return None

    def pick_worker(self, exclude_urls: Optional[set[str]] = None) -> Optional[WorkerNode]:
        exclude = exclude_urls or set()
        with self.lock:
            candidates = [w for w in self.workers if w.enabled and w.healthy and w.url not in exclude]
            if not candidates:
                # Last-resort fallback: try enabled workers even if health check hasn't flipped yet
                candidates = [w for w in self.workers if w.enabled and w.url not in exclude]
            if not candidates:
                return None
            if self.strategy == "round_robin":
                chosen = candidates[self._rr_idx % len(candidates)]
                self._rr_idx += 1
                return chosen
            # Least-Connections with round-robin tie breaker
            min_active = min(w.active_requests for w in candidates)
            tied = [w for w in candidates if w.active_requests == min_active]
            chosen = tied[self._rr_idx % len(tied)]
            self._rr_idx += 1
            return chosen


STATE = ClusterState()


async def _health_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(STATE.check_all_health)
        except Exception:
            pass
        await asyncio.sleep(STATE.health_interval)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await asyncio.to_thread(STATE.check_all_health)
    task = asyncio.create_task(_health_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="OCR On-Premise Load Balancer",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


@app.get("/lb/status")
def lb_status(_admin: str = Depends(require_lb_admin)) -> Dict[str, Any]:
    with STATE.lock:
        workers = [w.to_dict() for w in STATE.workers]
    total_reqs = sum(w["total_requests"] for w in workers)
    online = sum(1 for w in workers if w["healthy"])
    return {
        "strategy": STATE.strategy,
        "started_at": STATE.started_at,
        "online_workers": online,
        "total_workers": len(workers),
        "total_requests": total_reqs,
        "workers": workers,
    }


@app.post("/lb/reload")
def lb_reload(_admin: str = Depends(require_lb_admin)) -> Dict[str, Any]:
    STATE.load_config()
    STATE.check_all_health()
    return {"status": "reloaded", **lb_status(_admin)}


@app.get("/lb/topology")
def lb_get_topology(_admin: str = Depends(require_lb_admin)) -> Dict[str, Any]:
    topo = _load_topology()
    tok = topo.get("internal_token", "")
    fe = topo["frontend"]
    be = topo["backend"]
    nodes = list(topo["ocr_engines"])

    # Probe all tier nodes in parallel so total latency is bounded by a single timeout (~2.5s)
    max_workers = max(2, min(12, 2 + len(nodes)))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        f_fe = pool.submit(_probe_tier_node, "frontend", fe["url"], tok) if fe.get("enabled", True) else None
        f_be = pool.submit(_probe_tier_node, "backend", be["url"], tok) if be.get("enabled", True) else None
        f_ocrs = [
            pool.submit(_probe_tier_node, "ocr_engine", n["url"], tok) if n.get("enabled", True) else None
            for n in nodes
        ]
        fe_st = f_fe.result() if f_fe else {"online": False, "latency_ms": 0, "detail": "Nonaktif"}
        be_st = f_be.result() if f_be else {"online": False, "latency_ms": 0, "detail": "Nonaktif"}
        ocr_list = [
            {**n, **(fut.result() if fut else {"online": False, "latency_ms": 0, "detail": "Nonaktif"})}
            for n, fut in zip(nodes, f_ocrs)
        ]

    return {
        "frontend": {**fe, **fe_st},
        "backend": {**be, **be_st},
        "internal_token": tok,
        "ocr_engines": ocr_list,
        "online_ocr_count": sum(1 for x in ocr_list if x.get("online")),
        "total_ocr_count": len(ocr_list),
    }


def _push_tier_config(url: str, payload: Dict[str, Any], prev_tok: str, new_tok: str) -> requests.Response:
    first_tok = prev_tok or new_tok
    r = STATE.session.post(url, json=payload, headers={"X-Internal-Token": first_tok}, timeout=4)
    if r.status_code == 403 and new_tok and new_tok != first_tok:
        r = STATE.session.post(url, json=payload, headers={"X-Internal-Token": new_tok}, timeout=4)
    return r


@app.post("/lb/topology")
async def lb_save_topology(request: Request, _admin: str = Depends(require_lb_admin)) -> Dict[str, Any]:
    body = await request.json()
    prev_tok = _load_topology().get("internal_token", "")
    saved = _save_topology(body)
    tok = saved["internal_token"]
    sync_report: Dict[str, Any] = {}

    fe_url = saved["frontend"]["url"]
    be_url = saved["backend"]["url"]
    if saved["frontend"].get("enabled", True) and fe_url:
        try:
            r = await asyncio.to_thread(
                _push_tier_config,
                f"{fe_url}/frontend/config",
                {"backend_api_url": be_url, "internal_token": tok},
                prev_tok,
                tok,
            )
            sync_report["frontend"] = {"ok": r.status_code == 200, "detail": f"HTTP {r.status_code} → target {be_url}"}
        except Exception as exc:
            sync_report["frontend"] = {"ok": False, "detail": f"Tersimpan lokal (Frontend sedang offline: {str(exc)[:80]})"}

    active_ocr_urls = [e["url"] for e in saved["ocr_engines"] if e.get("enabled", True)]
    if saved["backend"].get("enabled", True) and be_url:
        try:
            r = await asyncio.to_thread(
                _push_tier_config,
                f"{be_url}/api/tier/config",
                {"ocr_engine_urls": active_ocr_urls, "internal_token": tok},
                prev_tok,
                tok,
            )
            sync_report["backend"] = {"ok": r.status_code == 200, "detail": f"HTTP {r.status_code} → {len(active_ocr_urls)} OCR Engine aktif"}
        except Exception as exc:
            sync_report["backend"] = {"ok": False, "detail": f"Tersimpan lokal (Backend sedang offline: {str(exc)[:80]})"}

    return {"status": "saved", "topology": saved, "sync": sync_report}


@app.post("/lb/topology/test-node")
async def lb_test_topology_node(request: Request, _admin: str = Depends(require_lb_admin)) -> Dict[str, Any]:
    body = await request.json()
    tier = str(body.get("tier") or "ocr_engine").strip().lower()
    url = str(body.get("url") or "").strip()
    token = str(body.get("internal_token") or _load_topology().get("internal_token") or "").strip()
    return _probe_tier_node(tier, url, token)


@app.get("/lb/dashboard", response_class=HTMLResponse)
def lb_dashboard(_admin: str = Depends(require_lb_admin)) -> HTMLResponse:
    html = DASHBOARD_HTML_PATH.read_text(encoding="utf-8") if DASHBOARD_HTML_PATH.is_file() else "<h1>dashboard.html belum ditemukan</h1>"
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-cache, must-revalidate",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
        },
    )


def _extract_job_id_from_body(body: bytes) -> str:
    if not body or b"job_id" not in body:
        return ""
    m = re.search(rb'name="job_id"\r\n\r\n([A-Za-z0-9_\-]{4,80})', body)
    return m.group(1).decode("ascii", errors="ignore") if m else ""


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy_all(full_path: str, request: Request) -> Response:
    if request.method.upper() in ("TRACE", "TRACK", "CONNECT"):
        return Response(status_code=405, content="Method Not Allowed")
    body = await request.body()
    query = request.url.query
    path_with_query = f"/{full_path}" + (f"?{query}" if query else "")

    fwd_headers = {
        k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP_HEADERS
    }
    fwd_headers["X-Forwarded-For"] = request.client.host if request.client else "127.0.0.1"

    # Sticky routing for /api/ocr/progress/{job_id}
    sticky_worker = None
    if full_path.startswith("api/ocr/progress/"):
        jid = full_path.split("api/ocr/progress/", 1)[1].strip("/")
        sticky_worker = STATE.get_sticky_worker(jid)

    tried_urls: set[str] = set()
    last_exc: Optional[Exception] = None

    for attempt in range(max(1, len(STATE.workers))):
        worker = sticky_worker if (attempt == 0 and sticky_worker) else STATE.pick_worker(exclude_urls=tried_urls)
        if not worker:
            break
        tried_urls.add(worker.url)

        # Record job_id affinity when starting /api/ocr or /api/ocr/batch
        if full_path in ("api/ocr", "api/ocr/batch") and request.method == "POST":
            jid = request.query_params.get("job_id") or _extract_job_id_from_body(body)
            if jid:
                STATE.bind_job(jid, worker.name)

        target_url = f"{worker.url}{path_with_query}"
        read_timeout = max(1800, STATE.request_timeout) if full_path.startswith("api/ocr/batch") else STATE.request_timeout
        t0 = time.perf_counter()
        with STATE.lock:
            worker.active_requests += 1
            worker.total_requests += 1

        try:
            upstream = await asyncio.to_thread(
                STATE.session.request,
                method=request.method,
                url=target_url,
                headers=fwd_headers,
                data=body if body else None,
                timeout=(10, read_timeout),
                allow_redirects=False,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            with STATE.lock:
                worker.active_requests = max(0, worker.active_requests - 1)
                worker.total_latency_ms += elapsed_ms
                worker.healthy = True

            resp_headers = {
                k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP_HEADERS
            }
            resp_headers["X-Served-By"] = worker.name
            return Response(
                content=upstream.content,
                status_code=upstream.status_code,
                headers=resp_headers,
                media_type=upstream.headers.get("content-type"),
            )
        except requests.exceptions.ReadTimeout as exc:
            with STATE.lock:
                worker.active_requests = max(0, worker.active_requests - 1)
                worker.error_count += 1
            raise HTTPException(
                status_code=504,
                detail=f"Proses OCR melebihi batas tunggu Load Balancer ({read_timeout} dtk), namun worker masih menyelesaikannya di latar belakang. Cek menu Monitor Batch. ({exc})",
            )
        except Exception as exc:
            last_exc = exc
            with STATE.lock:
                worker.active_requests = max(0, worker.active_requests - 1)
                worker.error_count += 1
                worker.healthy = False
                worker.last_error = str(exc)[:120]
            continue

    raise HTTPException(
        status_code=503,
        detail=f"Semua worker OCR tidak dapat dijangkau. Error terakhir: {last_exc}",
    )
